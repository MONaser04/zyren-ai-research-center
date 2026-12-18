const CSRF = document.querySelector('meta[name="zrc-csrf"]').getAttribute("content");
let latestSnap = null;
let eventFilter = "ALL";
let modalityFilter = "all";
let feedPage = 1;
let topicsCache = [];
let topicFormInitialized = false;
let limitsFormInitialized = false;
let floorInputInitialized = false;
let feedScope = "topic";
let allScopeSnap = null;
let lastActiveTopic = null;

function formatCountdown(targetEpoch) {
  if (!targetEpoch) return "—";
  const sec = Math.max(0, Math.floor(targetEpoch - Date.now() / 1000));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function relativeTime(isoStr) {
  if (!isoStr) return "—";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return isoStr;
  const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
  if (diffSec < 60) return "Just now";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}

function humanKind(kind, modality) {
  if (kind === "github_repo" || modality === "code") return { label: "GitHub Code", cls: "info" };
  if (modality === "paper" || kind === "pdf" || kind === "arxiv_latex") return { label: "Research Paper", cls: "busy" };
  if (modality === "video" || kind === "video_transcript") return { label: "Video Talk", cls: "ok" };
  return { label: "Article", cls: "warn" };
}

function switchTab(name) {
  document.querySelectorAll(".tab-view").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".nav-tab").forEach((el) => el.classList.remove("active"));
  const view = document.getElementById(`tab-${name}`);
  const btn = document.querySelector(`.nav-tab[data-tab="${name}"]`);
  if (view) view.classList.add("active");
  if (btn) btn.classList.add("active");
}

function renderResearchCard(item) {
  const k = humanKind(item.kind, item.modality);
  const pct = Math.round(Number(item.scores?.final ?? item.final_score ?? 0) * 100);
  let syncLabel = "✓ Synced in ZRC";
  let syncCls = "ok";
  if (!item.in_zrc) {
    if (item.state === "RUNNING") {
      syncLabel = "Downloading Now";
      syncCls = "busy";
    } else if (item.state === "QUEUED") {
      syncLabel = "Queued in SQLite";
      syncCls = "warn";
    } else {
      syncLabel = "Awaiting ZRC Sync";
      syncCls = "warn";
    }
  }
  const summary =
    item.summary ||
    (item.in_zrc
      ? `Collected from ${item.source} and indexed cleanly in ZRC v1.1.`
      : `Saved safely from ${item.source} — pending automatic sync into ŽYREN AI Research Center.`);
  const topicPill =
    feedScope === "all" && item.topic_slug
      ? `<span class="mini-pill info">${esc(item.topic_slug)}</span>`
      : "";
  const tierPill =
    String(item.scope_tier || "CORE").toUpperCase() === "ADJACENT"
      ? `<span class="mini-pill warn" title="Downstream application or shallow/personal repo (isolated from Core Vault)">Adjacent</span>`
      : "";
  return `
    <article class="frame-card research-card">
      <div class="research-meta-top">
        <div class="research-badges">
          <span class="mini-pill ${k.cls}">${esc(k.label)}</span>
          <span class="mini-pill ${syncCls}">${esc(syncLabel)}</span>
          ${tierPill}
          ${topicPill}
        </div>
        <span class="match-badge">${pct}% Relevance Match</span>
      </div>
      <a class="research-title" href="${esc(item.canonical_url)}" target="_blank" rel="noopener">${esc(item.title)}</a>
      <p class="research-summary">${esc(summary)}</p>
      <div class="research-foot">
        <span>Source: <strong>${esc(item.source)}</strong> · Published ${esc(item.published_date || "recent")}</span>
        <span>Added ${esc(relativeTime(item.updated_at))}</span>
      </div>
    </article>`;
}

function renderSnapshot(snap) {
  latestSnap = snap;
  const busy = Boolean(snap.action_state?.busy);
  const cont = snap.continuous_state || {};
  const contActive = Boolean(cont.active);
  const overall = (snap.overall_status || "HEALTHY").toLowerCase();
  const sched = snap.schedule || {};
  const counts = snap.counts || {};
  const items = snap.recent_items || [];
  const sources = snap.sources || [];
  const alerts = snap.alerts || [];

  // Top Status Pill & Home Screen Controls (Start Continuous / Run 1 Cycle / Stop / Background Schedule)
  const pill = document.getElementById("top-status-pill");
  const pillText = document.getElementById("top-status-text");
  const startContBtn = document.getElementById("btn-start-cont");
  const runBtn = document.getElementById("btn-run-once");
  const runLbl = document.getElementById("btn-run-label");
  const stopBtn = document.getElementById("btn-stop-run");
  const toggleBtn = document.getElementById("btn-toggle-247");
  const toggleLbl = document.getElementById("btn-247-label");

  if (busy || contActive) {
    pill.className = "status-pill running";
    pillText.textContent = contActive ? `Continuous · Cycle #${cont.cycle_count || 1}` : "Harvesting Now";
    startContBtn.disabled = true;
    runBtn.disabled = true;
    runLbl.textContent = busy ? "Running Cycle..." : "Continuous Active";
    stopBtn.classList.remove("hidden");
    if (contActive) {
      if (cont.mode) document.getElementById("sel-mode").value = cont.mode;
      if (cont.interval_minutes !== undefined) document.getElementById("sel-interval").value = String(cont.interval_minutes);
      if (cont.duration_hours !== undefined) document.getElementById("sel-duration").value = String(cont.duration_hours);
    }
  } else {
    startContBtn.disabled = false;
    runBtn.disabled = false;
    runLbl.textContent = "⚡ Run 1 Cycle Only";
    stopBtn.classList.add("hidden");
    if (overall === "error") {
      pill.className = "status-pill error";
      pillText.textContent = "Error";
    } else if (overall === "degraded") {
      pill.className = "status-pill degraded";
      pillText.textContent = "Attention Needed";
    } else {
      pill.className = "status-pill healthy";
      pillText.textContent = "All Systems Healthy";
    }
  }

  if (sched.enabled) {
    toggleBtn.className = "btn btn-schedule-on";
    toggleLbl.textContent = "⏸ Pause Background Schedule";
  } else {
    toggleBtn.className = "btn btn-schedule-off";
    toggleLbl.textContent = "▶ Enable Background Schedule";
  }

  document.getElementById("nav-feed-count").textContent = snap.total_feed_items ?? items.length;
  document.getElementById("nav-alert-dot").classList.toggle("hidden", alerts.length === 0);

  // Hero: What is happening RIGHT NOW?
  const activeTopic = snap.active_topic || "path-tracing-neural-rendering";
  if (lastActiveTopic && lastActiveTopic !== activeTopic) {
    topicFormInitialized = false;
    floorInputInitialized = false;
    feedPage = 1;
    allScopeSnap = null;
  }
  lastActiveTopic = activeTopic;
  document.getElementById("hero-topic").textContent = activeTopic;

  // Navbar isolated project switcher
  const navTopicSel = document.getElementById("nav-topic-select");
  const topicSums = snap.topics_summary || (snap.topics_detail || []).map((t) => ({ slug: t.slug, promoted: 0 }));
  if (navTopicSel && topicSums.length > 0 && document.activeElement !== navTopicSel) {
    navTopicSel.innerHTML = topicSums
      .map(
        (t) =>
          `<option value="${esc(t.slug)}" ${t.slug === activeTopic ? "selected" : ""}>${esc(t.slug)} (${Number(t.promoted || 0)})</option>`
      )
      .join("");
    navTopicSel.value = activeTopic;
  }
  document.getElementById("hero-next-run").textContent = contActive
    ? cont.phase === "running_cycle"
      ? `Running Cycle #${cont.cycle_count}`
      : `In ${formatCountdown(cont.next_cycle_epoch)}`
    : sched.enabled
      ? sched.next_run || "Every Hour"
      : "Manual Only";
  const lastRun = (snap.runs || []).find((r) => r.status !== "RUNNING") || (snap.runs || [])[0];
  const paceTxt = cont.interval_minutes === 0 ? "Continuous Stream" : `Every ${cont.interval_minutes}m`;
  document.getElementById("hero-last-run").textContent = contActive && cont.ends_at_epoch > 0
    ? `Auto-stops in ${formatCountdown(cont.ends_at_epoch)} · ${paceTxt}`
    : lastRun
      ? `Last completed: ${relativeTime(lastRun.finished_at || lastRun.started_at)} (${lastRun.accepted_count} saved)`
      : "No completed runs yet";

  const drillSum = snap.drill_summary || {};
  const progressWrap = document.getElementById("live-progress-wrap");
  if (busy || contActive) {
    progressWrap.classList.remove("hidden");
    if (busy) {
      const elapsed = Math.max(1, Math.floor(Date.now() / 1000 - (snap.action_state.started_epoch || Date.now() / 1000)));
      const liveSrc = drillSum.live_source ? `${String(drillSum.live_source).toUpperCase()} @ ` : "";
      const digHint = drillSum.all_exhausted
        ? `Checking for new releases (Archive done to ${drillSum.floor_date || "2018-01-01"})`
        : drillSum.current_digging_date
          ? `Digging ${liveSrc}${drillSum.current_digging_date} → ${drillSum.floor_date || "2018-01-01"}`
          : "Harvesting Research Live Right Now...";
      document.getElementById("hero-title").textContent = contActive
        ? `Cycle #${cont.cycle_count} Active — ${digHint}`
        : digHint;
      document.getElementById("live-elapsed").textContent = `Active task: ${snap.action_state.last_action} · ${elapsed}s elapsed · Auto-syncing to ZRC`;
    } else {
      const stopTxt = cont.ends_at_epoch > 0 ? `Auto-stops in ${formatCountdown(cont.ends_at_epoch)}` : "Running until you click Stop";
      if (drillSum.all_exhausted) {
        document.getElementById("hero-title").textContent = `Archive Complete (to ${drillSum.floor_date || "2018-01-01"}) — Watching for New Releases`;
        document.getElementById("live-elapsed").textContent = `Next fresh-release check in ${formatCountdown(cont.next_cycle_epoch)} · Historical dig 100% done (15m quiet-hour pause avoids API rate limits) · ${stopTxt}`;
      } else {
        document.getElementById("hero-title").textContent = `Continuous Mode Active — Waiting for Cycle #${(cont.cycle_count || 0) + 1}`;
        document.getElementById("live-elapsed").textContent = `Next cycle in ${formatCountdown(cont.next_cycle_epoch)} · ${drillSum.wait_reason || stopTxt}`;
      }
    }
  } else {
    progressWrap.classList.add("hidden");
    document.getElementById("hero-title").textContent = drillSum.all_exhausted
      ? `Archive Complete to ${drillSum.floor_date || "2018-01-01"} — Watching New Releases`
      : sched.enabled
        ? "Ready — Click Start Continuous Now or Wait for Auto-Schedule"
        : "Ready — Click Start Continuous Now to Begin Harvesting";
  }

  // Hero Historical Drill Status Strip (always visible!)
  const drillBar = document.getElementById("hero-drill-strip");
  if (drillBar) {
    const pct = Number(drillSum.percent_complete || 0);
    const doneAll = Boolean(drillSum.all_exhausted);
    drillBar.classList.toggle("complete", doneAll);
    const badge = document.getElementById("hero-drill-badge");
    badge.className = `mini-pill ${doneAll ? "ok" : drillSum.active_sources > 0 ? "busy" : "info"}`;
    badge.textContent = doneAll ? "✓ ARCHIVE 100%" : drillSum.total_sources > 0 ? `⛏ DIGGING ${pct}%` : "READY TO DIG";
    document.getElementById("hero-drill-title").textContent = drillSum.status_label || "Historical Backfill Ready";
    document.getElementById("hero-drill-stats").textContent = drillSum.total_sources > 0
      ? `${drillSum.exhausted_sources}/${drillSum.total_sources} sources done · ${drillSum.done_queries}/${drillSum.total_queries} queries · ${(drillSum.total_scanned || 0).toLocaleString()} scanned`
      : "No cursors yet";
    document.getElementById("hero-drill-fill").style.width = `${pct}%`;
    document.getElementById("hero-drill-reason").textContent = drillSum.wait_reason || "";
  }
  const floorInp = document.getElementById("inp-floor-year");
  if (floorInp && drillSum.floor_date && !floorInputInitialized && document.activeElement !== floorInp) {
    floorInp.value = String(drillSum.floor_date).slice(0, 4);
    floorInputInitialized = true;
  }

  // 4 Simple Human Metrics
  const totalSynced = (counts.PROMOTED || 0) + (counts.COMMITTED || 0);
  const queuedCnt = (counts.QUEUED || 0) + (counts.RUNNING || 0);
  const okSources = sources.filter((s) => s.last_status === "ok").length;
  document.getElementById("m-synced").textContent = totalSynced;
  document.getElementById("m-queued").textContent = queuedCnt;
  document.getElementById("m-sources").textContent = sources.length ? `${okSources} / ${sources.length}` : "Ready";
  document.getElementById("m-schedule").textContent = sched.enabled ? "ON" : "PAUSED";
  document.getElementById("live-updated-label").textContent = `Live · Updated ${relativeTime(snap.ts_utc)}`;

  // Alerts Strip (only shown if needed)
  const alertHtml = alerts
    .map(
      (a) => `<div class="alert-item ${esc(a.severity)}">
        <div><strong>${esc(a.title)}</strong><span>${esc(a.detail)}</span></div>
        <span class="mini-pill warn">${esc(a.severity.toUpperCase())}</span>
      </div>`
    )
    .join("");
  for (const id of ["live-alert-strip", "system-alerts-strip"]) {
    const box = document.getElementById(id);
    if (alerts.length > 0) {
      box.classList.remove("hidden");
      box.innerHTML = alertHtml;
    } else {
      box.classList.add("hidden");
      box.innerHTML = "";
    }
  }

  // 4 Agents Live Strip
  const srcMap = Object.fromEntries(sources.map((s) => [s.source, s]));
  const setAgent = (prefix, status, pillTextVal, metaVal) => {
    const p = document.getElementById(`${prefix}-pill`);
    p.className = `mini-pill ${status}`;
    p.textContent = pillTextVal;
    document.getElementById(`${prefix}-meta`).textContent = metaVal;
  };
  const nim = snap.nim || {};
  setAgent(
    "ag-planner",
    busy ? "busy" : nim.circuit_open ? "warn" : "ok",
    busy ? "Working" : nim.circuit_open ? "Fallback" : "Ready",
    `${nim.daily_calls || 0} AI calls today · Super 120B (High)`
  );
  const acadSources = ["arxiv", "openalex", "hf_papers", "openreview", "crossref"];
  const acadOkCnt = acadSources.filter((s) => srcMap[s]?.last_status === "ok").length;
  setAgent(
    "ag-academic",
    busy ? "busy" : acadOkCnt > 0 ? "ok" : "warn",
    busy ? "Searching" : acadOkCnt > 0 ? `Online (${acadOkCnt}/5)` : "Ready",
    "arXiv · OpenAlex · HF Papers · OpenReview · Crossref"
  );
  const vidSources = ["youtube_search", "youtube_rss", "media_ccc", "peertube", "youtube_oembed"];
  const vidOkCnt = vidSources.filter((s) => srcMap[s]?.last_status === "ok").length;
  setAgent(
    "ag-video",
    busy ? "busy" : vidOkCnt > 0 ? "ok" : "warn",
    busy ? "Scanning" : vidOkCnt > 0 ? `Online (${vidOkCnt})` : "Ready",
    "YouTube Topic Search · Cross-Modal · media.ccc · PeerTube"
  );
  const webSources = ["github", "hf_hub", "hacker_news", "stackexchange", "lobsters", "blogs_rss", "tavily"];
  const webOkCnt = webSources.filter((s) => srcMap[s]?.last_status === "ok").length;
  setAgent(
    "ag-web",
    busy ? "busy" : webOkCnt > 0 ? "ok" : "warn",
    busy ? "Scanning" : webOkCnt > 0 ? `Online (${webOkCnt})` : "Ready",
    "GitHub · HF Hub · HN · StackExchange · Lobste.rs"
  );

  // Dual-Direction Backward Drill Progress Strip
  const drillSecTitle = document.getElementById("drill-section-title");
  if (drillSecTitle && drillSum.floor_date) {
    drillSecTitle.textContent = drillSum.all_exhausted
      ? `Historical Backfill Depth (Today → ${drillSum.floor_date} · 100% Complete)`
      : `Historical Backfill Depth (Today → ${drillSum.floor_date} · ${drillSum.percent_complete || 0}%)`;
  }
  const drillEl = document.getElementById("drill-grid");
  const drills = snap.drill_progress || [];
  if (drills.length === 0) {
    drillEl.innerHTML = `<div class="frame-card agent-card"><div class="mono-muted">Click <strong>▶ Start Now</strong> to begin Forward Watch + Backward Historical Drill.</div></div>`;
  } else {
    drillEl.innerHTML = drills
      .map((d) => {
        const isDone = d.status === "EXHAUSTED";
        const isChrono = d.traversal_mode === "chronological";
        const stCls = isDone ? "ok" : d.status === "ACTIVE" ? "busy" : "warn";
        const pct = Number(d.percent || (isDone ? 100 : 0));
        const stLabel = isDone ? "✓ DONE" : d.status === "ACTIVE" ? `⛏ DIGGING ${pct}%` : "COOLDOWN";
        const modeTag = isChrono ? "DATE DRILL" : "RELEVANCE";
        let dateHeadline = "";
        let subLine = "";
        if (!isChrono) {
          dateHeadline = isDone
            ? `Relevance Sweep Done`
            : `${pct}% · ${d.exhausted_queries || 0}/${d.total_queries || 0} Queries Done`;
          subLine = isDone
            ? `All ${d.total_queries || 0} queries completed`
            : d.last_polled_query
              ? `Now: "${d.last_polled_query}"`
              : "Queued for next cycle";
        } else {
          dateHeadline = isDone
            ? d.oldest_date
              ? `Reached ${d.oldest_date}`
              : `Reached ${d.floor_date || "2018-01-01"}`
            : d.oldest_date
              ? `Reached ${d.oldest_date} → ${d.floor_date || "2018-01-01"}`
              : d.last_polled_date
                ? `At ${d.last_polled_date} → ${d.floor_date || "2018-01-01"}`
                : "Queued (Waiting Turn)";
          if (isDone) {
            subLine = `All ${d.total_queries || 0} queries reached ${d.floor_date || "2018-01-01"}`;
          } else if (d.last_polled_date && d.last_polled_query) {
            subLine = `Now: "${d.last_polled_query}" @ ${d.last_polled_date}`;
          } else if (d.avg_date) {
            subLine = `Avg across ${d.total_queries || 0} queries: ${d.avg_date}`;
          } else {
            subLine = "Will start on next drill turn";
          }
        }
        return `<article class="frame-card agent-card">
          <div class="agent-top">
            <strong style="text-transform:uppercase; font-family:var(--font-mono); font-size:0.78rem; color:#A5B4FC;">${esc(d.source)}</strong>
            <span class="mini-pill ${stCls}">${esc(stLabel)}</span>
          </div>
          <div style="font-family:var(--font-display); font-size:1.05rem; font-weight:700; color:var(--ice);">
            ${esc(dateHeadline)}
          </div>
          <div style="font-family:var(--font-mono); font-size:0.74rem; color:#94A3B8; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${esc(subLine)}">
            ${esc(subLine)}
          </div>
          <div class="drill-mini-rail"><div class="drill-mini-fill ${isDone ? "done" : ""}" style="width:${pct}%"></div></div>
          <div class="agent-foot">${esc(modeTag)} · ${esc(d.exhausted_queries || 0)}/${esc(d.total_queries || 0)} queries · ${esc((d.items_scanned || 0).toLocaleString())} scanned</div>
        </article>`;
      })
      .join("");
  }

  // Latest Research on Overview (Top 5 Core items first)
  const overviewEl = document.getElementById("overview-feed");
  const coreItems = items.filter((it) => String(it.scope_tier || "CORE").toUpperCase() !== "ADJACENT");
  const overviewPool = coreItems.length > 0 ? coreItems : items;
  if (overviewPool.length === 0) {
    overviewEl.innerHTML = `<div class="frame-card empty-state">No research items collected yet. Click <strong>Run Now</strong> above to start your first live harvest.</div>`;
  } else {
    overviewEl.innerHTML = overviewPool.slice(0, 5).map(renderResearchCard).join("");
  }

  // Full Research Feed tab
  renderFullFeed();

  // Topic & Schedule Tab
  topicsCache = snap.topics_detail || [];
  if (!topicFormInitialized && topicsCache.length > 0) {
    const sel = document.getElementById("topic-select");
    sel.innerHTML =
      topicsCache
        .map((t) => `<option value="${esc(t.slug)}" ${t.slug === activeTopic ? "selected" : ""}>${esc(t.slug)}</option>`)
        .join("") + `<option value="__new__">+ Create New Research Topic...</option>`;
    const cur = topicsCache.find((t) => t.slug === activeTopic) || topicsCache[0];
    document.getElementById("topic-slug").value = cur.slug;
    document.getElementById("topic-prompt").value = cur.prompt;
    const tf = document.getElementById("topic-floor-date");
    if (tf) tf.value = cur.backfill_floor_date || "2018-01-01";
    topicFormInitialized = true;
  }
  document.getElementById("sched-state-val").textContent = sched.enabled ? `Active (${sched.status})` : `Paused (${sched.status})`;
  document.getElementById("sched-next-val").textContent = sched.next_run || "—";
  document.getElementById("sched-watermark").textContent = snap.watermark || "none";

  // System Diagnostics Tab
  const maxDaily = Number(nim.max_daily_calls || 0);
  document.getElementById("sys-rpm").textContent = `${nim.rpm_last_60s || 0} / ${nim.max_rpm || 30} RPM`;
  document.getElementById("sys-bar-rpm").style.width = `${Math.min(100, ((nim.rpm_last_60s || 0) / (nim.max_rpm || 30)) * 100)}%`;
  document.getElementById("sys-daily").textContent = maxDaily === 0
    ? `${nim.daily_calls || 0} / Unlimited`
    : `${nim.daily_calls || 0} / ${maxDaily}`;
  if (!limitsFormInitialized) {
    document.getElementById("inp-max-rpm").value = nim.max_rpm || 30;
    document.getElementById("inp-daily-cap").value = maxDaily;
    limitsFormInitialized = true;
  }
  document.getElementById("sys-circuit").textContent = nim.circuit_open ? "OPEN (Fallback Mode)" : "Healthy (Closed)";
  document.getElementById("sys-models-list").innerHTML = Object.entries(nim.models || {})
    .map(([role, val]) => `<div class="model-item"><strong>${esc(role)}</strong><span>${esc(val)}</span></div>`)
    .join("");
  document.getElementById("sys-secrets").innerHTML = Object.entries(snap.secrets || {})
    .map(([k, ok]) => `<span class="mini-pill ${ok ? "ok" : "warn"}">${ok ? "✓" : "○"} ${esc(k)}</span>`)
    .join("");
  const disk = snap.disk || {};
  document.getElementById("sys-disk-used").textContent = `${(disk.harvest_gb || 0).toFixed(2)} / ${disk.max_harvest_gb || 30} GB`;
  document.getElementById("sys-disk-free").textContent = `${(disk.free_gb || 0).toFixed(1)} GB Free`;
  const rt = snap.runtime || {};
  document.getElementById("sys-tools").textContent = `yt-dlp: ${rt.yt_dlp ? "OK" : "Missing"} · JS: ${rt.js_runtime || "Missing"}`;

  renderEvents();
  bindSpotlight();
}

function onFeedControlChange() {
  feedPage = 1;
  renderFullFeed();
}

function goToFeedPage(p) {
  feedPage = Math.max(1, Number(p) || 1);
  renderFullFeed();
  const top = document.getElementById("tab-feed");
  if (top) top.scrollIntoView({ behavior: "smooth", block: "start" });
}

function setModalityFilter(mod, el) {
  modalityFilter = mod;
  feedPage = 1;
  el.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  el.classList.add("active");
  renderFullFeed();
}

function renderFullFeed() {
  if (!latestSnap) return;
  const srcSnap = feedScope === "all" && allScopeSnap ? allScopeSnap : latestSnap;
  const rawItems = srcSnap.recent_items || [];
  const pendingItems = srcSnap.pending_items || [];

  // Update tier filter dropdown with live Core vs Adjacent counts
  const coreCount = rawItems.filter((it) => String(it.scope_tier || "CORE").toUpperCase() !== "ADJACENT").length;
  const adjCount = rawItems.length - coreCount;
  const tierSel = document.getElementById("feed-tier");
  const tierFilter = tierSel ? tierSel.value || "CORE" : "ALL";
  if (tierSel) {
    const prevTier = tierSel.value || "CORE";
    tierSel.innerHTML = [
      `<option value="CORE">Tier: Core Research (${coreCount})</option>`,
      `<option value="ADJACENT">Tier: Adjacent / Shallow (${adjCount})</option>`,
      `<option value="ALL">Tier: All Collected (${rawItems.length})</option>`,
    ].join("");
    tierSel.value = prevTier;
  }

  const allItems = rawItems.filter((it) => {
    const t = String(it.scope_tier || "CORE").toUpperCase();
    if (tierFilter === "CORE") return t !== "ADJACENT";
    if (tierFilter === "ADJACENT") return t === "ADJACENT";
    return true;
  });

  // Update live category count badges on every filter button
  const modCounts = { all: allItems.length, paper: 0, code: 0, video: 0, web: 0, pending: pendingItems.length };
  const activePool = modalityFilter === "pending" ? pendingItems : allItems;
  const sourceCounts = {};
  for (const it of allItems) {
    const m = it.modality || "web";
    if (m in modCounts) modCounts[m] += 1;
    else modCounts.web += 1;
  }
  for (const it of activePool) {
    const s = it.source || "unknown";
    sourceCounts[s] = (sourceCounts[s] || 0) + 1;
  }
  for (const key of ["all", "paper", "code", "video", "web", "pending"]) {
    const el = document.getElementById(`cnt-${key}`);
    if (el) el.textContent = modCounts[key];
  }

  // Pending Sync banner (shown only when viewing Pending Sync tab)
  const pendingBanner = document.getElementById("pending-sync-banner");
  if (pendingBanner) {
    if (modalityFilter === "pending") {
      const nRun = pendingItems.filter((i) => i.state === "RUNNING").length;
      const nReady = pendingItems.filter((i) => i.state === "COMMITTED").length;
      const nQueued = pendingItems.filter((i) => i.state === "QUEUED").length;
      pendingBanner.classList.remove("hidden");
      if (pendingItems.length === 0) {
        pendingBanner.innerHTML = `<div class="alert-item info"><div><strong>All Caught Up — 0 Items Pending Sync</strong><span>Every harvested item is already promoted and indexed inside ŽYREN AI Research Center (ZRC v1.0).</span></div><span class="mini-pill ok">SYNCED</span></div>`;
      } else {
        const syncBtn = nReady > 0
          ? `<button class="btn btn-primary" onclick="triggerAction('promote')">⬆ Sync ${nReady} Ready to ZRC Now</button>`
          : `<span class="mini-pill warn">AUTO-SYNC ON</span>`;
        pendingBanner.innerHTML = `<div class="alert-item warning"><div><strong>${pendingItems.length} Items Pending Sync to ŽYREN AI Research Center</strong><span>Downloading now: ${nRun} · Ready for ZRC sync: ${nReady} · Safe in SQLite Queue: ${nQueued}</span></div>${syncBtn}</div>`;
      }
    } else {
      pendingBanner.classList.add("hidden");
      pendingBanner.innerHTML = "";
    }
  }

  // Keep source filter dropdown populated with live per-source counts without losing user's selection
  const srcSel = document.getElementById("feed-source");
  if (srcSel) {
    const prevVal = srcSel.value || "all";
    const opts = [`<option value="all">All Sources (${activePool.length})</option>`];
    for (const [src, cnt] of Object.entries(sourceCounts).sort((a, b) => a[0].localeCompare(b[0]))) {
      opts.push(`<option value="${esc(src)}">${esc(src)} (${cnt})</option>`);
    }
    srcSel.innerHTML = opts.join("");
    srcSel.value = prevVal in sourceCounts || prevVal === "all" ? prevVal : "all";
  }

  const q = (document.getElementById("feed-search")?.value || "").trim().toLowerCase();
  const srcFilter = document.getElementById("feed-source")?.value || "all";
  const sortMode = document.getElementById("feed-sort")?.value || "added_desc";

  let list = activePool.filter((it) => {
    const m = it.modality || "web";
    if (modalityFilter !== "all" && modalityFilter !== "pending" && m !== modalityFilter) return false;
    if (srcFilter !== "all" && it.source !== srcFilter) return false;
    if (q && !`${it.title} ${it.summary} ${it.source}`.toLowerCase().includes(q)) return false;
    return true;
  });

  // Multi-criteria sorting
  const scoreOf = (it) => Number(it.scores?.final ?? it.final_score ?? 0);
  const pubOf = (it) => String(it.published_date || "0000-00-00");
  const addOf = (it) => String(it.updated_at || "");
  list = [...list].sort((a, b) => {
    if (sortMode === "relevance_desc") return scoreOf(b) - scoreOf(a);
    if (sortMode === "date_desc") return pubOf(b).localeCompare(pubOf(a));
    if (sortMode === "date_asc") return pubOf(a).localeCompare(pubOf(b));
    if (sortMode === "title_asc") return String(a.title || "").localeCompare(String(b.title || ""), undefined, { sensitivity: "base" });
    if (sortMode === "title_desc") return String(b.title || "").localeCompare(String(a.title || ""), undefined, { sensitivity: "base" });
    if (sortMode === "source_asc") return String(a.source || "").localeCompare(String(b.source || "")) || scoreOf(b) - scoreOf(a);
    return addOf(b).localeCompare(addOf(a));
  });

  const pageSize = Math.max(10, Math.min(90, Number(document.getElementById("feed-page-size")?.value || 20)));
  const totalFiltered = list.length;
  const totalPages = Math.max(1, Math.ceil(totalFiltered / pageSize));
  if (feedPage > totalPages) feedPage = totalPages;
  if (feedPage < 1) feedPage = 1;
  const startIdx = (feedPage - 1) * pageSize;
  const endIdx = Math.min(totalFiltered, startIdx + pageSize);
  const pageItems = list.slice(startIdx, endIdx);

  const lbl = document.getElementById("feed-showing-label");
  if (lbl) {
    lbl.textContent =
      totalFiltered === 0
        ? `· Showing 0 of ${activePool.length}`
        : `· Showing ${startIdx + 1}–${endIdx} of ${totalFiltered} (Page ${feedPage}/${totalPages})`;
  }

  const container = document.getElementById("full-feed-list");
  container.innerHTML =
    pageItems.length === 0
      ? `<div class="frame-card empty-state">${modalityFilter === "pending" ? "No pending items — everything is synced to ŽYREN AI Research Center." : "No matching research items found."}</div>`
      : pageItems.map(renderResearchCard).join("");

  // Render clean compact pagination bar
  const pagEl = document.getElementById("feed-pagination");
  if (pagEl) {
    if (totalPages <= 1) {
      pagEl.classList.add("hidden");
      pagEl.innerHTML = "";
    } else {
      pagEl.classList.remove("hidden");
      const nums = new Set([1, totalPages, feedPage - 1, feedPage, feedPage + 1]);
      const sorted = [...nums].filter((n) => n >= 1 && n <= totalPages).sort((a, b) => a - b);
      let btns = `<button class="page-btn" ${feedPage <= 1 ? "disabled" : ""} onclick="goToFeedPage(${feedPage - 1})">← Prev</button>`;
      let prevN = 0;
      for (const n of sorted) {
        if (prevN && n - prevN > 1) btns += `<span class="page-ellipsis">…</span>`;
        btns += `<button class="page-btn ${n === feedPage ? "active" : ""}" onclick="goToFeedPage(${n})">${n}</button>`;
        prevN = n;
      }
      btns += `<button class="page-btn" ${feedPage >= totalPages ? "disabled" : ""} onclick="goToFeedPage(${feedPage + 1})">Next →</button>`;
      btns += `<span class="page-info">Page ${feedPage} of ${totalPages} · ${pageSize}/page</span>`;
      pagEl.innerHTML = btns;
    }
  }
  bindSpotlight();
}

function setEventFilter(lvl, el) {
  eventFilter = lvl;
  el.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  el.classList.add("active");
  renderEvents();
}

function renderEvents() {
  const events = latestSnap?.events || [];
  const filtered = eventFilter === "ALL" ? events : events.filter((e) => e.level === eventFilter);
  const el = document.getElementById("sys-events-list");
  el.innerHTML =
    filtered.length === 0
      ? `<div class="mono-muted">No matching activity events.</div>`
      : filtered
          .map(
            (e) => `<div class="log-row ${esc(e.level)}">
              <div class="log-meta">${esc(relativeTime(e.ts_utc))} · ${esc(e.level)} · ${esc(e.source)}</div>
              <div>${esc(e.message)}</div>
            </div>`
          )
          .join("");
}

function showToast(title, body) {
  document.getElementById("toast-bar").classList.remove("hidden");
  document.getElementById("toast-title").textContent = title;
  document.getElementById("toast-body").textContent = body;
}
function hideToast() {
  document.getElementById("toast-bar").classList.add("hidden");
}

async function switchTopicFromNav(slug) {
  if (!slug || slug === latestSnap?.active_topic) return;
  showToast("Switching Project...", `Loading isolated workspace for '${slug}'...`);
  try {
    const resp = await fetch("/api/topics/switch", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ slug }),
    });
    const data = await resp.json();
    showToast(resp.ok ? `Active Project: ${data.slug}` : `Error (${resp.status})`, data.output || data.detail || "");
    if (resp.ok) {
      topicFormInitialized = false;
      floorInputInitialized = false;
      feedPage = 1;
      allScopeSnap = null;
      const snapResp = await fetch("/api/snapshot");
      if (snapResp.ok) {
        renderSnapshot(await snapResp.json());
      }
    }
  } catch (err) {
    showToast("Switch Failed", String(err));
  }
}

async function toggleFeedScope() {
  const btn = document.getElementById("btn-feed-scope");
  if (feedScope === "topic") {
    feedScope = "all";
    if (btn) {
      btn.classList.add("active");
      btn.textContent = "Scope: All Topics (Opt-In)";
    }
    try {
      const resp = await fetch("/api/snapshot?scope=all");
      if (resp.ok) {
        allScopeSnap = await resp.json();
      }
    } catch (_) {}
  } else {
    feedScope = "topic";
    allScopeSnap = null;
    if (btn) {
      btn.classList.remove("active");
      btn.textContent = "Scope: Active Topic Only";
    }
  }
  feedPage = 1;
  renderFullFeed();
}

function onTopicSelect() {
  const val = document.getElementById("topic-select").value;
  if (val === "__new__") {
    document.getElementById("topic-slug").value = "";
    document.getElementById("topic-prompt").value = "";
    const tf = document.getElementById("topic-floor-date");
    if (tf) tf.value = "2018-01-01";
    document.getElementById("topic-slug").focus();
    return;
  }
  const found = topicsCache.find((t) => t.slug === val);
  if (found) {
    document.getElementById("topic-slug").value = found.slug;
    document.getElementById("topic-prompt").value = found.prompt;
    const tf = document.getElementById("topic-floor-date");
    if (tf) tf.value = found.backfill_floor_date || "2018-01-01";
  }
}

async function applyFloorYear() {
  const raw = String(document.getElementById("inp-floor-year")?.value || "").trim();
  if (!raw) return;
  showToast("Updating Target Year...", `Setting chronological drill target to ${raw}...`);
  try {
    const resp = await fetch("/api/topics/floor-date", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ floor_date: raw }),
    });
    const data = await resp.json();
    showToast(
      resp.ok ? `Target Year Updated: ${data.floor_date}` : `Error (${resp.status})`,
      data.output || data.detail || ""
    );
    if (resp.ok) {
      floorInputInitialized = false;
      topicFormInitialized = false;
    }
  } catch (err) {
    showToast("Update Failed", String(err));
  }
}

async function saveTopic() {
  const slug = document.getElementById("topic-slug").value.trim();
  const prompt = document.getElementById("topic-prompt").value.trim();
  const backfill_floor_date = (document.getElementById("topic-floor-date")?.value || "").trim() || null;
  showToast("Saving Topic...", "Updating topic config and 24/7 Windows schedule...");
  try {
    const resp = await fetch("/api/topics/save", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ slug, prompt, backfill_floor_date }),
    });
    const data = await resp.json();
    showToast(resp.ok ? `Activated Topic: ${data.slug}` : `Error (${resp.status})`, data.output || data.detail || "");
    if (resp.ok) {
      topicFormInitialized = false;
      floorInputInitialized = false;
    }
  } catch (err) {
    showToast("Save Failed", String(err));
  }
}

async function triggerAction(name) {
  showToast(`Running: ${name}...`, "Executing live guarded task...");
  try {
    const resp = await fetch(`/api/actions/${name}`, {
      method: "POST",
      headers: { "X-ZRC-CSRF": CSRF },
    });
    const data = await resp.json();
    showToast(`Completed: ${name} (${data.status || resp.status})`, data.output || JSON.stringify(data, null, 2));
  } catch (err) {
    showToast(`Error: ${name}`, String(err));
  }
}

async function startContinuous() {
  const mode = document.getElementById("sel-mode").value || "dual";
  const interval_minutes = Number(document.getElementById("sel-interval").value);
  const duration_hours = Number(document.getElementById("sel-duration").value || 24);
  const paceLabel = interval_minutes === 0 ? "Continuous Stream" : `every ${interval_minutes}m`;
  showToast("Starting Dual-Direction Engine...", `Mode: ${mode} · Pace: ${paceLabel} · Duration: ${duration_hours === 0 ? "Unlimited" : duration_hours + "h"}`);
  try {
    const resp = await fetch("/api/actions/start-continuous", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ mode, interval_minutes, duration_hours, drill_pages: 2 }),
    });
    const data = await resp.json();
    showToast(resp.ok ? "Engine Started Immediately" : `Error (${resp.status})`, data.output || data.detail || "");
  } catch (err) {
    showToast("Start Error", String(err));
  }
}

async function resetCursors() {
  showToast("Resetting History Cursors...", "Restarting backward drill from today...");
  const resp = await fetch("/api/cursors/reset", { method: "POST", headers: { "X-ZRC-CSRF": CSRF } });
  const data = await resp.json();
  showToast(resp.ok ? "Cursors Reset" : "Error", data.output || "");
}

async function saveLimits() {
  const max_rpm = Number(document.getElementById("inp-max-rpm").value || 30);
  const max_daily_nim_calls = Number(document.getElementById("inp-daily-cap").value || 0);
  showToast("Saving API Limits...", "Updating models.yaml...");
  try {
    const resp = await fetch("/api/settings/limits", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ max_rpm, max_daily_nim_calls }),
    });
    const data = await resp.json();
    showToast(resp.ok ? "API Limits Saved" : `Error (${resp.status})`, data.output || data.detail || "");
    if (resp.ok) limitsFormInitialized = false;
  } catch (err) {
    showToast("Save Error", String(err));
  }
}

async function toggle247() {
  const isOn = Boolean(latestSnap?.schedule?.enabled);
  await triggerSchedule(isOn ? "pause" : "resume");
}

async function triggerSchedule(mode) {
  showToast(`Updating 24/7 Schedule (${mode})...`, "Applying Windows Task Scheduler change...");
  const resp = await fetch(`/api/actions/schedule/${mode}`, {
    method: "POST",
    headers: { "X-ZRC-CSRF": CSRF },
  });
  const data = await resp.json();
  showToast(`Schedule ${mode}: ${data.status}`, data.output || "Updated.");
}

/* Signature ŽYREN .frame-card interactive radial spotlight */
function bindSpotlight() {
  document.querySelectorAll(".frame-card").forEach((card) => {
    if (card.dataset.spotBound) return;
    card.dataset.spotBound = "1";
    card.addEventListener("pointermove", (e) => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty("--spot-x", `${e.clientX - rect.left}px`);
      card.style.setProperty("--spot-y", `${e.clientY - rect.top}px`);
    });
  });
}

function connectSSE() {
  const es = new EventSource("/api/stream");
  es.addEventListener("snapshot", (ev) => {
    try {
      renderSnapshot(JSON.parse(ev.data));
    } catch (_) {}
  });
  es.onerror = () => {
    document.getElementById("live-updated-label").textContent = "Reconnecting live stream...";
  };
}

connectSSE();
