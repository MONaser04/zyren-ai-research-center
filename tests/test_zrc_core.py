"""Core multimodal ingestion, SQLite WAL+FTS5 concurrency, lazy zoom, and MCP bridge tests."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf as fitz
from pptx import Presentation

from zrc.config import BudgetConfig, ZRCPaths
from zrc.ingest.arxiv import ingest_arxiv
from zrc.ingest.auto import ingest_auto
from zrc.ingest.pdf import ingest_pdf
from zrc.ingest.pptx import ingest_pptx
from zrc.ingest.repos import ingest_repo, search_repos_live
from zrc.ingest.video import ingest_video
from zrc.ingest.web import ingest_web
from zrc.ingest.zoom import zoom_source
from zrc.mcp_bridge import TOOLS, handle_mcp_request
from zrc.storage.blobs import enforce_lru_cache
from zrc.storage.db import ZRCIndexDB


def _make_sample_pdf(path: Path) -> Path:
    doc = fitz.open()
    page1 = doc.new_page(width=600, height=800)
    page1.insert_text((72, 90), "Path Tracing and Multiple Importance Sampling (MIS)")
    page1.insert_text((72, 130), "Eq. (1): L_o(x, wo) = integral BRDF f_r(wo, wi) cos(theta) d_omega")
    # Draw vector box simulating a figure/chart
    for i in range(20):
        page1.draw_line((72 + i * 5, 200), (72 + i * 5, 280))
    doc.set_toc([[1, "1. Light Transport & MIS", 1]])
    doc.save(str(path))
    doc.close()
    return path


def _make_pptx_with_omml(path: Path) -> Path:
    """Create a real .pptx and inject a native PowerPoint a14:m / m:oMath equation inside mc:AlternateContent."""
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "SIGGRAPH Lecture: Microfacet GGX"
    slide.placeholders[1].text = "Standard slide body text discussing VNDF sampling."
    slide.notes_slide.notes_text_frame.text = "Speaker note: emphasize grazing angle energy loss."
    tmp_path = path.with_suffix(".raw.pptx")
    prs.save(str(tmp_path))

    # Inject native PowerPoint OMML equation wrapped in mc:AlternateContent (exact docling#4603 structure)
    omml_snippet = (
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<mc:Choice Requires=\"a14\">"
        "<a14:m><m:oMath>"
        "<m:r><m:t>f_r(wo,wi)=D(h)G(wo,wi)F(wo,h)/(4*ndotv*ndotl)</m:t></m:r>"
        "</m:oMath></a14:m>"
        "</mc:Choice>"
        "</mc:AlternateContent>"
    )
    with zipfile.ZipFile(tmp_path, "r") as zin, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "ppt/slides/slide1.xml":
                xml_str = data.decode("utf-8")
                xml_str = xml_str.replace("</p:spTree>", omml_snippet + "</p:spTree>")
                data = xml_str.encode("utf-8")
            zout.writestr(item, data)
    tmp_path.unlink(missing_ok=True)
    return path


def test_pdf_ingest_search_and_lazy_zoom(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)
    budget = BudgetConfig()

    pdf_file = _make_sample_pdf(tmp_path / "mis_paper.pdf")
    info = ingest_pdf(paths, db, pdf_file, title="MIS Light Transport")
    assert info["pages"] == 1
    assert info["flagged_zoom_pages"] == 1

    hits = db.search_lexical("Multiple Importance Sampling")
    assert len(hits) >= 1
    assert "NEEDS_VISUAL_ZOOM_FOR_DISPLAY_MATH" in hits[0].flags

    zoomed = zoom_source(paths, db, budget, info["source_id"], "1", bbox=(0.0, 0.0, 1.0, 0.5))
    img_path = Path(zoomed["image_path"])
    assert img_path.exists()
    assert img_path.suffix == ".webp"
    assert zoomed["cache_hit"] is False

    # Second identical call hits LRU cache
    zoomed2 = zoom_source(paths, db, budget, info["source_id"], "1", bbox=(0.0, 0.0, 1.0, 0.5))
    assert zoomed2["cache_hit"] is True


def test_zoom_canonical_cache_key_prevents_duplicate_renders(tmp_path: Path) -> None:
    """Equivalent target spellings ('1', 'page:1', 'PAGE:01', 'p1') & full-page bbox must share ONE WebP."""
    from zrc.ingest.zoom import _canonicalize_target

    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)
    budget = BudgetConfig()

    pdf_file = _make_sample_pdf(tmp_path / "gris_paper.pdf")
    info = ingest_pdf(paths, db, pdf_file, title="GRIS Test")
    sid = info["source_id"]

    first = zoom_source(paths, db, budget, sid, "1")
    assert first["cache_hit"] is False
    assert first["canonical_target"] == "page:1"
    assert "__page-1__" in Path(first["image_path"]).name

    for variant, box in [
        ("page:1", None),
        ("PAGE:01", None),
        (" 1 ", None),
        ("p1", None),
        ("p.1", (0.0, 0.0, 1.0, 1.0)),
        ("1", (0, 0, 1, 1)),
    ]:
        hit = zoom_source(paths, db, budget, sid, variant, bbox=box)
        assert hit["cache_hit"] is True, f"Expected cache hit for variant={variant!r}, bbox={box!r}"
        assert hit["image_path"] == first["image_path"]
        assert hit["canonical_target"] == "page:1"

    # Exactly ONE WebP file should exist in zoom_cache for all 7 calls
    assert len(list(paths.zoom_cache.glob("*.webp"))) == 1

    # Sub-crop gets its own cache entry and float noise rounds cleanly
    crop1 = zoom_source(paths, db, budget, sid, "page:1", bbox=(0.0, 0.2, 1.0, 0.8))
    crop2 = zoom_source(paths, db, budget, sid, "1", bbox=(0.0, 0.20001, 1.0, 0.79999))
    assert crop1["cache_hit"] is False
    assert crop2["cache_hit"] is True
    assert crop2["image_path"] == crop1["image_path"]
    assert len(list(paths.zoom_cache.glob("*.webp"))) == 2

    # Video timestamp normalization
    ts_variants = ["00:00:01", "ts:00:00:01", "0:01", "1", "ts:00:00:01-00:00:05"]
    assert len({_canonicalize_target("video", v)[0] for v in ts_variants}) == 1


def test_pptx_omml_math_not_silently_dropped(tmp_path: Path) -> None:
    """Regression test for docling#4603 / python-pptx#947 OMML silent equation drop."""
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    deck = _make_pptx_with_omml(tmp_path / "ggx_course.pptx")
    info = ingest_pptx(paths, db, deck, title="GGX Course")
    assert info["slides"] == 1
    assert info["omml_equations_extracted"] >= 1
    assert info["flagged_slides"] == 1

    hits = db.search_lexical("ndotv ndotl")
    assert len(hits) == 1
    assert "HAS_MATH_OR_FIGURE" in hits[0].flags
    assert "OMML_EXTRACTED" in hits[0].flags


def test_arxiv_raw_latex_ingest(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    tex_content = (
        "\\documentclass{article}\n"
        "\\title{Unbiased ReSTIR Path Guiding}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "We derive an unbiased reservoir estimator.\n"
        "\\section{Estimator}\n"
        "\\begin{equation} W = \\frac{1}{\\hat{p}(y)} \\sum_i w_i \\end{equation}\n"
        "\\end{document}\n"
    ).encode("utf-8")

    tar_path = tmp_path / "2601.99999.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        ti = tarfile.TarInfo("main.tex")
        ti.size = len(tex_content)
        tf.addfile(ti, io.BytesIO(tex_content))

    info = ingest_arxiv(paths, db, arxiv_id="2601.99999", local_source_file=tar_path)
    assert info["title"] == "Unbiased ReSTIR Path Guiding"
    assert info["chunks"] == 2
    hits = db.search_lexical("reservoir estimator")
    assert len(hits) >= 1
    assert "ARXIV_RAW_LATEX" in hits[0].flags


def test_video_ingest_and_lazy_ffmpeg_zoom(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return  # Skip frame extraction check only if ffmpeg absent

    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)
    budget = BudgetConfig()

    vid_path = tmp_path / "lecture.mp4"
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=10",
            "-pix_fmt", "yuv420p", str(vid_path),
        ],
        capture_output=True,
        check=True,
    )
    srt_path = tmp_path / "lecture.srt"
    srt_path.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nWelcome to Manifold Next Event Estimation for caustics.\n",
        encoding="utf-8",
    )

    info = ingest_video(paths, db, vid_path, transcript_path=srt_path, title="Caustics Lecture")
    assert info["chunks"] >= 1
    hits = db.search_lexical("Manifold Next Event Estimation")
    assert len(hits) == 1

    zoomed = zoom_source(paths, db, budget, info["source_id"], "00:00:01")
    assert Path(zoomed["image_path"]).exists()
    assert Path(zoomed["image_path"]).stat().st_size > 100


def test_repo_ingest_and_fallback_search(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    src_repo = tmp_path / "mini_mitsuba"
    src_repo.mkdir()
    (src_repo / "bsdf.slang").write_text(
        "float eval_vndf_pdf(float3 wo, float3 wm) { return max(0.0, wo.z) * 0.318309886; }\n",
        encoding="utf-8",
    )
    info = ingest_repo(paths, db, str(src_repo), name="mini-mitsuba")
    assert info["indexed_files"] == 1
    hits = search_repos_live(paths, "eval_vndf_pdf")
    assert len(hits) == 1
    assert "bsdf.slang:1" in hits[0].location


def test_sqlite_wal_8_worker_concurrency(tmp_path: Path) -> None:
    """Verify zero SQLITE_BUSY lock crashes across 8 concurrent readers/writers (swarm stress test)."""
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    def _worker(idx: int) -> int:
        db.upsert_source(
            source_id=f"doc:{idx}",
            kind="pdf",
            title=f"Worker Paper {idx}",
            sha256=f"{idx:064d}",
            blob_path=f".zrc/blobs/{idx}.pdf",
            ingested_at="2026-12-07T00:00:00Z",
            chunks=[
                {
                    "location": "page:1",
                    "heading": "Intro",
                    "content": f"Worker {idx} analyzes neural radiance caching and MIS variance.",
                    "flags": [],
                }
            ],
        )
        return len(db.search_lexical("neural radiance caching"))

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_worker, range(8)))
    assert all(r >= 1 for r in results)
    assert db.stats()["sources"] == 8


def test_lru_cache_eviction_and_mcp_bridge(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    # Verify MCP bridge exposes strictly 2 ultra-thin tools
    assert len(TOOLS) == 2
    init_resp = handle_mcp_request({"id": 1, "method": "initialize"}, paths)
    assert init_resp["result"]["serverInfo"]["name"] == "zrc-mcp-bridge"
    list_resp = handle_mcp_request({"id": 2, "method": "tools/list"}, paths)
    assert len(list_resp["result"]["tools"]) == 2
    status_resp = handle_mcp_request(
        {"id": 3, "method": "tools/call", "params": {"name": "zrc_eval_status", "arguments": {}}},
        paths,
    )
    parsed = json.loads(status_resp["result"]["content"][0]["text"])
    assert "index_stats" in parsed

    # LRU cache check
    f1 = paths.zoom_cache / "a.bin"
    f1.write_bytes(b"x" * 1024)
    evicted = enforce_lru_cache(paths.zoom_cache, max_mb=1)
    assert evicted == 0


def test_smart_3_tier_deduplication_and_folder_auto_ingest(tmp_path: Path) -> None:
    """
    Verify all 3 deduplication intelligence cases:
    1. Same file renamed -> skipped via exact_file_sha256
    2. Re-saved / metadata-edited file with identical text -> skipped via normalized_content_sha256
    3. Same filename with DIFFERENT content -> BOTH ingested safely without overwriting
    """
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    drop_dir = tmp_path / "agent_downloads"
    sub_a = drop_dir / "batch_a"
    sub_b = drop_dir / "batch_b"
    sub_a.mkdir(parents=True)
    sub_b.mkdir(parents=True)

    # Case 1: Identical PDF saved under two completely different names
    pdf_orig = _make_sample_pdf(sub_a / "original_paper.pdf")
    pdf_renamed = sub_b / "totally_different_title.pdf"
    shutil.copy2(pdf_orig, pdf_renamed)

    # Case 2: Re-saved Markdown with extra whitespace/case differences (different file SHA, same normalized content)
    (sub_a / "notes_v1.md").write_text(
        "ReSTIR GI uses spatiotemporal reservoir resampling for real-time diffuse global illumination.\n",
        encoding="utf-8",
    )
    (sub_b / "renamed_notes_copy.md").write_text(
        "  RESTIR GI   uses   spatiotemporal reservoir resampling for real-time diffuse global illumination!  ",
        encoding="utf-8",
    )

    # Case 3: IDENTICAL filename (`lecture.md`) in two folders with DIFFERENT content -> MUST keep both!
    (sub_a / "lecture.md").write_text(
        "Course A: Photon mapping and progressive photon beams for participating media.\n",
        encoding="utf-8",
    )
    (sub_b / "lecture.md").write_text(
        "Course B: 3D Gaussian Splatting adaptive density control and spherical harmonics.\n",
        encoding="utf-8",
    )

    # Also include a .pptx with OMML math inside the same folder
    _make_pptx_with_omml(sub_a / "slides.pptx")

    # Single-file mode first on pdf_orig
    single_res = ingest_auto(paths, db, pdf_orig)
    assert single_res["mode"] == "file"
    assert single_res["ingested"] == 1

    # Full recursive folder mode across everything
    folder_res = ingest_auto(paths, db, drop_dir)
    assert folder_res["mode"] == "folder"
    assert folder_res["errors"] == 0
    # 4 unique new files ingested (notes_v1, lecture A, lecture B, slides.pptx);
    # 3 duplicates skipped (pdf_orig already in DB, pdf_renamed exact match, renamed_notes_copy content match)
    assert folder_res["ingested"] == 4
    assert folder_res["skipped_duplicates"] == 3

    # Verify BOTH same-filename/different-content lectures are searchable!
    assert len(db.search_lexical("progressive photon beams")) == 1
    assert len(db.search_lexical("adaptive density control")) == 1


def test_web_page_archive_search_and_dedup(tmp_path: Path) -> None:
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    sample_html = """
    <html><head><title>NVIDIA Neural Shading Blog</title><script>var x=1;</script></head>
    <body><h1>Neural Materials in Slang</h1>
    <p>Inline neural networks in neural.slang accelerate material evaluation on tensor cores.</p>
    </body></html>
    """
    r1 = ingest_web(
        paths,
        db,
        url="https://developer.nvidia.com/blog/neural-shading",
        raw_html=sample_html,
        notes="Checked during sweep; useful kernel benchmark reference.",
    )
    assert r1["status"] == "INGESTED"
    assert len(db.search_lexical("neural.slang tensor cores")) == 1

    # Re-ingesting same content under a different tracking URL skips cleanly via normalized content hash
    r2 = ingest_web(
        paths,
        db,
        url="https://developer.nvidia.com/blog/neural-shading?utm_source=mirror",
        raw_html=sample_html.replace("<h1>", "  <h1>  "),
        notes="Checked during sweep; useful kernel benchmark reference.",
    )
    assert r2["status"] == "SKIPPED_DUPLICATE"
    assert r2["match_type"] == "normalized_content_sha256"


def test_docx_with_omml_and_csv_json_auto_ingest(tmp_path: Path) -> None:
    """Verify .docx (including Word m:oMath equations), .csv, and .json drop-in ingestion."""
    paths = ZRCPaths(tmp_path)
    paths.ensure_dirs()
    db = ZRCIndexDB(paths.db_path)

    drop = tmp_path / "opencode_drop"
    drop.mkdir()

    # Minimal valid Word .docx with both normal paragraph text and native OMML equation
    docx_path = drop / "derivation.docx"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<w:body>"
        "<w:p><w:r><w:t>Path Guiding Variance Derivation</w:t></w:r></w:p>"
        "<w:p><m:oMath><m:r><m:t>Var(F)=E[F^2]-E[F]^2</m:t></m:r></m:oMath></w:p>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)

    (drop / "benchmarks.csv").write_text("scene,psnr_db,spp\ncornell,34.2,64\n", encoding="utf-8")
    (drop / "params.json").write_text('{"integrator": "restir_pt", "m_cap": 20}\n', encoding="utf-8")

    res = ingest_auto(paths, db, drop)
    assert res["ingested"] == 3
    assert res["errors"] == 0
    assert len(db.search_lexical("Path Guiding Variance")) == 1
    assert len(db.search_lexical("restir_pt")) == 1
    assert len(db.search_lexical("cornell")) == 1


