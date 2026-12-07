const CSRF = document.querySelector('meta[name="zrc-csrf"]').getAttribute("content");
let latestEvents = [];
let eventFilter = "ALL";
let topicsCache = [];
let topicFormInitialized = false;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSnapshot(snap) {
  const status = (snap.overall_status || "HEALTHY").toLowerCase();
  const dot = document.getElementById("status-dot");
  const badge = document.getElementById("overall-badge");
  dot.className = `dot ${status}`;
  badge.className = `badge ${status}`;
  badge.textContent = snap.overall_status;

  // Alerts banner
  const strip = document.getElementById("alerts-strip");
  if (snap.alerts && snap.alerts.length > 0) {
    strip.classList.remove("hidden");
    strip.innerHTML = snap.alerts
      .map(
        (a) => `<div class="alert-card ${esc(a.severity)}">
          <div><strong>${esc(a.title)}</strong><span>${esc(a.detail)}</span></div>
          <span class="tag">${esc(a.severity.toUpperCase())}</span>
        </div>`
      )
      .join("");
  } else {
    strip.classList.add("hidden");
    strip.innerHTML = "";
  }

  // NIM KPI
  const nim = snap.nim || {};
  document.getElementById("kpi-rpm").textContent = nim.rpm_last_60s ?? 0;
  document.getElementById("kpi-max-rpm").textContent = nim.max_rpm ?? 30;
  document.getElementById("kpi-leases").textContent = `${nim.active_leases ?? 0}/${nim.max_concurrent ?? 3}`;
  document.getElementById("kpi-daily").textContent = `${nim.daily_calls ?? 0}/${nim.max_daily_calls ?? 600}`;
  document.getElementById("bar-rpm").style.width = `${Math.min(100, ((nim.rpm_last_60s || 0) / (nim.max_rpm || 30)) * 100)}%`;
  document.getElementById("kpi-circuit").textContent = nim.circuit_open
    ? `Circuit: OPEN (${nim.circuit_last_error || "fallback"})`
    : "Circuit: CLOSED · Super-VL-120B (reasoning_effort=high)";

  // Yield & Promotion KPI
  const counts = snap.counts || {};
  document.getElementById("kpi-committed").textContent = counts.COMMITTED ?? 0;
  document.getElementById("kpi-promoted").textContent = counts.PROMOTED ?? 0;
  document.getElementById("kpi-pending-slots").textContent = counts.unpromoted_slots ?? 0;
  document.getElementById("kpi-watermark").textContent = snap.watermark || "none";

  // Secrets & runtime pills
  const sec = snap.secrets || {};
  document.getElementById("secret-pills").innerHTML = Object.entries(sec)
    .map(([k, ok]) => `<span class="pill ${ok ? "ok" : "miss"}">${ok ? "✓" : "!"} ${esc(k)}</span>`)
    .join("");
  const rt = snap.runtime || {};
  document.getElementById("runtime-meta").textContent =
    `JS: ${rt.js_runtime || "MISSING"} · yt-dlp: ${rt.yt_dlp ? "OK" : "MISSING"} · Topics: ${(rt.topics || []).join(", ")}`;

  // Disk KPI
  const disk = snap.disk || {};
  document.getElementById("kpi-harvest-gb").textContent = (disk.harvest_gb ?? 0).toFixed(2);
  document.getElementById("kpi-free-gb").textContent = `${(disk.free_gb ?? 0).toFixed(1)} GB`;
  document.getElementById("kpi-wal-kb").textContent = `${disk.wal_kb ?? 0} KB`;
  document.getElementById("bar-disk").style.width = `${Math.min(100, ((disk.harvest_gb || 0) / (disk.max_harvest_gb || 30)) * 100)}%`;
  document.getElementById("kpi-updated").textContent = `Live SSE · Updated ${snap.ts_utc}`;

  // Topic selector & active badge
  const activeSlug = snap.active_topic || "path-tracing-neural-rendering";
  document.getElementById("active-topic-tag").textContent = `Active: ${activeSlug}`;
  topicsCache = snap.topics_detail || [];
  const sel = document.getElementById("topic-select");
  if (!topicFormInitialized && topicsCache.length > 0) {
    sel.innerHTML = topicsCache
      .map((t) => `<option value="${esc(t.slug)}" ${t.slug === activeSlug ? "selected" : ""}>${esc(t.slug)}</option>`)
      .join("") + `<option value="__new__">+ New Topic...</option>`;
    const cur = topicsCache.find((t) => t.slug === activeSlug) || topicsCache[0];
    document.getElementById("topic-slug").value = cur.slug;
    document.getElementById("topic-prompt").value = cur.prompt;
    topicFormInitialized = true;
  }

  // Models list
  const models = (nim.models) || {};
  document.getElementById("models-list").innerHTML = Object.entries(models)
    .map(([role, val]) => `<div class="model-row"><strong>${esc(role)}</strong><span>${esc(val)}</span></div>`)
    .join("");

  // Sources table
  const tbody = document.getElementById("sources-tbody");
  if (!snap.sources || snap.sources.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="muted">No source calls recorded today yet.</td></tr>`;
  } else {
    tbody.innerHTML = snap.sources
      .map(
        (s) => `<tr>
          <td><strong>${esc(s.source)}</strong></td>
          <td><span class="pill ${s.last_status === "ok" ? "ok" : "miss"}">${esc(s.last_status)}</span></td>
          <td>${esc(s.calls)}</td>
          <td>$${Number(s.spent_usd || 0).toFixed(3)}</td>
          <td class="muted">${esc(s.last_success_at || "—")}</td>
        </tr>`
      )
      .join("");
  }

  // Batches table
  const batches = snap.batches || [];
  document.getElementById("batch-count-tag").textContent = `${batches.length} slots`;
  const btbody = document.getElementById("batches-tbody");
  if (batches.length === 0) {
    btbody.innerHTML = `<tr><td colspan="5" class="muted">No committed harvest slots yet.</td></tr>`;
  } else {
    btbody.innerHTML = batches
      .map((b) => {
        const [day, hour] = b.slot_utc.split("/");
        return `<tr>
          <td><code>${esc(b.slot_utc)}</code></td>
          <td>${esc(b.item_count)}</td>
          <td>${esc(b.nim_calls_used)}</td>
          <td><span class="pill ${b.promoted ? "ok" : "miss"}">${b.promoted ? "PROMOTED" : "PENDING"}</span></td>
          <td><button class="btn" onclick="inspectBatch('${esc(day)}','${esc(hour)}')">Inspect</button></td>
        </tr>`;
      })
      .join("");
  }

  // Timeline
  latestEvents = snap.events || [];
  renderEvents();
}

function setEventFilter(level, el) {
  eventFilter = level;
  document.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  el.classList.add("active");
  renderEvents();
}

function renderEvents() {
  const container = document.getElementById("events-list");
  const filtered =
    eventFilter === "ALL" ? latestEvents : latestEvents.filter((e) => e.level === eventFilter);
  if (filtered.length === 0) {
    container.innerHTML = `<div class="muted">No matching events.</div>`;
    return;
  }
  container.innerHTML = filtered
    .map(
      (e) => `<div class="event-row ${esc(e.level)}">
        <div class="event-meta">${esc(e.ts_utc)} · <strong>${esc(e.level)}</strong> · ${esc(e.source)} (${esc(e.category)})</div>
        <div>${esc(e.message)}</div>
      </div>`
    )
    .join("");
}

async function inspectBatch(day, hour) {
  const resp = await fetch(`/api/batch/${encodeURIComponent(day)}/${encodeURIComponent(hour)}`);
  if (!resp.ok) return;
  const data = await resp.json();
  const box = document.getElementById("batch-inspector");
  box.classList.remove("hidden");
  document.getElementById("inspector-title").textContent = `Batch ${day}/${hour} (${data.manifest.items.length} items)`;
  document.getElementById("inspector-items").innerHTML = (data.manifest.items || [])
    .map(
      (it) => `<div class="item-card">
        <a href="${esc(it.canonical_url)}" target="_blank" rel="noopener">${esc(it.title)}</a>
        <div class="muted">
          Kind: <code>${esc(it.kind)}</code> · Cluster: <code>${esc(it.work_cluster_id)}</code> ·
          Score: <strong>${Number(it.scores?.final || 0).toFixed(3)}</strong> (rerank ${Number(it.scores?.rerank_prob || 0).toFixed(2)})
        </div>
        ${it.triage_summary ? `<div>${esc(it.triage_summary)}</div>` : ""}
      </div>`
    )
    .join("");
}

function closeInspector() {
  document.getElementById("batch-inspector").classList.add("hidden");
}

function closeActionBanner() {
  document.getElementById("action-banner").classList.add("hidden");
}

async function triggerAction(name) {
  const banner = document.getElementById("action-banner");
  banner.classList.remove("hidden");
  document.getElementById("action-title").textContent = `Running: ${name}...`;
  document.getElementById("action-output").textContent = "Executing guarded zrc-harvest CLI command...";
  try {
    const resp = await fetch(`/api/actions/${name}`, {
      method: "POST",
      headers: { "X-ZRC-CSRF": CSRF },
    });
    const data = await resp.json();
    document.getElementById("action-title").textContent = `Action ${name}: ${data.status || resp.status}`;
    document.getElementById("action-output").textContent = data.output || JSON.stringify(data, null, 2);
  } catch (err) {
    document.getElementById("action-title").textContent = `Action ${name}: ERROR`;
    document.getElementById("action-output").textContent = String(err);
  }
}

async function triggerSchedule(mode) {
  const banner = document.getElementById("action-banner");
  banner.classList.remove("hidden");
  document.getElementById("action-title").textContent = `Scheduler: ${mode}...`;
  const resp = await fetch(`/api/actions/schedule/${mode}`, {
    method: "POST",
    headers: { "X-ZRC-CSRF": CSRF },
  });
  const data = await resp.json();
  document.getElementById("action-title").textContent = `Scheduler ${mode}: ${data.status}`;
  document.getElementById("action-output").textContent = data.output || "Done.";
}

function onTopicSelect() {
  const val = document.getElementById("topic-select").value;
  if (val === "__new__") {
    document.getElementById("topic-slug").value = "";
    document.getElementById("topic-prompt").value = "";
    document.getElementById("topic-slug").focus();
    return;
  }
  const found = topicsCache.find((t) => t.slug === val);
  if (found) {
    document.getElementById("topic-slug").value = found.slug;
    document.getElementById("topic-prompt").value = found.prompt;
  }
}

async function saveTopic() {
  const slug = document.getElementById("topic-slug").value.trim();
  const prompt = document.getElementById("topic-prompt").value.trim();
  const banner = document.getElementById("action-banner");
  banner.classList.remove("hidden");
  document.getElementById("action-title").textContent = "Saving & Activating Topic...";
  document.getElementById("action-output").textContent = "Updating topic YAML, clearing weekly plan cache, and updating 24/7 schedule...";
  try {
    const resp = await fetch("/api/topics/save", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ZRC-CSRF": CSRF },
      body: JSON.stringify({ slug, prompt }),
    });
    const data = await resp.json();
    document.getElementById("action-title").textContent = resp.ok ? `Topic Active: ${data.slug}` : `Error (${resp.status})`;
    document.getElementById("action-output").textContent = data.output || data.detail || JSON.stringify(data, null, 2);
    if (resp.ok) topicFormInitialized = false;
  } catch (err) {
    document.getElementById("action-title").textContent = "Save Topic Error";
    document.getElementById("action-output").textContent = String(err);
  }
}

function connectSSE() {
  const es = new EventSource("/api/stream");
  es.addEventListener("snapshot", (ev) => {
    try {
      renderSnapshot(JSON.parse(ev.data));
    } catch (_) {}
  });
  es.onerror = () => {
    document.getElementById("kpi-updated").textContent = "SSE reconnecting...";
  };
}

connectSSE();
