"""Self-contained interactive web UI served at `/` for Codebase Onboarding Navigator."""

DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Codebase Onboarding Navigator</title>
  <script src="https://cdn.jsdelivr.net/npm/elkjs@0.9.3/lib/elk.bundled.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <style>
    :root {
      --bg: #0b1020;
      --card: #121933;
      --card2: #0e152b;
      --border: #253059;
      --text: #e6ecff;
      --muted: #98a6d4;
      --accent: #6c8cff;
      --accent2: #34d399;
      --warn: #fbbf24;
      --err: #f87171;
      --blue: #3b82f6;
      --orange: #f97316;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .container { max-width: 1380px; margin: 0 auto; padding: 20px 20px 64px; }
    header { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 18px; }
    h1 { font-size: 1.5rem; margin: 0; }
    h3 { margin: 0 0 10px 0; font-size: 1.04rem; }
    h4 { margin: 0 0 8px 0; font-size: 0.92rem; color: #c7d4ff; }
    .subtitle { color: var(--muted); font-size: 0.88rem; margin-top: 4px; }
    .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 15px 18px;
      margin-bottom: 16px;
    }
    input, select {
      background: #0d1328;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 12px;
      font-size: 0.9rem;
    }
    input[type="text"] { flex: 1; min-width: 220px; }
    button {
      background: var(--accent);
      color: #fff;
      border: 0;
      border-radius: 8px;
      padding: 8px 14px;
      font-weight: 600;
      cursor: pointer;
      font-size: 0.88rem;
    }
    button.secondary { background: #1d274b; border: 1px solid var(--border); }
    button.active-toggle { background: #1e3a8a; border: 1px solid #60a5fa; color: #dbeafe; }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    .pill {
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 0.75rem;
      background: #1d274b;
      color: var(--muted);
      border: 1px solid var(--border);
      margin-right: 4px;
      margin-bottom: 4px;
    }
    .pill.ok { color: var(--accent2); border-color: rgba(52, 211, 153, 0.35); }
    .pill.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.35); }
    .pill.err { color: var(--err); border-color: rgba(248, 113, 113, 0.35); }
    .pill.accent { color: #b8c7ff; border-color: rgba(108, 140, 255, 0.45); }
    .pill.blue { color: #93c5fd; border-color: rgba(59, 130, 246, 0.5); background: rgba(59, 130, 246, 0.14); }
    .pill.orange { color: #fdba74; border-color: rgba(249, 115, 22, 0.5); background: rgba(249, 115, 22, 0.14); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }
    .split-map { display: grid; grid-template-columns: 1.55fr 1fr; gap: 14px; align-items: start; }
    @media (max-width: 1020px) { .split-map { grid-template-columns: 1fr; } }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: var(--card2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
    .kpi .val { font-size: 1.28rem; font-weight: 700; color: #fff; }
    .kpi .lbl { font-size: 0.76rem; color: var(--muted); }
    .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }
    .tab-btn {
      background: #131b36;
      border: 1px solid var(--border);
      color: var(--muted);
      padding: 8px 13px;
      border-radius: 8px;
      font-weight: 600;
      cursor: pointer;
    }
    .tab-btn.active { background: var(--accent); color: #fff; border-color: var(--accent); }
    .tab-panel { display: none; }
    .tab-panel.active { display: block; }
    pre {
      background: #090e1e;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      overflow-x: auto;
      font-size: 0.79rem;
      color: #cbd5f7;
      margin: 6px 0;
    }
    .stage-bar { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0; }
    .muted { color: var(--muted); font-size: 0.85rem; }
    a { color: var(--accent); text-decoration: none; }
    table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
    th, td { text-align: left; padding: 7px 6px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; position: sticky; top: 0; background: var(--card); }
    .scrollbox { max-height: 360px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; background: var(--card2); }
    .map-viewport {
      position: relative;
      background: #070b18;
      border: 1px solid var(--border);
      border-radius: 10px;
      height: 540px;
      overflow: auto;
    }
    .map-tooltip {
      position: fixed;
      z-index: 50;
      pointer-events: none;
      max-width: 340px;
      background: #0d142c;
      border: 1px solid #3f5296;
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 0.8rem;
      box-shadow: 0 12px 30px rgba(0,0,0,0.55);
      display: none;
    }
    .crumb { cursor: pointer; color: #9ab3ff; font-weight: 600; }
    .crumb:hover { text-decoration: underline; }
    .legend-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 4px; }
    .mermaid-box {
      background: #080d1d;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      overflow-x: auto;
      min-height: 120px;
    }
    .cite-btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: #182348;
      border: 1px solid #3c4f94;
      color: #cfe0ff;
      border-radius: 6px;
      padding: 4px 9px;
      font-size: 0.78rem;
      cursor: pointer;
      margin: 2px 4px 2px 0;
    }
    .cite-btn:hover { background: #233368; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.8rem; color: #b9ccff; }
  </style>
</head>
<body>
  <div id="mapTooltip" class="map-tooltip"></div>

  <div class="container">
    <header>
      <div>
        <h1>Codebase Onboarding Navigator</h1>
        <div class="subtitle">ELKjs 3-Level Architecture Map · Guided Walkthroughs · File Connection &amp; Trace Panels · Hybrid GraphRAG Q&amp;A</div>
      </div>
      <div class="row">
        <button class="secondary" onclick="fillSampleRepo()">Load Sample Repo</button>
        <button class="secondary" onclick="connectGitHub()">Connect GitHub OAuth</button>
        <a href="/docs" target="_blank"><button class="secondary">Swagger API Docs</button></a>
      </div>
    </header>

    <div class="card">
      <div class="row">
        <input id="repoUrl" type="text" placeholder="https://github.com/owner/repo or local path (e.g. tests/fixtures/sample_repo)" />
        <input id="refInput" type="text" placeholder="Branch / ref" style="max-width: 140px;" />
        <select id="modeSelect">
          <option value="auto">Mode: Auto</option>
          <option value="git_clone">Git Shallow Clone</option>
          <option value="github_tarball">GitHub Tarball API</option>
          <option value="local_path">Local Path</option>
        </select>
        <label class="muted" style="display:flex;align-items:center;gap:6px;">
          <input id="churnChk" type="checkbox" checked /> Churn (500 commits)
        </label>
        <button id="ingestBtn" onclick="startIngest()">Ingest Repository</button>
      </div>
      <div id="oauthStatus" class="muted" style="margin-top:8px;"></div>
      <div id="jobStatus" style="margin-top:10px;"></div>
    </div>

    <div class="card">
      <div class="row" style="margin-bottom: 12px;">
        <strong style="font-size:0.92rem;">Active Repository:</strong>
        <input id="activeRepo" type="text" placeholder="owner/repo or sample_repo" style="max-width: 280px;" />
        <button class="secondary" onclick="loadRepoInsights(document.getElementById('activeRepo').value.trim())">Load Repository</button>
        <span class="muted" id="activeRepoHint"></span>
      </div>

      <div class="tabs">
        <button class="tab-btn active" data-tab="tabMap" onclick="switchTab('tabMap', this)">Interactive Architecture Map &amp; Walkthroughs</button>
        <button class="tab-btn" data-tab="tabAsk" onclick="switchTab('tabAsk', this)">"Where is X Handled?" Q&amp;A (GraphRAG)</button>
        <button class="tab-btn" data-tab="tab1" onclick="switchTab('tab1', this)">1. Acquisition &amp; Filtering</button>
        <button class="tab-btn" data-tab="tab2" onclick="switchTab('tab2', this)">2. AST &amp; Symbol Resolution</button>
        <button class="tab-btn" data-tab="tab3" onclick="switchTab('tab3', this)">3. Knowledge Graph &amp; Keystones</button>
        <button class="tab-btn" data-tab="tab4" onclick="switchTab('tab4', this)">4. Hierarchical Summarization</button>
        <button class="tab-btn" data-tab="tab5" onclick="switchTab('tab5', this)">5. Dual Index &amp; Search</button>
      </div>

      <!-- ARCHITECTURE MAP + WALKTHROUGHS + FILE CONNECTIONS -->
      <div id="tabMap" class="tab-panel active">
        <div class="row" style="justify-content:space-between;margin-bottom:10px;">
          <div class="row">
            <span id="mapBreadcrumbs" class="muted">Level 1: System Domains</span>
          </div>
          <div class="row">
            <button class="secondary" onclick="setMapLevel(1)">Level 1: Domains</button>
            <button class="secondary" onclick="setMapLevel(2)">Level 2: Modules</button>
            <button class="secondary" onclick="setMapLevel(3)">Level 3: All Files</button>
            <button id="dirBtn" class="secondary" onclick="toggleElkDirection()">Layout: Left → Right</button>
            <button id="blastBtn" class="secondary" onclick="toggleBlastRadius()">Highlight Blast Radius: OFF</button>
          </div>
        </div>

        <div class="row" style="margin-bottom:10px;font-size:0.78rem;">
          <span class="muted">Roles:</span>
          <span><span class="legend-dot" style="background:#7c6cff;"></span>Controller / Entrypoint</span>
          <span><span class="legend-dot" style="background:#38bdf8;"></span>Service</span>
          <span><span class="legend-dot" style="background:#34d399;"></span>Model / DB</span>
          <span><span class="legend-dot" style="background:#fbbf24;"></span>Bridge</span>
          <span><span class="legend-dot" style="background:#94a3b8;"></span>Utility</span>
          <span style="margin-left:10px;"><span class="legend-dot" style="background:#3b82f6;"></span>Blast: Upstream Callers</span>
          <span><span class="legend-dot" style="background:#f97316;"></span>Blast: Downstream Deps</span>
        </div>

        <div class="split-map">
          <div>
            <div class="map-viewport" id="mapViewport">
              <svg id="elkSvg" width="900" height="520"></svg>
            </div>
            <div class="card" style="margin-top:12px;margin-bottom:0;background:var(--card2);">
              <h4>Auto-Detected Guided Walkthroughs (Entrypoints → Execution Paths)</h4>
              <div id="walkthroughList" class="muted">Load a repository to generate guided walkthroughs from detected HTTP routes, Next.js pages, CLI commands, workers, and main() entry points.</div>
              <div id="walkthroughDetail" style="margin-top:10px;"></div>
            </div>
          </div>

          <div>
            <div class="card" style="margin:0;background:var(--card2);">
              <h3 style="margin-bottom:6px;">File Connection Panel</h3>
              <div id="fileConnectionPanel" class="muted">Click any file node in Level 3 (or click a walkthrough step / Q&amp;A citation) to view its plain-English role, upstream callers, downstream dependencies, external integrations, blast radius, and Mermaid Trace View.</div>
            </div>
          </div>
        </div>
      </div>

      <!-- GRAPHRAG Q&A -->
      <div id="tabAsk" class="tab-panel">
        <div class="row" style="margin-bottom:10px;">
          <input id="askQuery" type="text" placeholder="Ask anything: e.g. Where is STRIPE_WEBHOOK_SECRET validated? or Where is rate limiting enforced?" onkeydown="if(event.key==='Enter') runAsk()" />
          <button id="askBtn" onclick="runAsk()">Ask GraphRAG</button>
        </div>
        <div class="row" style="margin-bottom:12px;">
          <span class="muted">Examples:</span>
          <button class="secondary" onclick="quickAsk('Where is STRIPE_WEBHOOK_SECRET validated?')">Where is STRIPE_WEBHOOK_SECRET validated?</button>
          <button class="secondary" onclick="quickAsk('How does an incoming request flow from gateway to billing or auth?')">Trace gateway request flow</button>
        </div>
        <div id="askOutput" class="muted">Ask a question to execute Query Decomposition → Hybrid Vector+BM25 (RRF) → 1–2 Hop Graph Expansion → Grounded Synthesis &amp; Citation Verification.</div>
      </div>

      <!-- STAGE 1 -->
      <div id="tab1" class="tab-panel">
        <div id="stage1Content" class="muted">Ingest or select a repository to inspect Stage 1.</div>
      </div>

      <!-- STAGE 2 -->
      <div id="tab2" class="tab-panel">
        <div id="stage2Content" class="muted">Ingest or select a repository to inspect Stage 2.</div>
      </div>

      <!-- STAGE 3 -->
      <div id="tab3" class="tab-panel">
        <div id="stage3Content" class="muted">Ingest or select a repository to inspect Stage 3.</div>
      </div>

      <!-- STAGE 4 -->
      <div id="tab4" class="tab-panel">
        <div id="stage4Content" class="muted">Ingest or select a repository to inspect Stage 4.</div>
      </div>

      <!-- STAGE 5 -->
      <div id="tab5" class="tab-panel">
        <div class="row" style="margin-bottom:12px;">
          <input id="searchQuery" type="text" placeholder="Direct Hybrid Search (Vector + BM25)" onkeydown="if(event.key==='Enter') runSearch()" />
          <button onclick="runSearch()">Hybrid Search</button>
        </div>
        <div id="searchResults" style="margin-bottom:16px;"></div>
        <div id="stage5Content" class="muted">Ingest or select a repository to inspect Stage 5.</div>
      </div>
    </div>

    <div class="card">
      <h3>Recent Ingestion Jobs</h3>
      <div id="jobsList" class="muted">Loading jobs...</div>
    </div>
  </div>

  <script>
    if (window.mermaid) {
      mermaid.initialize({ startOnLoad: false, theme: "dark", securityLevel: "loose" });
    }

    let oauthSessionId = new URLSearchParams(location.search).get("oauth_session") || "";
    let archMap = null;
    let walkthroughs = [];
    let mapState = {
      level: 1,
      domainId: null,
      moduleId: null,
      selectedFile: null,
      direction: "RIGHT",
      blastRadius: false,
      blastUp: new Set(),
      blastDown: new Set(),
    };

    const ROLE_COLORS = {
      controller: "#7c6cff",
      service: "#38bdf8",
      model: "#34d399",
      bridge: "#fbbf24",
      utility: "#94a3b8",
    };

    if (oauthSessionId) {
      document.getElementById("oauthStatus").innerHTML = '<span class="pill ok">GitHub OAuth connected</span>';
    }

    function switchTab(id, btn) {
      document.querySelectorAll(".tab-panel").forEach(el => el.classList.remove("active"));
      document.querySelectorAll(".tab-btn").forEach(el => el.classList.remove("active"));
      document.getElementById(id).classList.add("active");
      if (btn) btn.classList.add("active");
      else {
        const match = document.querySelector(`.tab-btn[data-tab="${id}"]`);
        if (match) match.classList.add("active");
      }
    }

    function fillSampleRepo() {
      document.getElementById("repoUrl").value = "tests/fixtures/sample_repo";
      document.getElementById("modeSelect").value = "local_path";
      document.getElementById("churnChk").checked = false;
    }

    async function connectGitHub() {
      const r = await fetch("/auth/github/login");
      const data = await r.json();
      if (!r.ok) { alert(data.detail || "GitHub OAuth not configured"); return; }
      window.location.href = data.authorize_url;
    }

    async function startIngest() {
      const repo_url = document.getElementById("repoUrl").value.trim();
      if (!repo_url) return;
      const ref = document.getElementById("refInput").value.trim() || null;
      const acquisition_mode = document.getElementById("modeSelect").value;
      const include_churn = document.getElementById("churnChk").checked;
      document.getElementById("ingestBtn").disabled = true;

      const qs = oauthSessionId ? `?oauth_session=${encodeURIComponent(oauthSessionId)}` : "";
      const r = await fetch(`/ingest${qs}`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ repo_url, ref, acquisition_mode, include_churn })
      });
      const job = await r.json();
      document.getElementById("activeRepo").value = job.repo_name;
      pollJob(job.job_id);
    }

    async function pollJob(jobId) {
      const el = document.getElementById("jobStatus");
      const timer = setInterval(async () => {
        const r = await fetch(`/jobs/${jobId}`);
        const job = await r.json();
        const cls = job.status === "COMPLETED" ? "ok" : (job.status === "FAILED" ? "err" : "warn");
        const stages = (job.timings || []).map(t =>
          `<span class="pill ${t.duration_ms !== null ? 'ok' : 'warn'}">${t.stage}: ${t.duration_ms !== null ? t.duration_ms + ' ms' : 'running...'}</span>`
        ).join("");
        el.innerHTML = `
          <div><span class="pill ${cls}">${job.status}</span> <strong>${escapeHtml(job.repo_name)}</strong> (${job.progress_pct}%) — ${escapeHtml(job.current_stage)}</div>
          ${job.error ? `<div style="color:var(--err);margin-top:6px;">${escapeHtml(job.error)}</div>` : ""}
          <div class="stage-bar">${stages}</div>
        `;
        if (job.status === "COMPLETED" || job.status === "FAILED") {
          clearInterval(timer);
          document.getElementById("ingestBtn").disabled = false;
          loadJobs();
          if (job.status === "COMPLETED") {
            document.getElementById("activeRepo").value = job.repo_name;
            loadRepoInsights(job.repo_name);
          }
        }
      }, 650);
    }

    async function loadRepoInsights(repoId) {
      if (!repoId) return;
      document.getElementById("activeRepoHint").textContent = `Loading ${repoId}...`;
      const enc = encodeURIComponent(repoId);
      const [mapRes, wtRes, acqRes, astRes, gRes, dRes, idxRes] = await Promise.all([
        fetch(`/repos/${enc}/architecture-map`),
        fetch(`/repos/${enc}/walkthroughs`),
        fetch(`/repos/${enc}/acquisition`),
        fetch(`/repos/${enc}/ast`),
        fetch(`/repos/${enc}/graph`),
        fetch(`/repos/${enc}/domains`),
        fetch(`/repos/${enc}/index?limit=40`)
      ]);

      if (mapRes.ok) {
        archMap = await mapRes.json();
        mapState.level = 1;
        mapState.domainId = null;
        mapState.moduleId = null;
        mapState.selectedFile = null;
        mapState.blastUp = new Set();
        mapState.blastDown = new Set();
        await renderArchitectureMap();
      }
      if (wtRes.ok) {
        walkthroughs = await wtRes.json();
        renderWalkthroughs();
      }
      if (acqRes.ok) renderStage1(await acqRes.json());
      if (astRes.ok) renderStage2(await astRes.json());
      if (gRes.ok) renderStage3(await gRes.json());
      if (dRes.ok) renderStage4(await dRes.json());
      if (idxRes.ok) renderStage5(await idxRes.json());
      document.getElementById("activeRepoHint").textContent = `Loaded ${repoId}`;
    }

    function setMapLevel(lvl) {
      mapState.level = lvl;
      if (lvl === 1) { mapState.domainId = null; mapState.moduleId = null; }
      if (lvl === 2) { mapState.moduleId = null; }
      renderArchitectureMap();
    }

    function toggleElkDirection() {
      mapState.direction = mapState.direction === "RIGHT" ? "DOWN" : "RIGHT";
      document.getElementById("dirBtn").textContent =
        mapState.direction === "RIGHT" ? "Layout: Left → Right" : "Layout: Top → Bottom";
      renderArchitectureMap();
    }

    function toggleBlastRadius() {
      mapState.blastRadius = !mapState.blastRadius;
      const btn = document.getElementById("blastBtn");
      btn.textContent = mapState.blastRadius ? "Highlight Blast Radius: ON" : "Highlight Blast Radius: OFF";
      btn.className = mapState.blastRadius ? "active-toggle" : "secondary";
      renderArchitectureMap();
    }

    function updateBreadcrumbs() {
      const crumbs = [`<span class="crumb" onclick="setMapLevel(1)">Level 1: System Domains</span>`];
      if (mapState.level >= 2) {
        const d = (archMap?.domains || []).find(x => x.domain_id === mapState.domainId);
        crumbs.push(`<span class="crumb" onclick="setMapLevel(2)">Level 2: ${escapeHtml(d ? d.name : 'All Modules')}</span>`);
      }
      if (mapState.level === 3) {
        const m = (archMap?.modules || []).find(x => x.module_id === mapState.moduleId);
        crumbs.push(`<span>Level 3: ${escapeHtml(m ? m.label : 'All Files')}</span>`);
      }
      document.getElementById("mapBreadcrumbs").innerHTML = crumbs.join(" &rsaquo; ");
    }

    async function layoutWithElk(nodes, edges) {
      if (typeof ELK !== "undefined") {
        try {
          const elk = new ELK();
          const graph = {
            id: "root",
            layoutOptions: {
              "elk.algorithm": "layered",
              "elk.direction": mapState.direction,
              "elk.spacing.nodeNode": "36",
              "elk.layered.spacing.nodeNodeBetweenLayers": "78",
              "elk.edgeRouting": "ORTHOGONAL",
              "elk.padding": "[top=28,left=28,bottom=28,right=28]",
            },
            children: nodes.map(n => ({ id: n.id, width: n.width, height: n.height })),
            edges: edges.map((e, i) => ({ id: `e${i}`, sources: [e.source], targets: [e.target] })),
          };
          const laid = await elk.layout(graph);
          const pos = {};
          for (const c of (laid.children || [])) pos[c.id] = { x: c.x, y: c.y, w: c.width, h: c.height };
          return {
            width: Math.max(880, (laid.width || 880) + 40),
            height: Math.max(500, (laid.height || 500) + 40),
            pos,
            edges: laid.edges || [],
          };
        } catch (err) {
          console.warn("ELK fallback:", err);
        }
      }
      // Deterministic layered grid fallback
      const pos = {};
      const cols = Math.max(2, Math.ceil(Math.sqrt(nodes.length)));
      nodes.forEach((n, idx) => {
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        pos[n.id] = { x: 30 + col * (n.width + 50), y: 30 + row * (n.height + 45), w: n.width, h: n.height };
      });
      return { width: 920, height: 520, pos, edges: [] };
    }

    async function renderArchitectureMap() {
      if (!archMap) return;
      updateBreadcrumbs();
      const svg = document.getElementById("elkSvg");
      let nodes = [];
      let edges = [];

      if (mapState.level === 1) {
        nodes = (archMap.domains || []).map(d => ({
          id: d.domain_id,
          width: 220,
          height: 82,
          title: d.name,
          subtitle: `${d.file_count} files · ${d.entry_points_count} entrypoints`,
          badge: (d.integrations || []).slice(0, 2).join(", "),
          color: "#6c8cff",
          tooltip: `<strong>${escapeHtml(d.name)}</strong><br/>${escapeHtml(d.description)}<br/><em>Click to zoom into modules</em>`,
          onClick: () => { mapState.domainId = d.domain_id; mapState.level = 2; renderArchitectureMap(); },
        }));
        const idSet = new Set(nodes.map(n => n.id));
        edges = (archMap.domain_edges || []).filter(e => idSet.has(e.source) && idSet.has(e.target));
      } else if (mapState.level === 2) {
        const mods = (archMap.modules || []).filter(m => !mapState.domainId || m.domain_id === mapState.domainId);
        nodes = mods.map(m => ({
          id: m.module_id,
          width: 230,
          height: 84,
          title: m.label,
          subtitle: `${m.file_count} files · ${m.entry_points.length} entrypoints`,
          badge: (m.integrations || []).slice(0, 2).join(", "),
          color: m.entry_points.length ? "#34d399" : "#38bdf8",
          tooltip: `<strong>${escapeHtml(m.label)}</strong><br/>${escapeHtml(m.summary || 'Module folder')}<br/>Entrypoints: ${m.entry_points.map(e => escapeHtml(e.label)).join(', ') || 'none'}<br/><em>Click to zoom into files</em>`,
          onClick: () => { mapState.moduleId = m.module_id; mapState.level = 3; renderArchitectureMap(); },
        }));
        const idSet = new Set(nodes.map(n => n.id));
        edges = (archMap.module_edges || []).filter(e => idSet.has(e.source) && idSet.has(e.target));
      } else {
        let files = (archMap.files || []);
        if (mapState.moduleId) files = files.filter(f => f.module_id === mapState.moduleId);
        else if (mapState.domainId) files = files.filter(f => f.domain_id === mapState.domainId);
        files = files.slice(0, 65);
        const idSet = new Set(files.map(f => f.file_path));

        nodes = files.map(f => {
          let strokeColor = ROLE_COLORS[f.role] || "#94a3b8";
          let opacity = 1.0;
          if (mapState.blastRadius && mapState.selectedFile) {
            if (f.file_path === mapState.selectedFile) strokeColor = "#ffffff";
            else if (mapState.blastUp.has(f.file_path)) strokeColor = "#3b82f6";
            else if (mapState.blastDown.has(f.file_path)) strokeColor = "#f97316";
            else opacity = 0.25;
          }
          return {
            id: f.file_path,
            width: 210,
            height: 70,
            title: f.label,
            subtitle: `${f.role} · ${f.line_count}L` + (f.entry_points.length ? ` · ⚡` : ""),
            badge: (f.external_integrations || []).slice(0, 2).join(", "),
            color: strokeColor,
            opacity,
            selected: f.file_path === mapState.selectedFile,
            tooltip: `<strong>${escapeHtml(f.file_path)}</strong><br/><span class='pill'>${escapeHtml(f.role)}</span> ${f.entry_points.map(e => `<span class='pill ok'>${escapeHtml(e)}</span>`).join("")}<br/>${escapeHtml(f.summary || 'No summary')}<br/>Symbols: ${escapeHtml((f.symbols || []).slice(0, 5).join(', '))}`,
            onClick: () => selectFileOnMap(f.file_path),
          };
        });
        edges = (archMap.file_edges || []).filter(e => idSet.has(e.source) && idSet.has(e.target));
      }

      const laid = await layoutWithElk(nodes, edges);
      svg.setAttribute("width", laid.width);
      svg.setAttribute("height", laid.height);
      svg.setAttribute("viewBox", `0 0 ${laid.width} ${laid.height}`);

      let out = `<defs>
        <marker id="elkArr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#5c76c7"/>
        </marker>
      </defs>`;

      // Draw edges
      edges.forEach((e, idx) => {
        const a = laid.pos[e.source];
        const b = laid.pos[e.target];
        if (!a || !b) return;
        let pathD = "";
        const elkEdge = (laid.edges || [])[idx];
        if (elkEdge && elkEdge.sections && elkEdge.sections.length) {
          const sec = elkEdge.sections[0];
          const pts = [sec.startPoint, ...(sec.bendPoints || []), sec.endPoint];
          pathD = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");
        } else {
          pathD = `M ${a.x + a.w / 2} ${a.y + a.h / 2} L ${b.x + b.w / 2} ${b.y + b.h / 2}`;
        }
        let edgeColor = "#42589c";
        let edgeWidth = Math.min(3.5, 1.2 + (e.weight || 1) * 0.35);
        if (mapState.blastRadius && mapState.selectedFile) {
          if (e.target === mapState.selectedFile || (mapState.blastUp.has(e.source) && mapState.blastUp.has(e.target))) edgeColor = "#3b82f6";
          else if (e.source === mapState.selectedFile || (mapState.blastDown.has(e.source) && mapState.blastDown.has(e.target))) edgeColor = "#f97316";
          else edgeColor = "#1f294a";
        }
        out += `<path d="${pathD}" fill="none" stroke="${edgeColor}" stroke-width="${edgeWidth}" marker-end="url(#elkArr)" />`;
        if (e.weight > 1 && mapState.level < 3) {
          const mx = (a.x + a.w / 2 + b.x + b.w / 2) / 2;
          const my = (a.y + a.h / 2 + b.y + b.h / 2) / 2;
          out += `<text x="${mx}" y="${my - 4}" fill="#8da4e8" font-size="10" text-anchor="middle">${e.weight}</text>`;
        }
      });

      // Draw nodes
      nodes.forEach((n, idx) => {
        const p = laid.pos[n.id];
        if (!p) return;
        const fill = n.selected ? "#1e2e62" : "#111936";
        const sw = n.selected ? 2.8 : 1.8;
        out += `<g class="elk-node" data-idx="${idx}" style="cursor:pointer;opacity:${n.opacity ?? 1};">
          <rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="9" fill="${fill}" stroke="${n.color}" stroke-width="${sw}" />
          <rect x="${p.x}" y="${p.y}" width="6" height="${p.h}" rx="3" fill="${n.color}" />
          <text x="${p.x + 14}" y="${p.y + 23}" fill="#eef3ff" font-size="12" font-weight="600">${escapeHtml(n.title.slice(0, 26))}</text>
          <text x="${p.x + 14}" y="${p.y + 42}" fill="#97a9db" font-size="10.5">${escapeHtml(n.subtitle.slice(0, 32))}</text>
          ${n.badge ? `<text x="${p.x + 14}" y="${p.y + 58}" fill="#fbbf24" font-size="10">⚡ ${escapeHtml(n.badge.slice(0, 28))}</text>` : ""}
        </g>`;
      });

      svg.innerHTML = out;
      const tip = document.getElementById("mapTooltip");
      svg.querySelectorAll(".elk-node").forEach(el => {
        const node = nodes[Number(el.getAttribute("data-idx"))];
        el.addEventListener("click", () => node.onClick && node.onClick());
        el.addEventListener("mousemove", ev => {
          tip.innerHTML = node.tooltip;
          tip.style.display = "block";
          tip.style.left = `${ev.clientX + 14}px`;
          tip.style.top = `${ev.clientY + 14}px`;
        });
        el.addEventListener("mouseleave", () => { tip.style.display = "none"; });
      });
    }

    async function selectFileOnMap(filePath) {
      const repoId = document.getElementById("activeRepo").value.trim();
      if (!repoId || !filePath) return;
      mapState.selectedFile = filePath;
      const fObj = (archMap?.files || []).find(f => f.file_path === filePath);
      if (fObj) {
        mapState.level = 3;
        mapState.domainId = fObj.domain_id;
        mapState.moduleId = fObj.module_id;
      }

      const panelEl = document.getElementById("fileConnectionPanel");
      panelEl.innerHTML = `<div class="muted">Loading connections for <code>${escapeHtml(filePath)}</code>...</div>`;
      const r = await fetch(`/repos/${encodeURIComponent(repoId)}/file-connections?file_path=${encodeURIComponent(filePath)}`);
      if (!r.ok) {
        panelEl.innerHTML = `<div style="color:var(--err);">Could not load connections for ${escapeHtml(filePath)}</div>`;
        return;
      }
      const p = await r.json();
      mapState.blastUp = new Set(p.blast_radius_upstream || []);
      mapState.blastDown = new Set(p.blast_radius_downstream || []);
      await renderArchitectureMap();

      const upHtml = (p.upstream_callers || []).length
        ? p.upstream_callers.map(u => `<div><span class="pill blue">${escapeHtml(u.edge_kind)}</span> <a href="#" onclick="selectFileOnMap('${escapeHtml(u.file_path)}');return false;"><code>${escapeHtml(u.file_path)}</code></a> ${u.invoked_symbols.length ? `<span class="muted">(${escapeHtml(u.invoked_symbols.join(', '))})</span>` : ''}</div>`).join("")
        : '<div class="muted">No internal upstream callers (entry point or root).</div>';

      const downHtml = (p.downstream_internal || []).length
        ? p.downstream_internal.map(d => `<div><span class="pill orange">${escapeHtml(d.edge_kind)}</span> <a href="#" onclick="selectFileOnMap('${escapeHtml(d.file_path)}');return false;"><code>${escapeHtml(d.file_path)}</code></a> ${d.invoked_symbols.length ? `<span class="muted">(${escapeHtml(d.invoked_symbols.join(', '))})</span>` : ''}</div>`).join("")
        : '<div class="muted">No internal downstream dependencies.</div>';

      const extHtml = (p.downstream_external || []).length
        ? p.downstream_external.map(x => `<span class="pill warn">${escapeHtml(x)}</span>`).join("")
        : '<span class="muted">None detected</span>';

      panelEl.innerHTML = `
        <div style="margin-bottom:8px;">
          <code>${escapeHtml(p.file_path)}</code><br/>
          <span class="pill accent">${escapeHtml(p.domain_name)}</span>
          <span class="pill ok">${escapeHtml(p.role)}</span>
          ${p.github_url ? `<a href="${escapeHtml(p.github_url)}" target="_blank" class="pill">Open on GitHub ↗</a>` : ""}
        </div>
        <div style="margin-bottom:10px;">
          <h4>Role</h4>
          <div class="muted">${escapeHtml(p.plain_english_role)}</div>
        </div>
        <div style="margin-bottom:10px;">
          <h4>Upstream (Who calls this) · <span style="color:#93c5fd;">${(p.blast_radius_upstream || []).length} in blast radius</span></h4>
          ${upHtml}
        </div>
        <div style="margin-bottom:10px;">
          <h4>Downstream (What this relies on) · <span style="color:#fdba74;">${(p.blast_radius_downstream || []).length} in blast radius</span></h4>
          ${downHtml}
          <div style="margin-top:6px;"><strong>External Integrations:</strong> ${extHtml}</div>
        </div>
        <div>
          <h4>Trace View (Mermaid Sequence Diagram)</h4>
          <div id="fileMermaidBox" class="mermaid-box"></div>
        </div>
      `;
      await renderMermaidInto("fileMermaidBox", p.mermaid_sequence);
    }

    async function renderMermaidInto(containerId, code) {
      const box = document.getElementById(containerId);
      if (!box) return;
      if (window.mermaid && code) {
        try {
          const uid = "m_" + Math.random().toString(36).slice(2, 9);
          const { svg } = await mermaid.render(uid, code);
          box.innerHTML = svg;
          return;
        } catch (err) {
          console.warn("Mermaid render fallback:", err);
        }
      }
      box.innerHTML = `<pre>${escapeHtml(code)}</pre>`;
    }

    function renderWalkthroughs() {
      const listEl = document.getElementById("walkthroughList");
      if (!walkthroughs || !walkthroughs.length) {
        listEl.textContent = "No auto-detected entry points found.";
        return;
      }
      listEl.innerHTML = walkthroughs.map((w, idx) =>
        `<button class="secondary" style="margin:3px 6px 3px 0;" onclick="showWalkthrough(${idx})">⚡ ${escapeHtml(w.title)}</button>`
      ).join("");
      showWalkthrough(0);
    }

    async function showWalkthrough(idx) {
      const w = walkthroughs[idx];
      if (!w) return;
      const stepsHtml = (w.steps || []).map(s =>
        `<span class="cite-btn" onclick="selectFileOnMap('${escapeHtml(s.file_path)}')">${s.step_index}. ${escapeHtml(s.file_path)} <span class="pill">${escapeHtml(s.role)}</span></span>`
      ).join(" → ");
      document.getElementById("walkthroughDetail").innerHTML = `
        <div style="margin-bottom:8px;"><strong>Execution Path:</strong><br/>${stepsHtml}</div>
        <div id="wtMermaidBox" class="mermaid-box"></div>
      `;
      await renderMermaidInto("wtMermaidBox", w.mermaid_sequence);
    }

    function quickAsk(q) {
      document.getElementById("askQuery").value = q;
      runAsk();
    }

    async function runAsk() {
      const repoId = document.getElementById("activeRepo").value.trim();
      const query = document.getElementById("askQuery").value.trim();
      if (!repoId || !query) return;
      const out = document.getElementById("askOutput");
      out.innerHTML = '<div class="muted">Running Query Decomposition → Hybrid Vector+BM25 → 1–2 Hop Graph Expansion → Grounded Synthesis &amp; Citation Verification...</div>';

      const r = await fetch(`/repos/${encodeURIComponent(repoId)}/ask`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ query, top_k: 6 })
      });
      if (!r.ok) {
        out.innerHTML = `<div style="color:var(--err);">Error: ${escapeHtml(await r.text())}</div>`;
        return;
      }
      const data = await r.json();
      const dec = data.decomposition || {};

      const citesHtml = (data.citations || []).map(c => `
        <span class="cite-btn" onclick="jumpToCitation('${escapeHtml(c.file_path)}')">
          <span>${c.verified ? "✅" : "⚠️"} ${escapeHtml(c.file_path)}:${c.start_line}-${c.end_line}</span>
          ${c.symbol_name ? `<span class="pill">${escapeHtml(c.symbol_name)}</span>` : ""}
          ${c.github_url ? `<a href="${escapeHtml(c.github_url)}" target="_blank" onclick="event.stopPropagation()">GitHub ↗</a>` : ""}
        </span>
      `).join("");

      const graphHtml = (data.graph_expanded_nodes || []).map(g => `
        <div><span class="pill ${g.relation.startsWith('upstream') ? 'blue' : 'orange'}">Hop ${g.hop}: ${escapeHtml(g.relation)}</span>
          <a href="#" onclick="jumpToCitation('${escapeHtml(g.file_path)}');return false;"><code>${escapeHtml(g.file_path)}</code></a>
          <span class="muted">(via ${escapeHtml(g.via_file)}) — ${escapeHtml(g.summary || g.role)}</span></div>
      `).join("") || '<div class="muted">No additional 1-2 hop neighbors required.</div>';

      const chunksHtml = (data.retrieved_chunks || []).map(h => `
        <div class="card" style="background:var(--card2);margin-bottom:10px;">
          <div>
            <strong>${escapeHtml(h.file_path)}:${h.start_line}-${h.end_line}</strong>
            <span class="pill accent">${escapeHtml(h.domain_name)}</span>
            ${h.symbol_name ? `<span class="pill">${escapeHtml(h.symbol_name)}</span>` : ""}
            <span class="pill ok">RRF=${h.score} (vec=${h.vector_rank ?? "-"}, lex=${h.lexical_rank ?? "-"})</span>
            <button class="secondary" style="padding:3px 8px;font-size:0.75rem;" onclick="jumpToCitation('${escapeHtml(h.file_path)}')">Inspect on Map</button>
          </div>
          <pre>${escapeHtml(h.snippet)}</pre>
        </div>
      `).join("");

      out.innerHTML = `
        <div class="card" style="background:var(--card2);">
          <div style="margin-bottom:8px;">
            <span class="pill accent">Intent: ${escapeHtml(dec.intent)}</span>
            <span class="pill">Model: ${escapeHtml(data.model_used)}</span>
            ${(dec.keywords || []).map(k => `<span class="pill ok">${escapeHtml(k)}</span>`).join("")}
            ${(dec.expanded_terms || []).map(k => `<span class="pill warn">+${escapeHtml(k)}</span>`).join("")}
          </div>
          <h4>Grounded Answer</h4>
          <div style="font-size:0.96rem;margin-bottom:10px;">${escapeHtml(data.answer)}</div>
          <h4>Verified Citations (Click to jump to Architecture Map)</h4>
          <div style="margin-bottom:10px;">${citesHtml || '<span class="muted">None</span>'}</div>
          <h4>1–2 Hop Graph Expansion (Wiring &amp; Neighbor Context)</h4>
          ${graphHtml}
        </div>
        <h4>Top Retrieved Evidence (Vector + BM25 RRF)</h4>
        ${chunksHtml}
      `;
    }

    async function jumpToCitation(filePath) {
      switchTab("tabMap");
      await selectFileOnMap(filePath);
    }

    function renderStage1(acq) {
      const reasons = Object.entries(acq.filter_reasons || {}).map(([k, v]) => `<span class="pill warn">${escapeHtml(k)}: ${v}</span>`).join("") || '<span class="muted">None</span>';
      const hot = (acq.hot_files || []).map(f => `<span class="pill err">🔥 ${escapeHtml(f)}</span>`).join("") || '<span class="muted">No hot files flagged</span>';
      const fileRows = (acq.files || []).slice(0, 120).map(f => `
        <tr><td><code>${escapeHtml(f.rel_path)}</code></td><td><span class="pill">${escapeHtml(f.language)}</span></td><td>${f.line_count}</td><td>${(f.size_bytes/1024).toFixed(1)} KB</td><td>${f.churn.commit_count}</td></tr>
      `).join("");
      document.getElementById("stage1Content").innerHTML = `
        <div class="kpis">
          <div class="kpi"><div class="val">${escapeHtml(acq.acquisition_method)}</div><div class="lbl">Acquisition Method</div></div>
          <div class="kpi"><div class="val">${acq.commit_sha ? escapeHtml(acq.commit_sha.slice(0,8)) : 'N/A'}</div><div class="lbl">Commit SHA</div></div>
          <div class="kpi"><div class="val">${acq.total_scanned}</div><div class="lbl">Total Scanned</div></div>
          <div class="kpi"><div class="val">${(acq.files || []).length}</div><div class="lbl">Kept Source Files</div></div>
          <div class="kpi"><div class="val">${acq.filtered_out}</div><div class="lbl">Filtered Noise</div></div>
        </div>
        <div style="margin-bottom:10px;"><strong>Noise Filter Breakdown:</strong> ${reasons}</div>
        <div style="margin-bottom:12px;"><strong>Hot Files:</strong> ${hot}</div>
        <div class="scrollbox"><table><thead><tr><th>File Path</th><th>Language</th><th>Lines</th><th>Size</th><th>Commits</th></tr></thead><tbody>${fileRows}</tbody></table></div>
      `;
    }

    function renderStage2(ast) {
      const files = Object.values(ast.files || {});
      const allDefs = [], allImports = [], allRefs = [];
      let barrelCount = 0;
      for (const fp of files) {
        for (const d of (fp.definitions || [])) allDefs.push(d);
        for (const imp of (fp.imports || [])) { if (imp.via_barrel) barrelCount++; allImports.push({ file: fp.file_path, ...imp }); }
        for (const r of (fp.references || [])) { if (r.edge_kind !== "IMPORTS") allRefs.push(r); }
      }
      const defRows = allDefs.slice(0, 120).map(d => `
        <tr><td><span class="pill accent">${escapeHtml(d.kind)}</span></td><td><strong>${escapeHtml(d.qualified_name)}</strong>${d.route_path ? ` <span class="pill ok">${escapeHtml(d.route_method||'')} ${escapeHtml(d.route_path)}</span>` : ''}</td><td><code>${escapeHtml(d.file_path)}:${d.start_line}-${d.end_line}</code></td><td><code>${escapeHtml((d.signature||'').slice(0,60))}</code></td></tr>
      `).join("");
      const impRows = allImports.slice(0, 120).map(i => `
        <tr><td><code>${escapeHtml(i.file)}</code></td><td><code>${escapeHtml(i.raw_specifier)}</code></td><td>${i.resolved_file ? `<span class="pill ok">${escapeHtml(i.resolved_file)}</span>` : '<span class="muted">external</span>'}</td><td>${i.via_barrel ? `<span class="pill accent">${escapeHtml(i.via_barrel)}</span>` : '-'}</td></tr>
      `).join("");
      document.getElementById("stage2Content").innerHTML = `
        <div class="kpis">
          <div class="kpi"><div class="val">${files.length}</div><div class="lbl">AST-Parsed Files</div></div>
          <div class="kpi"><div class="val">${ast.total_definitions}</div><div class="lbl">Definitions</div></div>
          <div class="kpi"><div class="val">${ast.total_references}</div><div class="lbl">References</div></div>
          <div class="kpi"><div class="val">${ast.resolved_imports}</div><div class="lbl">Resolved Imports</div></div>
          <div class="kpi"><div class="val">${barrelCount}</div><div class="lbl">Barrel Re-exports</div></div>
        </div>
        <h4>Extracted Definitions</h4>
        <div class="scrollbox" style="margin-bottom:14px;"><table><thead><tr><th>Kind</th><th>Symbol</th><th>Location</th><th>Signature</th></tr></thead><tbody>${defRows}</tbody></table></div>
        <h4>Resolved Imports, Aliases &amp; Barrels</h4>
        <div class="scrollbox"><table><thead><tr><th>Source</th><th>Specifier</th><th>Resolved Target</th><th>Via Barrel</th></tr></thead><tbody>${impRows}</tbody></table></div>
      `;
    }

    function renderStage3(g) {
      const s = g.summary, kr = s.keystone_report;
      const makeTable = (items, colLabel, valFn) => {
        if (!items || !items.length) return '<div class="muted">No entries.</div>';
        return `<table><thead><tr><th>File</th><th>${colLabel}</th><th>In</th><th>Out</th></tr></thead><tbody>` +
          items.slice(0, 8).map(m => `<tr><td><a href="#" onclick="jumpToCitation('${escapeHtml(m.file_path)}');return false;"><code>${escapeHtml(m.file_path)}</code></a></td><td>${valFn(m)}</td><td>${m.in_degree}</td><td>${m.out_degree}</td></tr>`).join("") + `</tbody></table>`;
      };
      document.getElementById("stage3Content").innerHTML = `
        <div class="kpis">
          <div class="kpi"><div class="val">${s.node_count}</div><div class="lbl">Total Nodes</div></div>
          <div class="kpi"><div class="val">${s.edge_count}</div><div class="lbl">Total Edges</div></div>
        </div>
        <div class="grid">
          <div class="card" style="margin:0;background:var(--card2);"><h4>Foundational (PageRank / In-degree)</h4>${makeTable(kr.foundational_pagerank, "PageRank", m => m.pagerank.toFixed(4))}</div>
          <div class="card" style="margin:0;background:var(--card2);"><h4>Orchestrators (Out-degree)</h4>${makeTable(kr.orchestrators_out_degree, "Out-Deg", m => m.out_degree)}</div>
          <div class="card" style="margin:0;background:var(--card2);"><h4>Bridges (Betweenness)</h4>${makeTable(kr.bridges_betweenness, "Betweenness", m => m.betweenness.toFixed(4))}</div>
          <div class="card" style="margin:0;background:var(--card2);"><h4>Hot Files (Git Churn)</h4>${makeTable(kr.hot_files, "Commits", m => m.churn_commits)}</div>
        </div>
      `;
    }

    function renderStage4(d) {
      const domCards = (d.domains || []).map(dom => `
        <div class="card" style="margin:0;background:var(--card2);">
          <strong>${escapeHtml(dom.name)}</strong> <span class="pill accent">${(dom.files||[]).length} files</span>
          <div class="muted" style="margin:6px 0;">${escapeHtml(dom.description)}</div>
        </div>
      `).join("");
      const dirRows = Object.values(d.directory_summaries || {}).slice(0, 50).map(ds =>
        `<tr><td><code>${escapeHtml(ds.dir_path)}</code></td><td>${escapeHtml(ds.role)}</td><td>${(ds.child_files||[]).length}</td></tr>`
      ).join("");
      const fileRows = Object.values(d.file_summaries || {}).slice(0, 80).map(fs =>
        `<tr><td><code>${escapeHtml(fs.file_path)}</code><br/><span class="pill">${escapeHtml(fs.model_used)}</span></td><td>${escapeHtml(fs.responsibility)}</td><td>${escapeHtml(fs.inputs_outputs)}</td><td>${escapeHtml(fs.side_effects)}</td></tr>`
      ).join("");
      document.getElementById("stage4Content").innerHTML = `
        <div class="card" style="background:var(--card2);"><h4>Architecture Overview</h4><div>${escapeHtml(d.architecture_overview || "")}</div></div>
        <div class="grid" style="margin-bottom:14px;">${domCards}</div>
        <h4>Directory Summaries</h4>
        <div class="scrollbox" style="margin-bottom:14px;"><table><thead><tr><th>Directory</th><th>Role</th><th>Files</th></tr></thead><tbody>${dirRows}</tbody></table></div>
        <h4>File Summaries</h4>
        <div class="scrollbox"><table><thead><tr><th>File</th><th>Responsibility</th><th>I/O</th><th>Side Effects</th></tr></thead><tbody>${fileRows}</tbody></table></div>
      `;
    }

    function renderStage5(idx) {
      const st = idx.stats || {};
      const chunkCards = (idx.chunks || []).map(c => `
        <div style="margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid var(--border);">
          <div><code>${escapeHtml(c.file_path)}:${c.start_line}-${c.end_line}</code> <span class="pill accent">${escapeHtml(c.domain_name)}</span> <span class="pill">${escapeHtml(c.symbol_kind||'module')} ${escapeHtml(c.symbol_name||'')}</span></div>
          <pre>${escapeHtml((c.code_text||'').slice(0, 400))}</pre>
        </div>
      `).join("");
      document.getElementById("stage5Content").innerHTML = `
        <div class="kpis">
          <div class="kpi"><div class="val">${st.total_chunks || 0}</div><div class="lbl">AST Chunks</div></div>
          <div class="kpi"><div class="val">${escapeHtml(st.vector_backend || '-')}</div><div class="lbl">Vector Backend</div></div>
          <div class="kpi"><div class="val">${escapeHtml(st.lexical_backend || '-')}</div><div class="lbl">Lexical Backend</div></div>
          <div class="kpi"><div class="val">${escapeHtml(st.embedding_provider || '-')}</div><div class="lbl">Embedding Provider</div></div>
        </div>
        <div class="scrollbox">${chunkCards || '<div class="muted">No chunks indexed.</div>'}</div>
      `;
    }

    async function runSearch() {
      const repoId = document.getElementById("activeRepo").value.trim();
      const query = document.getElementById("searchQuery").value.trim();
      if (!repoId || !query) return;
      const r = await fetch(`/repos/${encodeURIComponent(repoId)}/search`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ query, top_k: 6 })
      });
      const data = await r.json();
      document.getElementById("searchResults").innerHTML = (data.hits || []).map(h => `
        <div class="card" style="background:var(--card2);margin-bottom:10px;">
          <div><strong>${escapeHtml(h.file_path)}:${h.start_line}-${h.end_line}</strong> <span class="pill ok">RRF=${h.score} (vec=${h.vector_rank??'-'}, lex=${h.lexical_rank??'-'})</span></div>
          <pre>${escapeHtml(h.snippet)}</pre>
        </div>
      `).join("") || '<div class="muted">No matches.</div>';
    }

    function escapeHtml(s) {
      return String(s || "").replace(/[&<>'"]/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#39;", '"':"&quot;" }[c]));
    }

    async function loadJobs() {
      const r = await fetch("/jobs?limit=10");
      const jobs = await r.json();
      if (!jobs.length) {
        document.getElementById("jobsList").textContent = "No ingestion jobs yet. Click 'Load Sample Repo' or paste a GitHub URL above.";
        return;
      }
      document.getElementById("jobsList").innerHTML = jobs.map(j =>
        `<div style="margin-bottom:6px;">
          <span class="pill ${j.status === "COMPLETED" ? "ok" : (j.status === "FAILED" ? "err" : "warn")}">${j.status}</span>
          <a href="#" onclick="selectRepo('${escapeHtml(j.repo_name)}');return false;"><strong>${escapeHtml(j.repo_name)}</strong></a>
          <span class="muted">(${escapeHtml(j.job_id)} · ${escapeHtml(j.current_stage)})</span>
        </div>`
      ).join("");

      const active = document.getElementById("activeRepo").value.trim();
      if (!active) {
        const firstDone = jobs.find(j => j.status === "COMPLETED") || jobs[0];
        if (firstDone) {
          document.getElementById("activeRepo").value = firstDone.repo_name;
          loadRepoInsights(firstDone.repo_name);
        }
      }
    }

    function selectRepo(name) {
      document.getElementById("activeRepo").value = name;
      loadRepoInsights(name);
    }

    loadJobs();
  </script>
</body>
</html>
"""
