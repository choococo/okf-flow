(() => {
  "use strict";

  const DEV_GATES = ["G1", "G2", "G3", "G4"];
  const DEV_DELIVERY = ["P5", "P6", "P7", "P8", "P11"];
  const DEBUG_STAGES = ["O1", "O2"];
  const KNOWN_STAGES = new Set([...DEV_GATES, ...DEV_DELIVERY, ...DEBUG_STAGES]);

  const STAGE_NAMES = {
    G1: "需求理解",
    G2: "方案设计",
    G3: "编码实现",
    G4: "单测验收",
    P5: "独立评审",
    P6: "测试方案",
    P7: "执行验证",
    P8: "提测发布",
    P11: "上线观察",
    O1: "取证",
    O2: "结论",
  };

  const PHASE_COLUMNS = [
    { id: "plan", title: "需求与方案", sub: "G1 · G2", dot: "dot-manual", stages: ["G1", "G2"] },
    { id: "build", title: "编码与单测", sub: "G3 · G4", dot: "dot-auto", stages: ["G3", "G4"] },
    { id: "verify", title: "评审与验证", sub: "P5 · P6 · P7", dot: "dot-conditional", stages: ["P5", "P6", "P7"] },
    {
      id: "ship",
      title: "发布与排查",
      sub: "P8 · P11 · O1–O2 · SOP",
      dot: "dot-on_demand",
      stages: ["P8", "P11", "O1", "O2"],
      catchAll: true,
    },
  ];

  const ICONS = {
    search: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.2" y2="16.2"/></svg>`,
    chevronDown: `<svg class="ui-select-chevron" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg>`,
    chevronRight: `<svg class="step-chevron" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`,
    check: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
    checkCircle: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><polyline points="8.5 12.2 10.8 14.5 15.8 9.5"/></svg>`,
    shield: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6l7-3z"/></svg>`,
    copy: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
    arrowLeft: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/></svg>`,
  };

  const state = {
    tab: "overview",
    mountedTab: "",
    autoRefresh: false,
    autoTimer: null,
    suppressNextHashLoad: false,
    // Board state
    boardData: null,
    boardKpi: "active", // active | stuck | readonly | today | closed
    boardLayout: "columns", // columns | list
    boardSearch: "",
    boardProject: "",
    boardStage: "",
    // Overview state
    overviewData: null,
    overviewSearch: "",
    selectedProjectId: "",
    selectedFlowId: "",
    selectedStepId: "",
    detailMode: "detail", // detail | toml | profile
    // Doctor & Variables state
    doctorData: null,
    doctorProjectId: "",
    doctorFlowId: "",
    highlightCapId: "",
    varScopeFilter: "all", // all | project | global | env | builtin
    varSearch: "",
    // Drawer state
    drawerOpen: false,
    drawerReqSeq: 0,
    drawerRun: null,
    drawerArtifactName: "",
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeDecode(segment) {
    try {
      return decodeURIComponent(segment);
    } catch {
      return segment;
    }
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => el.classList.add("hidden"), 2000);
  }

  async function copyText(text, label) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      showToast(`已复制${label ? " " + label : ""}`);
    } catch {
      showToast("复制失败，请手动选中复制");
    }
  }

  async function fetchJson(url) {
    const res = await fetch(url, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function gateInlineHtml(gateType, gateLabel) {
    const safeType = escapeHtml(gateType || "auto");
    const safeLabel = escapeHtml(gateLabel || gateType || "自动通过");
    return `<span class="gate-pill gate-${safeType}"><span class="s-dot dot-${safeType}"></span><span>${safeLabel}</span></span>`;
  }

  function stalenessDotClass(staleness) {
    if (staleness === "stuck") return "dot-fail";
    if (staleness === "aging") return "dot-warn";
    if (staleness === "closed") return "dot-muted";
    return "dot-ok";
  }

  function flowIconSvg(flow) {
    if (flow.kind === "debug") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.2" y2="16.2"/></svg>`;
    }
    if (flow.kind === "sop") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v14c0 1.66 3.13 3 7 3s7-1.34 7-3V5"/><path d="M5 12c0 1.66 3.13 3 7 3s7-1.34 7-3"/></svg>`;
    }
    if (String(flow.id || "").includes("lite")) {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>`;
    }
    return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><line x1="6" y1="3" x2="6" y2="15"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/></svg>`;
  }

  /* ==================== CUSTOM POPOVER SELECT ==================== */
  function closeAllSelects(exceptEl = null) {
    document.querySelectorAll(".ui-select.open").forEach((el) => {
      if (el !== exceptEl) {
        el.classList.remove("open");
        const menu = el.querySelector(".ui-select-menu");
        if (menu) menu.classList.add("hidden");
        const btn = el.querySelector(".ui-select-trigger");
        if (btn) btn.setAttribute("aria-expanded", "false");
      }
    });
  }

  function renderSelectHtml({ id, value, options, ariaLabel }) {
    const active = options.find((o) => o.value === value) || options[0] || { value: "", label: "" };
    return `
      <div class="ui-select" id="${escapeHtml(id)}">
        <button type="button" class="ui-select-trigger" aria-haspopup="listbox" aria-expanded="false" aria-label="${escapeHtml(ariaLabel || "")}">
          <span class="ui-select-label">${escapeHtml(active.label)}</span>
          ${ICONS.chevronDown}
        </button>
        <div class="ui-select-menu hidden" role="listbox">
          ${options
            .map(
              (o) => `
                <button type="button" class="ui-select-option ${o.value === value ? "selected" : ""}" role="option" aria-selected="${o.value === value ? "true" : "false"}" data-opt-value="${escapeHtml(o.value)}">
                  <span>${escapeHtml(o.label)}</span>
                  ${o.meta != null ? `<span class="ui-select-option-meta">${escapeHtml(o.meta)}</span>` : o.value === value ? ICONS.check : ""}
                </button>
              `
            )
            .join("")}
        </div>
      </div>
    `;
  }

  function bindSelect(id, onChange) {
    const root = $(id);
    if (!root) return;
    const trigger = root.querySelector(".ui-select-trigger");
    const menu = root.querySelector(".ui-select-menu");

    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !root.classList.contains("open");
      closeAllSelects(willOpen ? root : null);
      root.classList.toggle("open", willOpen);
      menu.classList.toggle("hidden", !willOpen);
      trigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });

    root.querySelectorAll(".ui-select-option").forEach((optBtn) => {
      optBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const nextVal = optBtn.dataset.optValue;
        closeAllSelects();
        onChange(nextVal);
      });
    });
  }

  function renderSafeMarkdown(mdText) {
    const lines = String(mdText || "").split(/\r?\n/);
    const out = [];
    let inList = false;
    let inCode = false;
    let codeBuf = [];

    const inlineFormat = (line) =>
      escapeHtml(line)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

    const closeList = () => {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
    };

    for (const raw of lines) {
      if (raw.trim().startsWith("```")) {
        closeList();
        if (inCode) {
          out.push(`<pre class="code-pre">${escapeHtml(codeBuf.join("\n"))}</pre>`);
          codeBuf = [];
          inCode = false;
        } else {
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        codeBuf.push(raw);
        continue;
      }
      const trimmed = raw.trim();
      if (!trimmed) {
        closeList();
        continue;
      }
      const hMatch = /^(#{1,3})\s+(.*)$/.exec(trimmed);
      if (hMatch) {
        closeList();
        const lvl = hMatch[1].length;
        out.push(`<h${lvl}>${inlineFormat(hMatch[2])}</h${lvl}>`);
        continue;
      }
      if (/^[-*]\s+/.test(trimmed)) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${inlineFormat(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
        continue;
      }
      closeList();
      out.push(`<p>${inlineFormat(trimmed)}</p>`);
    }
    if (inCode && codeBuf.length) {
      out.push(`<pre class="code-pre">${escapeHtml(codeBuf.join("\n"))}</pre>`);
    }
    closeList();
    return out.join("") || `<p class="muted">空文档</p>`;
  }

  /* ==================== ROUTING ==================== */
  function parseHash() {
    const rawFull = (window.location.hash || "#/board").replace(/^#\/?/, "");
    const qIdx = rawFull.indexOf("?");
    const pathPart = qIdx >= 0 ? rawFull.slice(0, qIdx) : rawFull;
    const queryPart = qIdx >= 0 ? rawFull.slice(qIdx + 1) : "";
    const qs = new URLSearchParams(queryPart);
    const parts = pathPart.split("/").filter(Boolean).map(safeDecode);
    const tab = parts[0] || "board";
    state.highlightCapId = "";
    if (tab === "overview") {
      state.tab = "overview";
      state.selectedProjectId = parts[1] || "";
      state.selectedFlowId = parts[2] || "";
      state.selectedStepId = parts[3] || "";
    } else if (tab === "capabilities") {
      state.tab = "capabilities";
      state.doctorProjectId = parts[1] || "";
      state.doctorFlowId = parts[2] || "";
      state.highlightCapId = qs.get("cap") || "";
    } else {
      state.tab = "board";
    }
  }

  function updateHash(path, { suppressLoad = false } = {}) {
    const next = `#/${path.replace(/^\/+/, "")}`;
    if (window.location.hash !== next) {
      if (suppressLoad) state.suppressNextHashLoad = true;
      window.location.hash = next;
      return true;
    }
    return false;
  }

  function syncNavTabs() {
    document.querySelectorAll(".nav-tab").forEach((el) => {
      el.classList.toggle("active", el.dataset.tab === state.tab);
    });
  }

  /* ==================== DATA LOADERS ==================== */
  async function loadCurrentTab() {
    syncNavTabs();
    closeAllSelects();
    const main = $("appMain");
    try {
      if (state.tab === "board") {
        state.boardData = await fetchJson("/api/board?include_closed=1");
        updateHeaderMeta(state.boardData.version, state.boardData.generated_at);
        renderBoard();
      } else if (state.tab === "overview") {
        state.overviewData = await fetchJson("/api/overview");
        updateHeaderMeta(state.overviewData.version, state.overviewData.generated_at);
        renderOverview();
      } else if (state.tab === "capabilities") {
        const qs = new URLSearchParams();
        if (state.doctorFlowId && state.doctorProjectId) {
          qs.set("project", state.doctorProjectId);
          qs.set("flow", state.doctorFlowId);
        }
        const suffix = qs.toString() ? `?${qs.toString()}` : "";
        state.doctorData = await fetchJson(`/api/doctor${suffix}`);
        updateHeaderMeta(state.doctorData.version, state.doctorData.generated_at);
        renderCapabilities();
      }
    } catch (err) {
      state.mountedTab = "";
      main.innerHTML = `<div class="empty-state">加载失败：${escapeHtml(err.message)}</div>`;
    }
  }

  function updateHeaderMeta(version, generatedAt) {
    if (version) $("versionBadge").textContent = version;
    if (generatedAt) $("syncStamp").textContent = generatedAt;
  }

  function bindImeSafeSearch(inputEl, onChange) {
    let composing = false;
    inputEl.addEventListener("compositionstart", () => {
      composing = true;
    });
    inputEl.addEventListener("compositionend", (e) => {
      composing = false;
      onChange(e.target.value);
    });
    inputEl.addEventListener("input", (e) => {
      if (composing || e.isComposing) return;
      onChange(e.target.value);
    });
  }

  /* ==================== TAB 1: BOARD ==================== */
  function getFilteredBoardCards() {
    const data = state.boardData;
    if (!data) return [];
    const q = state.boardSearch.trim().toLowerCase();
    return (data.cards || []).filter((c) => {
      if (state.boardKpi === "active" && c.run_status !== "active") return false;
      if (state.boardKpi === "stuck" && !c.is_stuck) return false;
      if (state.boardKpi === "readonly" && !c.is_readonly) return false;
      if (state.boardKpi === "today" && !c.is_updated_today) return false;
      if (state.boardKpi === "closed" && c.run_status === "active") return false;

      if (state.boardProject && c.project_id !== state.boardProject) return false;
      if (state.boardStage) {
        if (state.boardStage === "__SOP__") {
          if (KNOWN_STAGES.has(c.stage) && c.flow_kind !== "sop") return false;
        } else if (c.stage !== state.boardStage) {
          return false;
        }
      }
      if (q) {
        const hay = `${c.title} ${c.run_id} ${c.branch} ${c.project} ${c.flow} ${c.stage}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function ensureBoardShell() {
    if (state.mountedTab === "board" && $("boardDynamic")) return;
    state.mountedTab = "board";
    $("appMain").innerHTML = `
      <div class="subbar">
        <div class="subbar-left">
          <div id="boardKpiHost" class="view-tabs" role="tablist"></div>
        </div>
        <div class="subbar-right">
          <div class="search-box">
            <span class="search-icon">${ICONS.search}</span>
            <input id="boardSearchInput" class="search-input" type="search" placeholder="搜索需求或分支" value="${escapeHtml(state.boardSearch)}" />
            <span class="search-kbd">/</span>
          </div>
          <div id="boardSelectsHost" class="subbar-right"></div>
        </div>
      </div>
      <div id="boardDynamic"></div>
    `;

    const sInput = $("boardSearchInput");
    bindImeSafeSearch(sInput, (val) => {
      state.boardSearch = val;
      renderBoardDynamic();
    });
  }

  function renderBoard() {
    ensureBoardShell();
    const sInput = $("boardSearchInput");
    if (sInput && document.activeElement !== sInput && sInput.value !== state.boardSearch) {
      sInput.value = state.boardSearch;
    }
    renderBoardDynamic();
  }

  function renderBoardDynamic() {
    const data = state.boardData;
    const dyn = $("boardDynamic");
    if (!data || !dyn) return;

    const summary = data.summary || {};
    const stageCounts = data.stage_counts || {};
    const projects = data.projects || [];
    const cards = getFilteredBoardCards();

    // KPI view tabs inside subbar
    const kpiHost = $("boardKpiHost");
    if (kpiHost) {
      const kpis = [
        { id: "active", label: "在办", value: summary.active || 0 },
        { id: "stuck", label: "卡住", value: summary.stuck || 0 },
        { id: "readonly", label: "只读", value: summary.readonly || 0 },
        { id: "today", label: "今日", value: summary.updated_today || 0 },
        { id: "closed", label: "已归档", value: summary.closed || 0 },
      ];
      kpiHost.innerHTML = kpis
        .map(
          (k) => `
            <button type="button" role="tab" aria-selected="${state.boardKpi === k.id ? "true" : "false"}" class="view-tab ${state.boardKpi === k.id ? "active" : ""}" data-kpi="${k.id}">
              <span>${k.label}</span>
              <span class="num">${k.value}</span>
            </button>
          `
        )
        .join("");

      kpiHost.querySelectorAll("[data-kpi]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.boardKpi = btn.dataset.kpi;
          if (state.boardKpi === "closed") state.boardStage = "";
          renderBoardDynamic();
        });
      });
    }

    // Custom dropdowns
    const selectsHost = $("boardSelectsHost");
    if (selectsHost) {
      const projOptions = [
        { value: "", label: "全部项目", meta: projects.length },
        ...projects.map((p) => ({ value: p.project_id, label: p.name, meta: p.active })),
      ];
      const stageOptions = [
        { value: "", label: "全部阶段" },
        ...[...DEV_GATES, ...DEV_DELIVERY, ...DEBUG_STAGES].map((s) => ({
          value: s,
          label: `${s} ${STAGE_NAMES[s]}`,
          meta: stageCounts[s] || 0,
        })),
        { value: "__SOP__", label: "专项 SOP" },
      ];
      selectsHost.innerHTML =
        renderSelectHtml({
          id: "boardProjDropdown",
          value: state.boardProject,
          options: projOptions,
          ariaLabel: "按项目筛选",
        }) +
        (state.boardKpi !== "closed"
          ? renderSelectHtml({
              id: "boardStageDropdown",
              value: state.boardStage,
              options: stageOptions,
              ariaLabel: "按阶段筛选",
            }) +
            `<div class="seg-control" style="height:32px;align-items:center;" role="group" aria-label="视图切换">
              <button type="button" class="seg-btn ${state.boardLayout === "columns" ? "active" : ""}" style="height:26px;" data-board-layout="columns">看板</button>
              <button type="button" class="seg-btn ${state.boardLayout === "list" ? "active" : ""}" style="height:26px;" data-board-layout="list">列表</button>
            </div>`
          : "");

      bindSelect("boardProjDropdown", (val) => {
        state.boardProject = val;
        renderBoardDynamic();
      });
      if (state.boardKpi !== "closed") {
        bindSelect("boardStageDropdown", (val) => {
          state.boardStage = val;
          renderBoardDynamic();
        });
        selectsHost.querySelectorAll("[data-board-layout]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.boardLayout = btn.dataset.boardLayout;
            renderBoardDynamic();
          });
        });
      }
    }

    if (projects.length === 0) {
      dyn.innerHTML = `<div class="empty-state">尚未注册项目，在任意仓库运行 <code class="mono">okf_flow.py init-profile</code> 或 <code class="mono">start</code> 后刷新</div>`;
      return;
    }

    // Archived view -> Clean full-width ledger table (NO 11 empty columns!)
    if (state.boardKpi === "closed") {
      dyn.innerHTML = cards.length
        ? `
          <table class="ledger-table">
            <thead>
              <tr>
                <th>任务</th>
                <th style="width:140px;">项目</th>
                <th style="width:180px;">流程与风险</th>
                <th style="width:140px;">分支</th>
                <th style="width:110px;">状态</th>
                <th style="width:120px;text-align:right;">更新</th>
              </tr>
            </thead>
            <tbody>
              ${cards
                .map(
                  (c) => `
                    <tr class="ledger-row-clickable run-card" data-project-id="${escapeHtml(c.project_id)}" data-run-id="${escapeHtml(c.run_id)}" tabindex="0">
                      <td>
                        <div style="font-weight:500;">${escapeHtml(c.title)}</div>
                        <div class="mono muted" style="font-size:11.5px;margin-top:2px;">${escapeHtml(c.run_id)}</div>
                      </td>
                      <td class="muted">${escapeHtml(c.project)}</td>
                      <td class="mono muted" style="font-size:12px;">${escapeHtml(c.flow)}${c.risk_level ? ` · ${escapeHtml(c.risk_level)}` : ""}</td>
                      <td class="mono muted" style="font-size:12px;">${escapeHtml(c.branch)}</td>
                      <td>
                        <span class="gate-pill ${c.run_status === "completed" ? "pill-ok" : "pill-slate"}">
                          <span class="s-dot ${c.run_status === "completed" ? "dot-ok" : "dot-muted"}"></span>
                          <span>${c.run_status === "completed" ? "已完成" : escapeHtml(c.run_status)}</span>
                        </span>
                      </td>
                      <td class="num muted" style="text-align:right;font-size:12px;">${escapeHtml(c.age_label)}</td>
                    </tr>
                  `
                )
                .join("")}
            </tbody>
          </table>
        `
        : `<div class="empty-state">没有匹配的已归档任务</div>`;

      bindRunOpeners(dyn);
      return;
    }

    // Active / Stuck / Read-only / Today -> Hairline Stage Rail + 4-Column Zero-Scroll Board (or List Table)
    const sopCount = Object.entries(stageCounts)
      .filter(([st]) => !KNOWN_STAGES.has(st))
      .reduce((acc, [, cnt]) => acc + cnt, 0);

    const stageStripHtml = [
      ...DEV_GATES.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      `<span class="stage-sep">/</span>`,
      ...DEV_DELIVERY.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      `<span class="stage-sep">|</span>`,
      ...DEBUG_STAGES.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      ...(sopCount > 0 || cards.some((c) => !KNOWN_STAGES.has(c.stage))
        ? [`<span class="stage-sep">|</span>`, stageChipHtml("__SOP__", "专项 SOP", sopCount)]
        : []),
    ].join("");

    const archivedCallout =
      state.boardKpi === "active" && (summary.active || 0) === 0 && (summary.closed || 0) > 0
        ? `
          <div class="inline-callout">
            <span>当前无在办任务，共有 ${summary.closed} 条已归档记录（超期阈值 ${data.stale_hours}h）</span>
            <button type="button" class="btn btn-sm" id="switchToClosedBtn">查看已归档</button>
          </div>
        `
        : "";

    let mainBoardHtml = "";
    if (state.boardLayout === "list") {
      mainBoardHtml = cards.length
        ? `
          <table class="ledger-table">
            <thead>
              <tr>
                <th style="width:128px;">阶段</th>
                <th>任务</th>
                <th style="width:130px;">项目</th>
                <th style="width:170px;">流程与风险</th>
                <th style="width:140px;">分支</th>
                <th style="width:110px;">门禁</th>
                <th style="width:100px;text-align:right;">耗时</th>
              </tr>
            </thead>
            <tbody>
              ${cards
                .map(
                  (c) => `
                    <tr class="ledger-row-clickable run-card" data-project-id="${escapeHtml(c.project_id)}" data-run-id="${escapeHtml(c.run_id)}" tabindex="0">
                      <td>
                        <span class="status-inline">
                          <span class="s-dot ${stalenessDotClass(c.staleness)}"></span>
                          <span class="mono" style="font-weight:600;color:var(--accent-ink);">${escapeHtml(c.stage)}</span>
                          <span class="muted">${escapeHtml(c.stage_name)}</span>
                        </span>
                      </td>
                      <td>
                        <div style="font-weight:500;">${escapeHtml(c.title)}</div>
                        <div class="mono muted" style="font-size:11.5px;margin-top:2px;">${escapeHtml(c.run_id)}</div>
                      </td>
                      <td class="muted">${escapeHtml(c.project)}</td>
                      <td class="mono muted" style="font-size:12px;">${escapeHtml(c.flow)}${c.risk_level ? ` · ${escapeHtml(c.risk_level)}` : ""}</td>
                      <td class="mono muted" style="font-size:12px;">${escapeHtml(c.branch)}</td>
                      <td>${gateInlineHtml(c.gate_type, c.gate_label)}</td>
                      <td class="num muted" style="text-align:right;font-size:12px;">${escapeHtml(c.age_label)}</td>
                    </tr>
                  `
                )
                .join("")}
            </tbody>
          </table>
        `
        : `<div class="empty-state">当前筛选条件下暂无进行中的任务</div>`;
    } else {
      const buckets = Object.fromEntries(PHASE_COLUMNS.map((col) => [col.id, []]));
      for (const c of cards) {
        const targetCol =
          PHASE_COLUMNS.find((col) => col.stages.includes(c.stage)) ||
          PHASE_COLUMNS.find((col) => col.catchAll);
        if (targetCol) buckets[targetCol.id].push(c);
      }
      mainBoardHtml = `
        <div class="phase-board">
          ${PHASE_COLUMNS.map((col) => {
            const items = buckets[col.id] || [];
            return `
              <section class="phase-col">
                <div class="phase-col-head">
                  <div class="phase-col-title-wrap">
                    <span class="phase-col-title"><span class="s-dot ${col.dot}"></span><span>${escapeHtml(col.title)}</span></span>
                    <span class="phase-col-sub">${escapeHtml(col.sub)}</span>
                  </div>
                  <span class="phase-col-count ${items.length ? "nonzero" : ""}">${items.length}</span>
                </div>
                <div class="lane-cards">
                  ${items.length ? items.map(renderRunCard).join("") : `<div class="lane-empty">暂无任务</div>`}
                </div>
              </section>
            `;
          }).join("")}
        </div>
      `;
    }

    dyn.innerHTML = `
      <div class="stage-rail">${stageStripHtml}</div>
      ${archivedCallout}
      ${mainBoardHtml}
    `;

    const switchClosed = $("switchToClosedBtn");
    if (switchClosed) {
      switchClosed.addEventListener("click", () => {
        state.boardKpi = "closed";
        state.boardStage = "";
        renderBoardDynamic();
      });
    }

    dyn.querySelectorAll("[data-stage-chip]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.stageChip;
        state.boardStage = state.boardStage === val ? "" : val;
        renderBoardDynamic();
      });
    });

    bindRunOpeners(dyn);
  }

  function bindRunOpeners(container) {
    container.querySelectorAll(".run-card").forEach((cardEl) => {
      const open = () => openRunDrawer(cardEl.dataset.projectId, cardEl.dataset.runId);
      cardEl.addEventListener("click", open);
      cardEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }

  function stageChipHtml(stageId, label, count) {
    const active = state.boardStage === stageId ? "active" : "";
    const has = count > 0 ? "has-items" : "";
    return `<button type="button" class="stage-chip ${active} ${has}" data-stage-chip="${escapeHtml(stageId)}"><span>${escapeHtml(label)}</span><span class="cnt">${count}</span></button>`;
  }

  function renderRunCard(c) {
    const metaParts = [c.flow || "development"];
    if (c.risk_level) metaParts.push(c.risk_level);
    if (c.release_badge) metaParts.push(c.release_badge);
    const sw = c.swarm;
    const swarmBadge = sw
      ? `<span class="swarm-chip ${sw.blocked > 0 ? "blocked" : sw.ready_for_review ? "ready" : ""}">Swarm ${sw.done}/${sw.total}${sw.blocked > 0 ? ` · ${sw.blocked} 阻塞` : ""}</span>`
      : "";

    return `
      <article class="run-card" data-project-id="${escapeHtml(c.project_id)}" data-run-id="${escapeHtml(c.run_id)}" tabindex="0">
        <div class="run-card-head num">
          <span class="status-inline">
            <span class="s-dot ${stalenessDotClass(c.staleness)}"></span>
            <span class="run-card-stage">${escapeHtml(c.stage)}</span>
            <span>${escapeHtml(c.stage_name)}</span>
          </span>
          <span>${swarmBadge}${escapeHtml(c.age_label)}</span>
        </div>
        <div class="run-card-title">${escapeHtml(c.title)}</div>
        <div class="run-card-foot">
          <span class="run-card-branch" title="${escapeHtml(c.branch)}">${escapeHtml(c.project)} · ${escapeHtml(c.branch)}</span>
          <span class="mono" style="flex-shrink:0;">${escapeHtml(metaParts.join(" · "))}</span>
        </div>
      </article>
    `;
  }

  /* ==================== RUN DETAIL DRAWER ==================== */
  async function openRunDrawer(projectId, runId) {
    const reqSeq = ++state.drawerReqSeq;
    state.drawerOpen = true;
    const backdrop = $("drawerBackdrop");
    const drawer = $("runDrawer");
    const body = $("drawerBody");
    backdrop.classList.remove("hidden");
    drawer.classList.remove("hidden");
    $("drawerTitle").textContent = "加载任务详情";
    $("drawerSubtitle").textContent = runId;
    body.innerHTML = `<div class="muted">正在读取账本与阶段产物</div>`;

    try {
      const detail = await fetchJson(
        `/api/run?project=${encodeURIComponent(projectId)}&run_id=${encodeURIComponent(runId)}`
      );
      if (!state.drawerOpen || reqSeq !== state.drawerReqSeq) return;
      state.drawerRun = detail;
      const firstArtifact = (detail.artifacts || [])[0];
      state.drawerArtifactName = firstArtifact ? firstArtifact.name : "";
      renderRunDrawer();
    } catch (err) {
      if (!state.drawerOpen || reqSeq !== state.drawerReqSeq) return;
      body.innerHTML = `<div class="empty-state">无法读取任务详情：${escapeHtml(err.message)}</div>`;
    }
  }

  function closeRunDrawer() {
    state.drawerOpen = false;
    state.drawerReqSeq += 1;
    $("drawerBackdrop").classList.add("hidden");
    $("runDrawer").classList.add("hidden");
    state.drawerRun = null;
  }

  function renderRunDrawer() {
    const detail = state.drawerRun;
    if (!detail) return;
    const c = detail.card;
    const step = detail.step_spec;
    const swarm = detail.swarm;
    const artifacts = detail.artifacts || [];
    const activeArt = artifacts.find((a) => a.name === state.drawerArtifactName) || artifacts[0];

    const swarmSectionHtml = swarm
      ? `
        <div>
          <div class="section-label">Swarm 并行分片与共享黑板 · ${swarm.summary.done}/${swarm.summary.total} 完成${swarm.summary.blocked > 0 ? ` · ${swarm.summary.blocked} 阻塞` : ""}</div>
          <div class="swarm-slice-list">
            ${(swarm.tasks || [])
              .map(
                (t) => `
                  <div class="swarm-slice-row">
                    <div class="swarm-slice-top">
                      <span class="mono" style="font-weight:600;">${escapeHtml(t.id)}</span>
                      <span class="swarm-role-tag">${escapeHtml(t.role)} · ${escapeHtml(t.workspace_mode || "inherit")}</span>
                      <span class="swarm-status-pill st-${escapeHtml(t.status || "pending")}">${escapeHtml(t.status || "pending")}</span>
                      ${t.owner ? `<span class="muted">@${escapeHtml(t.owner)}</span>` : ""}
                    </div>
                    <div class="swarm-slice-scope">${escapeHtml(t.scope || "—")}</div>
                    ${t.summary ? `<div class="swarm-slice-summary">${escapeHtml(t.summary)}</div>` : ""}
                  </div>
                `
              )
              .join("")}
          </div>
          ${
            (swarm.recent_posts || []).length
              ? `<div class="swarm-post-list">
                  ${swarm.recent_posts
                    .slice(-6)
                    .reverse()
                    .map(
                      (p) =>
                        `<div class="swarm-post-item"><span class="swarm-post-kind kind-${escapeHtml(p.kind || "info")}">${escapeHtml((p.kind || "info").toUpperCase())}</span><span class="mono">@${escapeHtml(p.worker || "coordinator")}</span>${p.task_id ? `<span class="mono muted">(${escapeHtml(p.task_id)})</span>` : ""}<span>${escapeHtml(p.message || "")}</span></div>`
                    )
                    .join("")}
                </div>`
              : ""
          }
        </div>
      `
      : "";

    $("drawerTitle").textContent = c.title;
    $("drawerSubtitle").textContent = `${detail.project.name} · ${c.run_id}`;

    $("drawerBody").innerHTML = `
      <dl class="spec-dl" style="margin-bottom:0;">
        <div class="spec-row"><dt class="spec-dt">当前阶段</dt><dd class="spec-dd mono">${escapeHtml(c.stage)} ${escapeHtml(c.stage_name)} · ${gateInlineHtml(c.gate_type, c.gate_label)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">流程与风险</dt><dd class="spec-dd mono">${escapeHtml(c.flow)}${c.risk_level ? ` · ${escapeHtml(c.risk_level)}` : ""} · ${escapeHtml(c.run_status)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">分支 / 基线</dt><dd class="spec-dd mono">${escapeHtml(c.branch)} → ${escapeHtml(c.base_branch)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">工作区路径</dt><dd class="spec-dd mono">${escapeHtml(c.worktree)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">最后更新</dt><dd class="spec-dd num">${escapeHtml(c.updated_at_iso)} (${escapeHtml(c.age_label)})</dd></div>
        ${
          step
            ? `<div class="spec-row"><dt class="spec-dt">阶段权限</dt><dd class="spec-dd">${step.allow_edit_code ? "允许改代码" : "代码只读锁"} · ${step.allow_db_readonly ? "允许只读 SQL" : "禁止 DB 查询"} · when=${escapeHtml(step.when)}</dd></div>`
            : ""
        }
      </dl>

      ${swarmSectionHtml}

      <div>
        <div class="section-label">阶段产物</div>
        <div class="artifact-tabs">
          ${artifacts
            .map(
              (a) =>
                `<button type="button" class="artifact-tab ${activeArt && a.name === activeArt.name ? "active" : ""}" data-art="${escapeHtml(a.name)}">${escapeHtml(a.name)}</button>`
            )
            .join("")}
        </div>
        ${
          activeArt
            ? `<div class="md-preview">${renderSafeMarkdown(activeArt.content)}${activeArt.truncated ? `<p class="muted">内容超过 64KB 已截断</p>` : ""}</div>`
            : `<div class="muted">暂无产物文件</div>`
        }
      </div>

      <div>
        <div class="section-label">快捷 CLI 命令</div>
        <div class="cmd-list">
          ${(detail.commands || [])
            .map(
              (item, idx) => `
                <div class="cmd-item">
                  <div class="cmd-item-head">
                    <span>${escapeHtml(item.label)}</span>
                    <button type="button" class="btn btn-sm" data-copy-cmd="${idx}">${ICONS.copy}<span>复制</span></button>
                  </div>
                  <code class="cmd-code">${escapeHtml(item.cmd)}</code>
                </div>
              `
            )
            .join("")}
        </div>
      </div>
    `;

    document.querySelectorAll("[data-art]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.drawerArtifactName = btn.dataset.art;
        renderRunDrawer();
      });
    });

    document.querySelectorAll("[data-copy-cmd]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cmdObj = detail.commands[Number(btn.dataset.copyCmd)];
        if (cmdObj) copyText(cmdObj.cmd, cmdObj.label);
      });
    });
  }

  /* ==================== TAB 2: CONFIG OVERVIEW ==================== */
  function ensureOverviewShell() {
    if (state.mountedTab === "overview" && $("overviewDynamic")) return;
    state.mountedTab = "overview";
    $("appMain").innerHTML = `
      <div class="subbar">
        <div id="overviewSubLeft" class="subbar-left"></div>
        <div class="subbar-right">
          <span id="overviewSubMeta" class="subbar-meta"></span>
          <div class="search-box">
            <span class="search-icon">${ICONS.search}</span>
            <input id="overviewSearchInput" class="search-input" type="search" placeholder="搜索流程或步骤" value="${escapeHtml(state.overviewSearch)}" />
            <span class="search-kbd">/</span>
          </div>
        </div>
      </div>
      <div id="overviewDynamic"></div>
    `;

    const sInput = $("overviewSearchInput");
    bindImeSafeSearch(sInput, (val) => {
      state.overviewSearch = val;
      renderOverviewDynamic();
    });
  }

  function renderOverview() {
    ensureOverviewShell();
    const sInput = $("overviewSearchInput");
    if (sInput && document.activeElement !== sInput && sInput.value !== state.overviewSearch) {
      sInput.value = state.overviewSearch;
    }
    renderOverviewDynamic();
  }

  function renderOverviewDynamic() {
    const data = state.overviewData;
    const dyn = $("overviewDynamic");
    if (!data || !dyn) return;

    const projects = data.projects || [];
    const leftHost = $("overviewSubLeft");
    const metaHost = $("overviewSubMeta");

    if (!projects.length) {
      if (leftHost) leftHost.innerHTML = `<span class="subbar-title">配置总览</span>`;
      if (metaHost) metaHost.textContent = "0 个项目";
      dyn.innerHTML = `<div class="empty-state">暂无已注册项目，在项目目录运行 <code class="mono">okf_flow.py init-profile</code> 后刷新</div>`;
      return;
    }

    const proj = projects.find((p) => p.id === state.selectedProjectId) || projects[0];
    state.selectedProjectId = proj.id;

    const totalFlowsCount = (data.summary && data.summary.flows) || projects.reduce((s, p) => s + p.flow_count, 0);
    if (leftHost) {
      leftHost.innerHTML = `
        <span class="subbar-title"><span class="subbar-accent-bar"></span><span>配置总览</span></span>
        <span class="subbar-meta num">${projects.length} 个项目 · ${totalFlowsCount} 个流程</span>
      `;
    }
    if (metaHost) {
      metaHost.textContent = `${proj.mode} · ${proj.languages.join("/")} · ${proj.base_branch}`;
    }

    // Original compact architectural telemetry cards (distinct from generic hill clipart)
    const projThemes = ["tone-pine", "tone-amber", "tone-slate", "tone-indigo"];
    const projStripHtml = `
      <section class="proj-deck" aria-label="项目列表">
        ${projects
          .map((p, idx) => {
            const isActive = p.id === proj.id;
            const tone = projThemes[idx % projThemes.length];
            const missingCaps = Number(p.missing_capabilities || 0);
            const activeRuns = Number(p.active_runs || 0);
            const healthHtml =
              missingCaps > 0
                ? `<span class="proj-telemetry warn" title="存在 ${missingCaps} 项缺失能力"><span class="s-dot dot-warn"></span><span>${missingCaps} 缺失</span></span>`
                : `<span class="proj-telemetry ok" title="所有依赖能力就绪"><span class="s-dot dot-ok"></span><span>就绪</span></span>`;
            const runTag =
              activeRuns > 0
                ? `<span class="proj-telemetry active-run">${activeRuns} 在办</span>`
                : "";
            return `
              <button type="button" class="proj-card ${tone} ${isActive ? "active" : ""}" data-proj-id="${escapeHtml(p.id)}">
                <div class="proj-card-head">
                  <span class="proj-card-name">
                    <span>${escapeHtml(p.name)}</span>
                    ${isActive ? `<span class="proj-check-ico">${ICONS.checkCircle}</span>` : ""}
                  </span>
                  <span class="proj-card-badges">${runTag}${healthHtml}</span>
                </div>
                <div class="proj-card-foot">
                  <span class="num">${p.flow_count} 流程 · ${p.total_steps} 操作 · ${p.var_count || 0} 变量</span>
                  <span class="mono proj-card-env">${escapeHtml(p.base_branch)}</span>
                </div>
              </button>
            `;
          })
          .join("")}
      </section>
    `;

    const q = state.overviewSearch.trim().toLowerCase();
    const visibleFlows = proj.flows.filter((f) => {
      if (!q) return true;
      const hay = `${f.id} ${f.name} ${f.description} ${f.steps.map((s) => `${s.id} ${s.name} ${s.artifact}`).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });

    const flow = visibleFlows.find((f) => f.id === state.selectedFlowId) || visibleFlows[0] || null;
    if (flow) state.selectedFlowId = flow.id;

    const selectedStep =
      flow && state.selectedStepId
        ? flow.steps.find((s) => s.id === state.selectedStepId) || null
        : null;

    dyn.innerHTML = `
      ${projStripHtml}
      <section class="workbench">
        <div class="wb-col">
          <div class="wb-head">
            <span class="wb-title">流程 <span class="wb-count">${visibleFlows.length}</span></span>
          </div>
          <div class="wb-body">
            <div class="flow-list">
              ${
                visibleFlows.length
                  ? visibleFlows
                      .map(
                        (f) => `
                          <div class="flow-item ${flow && f.id === flow.id ? "active" : ""}" data-flow-id="${escapeHtml(f.id)}">
                            <div class="flow-item-left">
                              <span class="flow-item-icon">${flowIconSvg(f)}</span>
                              <div style="min-width:0;">
                                <div class="flow-item-name">${escapeHtml(f.name)}</div>
                                <div class="flow-item-meta">${f.step_count} 步 · ${f.source === "project" ? "自定义" : "内置"}</div>
                              </div>
                            </div>
                            ${ICONS.chevronRight}
                          </div>
                        `
                      )
                      .join("")
                  : `<div class="muted" style="padding:12px 10px;font-size:12.5px;">无匹配流程</div>`
              }
            </div>
          </div>
        </div>

        <div class="wb-col">
          <div class="wb-head">
            <span class="wb-title">操作序列 <span class="wb-count">${flow ? flow.step_count : 0}</span></span>
            <span class="wb-count">${selectedStep ? `已选 ${escapeHtml(selectedStep.id)}` : flow ? escapeHtml(flow.filename) : ""}</span>
          </div>
          <div class="wb-body">
            <div class="step-list">
              ${
                flow
                  ? flow.steps
                      .map((st) => {
                        const isSel = selectedStep && selectedStep.id === st.id;
                        const num = String(st.index).padStart(2, "0");
                        const condBadge =
                          st.when && st.when !== "always"
                            ? `<span class="step-cond-tag mono">when: ${escapeHtml(st.when)}</span>`
                            : st.optional
                            ? `<span class="step-cond-tag">可选</span>`
                            : "";
                        return `
                          <div class="step-row ${isSel ? "active" : ""}" data-step-id="${escapeHtml(st.id)}">
                            <span class="step-num">${num}</span>
                            <div class="step-main">
                              <div class="step-title-line">
                                <span class="step-name">${escapeHtml(st.name)}</span>
                                <span class="step-id">${escapeHtml(st.id)}</span>
                                ${condBadge}
                              </div>
                              <div class="step-sub">${escapeHtml(st.artifact)}</div>
                            </div>
                            <div class="step-tail">
                              ${gateInlineHtml(st.gate, st.gate_label)}
                              ${ICONS.chevronRight}
                            </div>
                          </div>
                        `;
                      })
                      .join("")
                  : `<div class="muted" style="padding:12px;">请选择左侧流程</div>`
              }
            </div>
          </div>
        </div>

        <div class="wb-col wb-col-detail">
          <div class="wb-head">
            <span class="wb-title">${selectedStep ? `步骤详情 · ${escapeHtml(selectedStep.id)}` : "配置详情"}</span>
            <div class="seg-control">
              <button type="button" class="seg-btn ${state.detailMode === "detail" ? "active" : ""}" data-detail-mode="detail">详情</button>
              <button type="button" class="seg-btn ${state.detailMode === "toml" ? "active" : ""}" data-detail-mode="toml">TOML</button>
              <button type="button" class="seg-btn ${state.detailMode === "profile" ? "active" : ""}" data-detail-mode="profile">Profile</button>
            </div>
          </div>
          <div class="wb-body">
            ${renderOverviewDetail(proj, flow, selectedStep, data.risk_descriptions || {})}
          </div>
        </div>
      </section>
    `;

    dyn.querySelectorAll("[data-proj-id]").forEach((el) => {
      el.addEventListener("click", () => {
        state.selectedProjectId = el.dataset.projId;
        state.selectedFlowId = "";
        state.selectedStepId = "";
        updateHash(`overview/${encodeURIComponent(state.selectedProjectId)}`, { suppressLoad: true });
        renderOverviewDynamic();
      });
    });

    dyn.querySelectorAll("[data-flow-id]").forEach((el) => {
      el.addEventListener("click", () => {
        state.selectedFlowId = el.dataset.flowId;
        state.selectedStepId = "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    });

    dyn.querySelectorAll("[data-step-id]").forEach((el) => {
      el.addEventListener("click", () => {
        const sid = el.dataset.stepId;
        state.selectedStepId = state.selectedStepId === sid ? "" : sid;
        state.detailMode = "detail";
        const suffix = state.selectedStepId ? `/${encodeURIComponent(state.selectedStepId)}` : "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}${suffix}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    });

    dyn.querySelectorAll("[data-detail-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.detailMode = btn.dataset.detailMode;
        renderOverviewDynamic();
      });
    });

    const backBtn = $("backToFlowBtn");
    if (backBtn) {
      backBtn.addEventListener("click", () => {
        state.selectedStepId = "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    }

    dyn.querySelectorAll("[data-jump-cap]").forEach((el) => {
      el.addEventListener("click", () => {
        const cid = el.dataset.jumpCap || "";
        const flowPart = flow ? `/${encodeURIComponent(flow.id)}` : "";
        const capQs = cid ? `?cap=${encodeURIComponent(cid)}` : "";
        updateHash(`capabilities/${encodeURIComponent(proj.id)}${flowPart}${capQs}`);
      });
    });

    dyn.querySelectorAll("[data-jump-vars]").forEach((el) => {
      el.addEventListener("click", () => {
        updateHash(`capabilities/${encodeURIComponent(proj.id)}`);
      });
    });

    const copyBtn = $("copyTomlBtn");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        const raw = state.detailMode === "profile" ? proj.profile_toml : flow ? flow.raw_toml : "";
        copyText(raw, state.detailMode === "profile" ? "profile.toml" : flow.filename);
      });
    }
  }

  function resolveLevelFlow(routing, lvl) {
    if (routing.levels && routing.levels[lvl]) {
      return routing.levels[lvl];
    }
    const liteLevels = Array.isArray(routing.lite_levels) ? routing.lite_levels : ["L0", "L1"];
    const liteFlow = routing.lite_flow || "development-lite";
    const defaultFlow = routing.default_flow || "development";
    return liteLevels.includes(lvl) ? liteFlow : defaultFlow;
  }

  function renderOverviewDetail(proj, flow, selectedStep, riskDesc) {
    if (state.detailMode === "profile") {
      return `
        <div class="code-head">
          <span class="muted mono" style="font-size:12px;">profile.toml${proj.profile_exists ? "" : " (未初始化)"}</span>
          <button type="button" id="copyTomlBtn" class="btn btn-sm">${ICONS.copy}<span>复制</span></button>
        </div>
        <pre class="code-pre">${escapeHtml(proj.profile_toml || "# profile.toml 尚未初始化，可运行 okf_flow.py init-profile 创建")}</pre>
      `;
    }

    if (!flow) {
      return `<div class="muted">请从左侧选择流程</div>`;
    }

    if (state.detailMode === "toml") {
      return `
        <div class="code-head">
          <span class="muted mono" style="font-size:12px;">${escapeHtml(flow.filename)}</span>
          <button type="button" id="copyTomlBtn" class="btn btn-sm">${ICONS.copy}<span>复制</span></button>
        </div>
        <pre class="code-pre">${escapeHtml(flow.raw_toml || "# 无原始 TOML 内容")}</pre>
      `;
    }

    if (selectedStep) {
      const stepVars = (proj.vars || []).filter(
        (v) => Array.isArray(v.used_by_steps) && v.used_by_steps.includes(selectedStep.id)
      );
      return `
        <button type="button" id="backToFlowBtn" class="back-link">${ICONS.arrowLeft}<span>返回流程总览</span></button>
        <div class="detail-heading">
          <h3>${escapeHtml(selectedStep.id)} ${escapeHtml(selectedStep.name)}</h3>
          ${gateInlineHtml(selectedStep.gate, selectedStep.gate_label)}
        </div>
        <p class="detail-desc">${escapeHtml(selectedStep.template_title || "")}</p>
        <dl class="spec-dl">
          <div class="spec-row"><dt class="spec-dt">阶段产物</dt><dd class="spec-dd mono">${escapeHtml(selectedStep.artifact)}</dd></div>
          <div class="spec-row"><dt class="spec-dt">前置依赖</dt><dd class="spec-dd mono">${selectedStep.needs.length ? escapeHtml(selectedStep.needs.join(", ")) : "无"}</dd></div>
          <div class="spec-row"><dt class="spec-dt">触发条件</dt><dd class="spec-dd mono">${escapeHtml(selectedStep.when)}</dd></div>
          <div class="spec-row"><dt class="spec-dt">下一阶段</dt><dd class="spec-dd mono">${escapeHtml(selectedStep.next_default)}</dd></div>
          <div class="spec-row"><dt class="spec-dt">代码编辑</dt><dd class="spec-dd">${selectedStep.allow_edit_code ? "允许" : "只读锁"}</dd></div>
          <div class="spec-row"><dt class="spec-dt">只读 SQL</dt><dd class="spec-dd">${selectedStep.allow_db_readonly ? "允许" : "禁止"}</dd></div>
          <div class="spec-row"><dt class="spec-dt">跳过策略</dt><dd class="spec-dd">${selectedStep.optional ? "可选阶段" : "必经阶段"}</dd></div>
        </dl>
        ${
          stepVars.length
            ? `
              <div class="section-label-row">
                <span class="section-label" style="margin:0;">关联变量</span>
                <button type="button" class="link-inline" data-jump-vars="1">变量中心 →</button>
              </div>
              <div class="mini-var-list">
                ${stepVars
                  .map(
                    (v) => `
                      <div class="mini-var-row">
                        <span class="mono mini-var-key">{{${escapeHtml(v.key)}}}</span>
                        <span class="mono mini-var-val">${escapeHtml(v.value)}</span>
                      </div>
                    `
                  )
                  .join("")}
              </div>
            `
            : ""
        }
        ${
          selectedStep.template_sections.length
            ? `
              <div class="section-label" style="margin-top:16px;">产物模板章节</div>
              <div style="display:flex;flex-direction:column;gap:6px;font-size:12.5px;color:var(--ink-secondary);">
                ${selectedStep.template_sections.map((s) => `<div>· ${escapeHtml(s.replace(/^#+\s*/, ""))}</div>`).join("")}
              </div>
            `
            : ""
        }
      `;
    }

    const kindNames = { dev: "开发交付", debug: "只读排查", sop: "专项 SOP" };
    const routing = proj.flow_routing || {};
    const capStatusMap = proj.capability_status || {};
    const escalateEnabled = routing.escalate_on_sql !== false;
    const escalateTarget = routing.sql_auto_escalate_to || routing.default_flow || "development";
    const capsHtml = flow.requires.length
      ? flow.requires
          .map((cid) => {
            const st = capStatusMap[cid];
            const isOk = st ? Boolean(st.ok) : true;
            const pillCls = isOk ? "pill-ok" : "pill-fail";
            const dotCls = isOk ? "dot-ok" : "dot-fail";
            const tip = isOk ? `${cid} 已就绪（点击查看详情）` : `${cid} 缺失（点击查看修复建议）`;
            return `<span class="gate-pill ${pillCls} mono cap-link" data-jump-cap="${escapeHtml(cid)}" title="${escapeHtml(tip)}"><span class="s-dot ${dotCls}"></span><span>${escapeHtml(cid)}</span></span>`;
          })
          .join(" ")
      : `<span class="muted">无外部依赖</span>`;

    const flowVars = (proj.vars || []).filter(
      (v) =>
        (Array.isArray(v.used_by_flows) && v.used_by_flows.includes(flow.id)) ||
        v.scope === "project"
    );

    return `
      <div class="detail-heading">
        <h3>${escapeHtml(flow.name)}</h3>
        <span class="muted mono" style="font-size:12px;">${escapeHtml(flow.id)}</span>
      </div>
      <p class="detail-desc">${escapeHtml(flow.description || "无描述")}</p>

      <dl class="spec-dl">
        <div class="spec-row"><dt class="spec-dt">流程类型</dt><dd class="spec-dd">${escapeHtml(kindNames[flow.kind] || flow.kind)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">配置文件</dt><dd class="spec-dd mono">${escapeHtml(flow.filename)}</dd></div>
        <div class="spec-row"><dt class="spec-dt">步骤数量</dt><dd class="spec-dd num">${flow.step_count}</dd></div>
        <div class="spec-row"><dt class="spec-dt">依赖能力</dt><dd class="spec-dd" style="display:flex;flex-wrap:wrap;gap:6px;">${capsHtml}</dd></div>
      </dl>

      ${
        flowVars.length
          ? `
            <div class="section-label-row">
              <span class="section-label" style="margin:0;">生效变量</span>
              <button type="button" class="link-inline" data-jump-vars="1">查看全部 (${proj.var_count || flowVars.length}) →</button>
            </div>
            <div class="mini-var-list" style="margin-bottom:18px;">
              ${flowVars
                .slice(0, 5)
                .map(
                  (v) => `
                    <div class="mini-var-row">
                      <span class="mono mini-var-key">${escapeHtml(v.key)}</span>
                      <span class="mono mini-var-val">${escapeHtml(v.value)}</span>
                    </div>
                  `
                )
                .join("")}
            </div>
          `
          : ""
      }

      <div class="section-label">风险分级与自动选模</div>
      <table class="routing-table">
        <tbody>
          ${["L0", "L1", "L2", "L3"]
            .map((lvl) => {
              const fullDesc = String(riskDesc[lvl] || "");
              const shortDesc = fullDesc.split("（")[0] || fullDesc;
              return `
                <tr>
                  <td class="mono muted" style="width:36px;">${lvl}</td>
                  <td class="mono" style="width:150px;">${escapeHtml(resolveLevelFlow(routing, lvl))}</td>
                  <td class="muted" title="${escapeHtml(fullDesc)}">${escapeHtml(shortDesc)}</td>
                </tr>
              `;
            })
            .join("")}
          <tr>
            <td class="muted" colspan="2">SQL / 迁移自动升格</td>
            <td>${escalateEnabled ? `<span class="gate-pill pill-accent mono">${escapeHtml(escalateTarget)}</span>` : `<span class="gate-pill pill-slate">已关闭</span>`}</td>
          </tr>
        </tbody>
      </table>
    `;
  }

  /* ==================== TAB 3: VARIABLES & CAPABILITIES CENTER ==================== */
  const VAR_SCOPE_META = {
    project: { label: "项目 profile", cls: "pill-accent" },
    global: { label: "全局 vars", cls: "pill-ok" },
    env: { label: "环境变量", cls: "pill-warn" },
    builtin: { label: "内置画像", cls: "pill-slate" },
  };

  function renderCapabilities() {
    state.mountedTab = "capabilities";
    const data = state.doctorData;
    const projects = data.projects || [];
    const selectorProjects = data.all_projects && data.all_projects.length ? data.all_projects : projects;
    if (!projects.length) {
      $("appMain").innerHTML = `<div class="empty-state">暂无已注册项目可供预检</div>`;
      return;
    }

    const activeProj = projects.find((p) => p.id === state.doctorProjectId) || projects[0];
    state.doctorProjectId = activeProj.id;

    const projOptions = selectorProjects.map((p) => ({ value: p.id, label: p.name }));
    const flowOptions = [
      { value: "", label: "全部能力（项目全量）" },
      ...(activeProj.available_flows || []).map((f) => ({
        value: f.id,
        label: f.name,
        meta: f.id,
      })),
    ];

    const brainText =
      activeProj.okf_brain_status === "ok"
        ? `<span class="status-inline"><span class="s-dot dot-ok"></span><span class="mono">${escapeHtml(activeProj.okf_brain)}</span></span>`
        : activeProj.okf_brain_status === "missing"
        ? `<span class="status-inline"><span class="s-dot dot-warn"></span><span>目录缺失 (${escapeHtml(activeProj.okf_brain)})</span></span>`
        : `<span class="muted">未配置</span>`;

    const allVars = activeProj.vars || [];
    const vc = activeProj.var_counts || {
      total: allVars.length,
      project: allVars.filter((v) => v.scope === "project").length,
      global: allVars.filter((v) => v.scope === "global").length,
      env: allVars.filter((v) => v.scope === "env").length,
      builtin: allVars.filter((v) => v.scope === "builtin").length,
    };

    const scopeTabs = [
      { id: "all", label: "全部", count: vc.total },
      { id: "project", label: "项目级", count: vc.project },
      { id: "global", label: "全局级", count: vc.global },
      { id: "env", label: "环境变量", count: vc.env },
      { id: "builtin", label: "内置", count: vc.builtin },
    ];

    const vq = state.varSearch.trim().toLowerCase();
    const visibleVars = allVars.filter((v) => {
      if (state.varScopeFilter !== "all" && v.scope !== state.varScopeFilter) return false;
      if (!vq) return true;
      const hay = `${v.key} ${v.value} ${v.description} ${(v.used_by_flows || []).join(" ")} ${(v.used_by_steps || []).join(" ")}`.toLowerCase();
      return hay.includes(vq);
    });

    $("appMain").innerHTML = `
      <div class="subbar">
        <div class="subbar-left">
          <span class="subbar-title"><span class="subbar-accent-bar"></span><span>变量与能力中心</span></span>
          <span class="privacy-caption">${ICONS.shield}<span>敏感字段与 $ENV 仅核验存在性并自动脱敏，绝不展示明文</span></span>
        </div>
        <div class="subbar-right">
          ${renderSelectHtml({
            id: "doctorProjDropdown",
            value: activeProj.id,
            options: projOptions,
            ariaLabel: "选择项目",
          })}
          ${renderSelectHtml({
            id: "doctorFlowDropdown",
            value: state.doctorFlowId,
            options: flowOptions,
            ariaLabel: "按流程过滤",
          })}
          <button type="button" id="recheckDoctorBtn" class="btn">重新检测</button>
        </div>
      </div>

      <div class="cap-summary-row">
        <div class="metric-group">
          <div class="metric-item">
            <span class="metric-label">生效变量</span>
            <span class="metric-value">${vc.total}</span>
          </div>
          <div class="metric-item">
            <span class="metric-label">能力就绪</span>
            <span class="metric-value text-ok">${activeProj.ready_count}</span>
          </div>
          <div class="metric-item">
            <span class="metric-label">缺失</span>
            <span class="metric-value ${activeProj.missing_count > 0 ? "text-fail" : ""}">${activeProj.missing_count}</span>
          </div>
          <div class="metric-item">
            <span class="metric-label">模式</span>
            <span class="metric-text">${activeProj.profile_exists ? "已初始化" : "未初始化"} · <span class="mono muted">${escapeHtml(activeProj.mode)}</span></span>
          </div>
          <div class="metric-item">
            <span class="metric-label">OKF 大脑</span>
            <span class="metric-text">${brainText}</span>
          </div>
        </div>
        <button type="button" id="copyDoctorCmdBtn" class="btn btn-sm">${ICONS.copy}<span>复制 doctor 命令</span></button>
      </div>

      <div class="cap-section-head var-section-head">
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
          <span class="section-label" style="margin:0;">分层生效变量</span>
          <div class="view-tabs">
            ${scopeTabs
              .map(
                (t) => `
                  <button type="button" class="view-tab ${state.varScopeFilter === t.id ? "active" : ""}" data-var-scope="${t.id}">
                    <span>${t.label}</span>
                    <span class="num">${t.count}</span>
                  </button>
                `
              )
              .join("")}
          </div>
        </div>
        <div class="search-box" style="width:220px;">
          <span class="search-icon">${ICONS.search}</span>
          <input id="varSearchInput" class="search-input" type="search" placeholder="筛选变量名或流程..." value="${escapeHtml(state.varSearch)}" />
          <span class="search-kbd">/</span>
        </div>
      </div>

      <table class="ledger-table">
        <thead>
          <tr>
            <th style="width:200px;">变量名</th>
            <th style="width:240px;">生效值</th>
            <th style="width:165px;">来源层</th>
            <th style="width:210px;">关联流程 / 步骤</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          ${
            visibleVars.length
              ? visibleVars
                  .map((v) => {
                    const sm = VAR_SCOPE_META[v.scope] || VAR_SCOPE_META.builtin;
                    const overrideBadge =
                      v.overrides && v.overrides.length
                        ? `<span class="var-override-tag" title="覆盖低优先级层：${escapeHtml(v.overrides.join(", "))}">覆盖 ${escapeHtml(v.overrides[0])}</span>`
                        : "";
                    const valHtml = v.redacted
                      ? `<span class="status-inline mono" style="font-size:12px;"><span class="s-dot ${v.status === "ok" ? "dot-ok" : "dot-fail"}"></span><span>${escapeHtml(v.value)}</span></span>`
                      : `<span class="mono" style="font-size:12.5px;">${escapeHtml(v.value)}</span>`;
                    const refs = [...(v.used_by_flows || []), ...(v.used_by_steps || [])];
                    const refsHtml = refs.length
                      ? `<span class="mono muted" style="font-size:12px;">${escapeHtml(refs.join(" · "))}</span>`
                      : `<span class="muted">—</span>`;
                    const copyToken = v.key.startsWith("$") ? v.key : `{{${v.key}}}`;
                    return `
                      <tr>
                        <td>
                          <button type="button" class="var-key-btn mono" data-copy-var="${escapeHtml(copyToken)}" title="点击复制 ${escapeHtml(copyToken)}">
                            ${escapeHtml(v.key)}
                          </button>
                        </td>
                        <td>${valHtml}</td>
                        <td>
                          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                            <span class="gate-pill ${sm.cls}">${sm.label}</span>
                            ${overrideBadge}
                          </div>
                        </td>
                        <td>${refsHtml}</td>
                        <td class="muted" style="font-size:12.5px;">${escapeHtml(v.description || "")}</td>
                      </tr>
                    `;
                  })
                  .join("")
              : `<tr><td colspan="5" class="muted" style="text-align:center;padding:18px;">暂无匹配变量，可在 <code class="mono">.okf-flow/profile.toml</code> 或 <code class="mono">~/.okf-flow/vars.toml</code> 的 <code class="mono">[vars]</code> 段定义</td></tr>`
          }
        </tbody>
      </table>

      <div class="cap-section-head">
        <span class="section-label" style="margin:0;">能力与环境预检</span>
      </div>

      <table class="ledger-table">
        <thead>
          <tr>
            <th style="width:180px;">能力</th>
            <th style="width:240px;">依赖检查</th>
            <th style="width:220px;">关联流程</th>
            <th style="width:100px;">状态</th>
            <th>说明与修复建议</th>
          </tr>
        </thead>
        <tbody>
          ${(activeProj.capabilities || [])
            .map((cap) => {
              const isHighlighted = state.highlightCapId && state.highlightCapId === cap.id;
              const statusHtml = cap.ok
                ? `<span class="gate-pill pill-ok"><span class="s-dot dot-ok"></span><span>就绪</span></span>`
                : cap.configured
                ? `<span class="gate-pill pill-fail"><span class="s-dot dot-fail"></span><span>缺失</span></span>`
                : `<span class="gate-pill pill-warn"><span class="s-dot dot-warn"></span><span>未定义</span></span>`;

              const checks = [];
              if (cap.cmd_binary) {
                checks.push(
                  `<div class="status-inline mono" style="font-size:12px;"><span class="s-dot ${cap.cmd_ok ? "dot-ok" : "dot-fail"}"></span><span>${escapeHtml(cap.cmd_binary)}</span><span class="muted">${cap.cmd_ok ? "已安装" : "未找到"}</span></div>`
                );
              }
              for (const envItem of cap.env_checks || []) {
                checks.push(
                  `<div class="status-inline mono" style="font-size:12px;"><span class="s-dot ${envItem.present ? "dot-ok" : "dot-fail"}"></span><span>$${escapeHtml(envItem.name)}</span><span class="muted">${envItem.present ? "SET" : "MISSING"}</span></div>`
                );
              }

              const usedBy = (cap.used_by_flows || []).length
                ? `<span class="mono muted" style="font-size:12px;">${escapeHtml(cap.used_by_flows.join(" · "))}</span>`
                : `<span class="muted">—</span>`;

              return `
                <tr class="${isHighlighted ? "row-highlight" : ""}" data-cap-row="${escapeHtml(cap.id)}">
                  <td class="mono" style="font-weight:500;">${escapeHtml(cap.id)}</td>
                  <td><div style="display:flex;flex-direction:column;gap:4px;">${checks.join("") || `<span class="muted">无外部依赖</span>`}</div></td>
                  <td>${usedBy}</td>
                  <td>${statusHtml}</td>
                  <td>
                    <div>${escapeHtml(cap.description)}</div>
                    ${!cap.ok && cap.hint ? `<div class="muted" style="font-size:12px;margin-top:4px;">${escapeHtml(cap.hint)}</div>` : ""}
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>

      <div class="cap-section-head">
        <span class="section-label" style="margin:0;">项目环境摘要</span>
      </div>
      <div class="env-kv-grid">
        <div class="env-kv-cell"><span class="muted">账本路径</span><span class="mono">${escapeHtml(activeProj.flow_root)}</span></div>
        <div class="env-kv-cell"><span class="muted">仓库目录</span><span class="mono">${escapeHtml(activeProj.repo_dir)}</span></div>
        <div class="env-kv-cell"><span class="muted">全局变量</span><span class="mono">${escapeHtml(activeProj.global_vars_path || "~/.okf-flow/vars.toml")} (${activeProj.global_vars_exists ? "已加载" : "未创建"})</span></div>
        <div class="env-kv-cell"><span class="muted">基线 / 平台</span><span class="mono">${escapeHtml(activeProj.base_branch)} · ${escapeHtml(activeProj.provider)} · ${escapeHtml(activeProj.languages.join(", "))}</span></div>
      </div>
    `;

    bindSelect("doctorProjDropdown", (val) => {
      state.doctorProjectId = val;
      state.doctorFlowId = "";
      state.highlightCapId = "";
      if (!updateHash(`capabilities/${encodeURIComponent(state.doctorProjectId)}`)) {
        loadCurrentTab();
      }
    });

    bindSelect("doctorFlowDropdown", (val) => {
      state.doctorFlowId = val;
      state.highlightCapId = "";
      const suffix = state.doctorFlowId ? `/${encodeURIComponent(state.doctorFlowId)}` : "";
      if (!updateHash(`capabilities/${encodeURIComponent(state.doctorProjectId)}${suffix}`)) {
        loadCurrentTab();
      }
    });

    document.querySelectorAll("[data-var-scope]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.varScopeFilter = btn.dataset.varScope;
        renderCapabilities();
      });
    });

    const vInput = $("varSearchInput");
    if (vInput) {
      bindImeSafeSearch(vInput, (val) => {
        state.varSearch = val;
        renderCapabilities();
        const nextInput = $("varSearchInput");
        if (nextInput) {
          nextInput.focus();
          nextInput.setSelectionRange(val.length, val.length);
        }
      });
    }

    document.querySelectorAll("[data-copy-var]").forEach((btn) => {
      btn.addEventListener("click", () => {
        copyText(btn.dataset.copyVar, btn.dataset.copyVar);
      });
    });

    $("recheckDoctorBtn").addEventListener("click", () => {
      loadCurrentTab();
      showToast("已完成变量与能力重新检测");
    });

    $("copyDoctorCmdBtn").addEventListener("click", () => {
      const flowFlag = state.doctorFlowId ? ` --flow ${state.doctorFlowId}` : "";
      const cmd = `python3 ~/.agents/skills/okf-flow/scripts/okf_flow.py doctor --root "${activeProj.flow_root}"${flowFlag}`;
      copyText(cmd, "doctor 命令");
    });

    if (state.highlightCapId) {
      const targetRow = document.querySelector(`[data-cap-row="${CSS.escape(state.highlightCapId)}"]`);
      if (targetRow && typeof targetRow.scrollIntoView === "function") {
        targetRow.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
  }

  /* ==================== THEME & GLOBAL CONTROLS ==================== */
  function syncThemeIcon() {
    const isDark = document.documentElement.dataset.theme === "dark";
    const icon = $("themeIcon");
    if (!icon) return;
    icon.innerHTML = isDark
      ? `<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>`
      : `<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>`;
  }

  function initTheme() {
    const saved = localStorage.getItem("okf_flow_ui_theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.dataset.theme = saved;
    }
    syncThemeIcon();
  }

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("okf_flow_ui_theme", next);
    syncThemeIcon();
  }

  function toggleAutoRefresh() {
    state.autoRefresh = !state.autoRefresh;
    $("autoRefreshBtn").classList.toggle("active", state.autoRefresh);
    clearInterval(state.autoTimer);
    if (state.autoRefresh) {
      state.autoTimer = setInterval(() => loadCurrentTab(), 30000);
      showToast("已开启 30 秒自动刷新");
    } else {
      showToast("已关闭自动刷新");
    }
  }

  function bindGlobalEvents() {
    document.addEventListener("click", () => closeAllSelects());

    window.addEventListener("hashchange", () => {
      if (state.suppressNextHashLoad) {
        state.suppressNextHashLoad = false;
        return;
      }
      parseHash();
      loadCurrentTab();
    });

    $("refreshBtn").addEventListener("click", () => {
      loadCurrentTab();
      showToast("已刷新");
    });
    $("autoRefreshBtn").addEventListener("click", toggleAutoRefresh);
    $("themeBtn").addEventListener("click", toggleTheme);
    $("drawerCloseBtn").addEventListener("click", closeRunDrawer);
    $("drawerBackdrop").addEventListener("click", closeRunDrawer);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeAllSelects();
        closeRunDrawer();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "/") {
        const input = $("boardSearchInput") || $("overviewSearchInput") || $("varSearchInput");
        if (input) {
          e.preventDefault();
          input.focus();
        }
      } else if (e.key === "r" || e.key === "R") {
        loadCurrentTab();
        showToast("已刷新");
      }
    });
  }

  initTheme();
  bindGlobalEvents();
  parseHash();
  loadCurrentTab();
})();
