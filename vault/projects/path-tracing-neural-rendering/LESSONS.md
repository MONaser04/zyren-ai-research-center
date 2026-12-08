# Verified Atomic Lessons (`LESSONS.md`)

> Bounded atomic playbook (ACE/MCE discipline). Hard cap: **<= 30 active rules** and **< 1,500 tokens**. When full, evict or merge a weaker rule before adding a new one. Every edit requires human `git diff` approval.

- **[L-001]** Never trust `pymupdf4llm` output for display equations in non-arXiv PDFs (0.29/10 in `pdf-parse-bench`); always run `zrc zoom` to visually inspect formulas.
- **[L-002]** Never rely on `shape.text` alone for `.pptx` lecture slides (`python-pptx` silently drops `a14:m / m:oMath` equations); verify `[HAS_MATH_OR_FIGURE]` tags and extracted OMML math.
- **[L-003]** Always inspect the 4-panel visual diagnostic contact sheet emitted by `zrc eval`; scalar PSNR hides fireflies, localized energy leaks, and bias floors.
