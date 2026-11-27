/* ==========================================================================
   AI BRAIN CORE — console application
   Vanilla JS. Hash routes, same-origin API, no build step.
   ========================================================================== */
(() => {
  "use strict";

  /* ------------------------------------------------------------------ state */
  const state = {
    session: null,
    view: "dashboard",
    params: {},
    graph: null,
    graphData: null,
    graphConflicts: [],
    graphProject: "",
    hiddenLayers: new Set(),
    explorer: { q: "", project: "", layer: "", status: "active", sort: "updated", items: [], total: 0, searching: false, offset: 0 },
    drawerMemory: null,
    modalStack: [],
    conflictsCount: 0,
  };

  const LAYER_FALLBACK = { label: "Memory", color: "#8fa3ba", hint: "" };

  /* ------------------------------------------------------------------ utils */
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const esc = (value = "") =>
    String(value).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

  const fmtNum = (n) => (typeof n === "number" ? n.toLocaleString("en-US") : n);
  const pct = (value) => `${Math.round((Number(value) || 0) * 100)}%`;

  function fmtBytes(bytes) {
    if (!bytes) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
    return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : index === 1 ? 0 : 2)} ${units[index]}`;
  }

  function relTime(iso) {
    if (!iso) return "—";
    const then = new Date(iso).getTime();
    if (Number.isNaN(then)) return "—";
    const diff = Math.max((Date.now() - then) / 1000, 0);
    if (diff < 45) return "just now";
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    if (diff < 86400 * 30) return `${Math.floor(diff / 86400)}d ago`;
    if (diff < 86400 * 365) return `${Math.floor(diff / (86400 * 30))}mo ago`;
    return `${Math.floor(diff / (86400 * 365))}y ago`;
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function fmtClock(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "—";
    const today = new Date();
    const sameDay = d.toDateString() === today.toDateString();
    return sameDay
      ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleDateString(undefined, { day: "2-digit", month: "short" });
  }

  const debounce = (fn, wait = 280) => {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), wait);
    };
  };

  function layerMeta(key) {
    return (state.session && state.session.layers && state.session.layers[key]) || LAYER_FALLBACK;
  }

  function api(path, options = {}) {
    const { method = "GET", body, query } = options;
    let url = path;
    if (query) {
      const qs = new URLSearchParams();
      Object.entries(query).forEach(([key, value]) => {
        if (value !== undefined && value !== null && value !== "") qs.set(key, value);
      });
      if (qs.toString()) url += `${url.includes("?") ? "&" : "?"}${qs.toString()}`;
    }
    const init = { method, credentials: "same-origin", headers: {} };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    return fetch(url, init).then(async (res) => {
      const text = await res.text();
      let data = null;
      if (text) {
        try { data = JSON.parse(text); } catch { data = text; }
      }
      if (!res.ok) {
        const detail = data && data.detail ? data.detail : `Request failed (${res.status})`;
        const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
        error.status = res.status;
        throw error;
      }
      return data;
    });
  }

  /* ------------------------------------------------------------------ icons */
  const ICONS = {
    layers: '<path d="M12 3.6 21 8l-9 4.4L3 8l9-4.4Z"/><path d="m3 12.2 9 4.4 9-4.4M3 16.4l9 4.4 9-4.4"/>',
    folder: '<path d="M3.6 7.6A1.6 1.6 0 0 1 5.2 6h4l1.8 2H19a1.5 1.5 0 0 1 1.5 1.5v7.9A1.5 1.5 0 0 1 19 19H5.1a1.5 1.5 0 0 1-1.5-1.5V7.6Z"/>',
    link: '<path d="M9.6 14.4 14.4 9.6"/><path d="M7.9 11.1 6 13a3.4 3.4 0 0 0 4.8 4.8l1.9-1.9"/><path d="M16.1 12.9 18 11a3.4 3.4 0 0 0-4.8-4.8l-1.9 1.9"/>',
    alert: '<path d="M12 4.2 21 19.5H3L12 4.2Z"/><path d="M12 9.5v4.3"/><circle cx="12" cy="16.6" r=".9" fill="currentColor" stroke="none"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="6.2"/><path d="m20 20-4.2-4.2"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.4 5.7"/><path d="M20 5v6h-6"/>',
    edit: '<path d="M4 20h4l10.2-10.2a2.1 2.1 0 0 0-3-3L5 17v3Z"/><path d="m13.8 4.8 3 3"/>',
    trash: '<path d="M4.5 6.5h15"/><path d="M9 6.5V4.6h6V6.5"/><path d="M6.4 6.5 7.3 20h9.4l.9-13.5"/>',
    check: '<path d="m5 12.5 4.4 4.4L19 7.2"/>',
    archive: '<rect x="3.6" y="4.6" width="16.8" height="4.2" rx="1.1"/><path d="M5.2 8.8V19h13.6V8.8"/><path d="M9.6 12.4h4.8"/>',
    clock: '<circle cx="12" cy="12" r="8.2"/><path d="M12 7.6V12l3 1.8"/>',
    book: '<path d="M4.4 5.4A1.4 1.4 0 0 1 5.8 4H19v16H5.8a1.4 1.4 0 0 1-1.4-1.4V5.4Z"/><path d="M8 4v16"/>',
    cube: '<path d="m12 3.8 7.6 4.1v8.2L12 20.2 4.4 16.1V7.9L12 3.8Z"/><path d="M4.6 8 12 12l7.4-4M12 12v8"/>',
    pulse: '<path d="M3.5 12h3.2l2.1-6 4.2 12 2.3-6h5.2"/>',
    brain: '<path d="M9.4 4.6a3 3 0 0 0-3 3 3.1 3.1 0 0 0-.8 5.9 3.1 3.1 0 0 0 2.2 5.1 2.8 2.8 0 0 0 2.4 1.3V4.6Z"/><path d="M14.6 4.6a3 3 0 0 1 3 3 3.1 3.1 0 0 1 .8 5.9 3.1 3.1 0 0 1-2.2 5.1 2.8 2.8 0 0 1-2.4 1.3V4.6Z"/>',
    x: '<path d="m6 6 12 12M18 6 6 18"/>',
    copy: '<rect x="8.6" y="8.6" width="10.8" height="10.8" rx="2"/><path d="M15.4 8.6V6.4A1.8 1.8 0 0 0 13.6 4.6H6.4A1.8 1.8 0 0 0 4.6 6.4v7.2a1.8 1.8 0 0 0 1.8 1.8h2.2"/>',
    key: '<circle cx="8" cy="15.6" r="3.1"/><path d="m10.3 13.3 8.6-8.6"/><path d="m15.6 8 2 2M17.9 5.7l2 2"/>',
    arrow: '<path d="M5 12h13"/><path d="m13.5 7 5 5-5 5"/>',
    download: '<path d="M12 4.5v10.4"/><path d="m8 11.2 4 4 4-4"/><path d="M5 19.4h14"/>',
    database: '<ellipse cx="12" cy="6" rx="7" ry="2.6"/><path d="M5 6v12c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6"/><path d="M5 12c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6"/>',
    shield: '<path d="M12 3.8 19 6v6.2c0 4.2-3 6.9-7 8-4-1.1-7-3.8-7-8V6l7-2.2Z"/>',
    zoomIn: '<circle cx="11" cy="11" r="6.2"/><path d="m20 20-4.2-4.2M11 8.4v5.2M8.4 11h5.2"/>',
    zoomOut: '<circle cx="11" cy="11" r="6.2"/><path d="m20 20-4.2-4.2M8.4 11h5.2"/>',
    maximize: '<path d="M9 4.5H4.5V9M15 4.5h4.5V9M9 19.5H4.5V15M15 19.5h4.5V15"/>',
    filter: '<path d="M4 6h16l-6.2 7.2V19l-3.6-2v-3.8L4 6Z"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
    spark: '<path d="M12 3.5v5M12 15.5v5M3.5 12h5M15.5 12h5M6.2 6.2l3 3M14.8 14.8l3 3M17.8 6.2l-3 3M9.2 14.8l-3 3"/>',
  };

  const LAYER_ICONS = { semantic: "brain", episodic: "clock", project: "cube", knowledge: "book", working: "pulse" };

  function icon(name, cls = "") {
    return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.spark}</svg>`;
  }

  function avatarGlyph(name = "?") {
    const key = String(name).toLowerCase();
    let cls = "";
    if (key.includes("claude")) cls = "a";
    else if (key.includes("ollama") || key.includes("memory")) cls = "v";
    else if (key.includes("chatgpt") || key.includes("operator")) cls = "b";
    const letter = key.includes("operator") ? "OP" : key.slice(0, 2).toUpperCase();
    return `<span class="actor-glyph ${cls}">${esc(letter)}</span>`;
  }

  /* --------------------------------------------------------------- feedback */
  function toast(message, kind = "ok", title = "") {
    const root = $("#toast-root");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    const glyph = kind === "err" ? "alert" : kind === "warn" ? "alert" : "check";
    el.innerHTML = `<span class="ti">${icon(glyph)}</span><div>${title ? `<strong>${esc(title)}</strong>` : ""}${esc(message)}</div>`;
    root.appendChild(el);
    setTimeout(() => el.classList.add("fade"), 4200);
    setTimeout(() => el.remove(), 4600);
  }

  function syncConflictBadge(count) {
    if (typeof count === "number") state.conflictsCount = count;
    const chip = $("#conflict-chip");
    if (!chip) return;
    chip.classList.toggle("hidden", !state.conflictsCount);
    $("#conflict-chip-text").textContent = `${state.conflictsCount} conflict${state.conflictsCount === 1 ? "" : "s"}`;
  }

  /* ----------------------------------------------------------------- modals */
  function openModal(content, options = {}) {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.innerHTML = `<div class="modal ${options.wide ? "wide" : ""}">${content}</div>`;
    document.body.appendChild(backdrop);
    const modal = backdrop.querySelector(".modal");
    state.modalStack.push(backdrop);

    backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop && options.dismissible !== false) closeModal(backdrop);
    });

    if (options.onMount) options.onMount(modal);
    const focusTarget = modal.querySelector("[autofocus]");
    if (focusTarget) setTimeout(() => focusTarget.focus(), 30);
    return { backdrop, modal };
  }

  function closeModal(element) {
    const target = element || state.modalStack[state.modalStack.length - 1];
    if (!target) return;
    target.remove();
    state.modalStack = state.modalStack.filter((m) => m !== target);
  }

  function closeTopLayer() {
    if (state.modalStack.length) {
      closeModal();
      return true;
    }
    if (drawerEl) {
      closeDrawer();
      return true;
    }
    return false;
  }

  function confirmDialog(title, text, { confirmLabel = "Confirm", danger = false } = {}) {
    return new Promise((resolve) => {
      const { modal } = openModal(
        `<div class="modal-head"><div><h3 class="modal-title">${esc(title)}</h3><div class="modal-sub">${esc(text)}</div></div></div>
         <div class="modal-foot">
           <button class="btn ghost" data-confirm="0">Cancel</button>
           <button class="btn ${danger ? "danger" : "primary"}" data-confirm="1">${esc(confirmLabel)}</button>
         </div>`,
        { dismissible: false }
      );
      modal.querySelectorAll("[data-confirm]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const ok = btn.dataset.confirm === "1";
          closeModal(modal.parentElement);
          resolve(ok);
        });
      });
    });
  }

  /* ----------------------------------------------------------------- drawer */
  let drawerEl = null;

  function closeDrawer() {
    if (!drawerEl) return;
    drawerEl.backdrop.remove();
    drawerEl.panel.remove();
    drawerEl = null;
    state.drawerMemory = null;
    $$(".memory-row.selected").forEach((row) => row.classList.remove("selected"));
  }

  async function openMemoryDrawer(id) {
    try {
      const memory = await api(`/api/memories/${id}`);
      closeDrawer();
      state.drawerMemory = memory;
      renderDrawer(memory);
      $$(".memory-row").forEach((row) => row.classList.toggle("selected", row.dataset.id === id));
    } catch (error) {
      toast(error.message, "err", "Could not open memory");
    }
  }

  function renderDrawer(memory) {
    const lm = layerMeta(memory.layer);
    const backdrop = document.createElement("div");
    backdrop.className = "drawer-backdrop";
    backdrop.dataset.action = "close-drawer";

    const panel = document.createElement("aside");
    panel.className = "drawer";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");

    const links = memory.links || [];
    const versions = memory.versions || [];
    const conflicts = memory.conflicts || [];

    const tags = (memory.tags || []).map((tag) => `<span class="tag">#${esc(tag)}</span>`).join(" ");

    panel.innerHTML = `
      <div class="drawer-head">
        <div style="min-width:0;flex:1">
          <div class="badges">
            <span class="badge layer" style="--c:${lm.color}">${esc(lm.label)}</span>
            <span class="badge kind">${esc(memory.kind)}</span>
            <span class="badge status-${esc(memory.status)}">${esc(memory.status)}</span>
            ${memory.pinned ? '<span class="badge amber">pinned</span>' : ""}
          </div>
          <h2 class="drawer-title">${esc(memory.title)}</h2>
        </div>
        <button class="drawer-close" data-action="close-drawer" aria-label="Close">${icon("x")}</button>
      </div>
      <div class="drawer-body">
        ${conflicts.length ? `<div class="key-reveal" style="border-color:rgba(251,113,133,.35);background:rgba(251,113,133,.05)">
            <div style="font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--danger);margin-bottom:6px">${conflicts.length} open conflict${conflicts.length > 1 ? "s" : ""}</div>
            <div style="font-size:12px;color:var(--text-dim)">This memory disagrees with another memory. Review the pair before relying on it.</div>
            <div style="margin-top:9px"><button class="btn sm" data-action="review-conflicts">Review conflicts ${icon("arrow")}</button></div>
          </div>` : ""}

        <div class="content-prose">${esc(memory.content)}</div>

        <div class="meta-grid">
          <div class="meta-cell"><div class="k">Project</div><div class="v">${esc(memory.project_name || "Global memory")}</div></div>
          <div class="meta-cell"><div class="k">Confidence</div><div class="v mono">${pct(memory.confidence)}</div></div>
          <div class="meta-cell"><div class="k">Importance</div><div class="v mono">${memory.importance} / 5</div></div>
          <div class="meta-cell"><div class="k">Access count</div><div class="v mono">${fmtNum(memory.access_count)}</div></div>
          <div class="meta-cell"><div class="k">Author</div><div class="v">${esc(memory.author || "—")}</div></div>
          <div class="meta-cell"><div class="k">Source type</div><div class="v">${esc(memory.source_type || "—")}</div></div>
          <div class="meta-cell"><div class="k">Created</div><div class="v mono">${fmtDate(memory.created_at)}</div></div>
          <div class="meta-cell"><div class="k">Updated</div><div class="v mono">${fmtDate(memory.updated_at)}</div></div>
          <div class="meta-cell"><div class="k">Last verified</div><div class="v mono">${memory.last_verified_at ? fmtDate(memory.last_verified_at) : "never"}</div></div>
          <div class="meta-cell"><div class="k">Memory id</div><div class="v mono">${esc(memory.id)}</div></div>
        </div>

        ${tags ? `<div class="section-label">Tags</div><div style="display:flex;gap:6px;flex-wrap:wrap">${tags}</div>` : ""}

        ${memory.source_ref ? `<div class="section-label">Provenance</div><div class="code-block">${esc(memory.source_ref)}</div>` : ""}

        <div class="section-label">Relationships <span class="muted">${links.length}</span></div>
        ${links.length ? links.map((link) => `
          <div class="kv-row" data-action="open-memory" data-id="${esc(link.direction === "out" ? link.to_id : link.from_id)}">
            <span class="rel ${esc(link.relation)}">${link.direction === "out" ? "→" : "←"} ${esc(link.relation)}</span>
            <span class="t">${esc(link.title)}</span>
          </div>`).join("") : '<div class="muted" style="font-size:12px">No links yet. Related memories are linked automatically when they share meaning.</div>'}

        <div class="section-label">Version history <span class="muted">${versions.length}</span></div>
        <div class="timeline">
          ${versions.map((version, index) => `
            <div class="tl-item ${index === 0 ? "current" : ""}">
              <div style="padding-left:1px"><div class="tl-dot"></div></div>
              <div>
                <div class="tl-version">v${version.version} · ${esc(version.edited_by || "unknown")} · ${relTime(version.edited_at)}</div>
                <div class="tl-text">${esc(version.change_note || "updated")}</div>
              </div>
            </div>`).join("")}
        </div>
      </div>
      <div class="drawer-foot">
        <button class="btn primary sm" data-action="edit-memory" data-id="${esc(memory.id)}">${icon("edit")} Edit</button>
        <button class="btn sm" data-action="verify-memory" data-id="${esc(memory.id)}">${icon("check")} Verify</button>
        <button class="btn sm" data-action="archive-memory" data-id="${esc(memory.id)}">${icon("archive")} Archive</button>
        <button class="btn danger sm" style="margin-left:auto" data-action="delete-memory" data-id="${esc(memory.id)}">${icon("trash")} Delete</button>
      </div>`;

    document.body.appendChild(backdrop);
    document.body.appendChild(panel);
    drawerEl = { backdrop, panel };
  }

  /* ------------------------------------------------------------------ boot */
  async function boot() {
    try {
      state.session = await api("/api/session");
    } catch (error) {
      renderAuthError(error);
      return;
    }
    const totalConflicts = (state.session.projects || []).reduce((sum, p) => sum + (p.open_conflicts || 0), 0);
    syncConflictBadge(totalConflicts);
    bindGlobalEvents();
    window.addEventListener("hashchange", () => renderRoute());
    if (!window.location.hash) {
      history.replaceState(null, "", "#/dashboard");
    }
    renderRoute();
  }

  function renderAuthError(error) {
    $("#view").innerHTML = `
      <div class="empty" style="margin-top:8vh">
        <div class="big">${icon("shield")}</div>
        <h4>Console session required</h4>
        <p>${esc(error.message)}<br><br>
        Open <code class="mono">http://127.0.0.1:${location.port || 80}</code> from this machine to receive a local operator session.</p>
      </div>`;
  }

  /* --------------------------------------------------------------- routing */
  const VIEW_TITLES = {
    dashboard: "Dashboard",
    memories: "Memory Explorer",
    graph: "Memory Graph",
    projects: "Projects",
    connections: "AI Connections",
    activity: "Activity Log",
    conflicts: "Conflict Review",
  };

  function parseHash() {
    const raw = (window.location.hash || "#/dashboard").replace(/^#\/?/, "");
    const [path, queryString] = raw.split("?");
    const parts = path.split("/").filter(Boolean);
    const view = VIEW_TITLES[parts[0]] ? parts[0] : "dashboard";
    const params = Object.fromEntries(new URLSearchParams(queryString || ""));
    return { view, params };
  }

  function go(hash) {
    if (window.location.hash === hash) renderRoute();
    else window.location.hash = hash;
  }

  async function renderRoute() {
    const { view, params } = parseHash();
    state.view = view;
    state.params = params;

    const host = $("#view");
    if (state.graph) {
      state.graph.destroy();
      state.graph = null;
    }
    closeDrawer();

    $$(".rail-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.view === view));
    $("#crumb-view").textContent = VIEW_TITLES[view] || "Dashboard";
    host.className = view === "graph" ? "view flush" : "view";
    host.innerHTML = `<div class="empty" style="border:0;background:none"><div class="big">${icon("spark")}</div><h4>Loading memory fabric…</h4></div>`;

    try {
      if (view === "dashboard") await renderDashboard(host);
      else if (view === "memories") await renderMemories(host, params);
      else if (view === "graph") await renderGraph(host, params);
      else if (view === "projects") await renderProjects(host);
      else if (view === "connections") await renderConnections(host);
      else if (view === "activity") await renderActivity(host, params);
      else if (view === "conflicts") await renderConflicts(host);
    } catch (error) {
      host.innerHTML = `<div class="empty"><div class="big">${icon("alert")}</div><h4>Could not load this view</h4><p>${esc(error.message)}</p></div>`;
    }
  }

  /* ------------------------------------------------------------- dashboard */
  async function renderDashboard(host) {
    const data = await api("/api/dashboard");
    const stats = data.stats;
    syncConflictBadge(stats.open_conflicts);

    const layerOrder = Object.keys(state.session.layers);
    const total = layerOrder.reduce((sum, key) => sum + (stats.by_layer[key] || 0), 0) || 1;
    const stack = layerOrder
      .map((key) => {
        const count = stats.by_layer[key] || 0;
        const color = layerMeta(key).color;
        return `<span style="width:${(count / total) * 100}%;background:${color};opacity:.85"></span>`;
      })
      .join("");

    const layerRows = layerOrder
      .map((key) => {
        const meta = layerMeta(key);
        const count = stats.by_layer[key] || 0;
        return `<div class="layer-row" data-action="filter-layer" data-layer="${key}">
          <span class="layer-glyph" style="--c:${meta.color}">${icon(LAYER_ICONS[key] || "layers")}</span>
          <div style="min-width:0">
            <div class="layer-name">${esc(meta.label)} <span class="muted" style="font-weight:400">· ${esc(meta.label_th || "")}</span></div>
            <div class="layer-hint">${esc(meta.hint || "")}</div>
          </div>
          <div style="text-align:right"><div class="layer-count">${fmtNum(count)}</div><div class="layer-pct">${((count / total) * 100).toFixed(0)}%</div></div>
        </div>`;
      })
      .join("");

    const statCard = (label, value, foot, tone, glyph, unit = "") => `
      <div class="stat ${tone}">
        <div class="stat-top"><span class="stat-label">${label}</span><span class="stat-icon">${icon(glyph)}</span></div>
        <div class="stat-value">${fmtNum(value)}${unit ? `<span class="unit">${unit}</span>` : ""}</div>
        <div class="stat-foot">${foot}</div>
      </div>`;

    const conflictCards = (data.conflicts || [])
      .slice(0, 3)
      .map((conflict) => conflictCard(conflict, true))
      .join("");

    const projects = (data.projects || [])
      .map((project) => projectCard(project))
      .join("");

    const activity = (data.recent_activity || []).slice(0, 8).map(activityItem).join("");

    const topTags = (stats.top_tags || [])
      .slice(0, 8)
      .map((tag) => `<span class="tag">#${esc(tag.tag)} <b style="color:var(--faint);font-weight:500">${tag.count}</b></span>`)
      .join(" ");

    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">Unified memory fabric</div>
          <h1 class="view-title">Brain overview</h1>
          <p class="view-sub">One shared memory for every AI you connect — ${fmtNum(stats.memories)} memories across ${stats.projects} projects, ${fmtNum(stats.open_conflicts)} contradictions waiting for review.</p>
        </div>
        <div class="view-actions">
          <button class="btn ghost sm" data-action="refresh">${icon("refresh")} Refresh</button>
          <button class="btn sm" data-action="new-memory">${icon("plus")} Remember something</button>
        </div>
      </div>

      <div class="stat-grid">
        ${statCard("Memories", stats.memories, `<span class="up">+${stats.new_7d}</span> this week · ${fmtNum(stats.memories_total_including_archived)} stored`, "", "layers")}
        ${statCard("Projects", stats.projects, `${stats.active_projects} active · ${fmtNum(stats.connections)} AI connections`, "violet", "folder")}
        ${statCard("Activity · 24h", stats.activity_24h, `<span class="up">LIVE</span> · ${fmtNum(stats.writes_24h)} writes · ${stats.connections} keys`, "blue", "pulse")}
        ${statCard("Open conflicts", stats.open_conflicts, `${stats.resolved_conflicts} resolved · review inbox`, "amber", "alert")}
      </div>

      <div class="dash-grid">
        <div class="dash-col">
          <section class="panel">
            <div class="panel-head"><span class="panel-title">Memory layers <span class="muted">· 5 tiers</span></span><span class="spacer"></span><span class="muted" style="font-size:11px">${fmtNum(stats.memories)} active</span></div>
            <div class="panel-body">
              <div class="layer-stack">${stack}</div>
              <div class="layer-rows">${layerRows}</div>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><span class="panel-title">Recent memories</span><span class="spacer"></span><a class="panel-link" href="#/memories">Open explorer ${icon("arrow")}</a></div>
            <div class="panel-body" style="padding:8px 10px">
              ${(data.recent_memories || []).map((memory) => miniMemory(memory)).join("") || '<div class="muted">No memories yet.</div>'}
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><span class="panel-title">Projects</span><span class="spacer"></span><a class="panel-link" href="#/projects">All projects ${icon("arrow")}</a></div>
            <div class="panel-body"><div class="project-grid">${projects}</div></div>
          </section>
        </div>

        <div class="dash-col">
          <section class="panel">
            <div class="panel-head"><span class="panel-title">System health</span><span class="spacer"></span><span class="badge status-active">healthy</span></div>
            <div class="panel-body">
              <div class="storage-bar"><span style="width:${Math.min((stats.storage_bytes / (25 * 1024 * 1024)) * 100, 100)}%"></span></div>
              <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--muted)">
                <span>SQLite storage</span><span class="mono">${fmtBytes(stats.storage_bytes)} / 25 MB</span>
              </div>
              <div class="mini-metrics" style="margin-top:14px">
                <div class="mini-metric"><span class="k">Avg confidence</span><span class="v">${pct(stats.avg_confidence)}</span></div>
                <div class="mini-metric"><span class="k">Unverified</span><span class="v">${fmtNum(stats.unverified)}</span></div>
                <div class="mini-metric"><span class="k">Stale &gt; 30d</span><span class="v">${fmtNum(stats.stale)}</span></div>
                <div class="mini-metric"><span class="k">Embeddings</span><span class="v" style="font-size:12px">${esc(stats.embedding_provider)}${stats.vector_dim ? ` <small>${stats.vector_dim}d</small>` : ""}</span></div>
              </div>
              <div style="margin-top:14px;display:flex;gap:6px;flex-wrap:wrap">${topTags}</div>
              <div style="display:flex;gap:6px;margin-top:14px;flex-wrap:wrap">
                <button class="btn ghost sm" data-action="reindex">${icon("refresh")} Reindex embeddings</button>
                <button class="btn ghost sm" data-action="backup">${icon("database")} Backup</button>
                <button class="btn ghost sm" data-action="export">${icon("download")} Export JSON</button>
              </div>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><span class="panel-title">Conflict inbox</span><span class="spacer"></span><a class="panel-link" href="#/conflicts">Review all ${icon("arrow")}</a></div>
            <div class="panel-body" style="padding:12px 14px">
              ${conflictCards || '<div class="muted" style="font-size:12px;padding:8px">No contradictions detected. Every memory agrees with its neighbours.</div>'}
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><span class="panel-title">Live activity</span><span class="spacer"></span><a class="panel-link" href="#/activity">Full log ${icon("arrow")}</a></div>
            <div class="panel-body" style="padding:6px 16px 12px"><div class="activity-feed">${activity}</div></div>
          </section>
        </div>
      </div>`;
  }

  function miniMemory(memory) {
    const lm = layerMeta(memory.layer);
    return `<div class="kv-row" data-action="open-memory" data-id="${esc(memory.id)}" style="border-color:transparent;border-bottom:1px dashed var(--line-soft);border-radius:0;padding:9px 6px;margin:0">
      <span class="mem-glyph" style="--c:${lm.color};width:24px;height:24px;border-radius:6px">${icon(LAYER_ICONS[memory.layer] || "layers")}</span>
      <div style="min-width:0;flex:1">
        <div class="mem-title" style="font-size:12.5px;margin:0"><span class="clip">${esc(memory.title)}</span></div>
        <div class="mem-meta" style="margin-top:2px"><span class="proj">${esc(memory.project_name || "Global")}</span><i class="sep"></i><span>${relTime(memory.updated_at)}</span></div>
      </div>
      <span class="badge layer" style="--c:${lm.color}">${esc(lm.label.split(" ")[0])}</span>
    </div>`;
  }

  function projectCard(project) {
    const layers = project.layers || {};
    const total = Object.values(layers).reduce((sum, n) => sum + n, 0) || 1;
    const bars = Object.keys(state.session.layers)
      .map((key) => {
        const count = layers[key] || 0;
        return count ? `<span style="width:${(count / total) * 100}%;background:${layerMeta(key).color}"></span>` : "";
      })
      .join("");
    return `<div class="project-card" data-action="open-project" data-id="${esc(project.id)}" style="--accent:${esc(project.accent || "#5eead4")}">
      <div class="project-card-head">
        <span style="width:7px;height:7px;border-radius:50%;background:${esc(project.accent || "#5eead4")};box-shadow:0 0 8px ${esc(project.accent || "#5eead4")}"></span>
        <span class="project-card-title">${esc(project.name)}</span>
        ${project.open_conflicts ? `<span class="badge amber" style="margin-left:auto">${project.open_conflicts} conflict</span>` : ""}
      </div>
      <div class="project-card-desc">${esc(project.description || "No description yet.")}</div>
      <div class="project-bars">${bars}</div>
      <div class="project-card-foot"><span><b>${fmtNum(project.memory_count)}</b> memories</span><span>·</span><span>${relTime(project.last_activity)}</span></div>
    </div>`;
  }

  function activityItem(item) {
    const writeActions = new Set(["create", "update", "verify", "link", "archive", "delete", "resolve", "reject", "import"]);
    const cls = item.action === "delete" || item.action === "archive" ? "delete" : writeActions.has(item.action) ? "write" : "";
    return `<div class="activity-item">
      ${avatarGlyph(item.actor)}
      <div class="activity-text"><span class="act ${cls}">${esc(item.action)}</span>${esc(item.detail || "")}</div>
      <div class="activity-time" title="${esc(fmtDate(item.ts))}">${relTime(item.ts)}</div>
    </div>`;
  }

  /* --------------------------------------------------------------- explorer */
  async function renderMemories(host, params) {
    state.explorer = {
      q: params.q || "",
      project: params.project || "",
      layer: params.layer || "",
      status: params.status || "active",
      sort: params.sort || "updated",
      items: [],
      total: 0,
      searching: Boolean(params.q),
      offset: 0,
    };

    const s = state.session;
    const projectOptions = [
      `<option value="">All projects</option>`,
      ...s.projects.map((p) => `<option value="${esc(p.id)}" ${state.explorer.project === p.id ? "selected" : ""}>${esc(p.name)}</option>`),
    ].join("");

    const layerChips = [
      `<button class="chip ${!state.explorer.layer ? "active" : ""}" data-action="set-layer" data-layer="">All layers</button>`,
      ...Object.keys(s.layers).map((key) => {
        const meta = s.layers[key];
        return `<button class="chip ${state.explorer.layer === key ? "active" : ""}" data-action="set-layer" data-layer="${key}">
          <span class="dot" style="--c:${meta.color}"></span>${esc(meta.label.split(" ")[0])}
        </button>`;
      }),
    ].join("");

    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">Memory explorer</div>
          <h1 class="view-title">Every memory, one fabric</h1>
          <p class="view-sub">Search across facts, decisions, assumptions and working notes. Every result carries provenance, confidence and its relationship to the rest of the brain.</p>
        </div>
        <div class="view-actions">
          <button class="btn ghost sm" data-action="refresh">${icon("refresh")} Refresh</button>
          <button class="btn primary sm" data-action="new-memory">${icon("plus")} New memory</button>
        </div>
      </div>

      <div class="toolbar">
        <div class="search-field">
          ${icon("search")}
          <input class="input" id="explorer-search" placeholder="Semantic + keyword search…" value="${esc(state.explorer.q)}" autocomplete="off">
          ${state.explorer.q ? '<button class="clear" data-action="clear-search" aria-label="Clear">×</button>' : ""}
        </div>
        <select class="select" id="explorer-project" aria-label="Project">${projectOptions}</select>
        <select class="select" id="explorer-status" aria-label="Status">
          ${["active", "superseded", "archived", "disputed", "all"]
            .map((value) => `<option value="${value}" ${state.explorer.status === value ? "selected" : ""}>${value === "all" ? "All status" : value}</option>`)
            .join("")}
        </select>
        <select class="select" id="explorer-sort" aria-label="Sort">
          ${[["updated", "Recently updated"], ["created", "Newest"], ["confidence", "Most confident"], ["importance", "Most important"], ["title", "Title A–Z"]]
            .map(([value, label]) => `<option value="${value}" ${state.explorer.sort === value ? "selected" : ""}>${label}</option>`)
            .join("")}
        </select>
        <div class="spacer" style="flex:1"></div>
        <span class="muted mono" id="explorer-count" style="font-size:11px"></span>
      </div>

      <div class="chips" style="margin:12px 1px 10px">${layerChips}</div>
      <div class="result-meta" id="memory-meta"></div>
      <div class="memory-list" id="memory-results"></div>`;

    bindExplorer();
    await loadMemoryList();
  }

  function bindExplorer() {
    const search = $("#explorer-search");
    if (search) {
      const run = debounce(() => {
        state.explorer.q = search.value.trim();
        state.explorer.searching = Boolean(state.explorer.q);
        state.explorer.offset = 0;
        updateHashQuery();
        loadMemoryList();
      }, 260);
      search.addEventListener("input", run);
      search.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          search.value = "";
          state.explorer.q = "";
          state.explorer.searching = false;
          updateHashQuery();
          loadMemoryList();
        }
      });
    }
    const project = $("#explorer-project");
    if (project) project.addEventListener("change", () => {
      state.explorer.project = project.value;
      state.explorer.offset = 0;
      updateHashQuery();
      loadMemoryList();
    });
    const statusSelect = $("#explorer-status");
    if (statusSelect) statusSelect.addEventListener("change", () => {
      state.explorer.status = statusSelect.value;
      state.explorer.offset = 0;
      updateHashQuery();
      loadMemoryList();
    });
    const sort = $("#explorer-sort");
    if (sort) sort.addEventListener("change", () => {
      state.explorer.sort = sort.value;
      updateHashQuery();
      loadMemoryList();
    });
  }

  function updateHashQuery() {
    const f = state.explorer;
    const qs = new URLSearchParams();
    if (f.q) qs.set("q", f.q);
    if (f.project) qs.set("project", f.project);
    if (f.layer) qs.set("layer", f.layer);
    if (f.status && f.status !== "active") qs.set("status", f.status);
    if (f.sort && f.sort !== "updated") qs.set("sort", f.sort);
    const next = `#/memories${qs.toString() ? `?${qs}` : ""}`;
    history.replaceState(null, "", next);
  }

  async function loadMemoryList(append = false) {
    const f = state.explorer;
    const results = $("#memory-results");
    if (!results) return;
    if (!append) {
      results.innerHTML = Array.from({ length: 4 }, () => '<div class="skeleton" style="height:86px"></div>').join("");
    }
    try {
      let data;
      if (f.searching && f.q) {
        data = await api("/api/search", { query: { q: f.q, project: f.project, layer: f.layer, limit: 40 } });
        data.items = data.items.map((item) => ({ ...item, project_name: projectName(item.project_id) }));
      } else {
        data = await api("/api/memories", {
          query: { project: f.project, layer: f.layer, status: f.status, sort: f.sort, limit: 30, offset: append ? f.offset : 0 },
        });
      }
      if (append) {
        f.items = f.items.concat(data.items);
      } else {
        f.items = data.items;
      }
      f.total = data.total !== undefined ? data.total : data.items.length;
      f.offset = f.items.length;

      const meta = $("#memory-meta");
      if (meta) {
        meta.innerHTML = f.searching && f.q
          ? `<span>Hybrid results for “<b>${esc(f.q)}</b>”</span><span class="spacer"></span><span>${f.items.length} matches · keyword + semantic</span>`
          : `<span><b>${fmtNum(f.total)}</b> memories</span><span class="spacer"></span><span>${f.project ? esc(projectName(f.project)) : "All projects"} · ${f.layer ? esc(layerMeta(f.layer).label) : "all layers"} · ${f.status === "all" ? "all status" : f.status}</span>`;
      }
      const count = $("#explorer-count");
      if (count) count.textContent = f.searching ? `${f.items.length} hits` : `${fmtNum(f.total)} total`;

      results.innerHTML = f.items.length
        ? f.items.map((memory) => memoryRow(memory)).join("") + (!f.searching && f.items.length < f.total
            ? `<div style="text-align:center;padding:14px"><button class="btn ghost sm" data-action="load-more">Load ${Math.min(30, f.total - f.items.length)} more</button></div>`
            : "")
        : `<div class="empty"><div class="big">${icon("search")}</div><h4>${f.searching ? "Nothing matched that query" : "No memories here yet"}</h4>
            <p>${f.searching ? "Try broader words, or clear the layer and project filters." : "Ask an AI to remember something, or add a memory manually."}</p>
            ${f.searching ? '<div style="margin-top:14px"><button class="btn sm" data-action="clear-search">Clear search</button></div>' : ""}</div>`;
    } catch (error) {
      results.innerHTML = `<div class="empty"><div class="big">${icon("alert")}</div><h4>Search failed</h4><p>${esc(error.message)}</p></div>`;
    }
  }

  function projectName(projectId) {
    const project = (state.session.projects || []).find((p) => p.id === projectId);
    return project ? project.name : "Global";
  }

  function memoryRow(memory) {
    const lm = layerMeta(memory.layer);
    const value = typeof memory.score === "number" ? memory.score : memory.confidence;
    const isSearch = Array.isArray(memory.match);
    const tags = (memory.tags || []).slice(0, 3).map((tag) => `<span class="tag">#${esc(tag)}</span>`).join("");
    const matches = isSearch
      ? (memory.match.includes("keyword") ? '<span class="badge" style="color:var(--blue);border-color:rgba(110,168,254,.25);background:rgba(110,168,254,.07)">keyword</span>' : "") +
        (memory.match.includes("semantic") ? '<span class="badge violet">semantic</span>' : "")
      : "";
    const snippet = (memory.summary || memory.content || "").slice(0, 240);
    return `<article class="memory-row" data-action="open-memory" data-id="${esc(memory.id)}" style="--c:${lm.color}">
      <div class="mem-glyph">${icon(LAYER_ICONS[memory.layer] || "layers")}</div>
      <div class="mem-main">
        <div class="mem-title"><span class="clip">${esc(memory.title)}</span>${matches}</div>
        <div class="mem-snippet">${esc(snippet)}</div>
        <div class="mem-meta">
          <span class="proj">${esc(memory.project_name || "Global")}</span><i class="sep"></i>
          <span class="badge layer" style="--c:${lm.color}">${esc(lm.label)}</span>
          <span class="badge kind">${esc(memory.kind)}</span>
          ${tags}<i class="sep"></i><span>${relTime(memory.updated_at)}</span>
          ${memory.status !== "active" ? `<span class="badge status-${esc(memory.status)}">${esc(memory.status)}</span>` : ""}
        </div>
      </div>
      <div class="mem-side">
        <div class="score-ring" style="--p:${Math.round(value * 100)}" title="${isSearch ? "relevance" : "confidence"}">${Math.round(value * 100)}</div>
        <div class="label">${isSearch ? "relevance" : "confidence"}</div>
        <div class="when">${fmtClock(memory.updated_at)}</div>
      </div>
    </article>`;
  }

  /* ------------------------------------------------------------------ graph */
  async function renderGraph(host, params) {
    const projectOptions = [
      `<option value="">Whole fabric</option>`,
      ...state.session.projects.map((p) => `<option value="${esc(p.id)}" ${params.project === p.id ? "selected" : ""}>${esc(p.name)}</option>`),
    ].join("");

    host.innerHTML = `
      <div class="graph-view">
        <canvas class="graph-canvas" id="graph-canvas"></canvas>
        <div class="graph-vignette"></div>
        <div class="graph-panel">
          <div class="graph-panel-head">${icon("spark")} Memory topology <span class="spacer"></span></div>
          <div class="graph-panel-body">
            <div class="field"><label>Project</label><select class="select" id="graph-project">${projectOptions}</select></div>
            <div class="graph-legend" id="graph-legend"></div>
          </div>
        </div>
        <div class="graph-stats" id="graph-stats"></div>
        <div class="graph-tools">
          <button data-action="graph-fit" title="Fit view">${icon("maximize")}</button>
          <button data-action="graph-zoom-in" title="Zoom in">${icon("zoomIn")}</button>
          <button data-action="graph-zoom-out" title="Zoom out">${icon("zoomOut")}</button>
          <button data-action="refresh" title="Reload">${icon("refresh")}</button>
        </div>
        <div class="graph-hint"><span>drag to pan</span><span>scroll to zoom</span><span>click a node to open</span></div>
        <div class="graph-tooltip" id="graph-tooltip"></div>
      </div>`;

    const [graphData, conflictData] = await Promise.all([api("/api/graph"), api("/api/conflicts")]);
    state.graphData = graphData;
    state.graphConflicts = conflictData.items || [];
    state.graphProject = params.project || "";
    state.hiddenLayers = new Set();

    buildGraphLegend(graphData.nodes);
    const statsEl = $("#graph-stats");
    statsEl.innerHTML = `
      <div class="graph-stat"><div class="k">nodes</div><div class="v" id="graph-node-count">${fmtNum(graphData.nodes.length)}</div></div>
      <div class="graph-stat"><div class="k">edges</div><div class="v" id="graph-edge-count">${fmtNum(graphData.links.length)}</div></div>
      <div class="graph-stat"><div class="k">conflicts</div><div class="v" id="graph-conflict-count" style="color:${state.graphConflicts.length ? "var(--amber)" : "inherit"}">${state.graphConflicts.length}</div></div>`;

    const canvas = $("#graph-canvas");
    const tooltip = $("#graph-tooltip");
    const graph = new MemoryGraph(canvas, {
      onHover: (node, x, y) => {
        if (!node) {
          tooltip.classList.remove("show");
          return;
        }
        const meta = layerMeta(node.layer);
        tooltip.innerHTML = `<b>${esc(node.label)}</b><div>${esc(meta.label)} · ${esc(node.kind)}</div><div class="meta">${esc(projectName(node.project_id))} · ${Math.round(node.confidence * 100)}% confidence · ${relTime(node.updated_at)}</div>`;
        const bounds = tooltip.parentElement.getBoundingClientRect();
        const left = Math.min(Math.max(x - bounds.left + 14, 8), bounds.width - 300);
        const top = Math.min(Math.max(y - bounds.top + 12, 8), bounds.height - 90);
        tooltip.style.left = `${left}px`;
        tooltip.style.top = `${top}px`;
        tooltip.classList.add("show");
      },
      onSelect: (node) => {
        if (node) openMemoryDrawer(node.id);
        else closeDrawer();
      },
    });
    state.graph = graph;

    $("#graph-project").addEventListener("change", (event) => {
      state.graphProject = event.target.value;
      const next = state.graphProject ? `#/graph?project=${encodeURIComponent(state.graphProject)}` : "#/graph";
      history.replaceState(null, "", next);
      applyGraphFilters(true);
    });

    buildGraphLegend(graphData.nodes);
    applyGraphFilters(false);
    graph.reheat(0.9);
  }

  function buildGraphLegend(nodes) {
    const legend = $("#graph-legend");
    if (!legend) return;
    const counts = {};
    nodes.forEach((node) => { counts[node.layer] = (counts[node.layer] || 0) + 1; });
    legend.innerHTML = Object.keys(state.session.layers)
      .map((key) => {
        const meta = state.session.layers[key];
        const off = state.hiddenLayers.has(key) ? "off" : "";
        return `<div class="legend-row ${off}" data-action="toggle-layer" data-layer="${key}">
          <span class="legend-dot" style="--c:${meta.color}"></span>${esc(meta.label)}
          <span class="legend-count">${counts[key] || 0}</span>
        </div>`;
      })
      .join("");
  }

  function applyGraphFilters(refit = false) {
    const graph = state.graph;
    if (!graph || !state.graphData) return;
    const project = state.graphProject;
    const nodes = state.graphData.nodes.filter((node) =>
      !state.hiddenLayers.has(node.layer) && (!project || node.project_id === project)
    );
    const keep = new Set(nodes.map((node) => node.id));
    const links = state.graphData.links.filter((link) => keep.has(link.source) && keep.has(link.target));
    const nodeCount = $("#graph-node-count");
    const edgeCount = $("#graph-edge-count");
    if (nodeCount) nodeCount.textContent = fmtNum(nodes.length);
    if (edgeCount) edgeCount.textContent = fmtNum(links.length);
    const hasLayout = graph.nodes.length > 0;
    graph.setData(nodes, links, state.graphConflicts.flatMap((conflict) => [conflict.memory_a, conflict.memory_b]), {
      fit: refit || !hasLayout,
    });
    $$(".legend-row").forEach((row) => row.classList.toggle("off", state.hiddenLayers.has(row.dataset.layer)));
  }

  /* --------------------------------------------------------------- projects */
  async function renderProjects(host) {
    const data = await api("/api/projects");
    const projects = data.items || [];
    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">Project memory</div>
          <h1 class="view-title">Projects</h1>
          <p class="view-sub">Each project keeps its own memory context. Every AI sees the same state the moment it connects.</p>
        </div>
        <div class="view-actions">
          <button class="btn ghost sm" data-action="refresh">${icon("refresh")} Refresh</button>
          <button class="btn primary sm" data-action="new-project">${icon("plus")} New project</button>
        </div>
      </div>
      <div class="project-grid" style="grid-template-columns:repeat(auto-fill,minmax(330px,1fr))">
        ${projects.map((project) => projectCard(project)).join("") || `<div class="empty"><h4>No projects</h4><p>Create a project to group memories.</p></div>`}
      </div>`;
  }

  /* ------------------------------------------------------------ connections */
  async function renderConnections(host) {
    const data = await api("/api/connections");
    const connections = data.items || [];
    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">AI connections</div>
          <h1 class="view-title">Who can remember</h1>
          <p class="view-sub">Each assistant gets its own scoped key. Revoke a key and that model loses access instantly — the memory stays.</p>
        </div>
        <div class="view-actions">
          <button class="btn primary sm" data-action="new-connection">${icon("plus")} Connect an AI</button>
        </div>
      </div>

      <div class="panel" style="margin-bottom:18px">
        <div class="panel-head"><span class="panel-title">Connection endpoint</span><span class="spacer"></span><span class="badge blue">MCP · REST</span></div>
        <div class="panel-body" style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
          <div>
            <div class="hint" style="margin:0 0 6px">REST base URL</div>
            <div class="conn-key"><span class="mono">${esc(location.origin)}/api</span><button class="btn icon sm" data-action="copy" data-copy="${esc(location.origin)}/api" title="Copy">${icon("copy")}</button></div>
          </div>
          <div>
            <div class="hint" style="margin:0 0 6px">MCP (JSON-RPC over HTTP)</div>
            <div class="conn-key"><span class="mono">${esc(location.origin)}/mcp</span><button class="btn icon sm" data-action="copy" data-copy="${esc(location.origin)}/mcp" title="Copy">${icon("copy")}</button></div>
          </div>
        </div>
      </div>

      <div class="conn-grid">
        ${connections.map(connectionCard).join("") || `<div class="empty"><h4>No connections yet</h4><p>Connect ChatGPT, Claude, a local Ollama model, or an agent.</p></div>`}
      </div>`;
  }

  function connectionCard(connection) {
    const provider = (connection.provider || "custom").toLowerCase();
    const initials = provider === "chatgpt" ? "GPT" : provider === "claude" ? "CL" : provider === "ollama" ? "LL" : provider === "agent" ? "AG" : "AI";
    const scopes = (connection.scopes || []).map((scope) => `<span class="badge ${scope === "write" ? "violet" : scope === "admin" ? "amber" : "blue"}">${esc(scope)}</span>`).join("");
    const active = connection.status === "active";
    return `<div class="conn-card">
      <div class="conn-head">
        <div class="conn-logo ${esc(provider)}">${initials}</div>
        <div style="min-width:0;flex:1">
          <div class="conn-name">${esc(connection.name)}</div>
          <div class="conn-model">${esc(connection.model || connection.provider)}</div>
        </div>
        <span class="badge ${active ? "status-active" : "status-archived"}">${esc(connection.status)}</span>
      </div>
      <div class="muted" style="font-size:11.5px;line-height:1.5">${esc(connection.description || "")}</div>
      <div class="conn-scopes">${scopes}</div>
      <div class="conn-meta">
        <div><div class="k">Key prefix</div><div class="v mono">${esc(connection.key_prefix)}…</div></div>
        <div><div class="k">Requests</div><div class="v mono">${fmtNum(connection.request_count || 0)}</div></div>
        <div><div class="k">Last seen</div><div class="v mono">${connection.last_seen_at ? relTime(connection.last_seen_at) : "never"}</div></div>
        <div><div class="k">Created</div><div class="v mono">${relTime(connection.created_at)}</div></div>
      </div>
      <div class="conn-foot">
        <button class="btn sm" data-action="rotate-key" data-id="${esc(connection.id)}">${icon("key")} Rotate key</button>
        ${active ? `<button class="btn danger sm" data-action="revoke-key" data-id="${esc(connection.id)}">Revoke</button>` : ""}
      </div>
    </div>`;
  }

  /* --------------------------------------------------------------- activity */
  async function renderActivity(host, params) {
    const project = params.project || "";
    const data = await api("/api/activity", { query: { limit: 120, project } });
    const projectOptions = [
      `<option value="">All projects</option>`,
      ...state.session.projects.map((p) => `<option value="${esc(p.id)}" ${project === p.id ? "selected" : ""}>${esc(p.name)}</option>`),
    ].join("");
    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">Activity log</div>
          <h1 class="view-title">Every read and write</h1>
          <p class="view-sub">An append-only ledger of what each AI read, remembered, changed or challenged — the audit trail behind every memory.</p>
        </div>
        <div class="view-actions">
          <select class="select" id="activity-project" aria-label="Project">${projectOptions}</select>
          <button class="btn ghost sm" data-action="refresh">${icon("refresh")} Refresh</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="data">
          <thead><tr><th style="width:100px">When</th><th style="width:150px">Actor</th><th style="width:100px">Action</th><th style="width:90px">Channel</th><th>Detail</th></tr></thead>
          <tbody>
            ${(data.items || []).map((item) => `
              <tr>
                <td class="time" title="${esc(fmtDate(item.ts))}">${relTime(item.ts)}</td>
                <td><span style="display:flex;align-items:center;gap:8px">${avatarGlyph(item.actor)}<span class="actor">${esc(item.actor)}</span></span></td>
                <td><span class="badge ${["create", "update", "verify"].includes(item.action) ? "violet" : item.action === "delete" ? "status-disputed" : ""}">${esc(item.action)}</span></td>
                <td><span class="channel-badge">${esc(item.channel)}</span></td>
                <td class="detail" title="${esc(item.detail)}">${esc(item.detail || "—")}</td>
              </tr>`).join("") || '<tr><td colspan="5" style="text-align:center;padding:30px;color:var(--faint)">No activity yet</td></tr>'}
          </tbody>
        </table>
      </div>`;

    const select = $("#activity-project");
    if (select) select.addEventListener("change", () => {
      const value = select.value;
      go(value ? `#/activity?project=${encodeURIComponent(value)}` : "#/activity");
    });
  }

  /* -------------------------------------------------------------- conflicts */
  async function renderConflicts(host) {
    const data = await api("/api/conflicts");
    const items = data.items || [];
    syncConflictBadge(items.length);
    host.innerHTML = `
      <div class="view-head">
        <div>
          <div class="eyebrow">Conflict review</div>
          <h1 class="view-title">When memories disagree</h1>
          <p class="view-sub">Contradictions are held back for a human decision instead of silently overwriting one another. Keep the statement you trust — the other becomes superseded, never lost.</p>
        </div>
        <div class="view-actions">
          <button class="btn ghost sm" data-action="refresh">${icon("refresh")} Refresh</button>
          <button class="btn sm" href="#/dashboard" data-action="nav" data-href="#/dashboard">Back to dashboard</button>
        </div>
      </div>
      <div class="conflict-list">
        ${items.map((conflict) => conflictCard(conflict, false)).join("") || `<div class="empty"><div class="big">${icon("check")}</div><h4>No open conflicts</h4><p>Every memory currently agrees with its neighbours.</p></div>`}
      </div>`;
  }

  function conflictCard(conflict, compact) {
    const severity = conflict.severity >= 0.8 ? "high" : "";
    return `<div class="conflict-card" data-conflict="${esc(conflict.id)}">
      <div class="conflict-head">
        <span class="sev ${severity}">${Math.round((conflict.severity || 0) * 100)}%</span>
        <span style="font-size:12px;color:var(--text-dim);font-weight:600">${esc(conflict.reason.replace(/-/g, " "))}</span>
        <span class="conflict-reason">${esc(conflict.project_name || "global")}</span>
      </div>
      <div class="conflict-pair">
        <div class="conflict-side">
          <div class="t">${esc(conflict.a_title)}</div>
          <div class="c">${esc((conflict.a_content || "").slice(0, 180))}</div>
        </div>
        <div class="conflict-vs">VS</div>
        <div class="conflict-side">
          <div class="t">${esc(conflict.b_title)}</div>
          <div class="c">${esc((conflict.b_content || "").slice(0, 180))}</div>
        </div>
      </div>
      <div class="conflict-detail">${esc(conflict.detail || "")}</div>
      <div class="conflict-actions">
        <button class="btn sm" data-action="resolve-conflict" data-id="${esc(conflict.id)}" data-resolution="keep_a">Keep left</button>
        <button class="btn sm" data-action="resolve-conflict" data-id="${esc(conflict.id)}" data-resolution="keep_b">Keep right</button>
        <button class="btn ghost sm" data-action="resolve-conflict" data-id="${esc(conflict.id)}" data-resolution="dismissed">Dismiss</button>
        ${compact ? "" : `<button class="btn ghost sm" data-action="open-memory" data-id="${esc(conflict.memory_a)}">Open left ${icon("arrow")}</button>
        <button class="btn ghost sm" data-action="open-memory" data-id="${esc(conflict.memory_b)}">Open right ${icon("arrow")}</button>`}
      </div>
    </div>`;
  }

  /* ---------------------------------------------------------------- editor */
  function openEditor(memory = null, presets = {}) {
    const s = state.session;
    const editing = Boolean(memory);
    const value = { ...(memory || {}), ...presets };
    const projectOptions = [
      `<option value="">Global memory</option>`,
      ...s.projects.map((p) => `<option value="${esc(p.id)}" ${value.project_id === p.id ? "selected" : ""}>${esc(p.name)}</option>`),
    ].join("");
    const layerOptions = Object.keys(s.layers)
      .map((key) => `<option value="${key}" ${(value.layer || "project") === key ? "selected" : ""}>${esc(s.layers[key].label)} · ${esc(s.layers[key].label_th)}</option>`)
      .join("");
    const kindOptions = s.kinds
      .map((kind) => `<option value="${kind}" ${(value.kind || "fact") === kind ? "selected" : ""}>${kind}</option>`)
      .join("");
    const sourceOptions = ["agent", "user", "document", "url", "system"]
      .map((type) => `<option value="${type}" ${(value.source_type || "agent") === type ? "selected" : ""}>${type}</option>`)
      .join("");

    const { modal } = openModal(
      `<div class="modal-head">
        <div><h3 class="modal-title">${editing ? "Edit memory" : "New memory"}</h3>
        <div class="modal-sub">${editing ? "Saving creates a new version — the previous one stays in history." : "Facts, decisions and assumptions live side by side; provenance is what makes them trustworthy."}</div></div>
      </div>
      <div class="modal-body">
        <form id="memory-form" class="form-grid">
          <div class="field full"><label for="f-title">Title</label><input class="input" id="f-title" name="title" required maxlength="200" value="${esc(value.title || "")}" autofocus></div>
          <div class="field full"><label for="f-content">Content</label><textarea class="textarea" id="f-content" name="content" required placeholder="What should every AI know?">${esc(value.content || "")}</textarea></div>
          <div class="field"><label for="f-project">Project</label><select class="select" id="f-project" name="project">${projectOptions}</select></div>
          <div class="field"><label for="f-layer">Layer</label><select class="select" id="f-layer" name="layer">${layerOptions}</select></div>
          <div class="field"><label for="f-kind">Kind</label><select class="select" id="f-kind" name="kind">${kindOptions}</select></div>
          <div class="field"><label for="f-tags">Tags (comma separated)</label><input class="input" id="f-tags" name="tags" value="${esc((value.tags || []).join(", "))}" placeholder="stack, decision"></div>
          <div class="field"><label for="f-confidence">Confidence <span id="confidence-out" class="mono muted">${pct(value.confidence || 0.7)}</span></label>
            <input type="range" id="f-confidence" name="confidence" min="0" max="100" value="${Math.round((value.confidence || 0.7) * 100)}" style="width:100%;accent-color:#5eead4"></div>
          <div class="field"><label for="f-importance">Importance</label>
            <select class="select" id="f-importance" name="importance">${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${(value.importance || 3) === n ? "selected" : ""}>${n} · ${["low", "minor", "normal", "high", "critical"][n - 1]}</option>`).join("")}</select></div>
          <div class="field"><label for="f-source">Source type</label><select class="select" id="f-source" name="source_type">${sourceOptions}</select></div>
          <div class="field"><label for="f-source-ref">Source reference</label><input class="input" id="f-source-ref" name="source_ref" value="${esc(value.source_ref || "")}" placeholder="URL, file, meeting…"></div>
          ${editing ? `<div class="field full"><label for="f-note">Change note</label><input class="input" id="f-note" name="change_note" value="${esc(value.change_note || "")}" placeholder="What changed and why?"></div>` : ""}
        </form>
      </div>
      <div class="modal-foot">
        <button class="btn ghost" data-modal-close>Cancel</button>
        <button class="btn primary" id="memory-save">${editing ? "Save version" : "Store memory"}</button>
      </div>`,
      { wide: true }
    );

    const form = modal.querySelector("#memory-form");
    const confidence = modal.querySelector("#f-confidence");
    const output = modal.querySelector("#confidence-out");
    confidence.addEventListener("input", () => { output.textContent = `${confidence.value}%`; });

    const layerSelect = modal.querySelector("#f-layer");
    layerSelect.addEventListener("change", () => {
      const defaults = { semantic: "preference", episodic: "status", project: "fact", knowledge: "document", working: "note" };
      if (defaults[layerSelect.value]) modal.querySelector("#f-kind").value = defaults[layerSelect.value];
    });

    modal.querySelector("[data-modal-close]").addEventListener("click", () => closeModal(modal.parentElement));

    modal.querySelector("#memory-save").addEventListener("click", async (event) => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      const formData = new FormData(form);
      const payload = {
        title: String(formData.get("title") || "").trim(),
        content: String(formData.get("content") || "").trim(),
        project_id: formData.get("project") || null,
        layer: formData.get("layer"),
        kind: formData.get("kind"),
        tags: String(formData.get("tags") || "").split(",").map((tag) => tag.trim()).filter(Boolean),
        confidence: Number(formData.get("confidence")) / 100,
        importance: Number(formData.get("importance")),
        source_type: formData.get("source_type"),
        source_ref: formData.get("source_ref") || "",
      };
      if (!payload.title || !payload.content) {
        toast("Title and content are required.", "warn");
        return;
      }
      const button = modal.querySelector("#memory-save");
      button.disabled = true;
      try {
        let result;
        if (editing) {
          payload.change_note = formData.get("change_note") || "";
          result = await api(`/api/memories/${memory.id}`, { method: "PATCH", body: payload });
        } else {
          result = await api("/api/memories", { method: "POST", body: payload });
        }
        closeModal(modal.parentElement);
        if (result.duplicate) {
          toast("An identical memory already exists — nothing was duplicated.", "warn", "Deduplicated");
        } else {
          toast(editing ? "New version saved." : "Memory stored in the fabric.", "ok");
        }
        if ((result.conflicts || []).length) {
          toast(`${result.conflicts.length} contradiction detected — added to the conflict inbox.`, "warn", "Needs review");
          state.conflictsCount += result.conflicts.length;
          syncConflictBadge();
        }
        if (editing && drawerEl) openMemoryDrawer(memory.id);
        refreshCurrentView();
      } catch (error) {
        toast(error.message, "err", "Could not save");
        button.disabled = false;
      }
    });
  }

  /* ---------------------------------------------------------- new connection */
  function openConnectionModal() {
    const { modal } = openModal(
      `<div class="modal-head"><div><h3 class="modal-title">Connect an AI</h3><div class="modal-sub">Issue a scoped key. The model can only read (or write) what you allow.</div></div></div>
      <div class="modal-body">
        <form id="connection-form" class="form-grid">
          <div class="field"><label for="c-name">Name</label><input class="input" id="c-name" required placeholder="Claude Code" autofocus></div>
          <div class="field"><label for="c-provider">Provider</label>
            <select class="select" id="c-provider">
              ${(state.session.providers || []).map((p) => `<option value="${p}">${p}</option>`).join("")}
            </select></div>
          <div class="field"><label for="c-model">Model</label><input class="input" id="c-model" placeholder="claude-sonnet-4.5"></div>
          <div class="field"><label for="c-project">Project scope</label>
            <select class="select" id="c-project">
              <option value="">All projects</option>
              ${state.session.projects.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}
            </select></div>
          <div class="field full"><label>Scopes</label>
            <div class="scope-toggle" id="c-scopes">
              <button type="button" data-scope="read" class="active">read</button>
              <button type="button" data-scope="write">write</button>
              <button type="button" data-scope="admin">admin</button>
            </div>
            <div class="hint">read = search & open · write = remember, update, verify · admin = manage connections and backups.</div>
          </div>
          <div class="field full"><label for="c-description">Description</label><input class="input" id="c-description" placeholder="What this assistant works on"></div>
        </form>
      </div>
      <div class="modal-foot">
        <button class="btn ghost" data-modal-close>Cancel</button>
        <button class="btn primary" id="connection-save">Create key</button>
      </div>`,
      { wide: true }
    );

    const scopes = new Set(["read"]);
    modal.querySelectorAll("[data-scope]").forEach((button) => {
      button.addEventListener("click", () => {
        const scope = button.dataset.scope;
        if (scopes.has(scope)) {
          scopes.delete(scope);
          button.classList.remove("active");
          if (scope === "read") {
            ["write", "admin"].forEach((dependent) => {
              scopes.delete(dependent);
              modal.querySelector(`[data-scope="${dependent}"]`).classList.remove("active");
            });
          }
        } else {
          scopes.add(scope);
          button.classList.add("active");
          if (scope === "write" || scope === "admin") {
            scopes.add("read");
            modal.querySelector('[data-scope="read"]').classList.add("active");
          }
        }
        if (!scopes.size) {
          scopes.add("read");
          modal.querySelector('[data-scope="read"]').classList.add("active");
        }
      });
    });

    modal.querySelector("[data-modal-close]").addEventListener("click", () => closeModal(modal.parentElement));

    modal.querySelector("#connection-save").addEventListener("click", async () => {
      const name = modal.querySelector("#c-name").value.trim();
      if (!name) {
        toast("Give this connection a name.", "warn");
        return;
      }
      const projectScope = modal.querySelector("#c-project").value;
      const payload = {
        name,
        provider: modal.querySelector("#c-provider").value,
        model: modal.querySelector("#c-model").value.trim(),
        description: modal.querySelector("#c-description").value.trim(),
        scopes: Array.from(scopes),
        project_scope: projectScope ? [projectScope] : null,
      };
      const button = modal.querySelector("#connection-save");
      button.disabled = true;
      try {
        const result = await api("/api/connections", { method: "POST", body: payload });
        closeModal(modal.parentElement);
        showKeyReveal(result, payload);
        if (state.view === "connections") refreshCurrentView();
      } catch (error) {
        toast(error.message, "err", "Could not create connection");
        button.disabled = false;
      }
    });
  }

  function showKeyReveal(result, payload) {
    const key = result.api_key;
    const origin = location.origin;
    const mcpConfig = JSON.stringify(
      {
        mcpServers: {
          "ai-brain-core": {
            type: "http",
            url: `${origin}/mcp`,
            headers: { Authorization: `Bearer ${key}` },
          },
        },
      },
      null,
      2
    );
    const { modal } = openModal(
      `<div class="modal-head"><div><h3 class="modal-title">Key created</h3><div class="modal-sub">This key is shown once. Store it in the AI's MCP config or environment.</div></div></div>
      <div class="modal-body">
        <div class="key-reveal">
          <div style="font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin-bottom:7px">${esc(result.connection.name)} · ${esc((result.connection.scopes || []).join(" + "))}</div>
          <code id="reveal-key">${esc(key)}</code>
          <div style="margin-top:10px;display:flex;gap:8px"><button class="btn sm" data-action="copy" data-copy="${esc(key)}">${icon("copy")} Copy key</button></div>
        </div>
        <div class="section-label">MCP config</div>
        <pre class="code-block" id="mcp-snippet">${esc(mcpConfig)}</pre>
        <div class="section-label">REST example</div>
        <pre class="code-block">curl -H <span class="s">"Authorization: Bearer ${esc(key)}"</span> \\
  <span class="s">"${esc(origin)}/api/search?q=งานล่าสุด"</span></pre>
      </div>
      <div class="modal-foot"><button class="btn primary" data-modal-close>Done</button></div>`,
      { wide: true }
    );
    modal.querySelector("[data-modal-close]").addEventListener("click", () => closeModal(modal.parentElement));
  }

  /* -------------------------------------------------------- command palette */
  let palette = null;

  function openPalette() {
    if (palette) return;
    const { modal } = openModal(
      `<div class="cmdk">
        <div class="cmdk-input">${icon("search")}<input id="cmdk-input" placeholder="Search memories, or jump to a view…" autocomplete="off"><kbd class="mono" style="font-size:10px;border:1px solid var(--line-bright);border-radius:4px;padding:1px 5px;color:var(--faint)">ESC</kbd></div>
        <div class="cmdk-results" id="cmdk-results">
          <div class="cmdk-group">Navigate</div>
          ${Object.entries({ dashboard: "Dashboard", memories: "Memory Explorer", graph: "Memory Graph", projects: "Projects", connections: "AI Connections", activity: "Activity Log", conflicts: "Conflict Review" })
            .map(([key, label]) => `<div class="cmdk-item" data-nav="${key}"><span class="mono" style="color:var(--faint);font-size:10px">${key.slice(0, 3).toUpperCase()}</span>${label}<span class="kind">view</span></div>`)
            .join("")}
          <div class="cmdk-group">Actions</div>
          <div class="cmdk-item" data-action="new-memory"><span class="mono" style="color:var(--faint);font-size:10px">NEW</span>Store a new memory<span class="kind">action</span></div>
        </div>
        <div class="cmdk-foot"><span><kbd>↑</kbd><kbd>↓</kbd> navigate</span><span><kbd>↵</kbd> open</span><span><kbd>esc</kbd> close</span></div>
      </div>`,
      { dismissible: true }
    );
    palette = { modal, backdrop: modal.parentElement };
    const input = modal.querySelector("#cmdk-input");
    const results = modal.querySelector("#cmdk-results");
    let activeIndex = 0;
    let searchTimer = null;

    const items = () => $$(".cmdk-item", results);
    const setActive = (index) => {
      const list = items();
      if (!list.length) return;
      activeIndex = (index + list.length) % list.length;
      list.forEach((item, i) => item.classList.toggle("active", i === activeIndex));
      list[activeIndex].scrollIntoView({ block: "nearest" });
    };

    const runSearch = async (query) => {
      if (!query) {
        results.innerHTML = `<div class="cmdk-group">Navigate</div>
          ${Object.entries(VIEW_TITLES).map(([key, label]) => `<div class="cmdk-item" data-nav="${key}"><span class="mono" style="color:var(--faint);font-size:10px">${key.slice(0, 3).toUpperCase()}</span>${label}<span class="kind">view</span></div>`).join("")}
          <div class="cmdk-group">Actions</div>
          <div class="cmdk-item" data-action="new-memory"><span class="mono" style="color:var(--faint);font-size:10px">NEW</span>Store a new memory<span class="kind">action</span></div>`;
        setActive(0);
        return;
      }
      results.innerHTML = `<div class="cmdk-empty">Searching…</div>`;
      try {
        const data = await api("/api/search", { query: { q: query, limit: 8 } });
        results.innerHTML = (data.items || []).length
          ? `<div class="cmdk-group">Memories</div>` +
            data.items.map((memory) => `<div class="cmdk-item" data-memory="${esc(memory.id)}">
              <span style="width:6px;height:6px;border-radius:50%;background:${layerMeta(memory.layer).color}"></span>
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(memory.title)}</span>
              <span class="kind">${esc(memory.kind)}</span></div>`).join("")
          : `<div class="cmdk-empty">No memories match “${esc(query)}”</div>`;
        setActive(0);
      } catch (error) {
        results.innerHTML = `<div class="cmdk-empty">${esc(error.message)}</div>`;
      }
    };

    input.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const value = input.value.trim();
      searchTimer = setTimeout(() => runSearch(value), 200);
    });

    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") { event.preventDefault(); setActive(activeIndex + 1); }
      else if (event.key === "ArrowUp") { event.preventDefault(); setActive(activeIndex - 1); }
      else if (event.key === "Enter") {
        event.preventDefault();
        const item = items()[activeIndex];
        if (item) item.click();
      }
    });

    results.addEventListener("click", (event) => {
      const item = event.target.closest(".cmdk-item");
      if (!item) return;
      closePalette();
      if (item.dataset.nav) go(`#/${item.dataset.nav}`);
      else if (item.dataset.memory) openMemoryDrawer(item.dataset.memory);
      else if (item.dataset.action === "new-memory") openEditor();
    });

    setTimeout(() => input.focus(), 40);
    state.modalStack = state.modalStack.filter((m) => m !== modal.parentElement);
    state.modalStack.push(modal.parentElement);
  }

  function closePalette() {
    if (!palette) return;
    closeModal(palette.backdrop);
    palette = null;
  }

  /* ------------------------------------------------------------- new project */
  function openProjectModal() {
    const { modal } = openModal(
      `<div class="modal-head"><div><h3 class="modal-title">New project</h3><div class="modal-sub">Projects keep separate memory contexts that every AI can read.</div></div></div>
      <div class="modal-body"><form id="project-form" class="form-grid">
        <div class="field full"><label for="p-name">Project name</label><input class="input" id="p-name" required placeholder="LIVE ARENA" autofocus></div>
        <div class="field full"><label for="p-description">Description</label><textarea class="textarea" id="p-description" style="min-height:74px" placeholder="What is this project?"></textarea></div>
      </form></div>
      <div class="modal-foot"><button class="btn ghost" data-modal-close>Cancel</button><button class="btn primary" id="project-save">Create project</button></div>`
    );
    modal.querySelector("[data-modal-close]").addEventListener("click", () => closeModal(modal.parentElement));
    modal.querySelector("#project-save").addEventListener("click", async () => {
      const name = modal.querySelector("#p-name").value.trim();
      if (!name) return;
      try {
        await api("/api/projects", {
          method: "POST",
          body: { name, description: modal.querySelector("#p-description").value.trim() },
        });
        closeModal(modal.parentElement);
        toast("Project created.", "ok");
        state.session = await api("/api/session");
        refreshCurrentView();
      } catch (error) {
        toast(error.message, "err", "Could not create project");
      }
    });
  }

  /* --------------------------------------------------------------- actions */
  function refreshCurrentView() {
    if (state.view === "graph") renderRoute();
    else renderRoute();
  }

  async function handleAction(action, element) {
    switch (action) {
      case "new-memory":
        openEditor(null, { project_id: state.explorer.project || state.params.project || "" });
        break;
      case "open-memory":
        if (element.dataset.id) openMemoryDrawer(element.dataset.id);
        break;
      case "close-drawer":
        closeDrawer();
        break;
      case "edit-memory": {
        const id = element.dataset.id;
        const memory = state.drawerMemory && state.drawerMemory.id === id ? state.drawerMemory : await api(`/api/memories/${id}`);
        closeDrawer();
        openEditor(memory);
        break;
      }
      case "verify-memory": {
        const id = element.dataset.id;
        try {
          await api(`/api/memories/${id}/verify`, { method: "POST" });
          toast("Memory verified — provenance timestamp refreshed.", "ok");
          await openMemoryDrawer(id);
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Could not verify");
        }
        break;
      }
      case "archive-memory": {
        const id = element.dataset.id;
        const ok = await confirmDialog("Archive this memory?", "It stays in the database with its history but drops out of active recall and search.", { confirmLabel: "Archive" });
        if (!ok) return;
        try {
          await api(`/api/memories/${id}`, { method: "DELETE" });
          closeDrawer();
          toast("Memory archived.", "ok");
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Could not archive");
        }
        break;
      }
      case "delete-memory": {
        const id = element.dataset.id;
        const ok = await confirmDialog("Delete permanently?", "This removes the memory, its versions and its links. Operators only. This cannot be undone.", { confirmLabel: "Delete forever", danger: true });
        if (!ok) return;
        try {
          await api(`/api/memories/${id}?hard=true`, { method: "DELETE" });
          closeDrawer();
          toast("Memory deleted.", "ok");
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Could not delete");
        }
        break;
      }
      case "review-conflicts":
        closeDrawer();
        go("#/conflicts");
        break;
      case "set-layer": {
        state.explorer.layer = element.dataset.layer;
        $$(".chips .chip").forEach((chip) => chip.classList.toggle("active", chip.dataset.layer === state.explorer.layer));
        state.explorer.offset = 0;
        updateHashQuery();
        loadMemoryList();
        break;
      }
      case "filter-layer":
        go(`#/memories?layer=${element.dataset.layer}`);
        break;
      case "open-project":
        go(`#/memories?project=${encodeURIComponent(element.dataset.id)}`);
        break;
      case "clear-search": {
        const input = $("#explorer-search");
        if (input) input.value = "";
        state.explorer.q = "";
        state.explorer.searching = false;
        state.explorer.offset = 0;
        updateHashQuery();
        loadMemoryList();
        break;
      }
      case "load-more":
        loadMemoryList(true);
        break;
      case "refresh":
        refreshCurrentView();
        break;
      case "reindex": {
        try {
          const result = await api("/api/admin/reindex", { method: "POST" });
          toast(`Re-embedded ${result.reindexed} memories with ${result.provider}:${result.model}.`, "ok", "Index rebuilt");
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Reindex failed");
        }
        break;
      }
      case "backup": {
        try {
          const result = await api("/api/backup/sqlite");
          const name = String(result.path).split(/[\\/]/).pop();
          toast(`${name} · ${fmtBytes(result.bytes)}`, "ok", "Backup saved");
        } catch (error) {
          toast(error.message, "err", "Backup failed");
        }
        break;
      }
      case "export":
        window.location.href = "/api/export";
        toast("JSON export started.", "ok");
        break;
      case "toggle-layer": {
        const key = element.dataset.layer;
        if (state.hiddenLayers.has(key)) state.hiddenLayers.delete(key);
        else state.hiddenLayers.add(key);
        applyGraphFilters(false);
        break;
      }
      case "graph-fit":
        if (state.graph) state.graph.fit();
        break;
      case "graph-zoom-in":
        if (state.graph) { state.graph.cam.k = Math.min(state.graph.cam.k * 1.25, 3.4); }
        break;
      case "graph-zoom-out":
        if (state.graph) { state.graph.cam.k = Math.max(state.graph.cam.k / 1.25, 0.32); }
        break;
      case "resolve-conflict": {
        const id = element.dataset.id;
        const resolution = element.dataset.resolution;
        const labels = { keep_a: "Keep the left statement", keep_b: "Keep the right statement", dismissed: "Dismiss this conflict" };
        const ok = await confirmDialog(labels[resolution], resolution === "dismissed" ? "Both memories stay unchanged and the item leaves the inbox." : "The other memory is marked superseded and linked to the winner. Nothing is deleted.", { confirmLabel: "Confirm" });
        if (!ok) return;
        try {
          await api(`/api/conflicts/${id}/resolve`, { method: "POST", body: { resolution } });
          toast("Conflict resolved.", "ok");
          closeDrawer();
          refreshCurrentView();
          state.session = await api("/api/session");
          syncConflictBadge((state.session.projects || []).reduce((sum, p) => sum + (p.open_conflicts || 0), 0));
        } catch (error) {
          toast(error.message, "err", "Could not resolve");
        }
        break;
      }
      case "new-project":
        openProjectModal();
        break;
      case "new-connection":
        openConnectionModal();
        break;
      case "rotate-key": {
        const id = element.dataset.id;
        const ok = await confirmDialog("Rotate this key?", "The previous key stops working immediately. The connection keeps its scopes and history.", { confirmLabel: "Rotate" });
        if (!ok) return;
        try {
          const result = await api(`/api/connections/${id}/rotate`, { method: "POST" });
          showKeyReveal({ ...result, connection: { name: "Rotated key", scopes: [] } }, {});
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Could not rotate key");
        }
        break;
      }
      case "revoke-key": {
        const id = element.dataset.id;
        const ok = await confirmDialog("Revoke this connection?", "Its API key will stop working immediately. Memories it wrote stay in the fabric.", { confirmLabel: "Revoke", danger: true });
        if (!ok) return;
        try {
          await api(`/api/connections/${id}/revoke`, { method: "POST" });
          toast("Connection revoked.", "ok");
          refreshCurrentView();
        } catch (error) {
          toast(error.message, "err", "Could not revoke");
        }
        break;
      }
      case "copy": {
        const text = element.dataset.copy || "";
        try {
          await navigator.clipboard.writeText(text);
          toast("Copied to clipboard.", "ok");
        } catch {
          const area = document.createElement("textarea");
          area.value = text;
          document.body.appendChild(area);
          area.select();
          document.execCommand("copy");
          area.remove();
          toast("Copied to clipboard.", "ok");
        }
        break;
      }
      case "nav":
        go(element.dataset.href);
        break;
      default:
        break;
    }
  }

  /* --------------------------------------------------------------- events */
  function bindGlobalEvents() {
    document.addEventListener("click", (event) => {
      const actionEl = event.target.closest("[data-action]");
      if (!actionEl) return;
      if (actionEl.closest("[data-confirm]")) return;
      if (actionEl.closest(".cmdk")) return; // palette handles its own actions
      event.preventDefault();
      handleAction(actionEl.dataset.action, actionEl).catch((error) => toast(error.message, "err"));
    });

    $("#new-memory-btn").addEventListener("click", () => openEditor());
    $("#omni-btn").addEventListener("click", openPalette);
    $("#rail-search").addEventListener("click", openPalette);
    $("#rail-guide").addEventListener("click", showGuide);
    $("#conflict-chip").addEventListener("click", () => go("#/conflicts"));

    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
        return;
      }
      if (event.key === "Escape") {
        if (palette) { closePalette(); return; }
        if (closeTopLayer()) event.preventDefault();
      }
    });
  }

  function showGuide() {
    openModal(
      `<div class="modal-head"><div><h3 class="modal-title">How AI BRAIN CORE works</h3><div class="modal-sub">Five layers of memory, one shared brain, no lock-in to a single model.</div></div></div>
      <div class="modal-body">
        <div class="content-prose" style="font-size:12.5px">Every AI connects with its own scoped key and reads the same memory fabric. Nothing is tied to a provider — switch from ChatGPT to Claude to a local Ollama model without relearning the project.

Memory is not a chat transcript. Each entry records its layer, kind, confidence, source and version history. When two entries disagree, the conflict inbox asks a human to decide instead of silently overwriting.</div>
        <div class="section-label">Layers</div>
        ${Object.entries(state.session.layers).map(([key, meta]) => `
          <div class="kv-row" style="cursor:default">
            <span class="layer-glyph" style="--c:${meta.color};width:24px;height:24px">${icon(LAYER_ICONS[key] || "layers")}</span>
            <div style="min-width:0"><div style="color:var(--text-dim);font-size:12px;font-weight:600">${esc(meta.label)} · ${esc(meta.label_th)}</div><div style="color:var(--faint);font-size:11px">${esc(meta.hint)}</div></div>
          </div>`).join("")}
        <div class="section-label">API endpoints</div>
        <pre class="code-block">GET  ${esc(location.origin)}/api/search?q=…
POST ${esc(location.origin)}/api/memories
POST ${esc(location.origin)}/mcp      <span class="c"># MCP JSON-RPC</span>
GET  ${esc(location.origin)}/docs      <span class="c"># OpenAPI</span></pre>
      </div>
      <div class="modal-foot"><button class="btn primary" data-modal-close>Got it</button></div>`,
      { wide: true }
    ).modal.querySelector("[data-modal-close]").addEventListener("click", (event) => closeModal(event.target.closest(".modal-backdrop")));
  }

  /* ------------------------------------------------------------------ start */
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
