const SYSTEM_COLORS = {
  COC: "#5c9e82",
  红心杯: "#d45c72",
  空想杯: "#7b7be5",
  胜率杯: "#d89238",
  其他圣杯战: "#b2699e",
  无限: "#4e92d4",
  宝可梦: "#e09f3e",
  最终物语: "#986ad6",
  宏观界域: "#47a8bd",
  "DND / PF": "#c86246",
  蔚蓝档案: "#3fa4e8",
  行于泰拉: "#7c8d9e",
  诡秘: "#9c7056",
  赛博朋克: "#e05a7a",
  战锤: "#a85c48",
  黑暗世界: "#6f6496",
  问道寻仙: "#54a89c",
};

const KIND_LABELS = {
  character: "角色卡",
  template: "空白卡",
  other: "杂项",
  rulebook: "规则书",
  log: "跑团Log",
  module: "模组",
};

const MOD_STATUS_META = {
  unplayed: { label: "📖 未跑", cls: "st-unplayed" },
  playing: { label: "🎲 跑团中", cls: "st-playing" },
  played_pl: { label: "✅ 已跑(PL)", cls: "st-pl" },
  played_kp: { label: "👑 已带(KP)", cls: "st-kp" },
};

const DEFAULT_COMMON_TAGS = {
  character: ["常用", "待续团", "美强惨", "搞笑役"],
  "character::COC": ["常用", "1920s", "现代", "秘密团", "调查向", "战斗向", "社交向", "美强惨", "待续团"],
  "character::红心杯": ["从者", "御主", "一审", "二审", "终版", "高难", "常用"],
  "character::DND / PF": ["前排", "施法者", "辅助", "潜行", "跑团中", "常用"],
  module: ["单人/1v1", "多人团", "短团", "长团", "秘密团", "推理", "探索", "恐怖", "日式", "美式", "高评分"],
  rulebook: ["核心规则", "扩展/村规", "怪物图鉴", "职业技能", "背景设定", "速查表"],
  log: ["已完结", "连载中", "高光名场面", "茶番", "刀子", "喜剧", "秘密团"],
  template: ["主力模板", "自动计算", "美化版", "精简版"],
  other: ["GM工具", "速查表", "杂项"],
};

const TAG_SCOPE_LABELS = {
  character: "角色卡",
  module: "模组库",
  rulebook: "规则书",
  log: "跑团 Log",
  template: "空白模板",
  other: "GM表 / 杂项",
};

function getTagScope(kind, systemName = "") {
  if (kind === "module") return "module";
  if (kind === "rulebook") return "rulebook";
  if (kind === "log") return "log";
  if (kind === "template") return "template";
  if (kind === "other") return "other";
  const sys = String(systemName || "").trim();
  if (sys && sys !== "其他规则") return `character::${sys}`;
  return "character";
}

function getTagScopeLabel(scope) {
  if (scope.startsWith("character::")) {
    return `${scope.slice("character::".length)} 角色卡`;
  }
  return TAG_SCOPE_LABELS[scope] || "当前";
}

function getCommonTagsForScope(scope) {
  const cfgMap = (state.library.config && state.library.config.commonTags) || {};
  let list = cfgMap[scope];
  if (!Array.isArray(list)) {
    if (Array.isArray(DEFAULT_COMMON_TAGS[scope])) {
      list = DEFAULT_COMMON_TAGS[scope];
    } else if (scope.startsWith("character::")) {
      list = DEFAULT_COMMON_TAGS.character;
    } else {
      list = DEFAULT_COMMON_TAGS.character;
    }
  }
  return Array.from(new Set(list.map((s) => String(s || "").trim()).filter(Boolean)));
}

async function saveCommonTagsForScope(scope, nextList) {
  const curMap = { ...DEFAULT_COMMON_TAGS, ...((state.library.config && state.library.config.commonTags) || {}) };
  curMap[scope] = Array.from(new Set(nextList.map((s) => String(s || "").trim()).filter(Boolean)));
  const res = await api().update_config({ commonTags: curMap });
  if (res && res.ok) {
    state.library = res.library;
    return true;
  }
  return false;
}

function getDetailSelectedTags() {
  const picked = Array.from(document.querySelectorAll("#detail-common-tags .pick-chip.active"))
    .map((b) => b.dataset.tagVal)
    .filter(Boolean);
  const rawExtra = (document.getElementById("edit-tags") && document.getElementById("edit-tags").value) || "";
  const extra = rawExtra
    .split(/[,，、\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
  return Array.from(new Set([...picked, ...extra]));
}

function renderDetailTagEditor(kind, currentTags, systemName = "") {
  const scope = getTagScope(kind, systemName);
  const scopeLabel = getTagScopeLabel(scope);
  const commonList = getCommonTagsForScope(scope);
  const commonSet = new Set(commonList);
  const selectedSet = new Set((currentTags || []).map((t) => String(t || "").trim()).filter(Boolean));
  const extraTags = Array.from(selectedSet).filter((t) => !commonSet.has(t));

  const labelEl = document.getElementById("detail-common-tags-label");
  if (labelEl) {
    labelEl.textContent = `${scopeLabel}常用标签（点击开关，右键可移出常用）`;
  }

  const picker = document.getElementById("detail-common-tags");
  if (picker) {
    picker.dataset.scope = scope;
    picker.innerHTML = commonList
      .map(
        (t) => `<button type="button" class="pick-chip${selectedSet.has(t) ? " active" : ""}" data-tag-val="${escapeHtml(t)}" title="左键勾选/取消 · 右键移出常用标签">#${escapeHtml(t)}</button>`
      )
      .join("");
    picker.querySelectorAll(".pick-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        btn.classList.toggle("active");
      });
      btn.addEventListener("contextmenu", async (e) => {
        e.preventDefault();
        const tagVal = btn.dataset.tagVal;
        if (!window.confirm(`要将「#${tagVal}」从${scopeLabel}常用标签中移出吗？（不会删除已打在卡片上的标签）`)) {
          return;
        }
        const wasSelected = getDetailSelectedTags();
        const nextCommon = getCommonTagsForScope(scope).filter((x) => x !== tagVal);
        const ok = await saveCommonTagsForScope(scope, nextCommon);
        if (ok) {
          renderDetailTagEditor(kind, wasSelected, systemName);
          renderSidebar();
          showToast(`已从常用标签移出「#${tagVal}」`);
        }
      });
    });
  }

  const extraInput = document.getElementById("edit-tags");
  if (extraInput) {
    extraInput.value = extraTags.join(", ");
  }
}

function renderBatchCommonTags(scope) {
  const labelEl = document.getElementById("batch-common-tags-label");
  if (labelEl) {
    labelEl.textContent = `${getTagScopeLabel(scope)}常用标签（点击多选）`;
  }
  const picker = document.getElementById("batch-common-tags");
  if (!picker) return;
  const commonList = getCommonTagsForScope(scope);
  picker.innerHTML = commonList
    .map((t) => `<button type="button" class="pick-chip" data-tag-val="${escapeHtml(t)}">#${escapeHtml(t)}</button>`)
    .join("");
  picker.querySelectorAll(".pick-chip").forEach((btn) => {
    btn.addEventListener("click", () => btn.classList.toggle("active"));
  });
}

function populateSystemSelect(selEl, selectedVal = "", includeEmpty = false) {
  if (!selEl) return;
  const sysNames = (state.library.systems || []).map((x) => x.name);
  const cur = String(selectedVal || "").trim();
  const list = Array.from(new Set(cur && !sysNames.includes(cur) ? [cur, ...sysNames] : sysNames));
  selEl.innerHTML =
    (includeEmpty ? `<option value="">（自动 / 未指定）</option>` : "") +
    list.map((n) => `<option value="${escapeHtml(n)}"${n === cur ? " selected" : ""}>${escapeHtml(n)}</option>`).join("") +
    `<option value="__custom_sys__">✏️ 自定义新规则…</option>`;
  selEl.dataset.prevVal = cur;
}

const UI_STATE_KEY = "trpg_ui_state_v1";

const TEXT_EXTS = new Set(["txt", "md", "log", "json"]);

const state = {
  library: { cards: [], systems: [], tags: [], stats: {}, config: {} },
  filterKind: "character",
  filterSystem: null,
  filterTag: null,
  filterExt: "all",
  filterRipped: "all",
  search: "",
  sort: "mtime-desc",
  view: "grid",
  activeCardId: null,
  draftHistory: [],
  dirSignature: "",
  renameTargetId: null,
  contextTargetId: null,
  textEditTargetId: null,
  logReaderTargetId: null,
  logReaderData: null,
  logFilterSpeaker: null,
  pendingDeleteIds: [],
  artTargetCardId: null,
  batchMode: false,
  selectedIds: new Set(),
  lastClickedId: null,
  dragIds: [],
};

const LAN_TOKEN_KEY = "trpg_lan_token_v1";

let isWebMode = false;
let webAllowUpload = false;
let lanAuthToken = sessionStorage.getItem(LAN_TOKEN_KEY) || "";
let smartUploadQueue = []; // [{file, name, size, target, system, hint}]

function _authHeaders(extra = {}) {
  const h = { ...extra };
  if (lanAuthToken) h["X-Auth-Token"] = lanAuthToken;
  return h;
}

async function _webFetchJson(url, opts = {}) {
  const resp = await fetch(url, {
    ...opts,
    headers: _authHeaders(opts.headers || {}),
  });
  const data = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
  if (resp.status === 401 && data.authRequired) {
    openLanAuthDialog();
  }
  return data;
}

const webApiProxy = {
  async get_library() {
    return await _webFetchJson("/api/library");
  },
  async read_log_colored(cardId) {
    return await _webFetchJson(`/api/log?id=${encodeURIComponent(cardId)}`);
  },
  async read_text_file(cardId) {
    return await _webFetchJson(`/api/text?id=${encodeURIComponent(cardId)}`);
  },
  async open_card(cardId) {
    const q = new URLSearchParams({ id: cardId, inline: "1" });
    if (lanAuthToken) q.set("token", lanAuthToken);
    window.open(`/api/download?${q.toString()}`, "_blank", "noopener");
    return { ok: true };
  },
  async open_file(cardId) {
    return this.open_card(cardId);
  },
  async get_dir_signature() {
    return { sig: state.dirSignature || "web" };
  },
  async update_card() {
    showToast("手机浏览模式为只读，请在电脑端编辑", true);
    return { ok: false };
  },
  async update_config() {
    return { ok: false };
  },
};

function api() {
  if (window.pywebview && window.pywebview.api) return window.pywebview.api;
  if (isWebMode) return webApiProxy;
  return null;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getSysColor(sys) {
  return SYSTEM_COLORS[sys] || "#b4834c";
}

function showToast(msg, isError = false) {
  const host = document.getElementById("toast-host");
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 2800);
}

/* Persist & restore UI filter/view state */
function saveUiState() {
  try {
    localStorage.setItem(
      UI_STATE_KEY,
      JSON.stringify({
        filterKind: state.filterKind,
        filterSystem: state.filterSystem,
        filterTag: state.filterTag,
        filterExt: state.filterExt,
        filterRipped: state.filterRipped,
        sort: state.sort,
        view: state.view,
      })
    );
  } catch {}
}

function restoreUiState() {
  try {
    const raw = localStorage.getItem(UI_STATE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (saved.filterKind) state.filterKind = saved.filterKind;
    if (saved.filterSystem !== undefined) state.filterSystem = saved.filterSystem;
    if (saved.filterTag !== undefined) state.filterTag = saved.filterTag;
    if (saved.filterExt) state.filterExt = saved.filterExt;
    if (saved.filterRipped) state.filterRipped = saved.filterRipped;
    if (saved.sort) state.sort = saved.sort;
    if (saved.view === "grid" || saved.view === "list") state.view = saved.view;
  } catch {}

  document.getElementById("ext-filter").value = state.filterExt;
  document.getElementById("ripped-filter").value = state.filterRipped;
  document.getElementById("sort-select").value = state.sort;
  syncViewButtons();
}

function syncViewButtons() {
  const isGrid = state.view === "grid";
  document.getElementById("view-grid").classList.toggle("active", isGrid);
  document.getElementById("view-grid").setAttribute("aria-pressed", String(isGrid));
  document.getElementById("view-list").classList.toggle("active", !isGrid);
  document.getElementById("view-list").setAttribute("aria-pressed", String(!isGrid));
}

/* Dialog light-dismiss fallback for engines without closedby */
function applyDialogOutsideClose(enabled) {
  const val = enabled ? "any" : "closerequest";
  document.querySelectorAll("dialog").forEach((dlg) => {
    dlg.setAttribute("closedby", val);
  });
}

function setupDialogs() {
  document.querySelectorAll("dialog").forEach((dialog) => {
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      dialog.addEventListener("click", (event) => {
        if (dialog.getAttribute("closedby") === "closerequest") return;
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        const inside =
          rect.top <= event.clientY &&
          event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX &&
          event.clientX <= rect.left + rect.width;
        if (!inside) dialog.close();
      });
    }
  });

  document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-close-dialog");
      const dlg = document.getElementById(id);
      if (dlg && dlg.open) dlg.close();
    });
  });
}

/* Theme management following Modern Web Guidance */
function getStoredTheme() {
  try {
    return localStorage.getItem("color-scheme") || "system";
  } catch {
    return "system";
  }
}

function applyTheme(mode) {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (mode === "light" || mode === "dark") {
    meta.content = mode;
    try {
      localStorage.setItem("color-scheme", mode);
    } catch {}
  } else {
    meta.content = "light dark";
    try {
      localStorage.removeItem("color-scheme");
    } catch {}
  }
  document.querySelectorAll('input[name="theme-mode"]').forEach((r) => {
    r.checked = r.value === mode;
  });
}

/* Selection & Batch Mode */
function setBatchMode(enabled) {
  state.batchMode = enabled;
  document.body.classList.toggle("batch-mode", enabled);
  const btn = document.getElementById("btn-batch-mode");
  btn.classList.toggle("active-toggle", enabled);
  btn.setAttribute("aria-pressed", String(enabled));
  if (!enabled) {
    state.selectedIds.clear();
    state.lastClickedId = null;
  }
  updateBatchBar();
  renderCards();
}

function toggleCardSelection(cardId, shiftKey = false) {
  const visible = getFilteredCards();
  if (shiftKey && state.lastClickedId) {
    const idxA = visible.findIndex((c) => c.id === state.lastClickedId);
    const idxB = visible.findIndex((c) => c.id === cardId);
    if (idxA !== -1 && idxB !== -1) {
      const [start, end] = idxA < idxB ? [idxA, idxB] : [idxB, idxA];
      for (let i = start; i <= end; i++) {
        state.selectedIds.add(visible[i].id);
      }
      state.lastClickedId = cardId;
      updateBatchBar();
      renderCards();
      return;
    }
  }

  if (state.selectedIds.has(cardId)) {
    state.selectedIds.delete(cardId);
  } else {
    state.selectedIds.add(cardId);
  }
  state.lastClickedId = cardId;
  if (state.selectedIds.size > 0 && !state.batchMode) {
    state.batchMode = true;
    document.body.classList.add("batch-mode");
    const btn = document.getElementById("btn-batch-mode");
    btn.classList.add("active-toggle");
    btn.setAttribute("aria-pressed", "true");
  }
  updateBatchBar();
  renderCards();
}

function updateBatchBar() {
  const bar = document.getElementById("batch-bar");
  const count = state.selectedIds.size;
  if (count === 0 && !state.batchMode) {
    bar.hidden = true;
    return;
  }
  bar.hidden = count === 0;
  document.getElementById("batch-count").textContent = `已选 ${count} 项`;
}

async function runMoveToBucket(ids, bucket) {
  if (!ids || ids.length === 0 || !bucket) return;
  setTopLoading(true);
  try {
    const res = await api().move_cards_to_bucket(ids, bucket);
    if (res && res.ok) {
      state.library = res.library;
      state.selectedIds.clear();
      renderAll();
      const errNote = res.errors && res.errors.length ? `（${res.errors.length} 个跳过：${res.errors[0]}）` : "";
      showToast(`已将 ${res.moved} 个文件移动到「${res.label}」文件夹${errNote}`);
    } else {
      showToast((res && res.error) || "移动文件失败", true);
    }
  } finally {
    setTopLoading(false);
  }
}

async function runBatchUpdate(ids, patch, successMsg) {
  if (!ids || ids.length === 0) return;
  const res = await api().batch_update_cards(ids, patch);
  if (res.ok) {
    state.library = res.library;
    renderAll();
    showToast(successMsg);
  } else {
    showToast(res.error || "批量操作失败", true);
  }
}

/* Filtering & Sorting */
function getFilteredCards() {
  const q = state.search.trim().toLowerCase();
  const list = state.library.cards.filter((c) => {
    if (state.filterKind === "starred") {
      if (!c.starred) return false;
    } else if (state.filterKind === "all") {
      if (c.kind === "rulebook" || c.kind === "log" || c.kind === "module") return false;
    } else {
      if (c.kind !== state.filterKind) return false;
    }
    if (state.filterSystem && c.system !== state.filterSystem) return false;
    if (state.filterTag && !(c.tags || []).includes(state.filterTag)) return false;
    if (state.filterExt !== "all") {
      const exts = c.allExts && c.allExts.length ? c.allExts : [c.ext];
      if (!exts.includes(state.filterExt)) return false;
    }
    if (state.filterRipped === "ripped" && !c.ripped) return false;
    if (state.filterRipped === "alive" && c.ripped) return false;
    if (q) {
      const p = c.parsed || {};
      const histText = (c.history || []).map((h) => `${h.module} ${h.summary}`).join(" ");
      const hay = [
        c.displayName,
        c.fileName,
        c.system,
        ...(c.tags || []),
        c.note || "",
        histText,
        p.name || "",
        p.occupation || "",
        p.era || "",
        p.role || "",
        p.alignment || "",
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  list.sort((a, b) => {
    const starDiff = Number(Boolean(b.starred)) - Number(Boolean(a.starred));
    if (starDiff !== 0) return starDiff;
    switch (state.sort) {
      case "name-asc":
        return a.displayName.localeCompare(b.displayName, "zh-CN");
      case "system-asc":
        return (
          a.system.localeCompare(b.system, "zh-CN") ||
          a.displayName.localeCompare(b.displayName, "zh-CN")
        );
      case "star-desc":
        return b.mtime - a.mtime;
      case "mtime-desc":
      default:
        return b.mtime - a.mtime;
    }
  });
  return list;
}

function buildSubtitle(c) {
  const p = c.parsed || {};
  const parts = [];
  if (p.name && p.name !== c.displayName) parts.push(p.name);
  if (p.era) parts.push(p.era);
  if (p.occupation) parts.push(p.occupation);
  if (p.role) parts.push(p.role);
  if (p.alignment) parts.push(p.alignment);
  if (p.logDate) parts.push(p.logDate);
  if (p.entryCount) parts.push(`${p.entryCount} 条发言`);
  if (Array.isArray(p.topSpeakers) && p.topSpeakers.length > 0) {
    parts.push(p.topSpeakers.slice(0, 3).join(" / "));
  }
  if (p.folder) parts.push(`目录：${p.folder}`);
  if (parts.length > 0) return parts.join(" · ");
  if (c.note) return c.note;
  return c.fileName;
}

/* Drop target helper for sidebar nav items */
function attachDropTarget(el, onDropIds) {
  el.addEventListener("dragover", (e) => {
    if (state.dragIds.length === 0) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    el.classList.add("drop-target");
  });
  el.addEventListener("dragleave", () => {
    el.classList.remove("drop-target");
  });
  el.addEventListener("drop", async (e) => {
    e.preventDefault();
    el.classList.remove("drop-target");
    const ids = state.dragIds.slice();
    state.dragIds = [];
    if (ids.length > 0) {
      await onDropIds(ids);
    }
  });
}

/* Render Profile Card */
function renderProfile() {
  const cfg = state.library.config || {};
  const prof = cfg.profile || {};
  const avatarUrl = prof.avatar || "/icon.png";
  const nickname = prof.nickname || "调查员";
  const bio = prof.bio || prof.roleTendency || "多规则跑团档案馆";

  document.getElementById("sidebar-avatar").src = avatarUrl;
  document.getElementById("sidebar-nickname").textContent = nickname;
  document.getElementById("sidebar-bio").textContent = bio;

  const navRb = document.getElementById("nav-rulebook");
  if (navRb) navRb.hidden = cfg.rulebookEnabled === false;

  const navLog = document.getElementById("nav-log");
  if (navLog) navLog.hidden = cfg.logEnabled === false;

  const achBtn = document.getElementById("btn-achievements");
  if (achBtn) achBtn.hidden = cfg.achievementsEnabled === false;

  document.body.classList.remove("density-compact", "density-comfortable");
  if (cfg.cardDensity === "compact") document.body.classList.add("density-compact");
  else if (cfg.cardDensity === "comfortable") document.body.classList.add("density-comfortable");

  applyDialogOutsideClose(cfg.clickOutsideClose !== false);
}

/* Render Sidebar */
function renderSidebar() {
  renderProfile();
  const cfg = state.library.config || {};
  const s = state.library.stats || {};
  document.getElementById("count-character").textContent = s.character ?? 0;
  document.getElementById("count-template").textContent = s.template ?? 0;
  document.getElementById("count-rulebook").textContent = s.rulebook ?? 0;
  document.getElementById("count-log").textContent = s.log ?? 0;
  const modNav = document.getElementById("nav-module");
  if (modNav) modNav.hidden = cfg.moduleEnabled === false;
  const modCountEl = document.getElementById("count-module");
  if (modCountEl) modCountEl.textContent = s.module ?? 0;
  document.getElementById("count-starred").textContent = s.starred ?? 0;
  document.getElementById("count-other").textContent = s.other ?? 0;
  document.getElementById("count-all").textContent = s.total ?? 0;

  document.querySelectorAll(".nav-item[data-kind]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.kind === state.filterKind);
  });

  // Compute system counts scoped to rulebooks / logs / modules / cards so sidebar numbers match current view
  const inRulebooks = state.filterKind === "rulebook";
  const inLogs = state.filterKind === "log";
  const inModules = state.filterKind === "module";
  const scopedCards = (state.library.cards || []).filter((c) => {
    if (inRulebooks) return c.kind === "rulebook";
    if (inLogs) return c.kind === "log";
    if (inModules) return c.kind === "module";
    return c.kind !== "rulebook" && c.kind !== "log" && c.kind !== "module";
  });
  const scopedMap = {};
  scopedCards.forEach((c) => {
    scopedMap[c.system] = (scopedMap[c.system] || 0) + 1;
  });

  const sysContainer = document.getElementById("system-list");
  const allSysBtn = `<button class="nav-item${!state.filterSystem ? " active" : ""}" data-system="">
    <span class="nav-name">全部规则</span>
    <span class="badge">${scopedCards.length}</span>
  </button>`;

  const sysItems = (state.library.systems || [])
    .filter((item) => (scopedMap[item.name] || 0) > 0 || state.filterSystem === item.name)
    .map(
      (item) => `<button class="nav-item${state.filterSystem === item.name ? " active" : ""}" data-system="${escapeHtml(item.name)}">
        <span class="nav-name">${escapeHtml(item.name)}</span>
        <span class="badge">${scopedMap[item.name] || 0}</span>
      </button>`
    )
    .join("");
  sysContainer.innerHTML = allSysBtn + sysItems;

  sysContainer.querySelectorAll(".nav-item[data-system]").forEach((btn) => {
    const sysName = btn.dataset.system || null;
    btn.addEventListener("click", () => {
      state.filterSystem = sysName;
      saveUiState();
      renderAll();
    });
    if (sysName) {
      attachDropTarget(btn, async (ids) => {
        await runBatchUpdate(ids, { system: sysName }, `已将 ${ids.length} 项移至「${sysName}」`);
      });
    }
  });

  // Compute tag counts strictly scoped to current view + active rule system
  const viewCards = (state.library.cards || []).filter((c) => {
    if (state.filterSystem && c.system !== state.filterSystem) return false;
    if (state.filterKind === "starred") return Boolean(c.starred);
    if (state.filterKind === "all") return c.kind !== "rulebook" && c.kind !== "log" && c.kind !== "module";
    return c.kind === state.filterKind;
  });
  const tagScope = getTagScope(state.filterKind, state.filterSystem || "");
  const commonList = getCommonTagsForScope(tagScope);
  const commonSet = new Set(commonList);
  const viewTagMap = {};
  viewCards.forEach((c) => {
    (c.tags || []).forEach((t) => {
      viewTagMap[t] = (viewTagMap[t] || 0) + 1;
    });
  });

  const tagSection = document.getElementById("tag-section");
  const tagLabelEl = document.getElementById("tag-section-label");
  const tagList = document.getElementById("tag-list");
  const autoDetails = document.getElementById("auto-tag-details");
  const autoSummary = document.getElementById("auto-tag-summary");
  const autoList = document.getElementById("auto-tag-list");

  const scopeTitle =
    state.filterKind === "starred"
      ? "我的收藏"
      : state.filterKind === "all" && !state.filterSystem
        ? "人物卡"
        : getTagScopeLabel(tagScope);
  if (tagLabelEl) tagLabelEl.textContent = `常用标签 · ${scopeTitle}`;

  const commonItems = commonList
    .filter((name) => (viewTagMap[name] || 0) > 0 || state.filterTag === name)
    .map((name) => ({ name, count: viewTagMap[name] || 0 }));
  const autoItems = Object.entries(viewTagMap)
    .filter(([name]) => !commonSet.has(name))
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "zh-Hans-CN"));

  tagSection.hidden = false;
  if (commonItems.length === 0) {
    tagList.innerHTML = `<span class="mono-sub" style="font-size:11.5px;padding:2px 2px">暂无已打常用标签</span>`;
  } else {
    tagList.innerHTML = commonItems
      .map(
        (t) => `<button class="tag-chip${state.filterTag === t.name ? " active" : ""}" data-tag="${escapeHtml(t.name)}">#${escapeHtml(t.name)} (${t.count})</button>`
      )
      .join("");
  }

  if (autoItems.length === 0) {
    autoDetails.hidden = true;
    autoList.innerHTML = "";
  } else {
    autoDetails.hidden = false;
    autoSummary.textContent = `自动 / 其他标签 (${autoItems.length})`;
    if (autoItems.some((t) => t.name === state.filterTag)) {
      autoDetails.open = true;
    }
    autoList.innerHTML = autoItems
      .map(
        (t) => `<button class="tag-chip auto-chip${state.filterTag === t.name ? " active" : ""}" data-tag="${escapeHtml(t.name)}">#${escapeHtml(t.name)} (${t.count})</button>`
      )
      .join("");
  }

  tagSection.querySelectorAll(".tag-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const name = btn.dataset.tag;
      state.filterTag = state.filterTag === name ? null : name;
      saveUiState();
      renderAll();
    });
  });

  // Update system selects, batch system select & context submenu
  const sysNames = (state.library.systems || []).map((x) => x.name);
  populateSystemSelect(document.getElementById("new-log-system"), "", true);

  const batchSysSel = document.getElementById("batch-system-select");
  batchSysSel.innerHTML =
    `<option value="">移至规则…</option>` +
    sysNames.map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join("");

  const ctxSub = document.getElementById("ctx-system-submenu");
  ctxSub.innerHTML = sysNames
    .map((n) => `<button class="ctx-item" data-ctx-sys="${escapeHtml(n)}">${escapeHtml(n)}</button>`)
    .join("");
  ctxSub.querySelectorAll("[data-ctx-sys]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const targetSys = btn.dataset.ctxSys;
      const ids = getContextActionIds();
      hideContextMenu();
      await runBatchUpdate(ids, { system: targetSys }, `已将 ${ids.length} 项移至「${targetSys}」`);
    });
  });
}

/* Render Active Filter Pills & Summary */
function renderStatusBar(shownCount) {
  const pills = [];
  if (state.filterSystem) {
    pills.push(
      `<span class="filter-pill">规则: ${escapeHtml(state.filterSystem)} <button data-clear="system" aria-label="清除规则筛选">✕</button></span>`
    );
  }
  if (state.filterTag) {
    pills.push(
      `<span class="filter-pill">标签: #${escapeHtml(state.filterTag)} <button data-clear="tag" aria-label="清除标签筛选">✕</button></span>`
    );
  }
  if (state.filterExt !== "all") {
    pills.push(
      `<span class="filter-pill">格式: .${escapeHtml(state.filterExt)} <button data-clear="ext" aria-label="清除格式筛选">✕</button></span>`
    );
  }
  if (state.filterRipped === "ripped") {
    pills.push(
      `<span class="filter-pill">💀 仅看已撕卡 <button data-clear="ripped" aria-label="清除撕卡筛选">✕</button></span>`
    );
  } else if (state.filterRipped === "alive") {
    pills.push(
      `<span class="filter-pill">隐藏已撕卡 <button data-clear="ripped" aria-label="清除撕卡筛选">✕</button></span>`
    );
  }
  const activeEl = document.getElementById("active-filters");
  activeEl.innerHTML = pills.join("");
  activeEl.querySelectorAll("button[data-clear]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.clear;
      if (k === "system") state.filterSystem = null;
      if (k === "tag") state.filterTag = null;
      if (k === "ext") {
        state.filterExt = "all";
        document.getElementById("ext-filter").value = "all";
      }
      if (k === "ripped") {
        state.filterRipped = "all";
        document.getElementById("ripped-filter").value = "all";
      }
      saveUiState();
      renderAll();
    });
  });

  const hiddenBak = state.library.stats?.backupsHidden || 0;
  const bakNote = hiddenBak > 0 ? `（已隐藏 ${hiddenBak} 个备份）` : "";
  document.getElementById("result-summary").textContent = `显示 ${shownCount} 项${bakNote}`;
}

/* Render Cards / List */
function renderCards() {
  const container = document.getElementById("cards-container");
  const emptyState = document.getElementById("empty-state");
  const cards = getFilteredCards();

  // Prune selectedIds that no longer exist in library
  const validIds = new Set(state.library.cards.map((c) => c.id));
  for (const id of Array.from(state.selectedIds)) {
    if (!validIds.has(id)) state.selectedIds.delete(id);
  }
  updateBatchBar();
  renderStatusBar(cards.length);

  if (cards.length === 0) {
    container.innerHTML = "";
    const emptyText = document.getElementById("empty-text");
    const emptyBtn = document.getElementById("btn-clear-filters");
    if (state.filterKind === "log" && !state.filterSystem && !state.search) {
      emptyText.textContent = "跑团 Log 库还是空的，点击右上角「＋ 新增文件」导入或粘贴你的第一篇跑团记录吧！";
      emptyBtn.textContent = "📜 导入 / 粘贴第一篇 Log";
      emptyBtn.dataset.mode = "add-log";
    } else {
      emptyText.textContent = "当前筛选条件下没有找到文件";
      emptyBtn.textContent = "清空筛选条件";
      emptyBtn.dataset.mode = "clear";
    }
    emptyState.hidden = false;
    return;
  }
  emptyState.hidden = true;

  if (state.view === "grid") {
    container.className = "cards-grid";
    container.innerHTML = cards
      .map((c) => {
        const sysColor = getSysColor(c.system);
        const sub = buildSubtitle(c);
        const initial = (c.displayName || "?").slice(0, 1).toUpperCase();
        const selected = state.selectedIds.has(c.id);
        const coverHtml = c.coverUrl
          ? `<img src="${escapeHtml(c.coverUrl)}" alt="${escapeHtml(c.displayName)}" loading="lazy" draggable="false" />`
          : `<div class="card-cover-fallback">
              <div class="fallback-monogram">${escapeHtml(initial)}</div>
              <span class="fallback-ext">.${escapeHtml(c.ext)}</span>
            </div>`;
        const tagHtml = (c.tags || [])
          .slice(0, 3)
          .map((t) => `<span class="pill tag">#${escapeHtml(t)}</span>`)
          .join("");
        const histCount = (c.history || []).length;
        const histHtml = histCount > 0 ? `<span class="pill">📖 ${histCount}团</span>` : "";
        let modExtraHtml = "";
        if (c.kind === "module") {
          const ms = MOD_STATUS_META[c.playStatus || "unplayed"] || MOD_STATUS_META.unplayed;
          modExtraHtml += `<span class="pill mod-status-pill ${ms.cls}">${ms.label}</span>`;
          if (c.players) modExtraHtml += `<span class="pill">👥 ${escapeHtml(c.players)}</span>`;
          if (c.duration) modExtraHtml += `<span class="pill">⏱ ${escapeHtml(c.duration)}</span>`;
          if (c.rating > 0) modExtraHtml += `<span class="pill" style="color:#f6c959">★${c.rating}</span>`;
        }
        const ribbonHtml = c.ripped ? `<div class="ripped-ribbon">已 撕 卡 · R.I.P</div>` : "";
        const pinBadgeHtml = c.starred ? `<div class="card-pin-badge">★ 置顶收藏</div>` : "";

        return `<article class="card${selected ? " selected" : ""}${c.ripped ? " ripped" : ""}${c.starred ? " is-starred" : ""}" data-id="${escapeHtml(c.id)}" draggable="true" style="--sys-color:${sysColor}">
          <div class="card-cover">
            ${coverHtml}
            ${pinBadgeHtml}
            ${ribbonHtml}
            <button class="card-select-badge" data-action="select" title="勾选/取消勾选" aria-label="选择">
              ${selected ? "✓" : ""}
            </button>
            <button class="card-star${c.starred ? " starred" : ""}" data-action="star" title="收藏/取消收藏" aria-label="收藏">
              ${c.starred ? "★" : "☆"}
            </button>
            <button class="card-quick-open" data-action="open" title="用本地软件打开">打开</button>
          </div>
          <div class="card-body">
            <h3 class="card-title" title="${escapeHtml(c.displayName)}">${escapeHtml(c.displayName)}</h3>
            <div class="card-sub" title="${escapeHtml(sub)}">${escapeHtml(sub)}</div>
            <div class="card-pills">
              <span class="pill sys">${escapeHtml(c.system)}</span>
              ${modExtraHtml}
              ${histHtml}
              ${
                c.variants && c.variants.length
                  ? `<span class="pill multi-ext" title="已合并 ${c.variants.length + 1} 个文件版本">📑 ${(c.allExts || [c.ext]).map((e) => `.${escapeHtml(e)}`).join(" + ")}</span>`
                  : `<span class="pill">.${escapeHtml(c.ext)}</span>`
              }
              ${tagHtml}
            </div>
            <div class="card-footer-meta">
              <span>${escapeHtml(c.mtimeText)}</span>
              <span>${formatSize(c.size)}</span>
            </div>
          </div>
        </article>`;
      })
      .join("");
  } else {
    container.className = "cards-list";
    container.innerHTML = cards
      .map((c) => {
        const sysColor = getSysColor(c.system);
        const sub = buildSubtitle(c);
        const initial = (c.displayName || "?").slice(0, 1).toUpperCase();
        const selected = state.selectedIds.has(c.id);
        const thumbHtml = c.coverUrl
          ? `<img src="${escapeHtml(c.coverUrl)}" alt="" loading="lazy" draggable="false" />`
          : escapeHtml(initial);
        const tagsText = (c.tags || []).map((t) => `#${t}`).join(" ");
        return `<div class="list-row${selected ? " selected" : ""}${c.starred ? " is-starred" : ""}" data-id="${escapeHtml(c.id)}" draggable="true" style="--sys-color:${sysColor}">
          <div class="list-thumb" data-action="select" title="点击勾选">${selected ? "✓" : thumbHtml}</div>
          <div class="list-title-col">
            <div class="list-title">${c.starred ? `<span class="pill" style="margin-right:6px;background:rgba(229,169,60,0.2);color:#e5a93c;border-color:rgba(229,169,60,0.45)">★ 置顶</span>` : ""}${c.ripped ? `<span class="pill st-dead" style="margin-right:6px">💀 已撕卡</span>` : ""}${escapeHtml(c.displayName)}</div>
            <div class="list-sub">${escapeHtml(sub)}</div>
          </div>
          <div><span class="pill sys">${escapeHtml(c.system)}</span></div>
          <div><span class="pill">.${escapeHtml(c.ext)}</span></div>
          <div class="list-sub">${escapeHtml(tagsText || KIND_LABELS[c.kind] || "")}</div>
          <div class="list-sub">${escapeHtml(c.mtimeText)}</div>
          <div class="list-actions">
            <button class="btn small ghost" data-action="star" title="收藏">${c.starred ? "★" : "☆"}</button>
            <button class="btn small primary" data-action="open">打开</button>
          </div>
        </div>`;
      })
      .join("");
  }

  // Bind card events (click, dblclick, contextmenu, drag)
  container.querySelectorAll("[data-id]").forEach((el) => {
    const cardId = el.dataset.id;

    el.addEventListener("click", (e) => {
      hideContextMenu();
      const actionBtn = e.target.closest("[data-action]");
      if (actionBtn) {
        e.stopPropagation();
        const act = actionBtn.dataset.action;
        if (act === "open") {
          handleOpenFile(cardId);
        } else if (act === "star") {
          handleToggleStar(cardId);
        } else if (act === "select") {
          toggleCardSelection(cardId, e.shiftKey);
        }
        return;
      }
      if (state.batchMode || e.ctrlKey || e.metaKey || e.shiftKey) {
        toggleCardSelection(cardId, e.shiftKey);
        return;
      }
      openDetailDialog(cardId);
    });

    el.addEventListener("dblclick", (e) => {
      if (e.target.closest("[data-action]") || state.batchMode) return;
      const cardObj = state.library.cards.find((c) => c.id === cardId);
      if (cardObj && cardObj.kind === "log") {
        openLogReader(cardId);
      } else {
        handleOpenFile(cardId);
      }
    });

    el.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      openContextMenu(e.clientX, e.clientY, cardId);
    });

    el.addEventListener("dragstart", (e) => {
      hideContextMenu();
      if (state.selectedIds.has(cardId) && state.selectedIds.size > 1) {
        state.dragIds = Array.from(state.selectedIds);
      } else {
        state.dragIds = [cardId];
      }
      el.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", state.dragIds.join("\n"));
    });

    el.addEventListener("dragend", () => {
      el.classList.remove("dragging");
      state.dragIds = [];
      document.querySelectorAll(".drop-target").forEach((n) => n.classList.remove("drop-target"));
    });
  });
}

function renderAll() {
  if (Array.isArray(state.library?.newlyUnlocked) && state.library.newlyUnlocked.length > 0) {
    const unlocked = state.library.newlyUnlocked.slice();
    state.library.newlyUnlocked = [];
    enqueueMcAchievements(unlocked);
  }
  renderSidebar();
  renderCards();
}

/* Context Menu */
function getContextActionIds() {
  if (state.contextTargetId && state.selectedIds.has(state.contextTargetId) && state.selectedIds.size > 1) {
    return Array.from(state.selectedIds);
  }
  return state.contextTargetId ? [state.contextTargetId] : [];
}

function openContextMenu(x, y, cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  if (!card) return;
  state.contextTargetId = cardId;

  const variantsBox = document.getElementById("detail-variants-box");
  if (variantsBox) {
    const vars = card.variants || [];
    if (vars.length === 0) {
      variantsBox.hidden = true;
      variantsBox.innerHTML = "";
    } else {
      variantsBox.hidden = false;
      variantsBox.innerHTML = `
        <div class="variants-title">📎 同卡多格式版本（共 ${vars.length + 1} 份文件，均保留在磁盘）</div>
        <div class="variant-row">
          <span class="variant-ext-pill">.${escapeHtml(card.ext)}</span>
          <span class="variant-name" title="${escapeHtml(card.fileName)}">${escapeHtml(card.fileName)}</span>
          <span class="dup-keep-badge">主卡</span>
          <button type="button" class="btn small ghost" data-var-open="${escapeHtml(card.id)}">打开</button>
        </div>
        ${vars
          .map(
            (v) => `<div class="variant-row">
              <span class="variant-ext-pill">.${escapeHtml(v.ext)}</span>
              <span class="variant-name" title="${escapeHtml(v.fileName)}">${escapeHtml(v.fileName)}</span>
              <button type="button" class="btn small ghost" data-var-open="${escapeHtml(v.id)}">打开</button>
              <button type="button" class="btn small ghost" data-var-primary="${escapeHtml(v.id)}">设为主卡</button>
              <button type="button" class="btn small ghost" data-var-unmerge="${escapeHtml(v.id)}">拆分</button>
            </div>`
          )
          .join("")}
      `;
      variantsBox.querySelectorAll("[data-var-open]").forEach((b) => {
        b.addEventListener("click", () => handleOpenFile(b.dataset.varOpen));
      });
      variantsBox.querySelectorAll("[data-var-primary]").forEach((b) => {
        b.addEventListener("click", async () => {
          const r = await api().set_primary_variant(card.id, b.dataset.varPrimary);
          if (r && r.ok) {
            state.library = r.library;
            renderAll();
            showToast("已切换主卡格式");
            openDetailDialog(r.newPrimaryId);
          } else {
            showToast((r && r.error) || "切换失败", true);
          }
        });
      });
      variantsBox.querySelectorAll("[data-var-unmerge]").forEach((b) => {
        b.addEventListener("click", async () => {
          const r = await api().unmerge_card(b.dataset.varUnmerge);
          if (r && r.ok) {
            state.library = r.library;
            renderAll();
            showToast("已拆分回独立卡片");
            openDetailDialog(card.id);
          } else {
            showToast((r && r.error) || "拆分失败", true);
          }
        });
      });
    }
  }

  const isChar = card.kind === "character";
  const isLog = card.kind === "log";
  const isCardBucket = card.source !== "rulebooks" && card.source !== "logs";

  const menu = document.getElementById("context-menu");
  document.getElementById("ctx-star-btn").textContent = card.starred ? "☆ 取消收藏" : "★ 收藏";
  document.getElementById("ctx-rip-btn").textContent = card.ripped ? "✨ 取消撕卡标记" : "💀 标记已撕卡";
  document.getElementById("ctx-rip-btn").hidden = !isChar;
  document.getElementById("ctx-export-btn").hidden = !isChar;
  document.getElementById("ctx-export-html-btn").hidden = !isLog;
  document.getElementById("ctx-kind-wrap").hidden = !isCardBucket;
  document.getElementById("ctx-edit-text-btn").hidden = !TEXT_EXTS.has(card.ext);
  document.getElementById("ctx-read-log-btn").hidden = !isLog;
  document.getElementById("ctx-copy-st-btn").hidden = !(card.parsed && card.parsed.stCommand);

  menu.hidden = false;
  const mw = menu.offsetWidth || 196;
  const mh = menu.offsetHeight || 280;
  const spaceRight = window.innerWidth - x - 10;
  const spaceLeft = x - 10;
  const left = spaceRight < mw && spaceLeft > spaceRight ? Math.max(8, x - mw) : Math.max(8, Math.min(x, window.innerWidth - mw - 10));

  const spaceBelow = window.innerHeight - y - 10;
  const spaceAbove = y - 10;
  const top = spaceBelow < mh && spaceAbove > spaceBelow ? Math.max(8, y - mh) : Math.max(8, Math.min(y, window.innerHeight - mh - 10));

  menu.style.left = `${left}px`;
  menu.style.top = `${top}px`;

  // Flip submenu horizontally and vertically based on remaining viewport space
  const flipLeft = left + mw + 210 > window.innerWidth;
  menu.querySelectorAll(".ctx-sub-wrap").forEach((w) => {
    w.classList.toggle("flip-left", flipLeft);
    const rect = w.getBoundingClientRect();
    const subBelow = window.innerHeight - rect.top - 10;
    const subAbove = rect.bottom - 10;
    w.classList.toggle("flip-up", subBelow < 220 && subAbove > subBelow);
  });
}

function hideContextMenu() {
  const menu = document.getElementById("context-menu");
  if (menu) menu.hidden = true;
}

/* Rename Dialog */
function openRenameDialog(cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  if (!card) return;
  state.renameTargetId = cardId;
  const dotIdx = card.fileName.lastIndexOf(".");
  const stem = dotIdx > 0 ? card.fileName.slice(0, dotIdx) : card.fileName;
  const ext = dotIdx > 0 ? card.fileName.slice(dotIdx) : "";
  const input = document.getElementById("rename-stem-input");
  input.value = stem;
  document.getElementById("rename-ext-badge").textContent = ext || "(无后缀)";
  document.getElementById("rename-dialog").showModal();
  input.focus();
  input.select();
}

/* API Actions */
function setTopLoading(active) {
  const bar = document.getElementById("top-loading-bar");
  if (bar) bar.hidden = !active;
}

function dismissBootLoader() {
  const boot = document.getElementById("app-boot-loader");
  if (boot && !boot.classList.contains("fade-out")) {
    boot.classList.add("fade-out");
    setTimeout(() => {
      boot.hidden = true;
    }, 360);
  }
}

const _mcAchQueue = [];
let _mcAchBusy = false;

function enqueueMcAchievements(items) {
  if (!Array.isArray(items) || !items.length) return;
  for (const it of items) _mcAchQueue.push(it);
  if (!_mcAchBusy) _drainMcAchQueue();
}

function _drainMcAchQueue() {
  const host = document.getElementById("mc-ach-host");
  if (!_mcAchQueue.length) {
    _mcAchBusy = false;
    if (host && typeof host.hidePopover === "function") {
      try {
        host.hidePopover();
      } catch {}
    }
    return;
  }
  _mcAchBusy = true;
  if (!host) {
    _mcAchQueue.length = 0;
    _mcAchBusy = false;
    return;
  }
  if (typeof host.showPopover === "function") {
    try {
      host.showPopover();
    } catch {}
  }
  const ach = _mcAchQueue.shift();
  const el = document.createElement("div");
  el.className = "mc-ach-banner";
  el.innerHTML = `
    <div class="mc-ach-icon">${escapeHtml(ach.icon || "🏆")}</div>
    <div class="mc-ach-body">
      <div class="mc-ach-kicker">成就解锁！</div>
      <div class="mc-ach-title">${escapeHtml(ach.title || "跑团新成就")}</div>
      ${ach.desc ? `<div class="mc-ach-desc">${escapeHtml(ach.desc)}</div>` : ""}
    </div>
  `;
  el.addEventListener("click", () => {
    if (typeof openAchievementsDialog === "function") openAchievementsDialog();
  });
  host.appendChild(el);
  requestAnimationFrame(() => el.classList.add("show"));
  setTimeout(() => {
    el.classList.remove("show");
    setTimeout(() => {
      el.remove();
      _drainMcAchQueue();
    }, 380);
  }, 4200);
}

async function loadLibrary(showNotice = false) {
  setTopLoading(true);
  try {
    const data = await api().get_library();
    state.library = data;
    try {
      state.dirSignature = await api().get_dir_signature();
    } catch {}
    if (data.error) {
      showToast(data.error, true);
    } else if (showNotice) {
      showToast(`已刷新，共 ${data.stats.total} 份人物卡 · ${data.stats.rulebook || 0} 本规则书`);
    }
    renderAll();
    if (window.TRPGPlugins && window.TRPGPlugins._emit) {
      window.TRPGPlugins._emit("library:loaded", state.library);
    }
  } catch (err) {
    showToast(`读取目录失败：${err}`, true);
  } finally {
    setTopLoading(false);
    dismissBootLoader();
  }
}

async function copyStCommand(cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  const cmd = card?.parsed?.stCommand;
  if (!cmd) {
    showToast("该人物卡没有可复制的 .st 指令", true);
    return;
  }
  try {
    await navigator.clipboard.writeText(cmd);
    showToast("已复制 .st 骰娘导入指令到剪贴板");
  } catch {
    const ta = document.createElement("textarea");
    ta.value = cmd;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast("已复制 .st 骰娘导入指令到剪贴板");
  }
}

async function checkDirChanges() {
  const cfg = state.library.config || {};
  if (cfg.autoWatch === false) return;
  if (!api() || document.hidden || document.querySelector("dialog[open]")) return;
  try {
    const sig = await api().get_dir_signature();
    if (sig && state.dirSignature && sig !== state.dirSignature) {
      state.dirSignature = sig;
      const data = await api().get_library();
      state.library = data;
      renderAll();
      showToast("检测到文件夹变动，已自动刷新");
    }
  } catch {}
}

async function handleOpenFile(cardId) {
  const res = await api().open_file(cardId);
  if (!res.ok) showToast(res.error || "打开失败", true);
}

async function handleToggleStar(cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  if (!card) return;
  const res = await api().update_card(cardId, { starred: !card.starred });
  if (res.ok) {
    state.library = res.library;
    renderAll();
  }
}

async function handleToggleRip(cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  if (!card) return;
  const next = !card.ripped;
  const res = await api().update_card(cardId, { ripped: next });
  if (res.ok) {
    state.library = res.library;
    renderAll();
    showToast(next ? "已标记为已撕卡" : "已取消撕卡标记");
  }
}

let activePreviewFile = "";

async function openPngPreviewModal(title, fetchResPromise) {
  showToast("正在渲染预览图…");
  const res = await fetchResPromise;
  if (!res || !res.ok || !res.dataUrl) {
    showToast((res && res.error) || "生成预览失败", true);
    return;
  }
  activePreviewFile = res.previewFile || "";
  const dlg = document.getElementById("png-preview-dialog");
  const titleEl = document.getElementById("png-preview-title");
  const metaEl = document.getElementById("png-preview-meta");
  const stageEl = document.getElementById("png-preview-stage");
  const imgEl = document.getElementById("png-preview-img");
  if (titleEl) titleEl.textContent = title;
  if (metaEl) {
    const dim = res.width && res.height ? `${res.width} × ${res.height} px` : "";
    const kb = res.sizeKB ? `${res.sizeKB} KB` : "";
    metaEl.textContent = [res.suggestedName, dim, kb].filter(Boolean).join(" · ");
  }
  if (stageEl) stageEl.classList.remove("zoomed");
  if (imgEl) imgEl.src = res.dataUrl;
  if (dlg && !dlg.open) dlg.showModal();
}

async function handleExportPng(cardId) {
  if (typeof api().preview_card_png === "function") {
    await openPngPreviewModal("🖼️ 分享卡导出预览", api().preview_card_png(cardId));
    return;
  }
  showToast("正在生成分享卡 PNG…");
  const res = await api().export_card_png(cardId);
  if (res.ok) {
    showToast(`已导出：${res.fileName}`);
  } else {
    showToast(res.error || "导出失败", true);
  }
}

/* Detail Dialog */
function openDetailDialog(cardId) {
  const card = state.library.cards.find((c) => c.id === cardId);
  if (!card) return;
  state.activeCardId = cardId;

  document.getElementById("detail-title").textContent = card.displayName;
  document.getElementById("detail-filename").textContent = card.fileName;

  const img = document.getElementById("detail-cover-img");
  const ph = document.getElementById("detail-cover-placeholder");
  if (card.coverUrl) {
    img.src = card.coverUrl;
    img.hidden = false;
    ph.hidden = true;
  } else {
    img.hidden = true;
    ph.hidden = false;
    document.getElementById("detail-cover-sys").textContent = card.system;
  }

  const variantsBox = document.getElementById("detail-variants-box");
  if (variantsBox) {
    const vars = card.variants || [];
    if (vars.length === 0) {
      variantsBox.hidden = true;
      variantsBox.innerHTML = "";
    } else {
      variantsBox.hidden = false;
      variantsBox.innerHTML = `
        <div class="variants-title">📎 同卡多格式版本（共 ${vars.length + 1} 份文件，均保留在磁盘）</div>
        <div class="variant-row">
          <span class="variant-ext-pill">.${escapeHtml(card.ext)}</span>
          <span class="variant-name" title="${escapeHtml(card.fileName)}">${escapeHtml(card.fileName)}</span>
          <span class="dup-keep-badge">主卡</span>
          <button type="button" class="btn small ghost" data-var-open="${escapeHtml(card.id)}">打开</button>
        </div>
        ${vars
          .map(
            (v) => `<div class="variant-row">
              <span class="variant-ext-pill">.${escapeHtml(v.ext)}</span>
              <span class="variant-name" title="${escapeHtml(v.fileName)}">${escapeHtml(v.fileName)}</span>
              <button type="button" class="btn small ghost" data-var-open="${escapeHtml(v.id)}">打开</button>
              <button type="button" class="btn small ghost" data-var-primary="${escapeHtml(v.id)}">设为主卡</button>
              <button type="button" class="btn small ghost" data-var-unmerge="${escapeHtml(v.id)}">拆分</button>
            </div>`
          )
          .join("")}
      `;
      variantsBox.querySelectorAll("[data-var-open]").forEach((b) => {
        b.addEventListener("click", () => handleOpenFile(b.dataset.varOpen));
      });
      variantsBox.querySelectorAll("[data-var-primary]").forEach((b) => {
        b.addEventListener("click", async () => {
          const r = await api().set_primary_variant(card.id, b.dataset.varPrimary);
          if (r && r.ok) {
            state.library = r.library;
            renderAll();
            showToast("已切换主卡格式");
            openDetailDialog(r.newPrimaryId);
          } else {
            showToast((r && r.error) || "切换失败", true);
          }
        });
      });
      variantsBox.querySelectorAll("[data-var-unmerge]").forEach((b) => {
        b.addEventListener("click", async () => {
          const r = await api().unmerge_card(b.dataset.varUnmerge);
          if (r && r.ok) {
            state.library = r.library;
            renderAll();
            showToast("已拆分回独立卡片");
            openDetailDialog(card.id);
          } else {
            showToast((r && r.error) || "拆分失败", true);
          }
        });
      });
    }
  }

  const isChar = card.kind === "character";
  const isLog = card.kind === "log";
  const isRulebook = card.kind === "rulebook";
  const isModule = card.kind === "module";
  const isCardBucket = !isLog && !isRulebook && !isModule;

  document.getElementById("detail-file-meta").innerHTML = `
    <div>格式：.${escapeHtml(card.ext)} · ${formatSize(card.size)}</div>
    <div>修改：${escapeHtml(card.mtimeText)}</div>
  `;
  document.getElementById("btn-detail-edit-text").hidden = !TEXT_EXTS.has(card.ext);
  document.getElementById("btn-detail-read-log").hidden = !isLog;
  document.getElementById("btn-detail-export-html").hidden = !isLog;
  document.getElementById("btn-detail-export").hidden = !isChar;

  // Toggle open-button emphasis: Log makes "染色阅读" primary, others make "打开原文件" primary
  document.getElementById("btn-detail-open").className = isLog ? "btn ghost full" : "btn primary full";

  // Hide embedded-image picker when file cannot contain embedded office media
  const canEmb = card.ext === "xlsx" || card.ext === "docx";
  document.getElementById("btn-emb-cover").hidden = !canEmb;
  document.getElementById("btn-emb-cover").disabled = !canEmb;

  // Type-specific form sections (no irrelevant fields on Log / Rulebook / Module / Template)
  document.getElementById("field-edit-kind").hidden = !isCardBucket;
  document.getElementById("field-edit-ripped").hidden = !isChar;
  document.getElementById("field-edit-history").hidden = !isChar;
  const modField = document.getElementById("field-edit-module");
  if (modField) {
    modField.hidden = !isModule;
    if (isModule) {
      document.getElementById("edit-mod-status").value = card.playStatus || "unplayed";
      document.getElementById("edit-mod-rating").value = String(card.rating || 0);
      document.getElementById("edit-mod-players").value = card.players || "";
      document.getElementById("edit-mod-duration").value = card.duration || "";
      document.getElementById("edit-mod-era").value = card.era || "";
    }
  }
  document.getElementById("label-edit-starred").textContent =
    card.kind === "template" ? "设为常用置顶模板" : isRulebook ? "收藏为常用规则书" : isLog ? "收藏这篇跑团 Log" : isModule ? "收藏这个跑团模组" : "收藏为常用角色";

  // Parsed preview (COC stats / docx info)
  const parsedBox = document.getElementById("detail-parsed-box");
  const p = card.parsed || {};
  const metaParts = [];
  if (p.name) metaParts.push(`姓名：${p.name}`);
  if (p.role) metaParts.push(`身份：${p.role}`);
  if (p.occupation) metaParts.push(`职业：${p.occupation}`);
  if (p.era) metaParts.push(`时代：${p.era}`);
  if (p.age) metaParts.push(`年龄：${p.age}`);
  if (p.gender) metaParts.push(`性别：${p.gender}`);
  if (p.alignment) metaParts.push(`阵营：${p.alignment}`);
  if (p.className) metaParts.push(`职阶：${p.className}`);
  if (p.logTitle) metaParts.push(`识别模组：${p.logTitle}`);
  if (p.logDate) metaParts.push(`日期：${p.logDate}`);
  if (p.entryCount) metaParts.push(`发言：${p.entryCount} 条`);
  if (p.charCount) metaParts.push(`字数：${Number(p.charCount).toLocaleString()}`);

  const statEntries = Object.entries(p.stats || {});
  const vitalEntries = Object.entries(p.vitals || {});
  const speakerEntries = Array.isArray(p.topSpeakers) ? p.topSpeakers : [];

  if (metaParts.length > 0 || statEntries.length > 0 || speakerEntries.length > 0) {
    const stBtn = p.stCommand
      ? `<button type="button" class="btn small primary" id="btn-copy-st-detail">📋 复制 .st 指令</button>`
      : "";
    const boxHeading = isLog ? "自动识别的跑团 Log 摘要" : "自动读取的档案信息";
    let html = `<div class="parsed-head-row"><div class="parsed-title">${boxHeading}</div>${stBtn}</div>`;
    if (metaParts.length > 0) {
      html += `<div class="parsed-meta-line">${escapeHtml(metaParts.join("  ·  "))}</div>`;
    }
    if (statEntries.length > 0 || vitalEntries.length > 0) {
      const cells = [...vitalEntries, ...statEntries]
        .map(([k, v]) => `<div class="stat-cell"><span class="stat-k">${escapeHtml(k)}</span><span class="stat-v">${escapeHtml(v)}</span></div>`)
        .join("");
      html += `<div class="stats-grid">${cells}</div>`;
    }
    if (Array.isArray(p.topSkills) && p.topSkills.length > 0) {
      const pills = p.topSkills
        .map(
          (sk) =>
            `<button type="button" class="skill-pill clickable" data-skill-roll="${escapeHtml(sk.name)}" data-skill-val="${escapeHtml(sk.value)}" title="点击模拟 COC 检定">${escapeHtml(sk.name)} ${escapeHtml(sk.value)}</button>`
        )
        .join("");
      html += `<div class="skills-row">${pills}</div>`;
    }
    if (speakerEntries.length > 0) {
      const pills = speakerEntries
        .map((sp) => `<span class="skill-pill">${escapeHtml(sp)}</span>`)
        .join("");
      html += `<div class="skills-row">${pills}</div>`;
    }
    parsedBox.innerHTML = html;
    parsedBox.hidden = false;
    parsedBox.querySelectorAll("[data-skill-roll]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sName = btn.dataset.skillRoll;
        const sVal = parseInt(btn.dataset.skillVal, 10);
        if (!Number.isNaN(sVal)) rollCocSkillCheck(sName, sVal);
      });
    });
    const copyBtn = document.getElementById("btn-copy-st-detail");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => copyStCommand(cardId));
    }
  } else {
    parsedBox.hidden = true;
  }

  const coverBox = document.getElementById("detail-cover-box");
  coverBox.classList.toggle("ripped", Boolean(card.ripped));
  document.getElementById("detail-ripped-ribbon").hidden = !card.ripped;

  document.getElementById("edit-name").value = card.displayName || "";
  document.getElementById("edit-kind").value = card.kind || "character";
  populateSystemSelect(document.getElementById("edit-system"), card.system || "", false);
  document.getElementById("edit-ripped").checked = Boolean(card.ripped);
  document.getElementById("edit-starred").checked = Boolean(card.starred);
  renderDetailTagEditor(card.kind || "character", card.tags || [], card.system || "");
  document.getElementById("edit-note").value = card.note || "";

  state.draftHistory = (card.history || []).map((h) => ({ ...h }));
  renderDraftHistory();
  document.getElementById("hist-module-input").value = "";
  document.getElementById("hist-date-input").value = "";
  document.getElementById("hist-summary-input").value = "";
  const logSel = document.getElementById("hist-log-select");
  const matchedLogs = card.kind === "character" ? findMatchedLogsForCard(card) : [];
  const matchedIdSet = new Set(matchedLogs.map((m) => m.log.id));
  if (logSel) {
    const logs = (state.library.cards || []).filter((c) => c.kind === "log");
    const sortedLogs = [
      ...logs.filter((l) => matchedIdSet.has(l.id)),
      ...logs.filter((l) => !matchedIdSet.has(l.id)),
    ];
    logSel.innerHTML =
      `<option value="">不关联 Log</option>` +
      sortedLogs
        .map((l) => {
          const prefix = matchedIdSet.has(l.id) ? "⭐ 出场 · " : "📜 ";
          return `<option value="${escapeHtml(l.id)}">${prefix}${escapeHtml(l.displayName || l.fileName)}</option>`;
        })
        .join("");
    logSel.value = "";
  }
  renderAutoMatchedLogs(card, matchedLogs);
  renderPluginCardActions(card);

  document.getElementById("detail-dialog").showModal();
  if (window.TRPGPlugins && window.TRPGPlugins._emit) {
    window.TRPGPlugins._emit("card:opened", card);
  }
}

const DICE_SPEAKER_RE = /(骰|公骰|三号机|二号机|一号机|bot|dice|海豹|kp|gm|旁白|系统)/i;

function _normMatchName(s) {
  return String(s || "")
    .trim()
    .replace(/^[<\[\(（【]+|[>\]\)）】]+$/g, "")
    .replace(/[（(【\[][^）)】\]]*[）)】\]]/g, "")
    .replace(/^\s*(coc|dnd|红心杯|空想杯|胜率杯|无限)[—\-_\s]+/i, "")
    .trim()
    .toLowerCase();
}

function _splitNameTokens(normStr) {
  return normStr.split(/[·・.\s\-_/]+/).filter((t) => t.length >= 2);
}

function _extractCardFullNames(card) {
  const stopWords = new Set(["角色卡", "人物卡", "空白卡", "白卡", "模板", "调查员", "未命名", "副本"]);
  const out = [];
  for (const raw of [card?.parsed?.name, card?.displayName]) {
    const n = _normMatchName(raw);
    if (n.length >= 2 && !stopWords.has(n) && !out.includes(n)) {
      out.push(n);
    }
  }
  return out;
}

function findMatchedLogsForCard(card) {
  const fullNames = _extractCardFullNames(card);
  if (!fullNames.length) return [];
  const logs = (state.library.cards || []).filter((c) => c.kind === "log");
  const matched = [];
  for (const lg of logs) {
    const p = lg.parsed || {};
    const speakers = Array.isArray(p.allSpeakers) && p.allSpeakers.length ? p.allSpeakers : p.topSpeakers || [];
    let hitSpeaker = "";
    for (const sp of speakers) {
      const rawSp = String(sp || "").trim();
      if (!rawSp || DICE_SPEAKER_RE.test(rawSp)) continue;
      const sn = _normMatchName(rawSp);
      if (sn.length < 2) continue;
      const st = _splitNameTokens(sn);
      let ok = false;
      for (const fn of fullNames) {
        const ft = _splitNameTokens(fn);
        if (sn === fn) {
          ok = true;
          break;
        }
        if (ft.length === 1 && st.includes(fn)) {
          ok = true;
          break;
        }
        if (st.length === 1 && ft.includes(sn)) {
          ok = true;
          break;
        }
      }
      if (ok) {
        hitSpeaker = rawSp;
        break;
      }
    }
    if (hitSpeaker) {
      matched.push({ log: lg, matchedBy: hitSpeaker });
    }
  }
  return matched;
}

function renderAutoMatchedLogs(card, matchedLogs = null) {
  const box = document.getElementById("auto-matched-logs");
  if (!box) return;
  if (!card || card.kind !== "character") {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  const list = matchedLogs || findMatchedLogsForCard(card);
  if (!list.length) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  const linkedIds = new Set((state.draftHistory || []).map((h) => h.logId).filter(Boolean));
  box.hidden = false;
  box.innerHTML = `
    <div class="auto-logs-title">🔍 按角色名自动匹配到 ${list.length} 篇出场 Log（点击直接阅读）</div>
    <div class="auto-logs-list">
      ${list
        .map(({ log, matchedBy }) => {
          const title = log.displayName || log.fileName;
          const isLinked = linkedIds.has(log.id);
          return `<span class="auto-log-chip" title="匹配发言人：${escapeHtml(matchedBy)}">
            <button type="button" class="auto-log-open" data-auto-open-log="${escapeHtml(log.id)}">📜 ${escapeHtml(title)}</button>
            ${
              isLinked
                ? `<span class="auto-log-added">✓ 已关联</span>`
                : `<button type="button" class="auto-log-add" data-auto-add-log="${escapeHtml(log.id)}">＋ 收入履历</button>`
            }
          </span>`;
        })
        .join("")}
    </div>
  `;
  box.querySelectorAll("[data-auto-open-log]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lid = btn.dataset.autoOpenLog;
      const detailDlg = document.getElementById("detail-dialog");
      if (detailDlg && detailDlg.open) detailDlg.close();
      openLogReader(lid);
    });
  });
  box.querySelectorAll("[data-auto-add-log]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lid = btn.dataset.autoAddLog;
      const lg = (state.library.cards || []).find((c) => c.id === lid);
      if (!lg) return;
      const mod = lg.displayName || lg.fileName;
      const dt = (lg.parsed && lg.parsed.logDate) ? String(lg.parsed.logDate).slice(0, 7) : "";
      state.draftHistory.unshift({ module: mod, date: dt, summary: "", logId: lid });
      renderDraftHistory();
      renderAutoMatchedLogs(card, list);
      showToast(`已将《${mod}》收入履历（记得点下方保存修改）`);
    });
  });
}

function renderDraftHistory() {
  const host = document.getElementById("edit-history-list");
  if (!state.draftHistory.length) {
    host.innerHTML = `<div class="mono-sub">暂无跑团履历，可在下方添加跑过的模组</div>`;
    return;
  }
  host.innerHTML = state.draftHistory
    .map(
      (h, idx) => `<div class="history-item">
        <div class="history-item-main">
          <span class="history-mod">${escapeHtml(h.module)}</span>
          ${h.date ? `<span class="history-date">${escapeHtml(h.date)}</span>` : ""}
          ${h.summary ? `<span class="history-sum">· ${escapeHtml(h.summary)}</span>` : ""}
          ${h.logId ? `<button type="button" class="history-log-link" data-open-hist-log="${escapeHtml(h.logId)}">📜 阅读 Log</button>` : ""}
        </div>
        <button type="button" class="icon-mini-btn" data-del-hist="${idx}" title="删除这条记录">✕</button>
      </div>`
    )
    .join("");
  host.querySelectorAll("[data-del-hist]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const i = Number(btn.dataset.delHist);
      state.draftHistory.splice(i, 1);
      renderDraftHistory();
    });
  });
  host.querySelectorAll("[data-open-hist-log]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lid = btn.dataset.openHistLog;
      const detailDlg = document.getElementById("detail-dialog");
      if (detailDlg && detailDlg.open) detailDlg.close();
      openLogReader(lid);
    });
  });
}

/* Create From Template Dialog */
function renderTemplateOptions(query = "") {
  const select = document.getElementById("tpl-select");
  const q = query.trim().toLowerCase();
  const templates = state.library.cards
    .filter((c) => c.kind === "template")
    .filter((c) => !q || c.fileName.toLowerCase().includes(q) || c.system.toLowerCase().includes(q))
    .sort((a, b) => Number(b.starred) - Number(a.starred) || a.fileName.localeCompare(b.fileName, "zh-CN"));

  select.innerHTML = templates
    .map(
      (t) => `<option value="${escapeHtml(t.id)}" data-system="${escapeHtml(t.system)}" data-ext="${escapeHtml(t.ext)}">${t.starred ? "★ " : ""}[${escapeHtml(t.system)}] ${escapeHtml(t.fileName)}</option>`
    )
    .join("");

  if (templates.length > 0) {
    select.selectedIndex = 0;
    syncNewCardPrefix();
  } else {
    updateNewFilenamePreview();
  }
}

function syncNewCardPrefix() {
  const select = document.getElementById("tpl-select");
  const opt = select.selectedOptions[0];
  if (opt && opt.dataset.system) {
    const sysInput = document.getElementById("new-system");
    if (!sysInput.dataset.touched) {
      sysInput.value = opt.dataset.system === "其他规则" ? "" : opt.dataset.system;
    }
  }
  updateNewFilenamePreview();
}

function updateNewFilenamePreview() {
  const select = document.getElementById("tpl-select");
  const opt = select.selectedOptions[0];
  const ext = opt ? `.${opt.dataset.ext}` : "";
  const sys = document.getElementById("new-system").value.trim();
  const name = document.getElementById("new-char-name").value.trim() || "角色名";
  const stem = sys ? `${sys}——${name}` : name;
  document.getElementById("new-filename-preview").textContent = opt ? `${stem}${ext}` : "请先选择模板";
}

function switchAddTab(tabName) {
  document.querySelectorAll("[data-add-tab]").forEach((btn) => {
    const active = btn.dataset.addTab === tabName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll("[data-add-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.addPanel !== tabName;
  });
}

function openNewCardDialog(initialTab = "template") {
  document.getElementById("tpl-search").value = "";
  const sysInput = document.getElementById("new-system");
  delete sysInput.dataset.touched;
  sysInput.value = "";
  document.getElementById("new-char-name").value = "";
  document.getElementById("new-text-name").value = "";
  document.getElementById("new-text-content").value = "";
  document.getElementById("new-log-title").value = "";
  document.getElementById("new-log-system").value = "";
  document.getElementById("new-log-content").value = "";
  renderTemplateOptions("");
  switchAddTab(initialTab);
  document.getElementById("new-card-dialog").showModal();
}

/* Colored Log Reader */
async function openLogReader(cardId) {
  state.logReaderTargetId = cardId;
  state.logFilterSpeaker = null;
  document.getElementById("log-search-input").value = "";
  document.getElementById("log-hide-ooc").checked = false;
  document.getElementById("log-hide-dice").checked = false;
  document.getElementById("log-reader-title").textContent = "📜 正在解析跑团 Log…";
  document.getElementById("log-reader-meta").textContent = "";
  document.getElementById("log-speakers-bar").innerHTML = "";
  document.getElementById("log-entries-scroll").innerHTML = `<div class="mono-sub">加载中…</div>`;
  document.getElementById("log-reader-dialog").showModal();

  const res = await api().read_log_colored(cardId);
  if (!res.ok) {
    document.getElementById("log-reader-title").textContent = "解析失败";
    document.getElementById("log-entries-scroll").innerHTML = `<div class="mono-sub">${escapeHtml(res.error || "无法读取")}</div>`;
    return;
  }
  state.logReaderData = res;
  const card = state.library.cards.find((c) => c.id === cardId);
  const shownTitle = (card && card.displayName) || res.detectedTitle || res.title;
  document.getElementById("log-reader-title").textContent = `📜 ${shownTitle}`;
  document.getElementById("log-reader-meta").textContent =
    `${res.fileName} · 共 ${res.totalEntries} 条发言 · ${res.speakers.length} 位角色 · ${res.charCount.toLocaleString()} 字${res.truncated ? "（已截取前 5000 条）" : ""}`;
  document.getElementById("btn-log-edit-raw").hidden = !(card && TEXT_EXTS.has(card.ext));

  renderLogSpeakers();
  renderLogEntries();
}

function renderLogSpeakers() {
  const data = state.logReaderData;
  const bar = document.getElementById("log-speakers-bar");
  if (!data || !data.speakers || data.speakers.length === 0) {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  const allBtn = `<button type="button" class="spk-chip${!state.logFilterSpeaker ? " active" : ""}" data-spk="">全部角色</button>`;
  const items = data.speakers
    .slice(0, 24)
    .map(
      (s) => `<button type="button" class="spk-chip${state.logFilterSpeaker === s.name ? " active" : ""}" data-spk="${escapeHtml(s.name)}">
        <span class="spk-dot" style="background:${s.color}"></span>${escapeHtml(s.name)} (${s.count})
      </button>`
    )
    .join("");
  bar.innerHTML = allBtn + items;
  bar.querySelectorAll(".spk-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.logFilterSpeaker = btn.dataset.spk || null;
      renderLogSpeakers();
      renderLogEntries();
    });
  });
}

function renderLogEntries() {
  const data = state.logReaderData;
  const host = document.getElementById("log-entries-scroll");
  if (!data) return;
  const q = document.getElementById("log-search-input").value.trim().toLowerCase();
  const hideOoc = document.getElementById("log-hide-ooc").checked;
  const hideDice = document.getElementById("log-hide-dice").checked;

  const filtered = (data.entries || []).filter((e) => {
    if (hideOoc && e.isOoc) return false;
    if (hideDice && e.isDice) return false;
    if (state.logFilterSpeaker && e.speaker !== state.logFilterSpeaker) return false;
    if (q && !(e.text.toLowerCase().includes(q) || (e.speaker || "").toLowerCase().includes(q))) return false;
    return true;
  });

  if (filtered.length === 0) {
    host.innerHTML = `<div class="mono-sub">当前筛选条件下没有匹配的发言记录</div>`;
    return;
  }
  host.innerHTML = filtered
    .map((e) => {
      const cls = `log-entry${e.isOoc ? " ooc" : ""}${e.isDice ? " dice" : ""}`;
      const head = e.speaker
        ? `<div class="log-entry-head"><span class="log-entry-spk">${escapeHtml(e.speaker)}</span><span class="log-entry-ts">${escapeHtml(e.time || "")}</span></div>`
        : "";
      return `<div class="${cls}" style="--spk-color:${e.color}">${head}<div class="log-entry-body">${escapeHtml(e.text)}</div></div>`;
    })
    .join("");
}

/* Text Editor Dialog */
async function openTextEditor(cardId) {
  const res = await api().read_text_file(cardId);
  if (!res.ok) {
    showToast(res.error || "读取文本失败", true);
    return;
  }
  state.textEditTargetId = cardId;
  document.getElementById("text-editor-filename").textContent = res.fileName;
  document.getElementById("text-editor-area").value = res.content || "";
  document.getElementById("text-editor-dialog").showModal();
}

/* Duplicate & Confirm Delete */
async function handleDuplicateFile(cardId) {
  const res = await api().duplicate_file(cardId);
  if (res.ok) {
    state.library = res.library;
    renderAll();
    showToast(`已复制副本「${res.newId}」`);
  } else {
    showToast(res.error || "复制失败", true);
  }
}

function askDeleteFiles(ids) {
  if (!ids || ids.length === 0) return;
  state.pendingDeleteIds = ids.slice();
  const msg =
    ids.length === 1
      ? `确定将「${ids[0]}」移入回收站吗？`
      : `确定将选中的 ${ids.length} 个文件移入回收站吗？`;
  document.getElementById("confirm-del-msg").textContent = msg;
  document.getElementById("confirm-delete-dialog").showModal();
}

/* Art Gallery Picker */
async function loadArtGallery(query = "") {
  const grid = document.getElementById("art-grid");
  grid.innerHTML = `<div class="mono-sub">加载图片中…</div>`;
  const res = await api().list_art_images(query);
  if (!res.ok) {
    grid.innerHTML = `<div class="mono-sub">${escapeHtml(res.error || "图库不可用")}</div>`;
    return;
  }
  document.getElementById("art-gallery-sub").textContent = `目录：${res.artDir}（显示 ${res.items.length} 张，点击即设为封面）`;
  if (res.items.length === 0) {
    grid.innerHTML = `<div class="mono-sub">没有找到匹配的图片</div>`;
    return;
  }
  grid.innerHTML = res.items
    .map(
      (it) => `<button type="button" class="art-item" data-art-rel="${escapeHtml(it.rel)}" title="${escapeHtml(it.rel)}">
        <img src="${escapeHtml(it.url)}" alt="${escapeHtml(it.name)}" loading="lazy" />
        <div class="art-item-name">${escapeHtml(it.name)}</div>
      </button>`
    )
    .join("");
  grid.querySelectorAll(".art-item").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const rel = btn.dataset.artRel;
      if (!state.artTargetCardId) return;
      const r = await api().set_art_cover(state.artTargetCardId, rel);
      if (r.ok) {
        state.library = r.library;
        document.getElementById("art-gallery-dialog").close();
        renderAll();
        const detailDlg = document.getElementById("detail-dialog");
        if (detailDlg.open && state.activeCardId === state.artTargetCardId) {
          openDetailDialog(state.artTargetCardId);
        }
        showToast("已应用图库封面");
      } else {
        showToast(r.error || "应用封面失败", true);
      }
    });
  });
}

function openArtGallery(cardId) {
  state.artTargetCardId = cardId;
  document.getElementById("art-gallery-title").textContent = "从「跑团用图」选择封面";
  const searchRow = document.getElementById("art-search-input").closest(".form-row");
  if (searchRow) searchRow.hidden = false;
  document.getElementById("art-search-input").value = "";
  document.getElementById("art-gallery-dialog").showModal();
  loadArtGallery("");
}

async function openEmbeddedGallery(cardId) {
  state.artTargetCardId = cardId;
  document.getElementById("art-gallery-title").textContent = "从人物卡内嵌图片中选择封面";
  const searchRow = document.getElementById("art-search-input").closest(".form-row");
  if (searchRow) searchRow.hidden = true;
  const grid = document.getElementById("art-grid");
  grid.innerHTML = `<div class="mono-sub">正在读取文件内嵌图片…</div>`;
  document.getElementById("art-gallery-sub").textContent = "正在解析…";
  document.getElementById("art-gallery-dialog").showModal();

  const res = await api().list_embedded_images(cardId);
  if (!res.ok) {
    document.getElementById("art-gallery-sub").textContent = res.error || "读取失败";
    grid.innerHTML = `<div class="mono-sub">${escapeHtml(res.error || "读取失败")}</div>`;
    return;
  }
  document.getElementById("art-gallery-sub").textContent = `${res.fileName} · 共找到 ${res.items.length} 张内嵌图片，点击即可设为封面`;
  if (res.items.length === 0) {
    grid.innerHTML = `<div class="mono-sub">这份人物卡里没有内嵌图片，可以试试「图库选图」或「本地选图」</div>`;
    return;
  }
  grid.innerHTML = res.items
    .map(
      (it) => `<button type="button" class="art-item" data-emb-path="${escapeHtml(it.mediaPath)}" title="${escapeHtml(it.name)} (${it.width}×${it.height})">
        <img src="${escapeHtml(it.url)}" alt="${escapeHtml(it.name)}" loading="lazy" />
        <div class="art-item-name">${escapeHtml(it.name)} · ${it.width}×${it.height}</div>
      </button>`
    )
    .join("");
  grid.querySelectorAll(".art-item").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const mpath = btn.dataset.embPath;
      if (!state.artTargetCardId) return;
      const r = await api().set_embedded_cover(state.artTargetCardId, mpath);
      if (r.ok) {
        state.library = r.library;
        document.getElementById("art-gallery-dialog").close();
        renderAll();
        const detailDlg = document.getElementById("detail-dialog");
        if (detailDlg.open && state.activeCardId === state.artTargetCardId) {
          openDetailDialog(state.artTargetCardId);
        }
        showToast("已应用卡内图片作为封面");
      } else {
        showToast(r.error || "应用封面失败", true);
      }
    });
  });
}

/* Stats Overview Dialog */
function openStatsDialog() {
  const cards = state.library.cards || [];
  const s = state.library.stats || {};
  const charCards = cards.filter((c) => c.kind === "character");

  // System distribution for character cards
  const sysMap = {};
  charCards.forEach((c) => {
    sysMap[c.system] = (sysMap[c.system] || 0) + 1;
  });
  const sysRows = Object.entries(sysMap).sort((a, b) => b[1] - a[1]);
  const maxSys = sysRows[0]?.[1] || 1;

  // COC average stats & occupations
  const cocCards = charCards.filter((c) => c.parsed && c.parsed.stats);
  const statSums = {};
  const statCounts = {};
  const occMap = {};
  cocCards.forEach((c) => {
    Object.entries(c.parsed.stats).forEach(([k, v]) => {
      statSums[k] = (statSums[k] || 0) + Number(v);
      statCounts[k] = (statCounts[k] || 0) + 1;
    });
    if (c.parsed.occupation) {
      occMap[c.parsed.occupation] = (occMap[c.parsed.occupation] || 0) + 1;
    }
  });
  const avgStats = ["STR", "CON", "SIZ", "DEX", "APP", "INT", "POW", "EDU", "LUCK"]
    .filter((k) => statCounts[k])
    .map((k) => [k, Math.round(statSums[k] / statCounts[k])]);
  const topOccs = Object.entries(occMap).sort((a, b) => b[1] - a[1]).slice(0, 6);

  const body = document.getElementById("stats-modal-body");
  body.innerHTML = `
    <div class="kpi-row">
      <div class="kpi-card"><div class="kpi-val">${s.character ?? 0}</div><div class="kpi-label">角色卡</div></div>
      <div class="kpi-card"><div class="kpi-val">${s.template ?? 0}</div><div class="kpi-label">空白模板</div></div>
      <div class="kpi-card"><div class="kpi-val">${s.starred ?? 0}</div><div class="kpi-label">已收藏</div></div>
      <div class="kpi-card"><div class="kpi-val">${(state.library.systems || []).length}</div><div class="kpi-label">规则分类</div></div>
    </div>

    <div class="stats-section">
      <h3>角色卡 · 按规则分布（共 ${charCards.length} 张）</h3>
      <div class="bar-list">
        ${sysRows
          .map(
            ([name, cnt]) => `<div class="bar-row">
              <span>${escapeHtml(name)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${Math.round((cnt / maxSys) * 100)}%;background:${getSysColor(name)}"></div></div>
              <span style="text-align:right">${cnt} 张</span>
            </div>`
          )
          .join("")}
      </div>
    </div>

    ${
      avgStats.length > 0
        ? `<div class="stats-section">
            <h3>COC 调查员平均属性（样本 ${cocCards.length} 张）</h3>
            <div class="stats-grid">
              ${avgStats
                .map(([k, v]) => `<div class="stat-cell"><span class="stat-k">${k}</span><span class="stat-v">${v}</span></div>`)
                .join("")}
            </div>
          </div>`
        : ""
    }

    ${
      topOccs.length > 0
        ? `<div class="stats-section">
            <h3>COC 常用职业 Top ${topOccs.length}</h3>
            <div class="skills-row">
              ${topOccs.map(([o, n]) => `<span class="skill-pill">${escapeHtml(o)} ×${n}</span>`).join("")}
            </div>
          </div>`
        : ""
    }
  `;
  document.getElementById("stats-dialog").showModal();
}

/* Achievements Dialog */
function openAchievementsDialog() {
  const list = state.library.achievements || [];
  const unlockedCount = list.filter((a) => a.unlocked).length;
  document.getElementById("ach-summary").textContent = `已解锁 ${unlockedCount} / ${list.length} 项成就（金色为已达成）`;
  const body = document.getElementById("ach-body");
  if (list.length === 0) {
    body.innerHTML = `<div class="mono-sub">成就系统已关闭，可在设置 → 外观与维护中开启。</div>`;
  } else {
    body.innerHTML = list
      .map((a) => {
        const pct = Math.min(100, Math.round((a.current / Math.max(1, a.target)) * 100));
        return `<div class="ach-card${a.unlocked ? " unlocked" : ""}">
          <div class="ach-icon">${escapeHtml(a.icon)}</div>
          <div class="ach-info">
            <div class="ach-head">
              <span class="ach-name">${escapeHtml(a.title)}</span>
              <span class="ach-cat">${escapeHtml(a.category)}</span>
            </div>
            <div class="ach-desc">${escapeHtml(a.desc)}</div>
            <div class="ach-progress-row">
              <div class="ach-bar"><div class="ach-bar-fill" style="width:${pct}%"></div></div>
              <span>${a.unlocked ? "✓ 已达成" : `${a.current}/${a.target}`}</span>
            </div>
          </div>
        </div>`;
      })
      .join("");
  }
  const achDlg = document.getElementById("achievements-dialog");
  if (achDlg && !achDlg.open) achDlg.showModal();
}

/* Settings Dialog */
function switchSettingsTab(tabName) {
  document.querySelectorAll("[data-set-tab]").forEach((btn) => {
    const active = btn.dataset.setTab === tabName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll("[data-set-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.setPanel !== tabName;
  });
}

function setChipGroupValues(groupName, values) {
  const set = new Set(values || []);
  document.querySelectorAll(`.chip-picker[data-chip-group="${groupName}"] .pick-chip`).forEach((btn) => {
    btn.classList.toggle("active", set.has(btn.dataset.val));
  });
}

function getChipGroupValues(groupName) {
  const out = [];
  document.querySelectorAll(`.chip-picker[data-chip-group="${groupName}"] .pick-chip.active`).forEach((btn) => {
    out.push(btn.dataset.val);
  });
  return out;
}

function openSettingsDialog(initialTab = "dirs") {
  const cfg = state.library.config || {};
  const prof = cfg.profile || {};
  document.getElementById("set-avatar-preview").src = prof.avatar || "/icon.png";
  document.getElementById("set-nickname").value = prof.nickname || "调查员";
  document.getElementById("set-since").value = prof.since || "";
  document.getElementById("set-role-tendency").value = prof.roleTendency || "PL为主";
  document.getElementById("set-rip-attitude").value = prof.ripAttitude || "合理就能接受";
  document.getElementById("set-bio").value = prof.bio || "";
  document.getElementById("set-avoid-note").value = prof.avoidNote || "";
  setChipGroupValues("formats", prof.formats);
  setChipGroupValues("platforms", prof.platforms);
  setChipGroupValues("schedule", prof.schedule);
  setChipGroupValues("focus", prof.focus);

  document.getElementById("set-source-dir").value = cfg.sourceDir || "";
  document.getElementById("set-rulebook-dir").value = cfg.rulebookDir || "";
  document.getElementById("set-rulebook-enabled").checked = cfg.rulebookEnabled !== false;
  document.getElementById("set-log-dir").value = cfg.logDir || "";
  document.getElementById("set-log-enabled").checked = cfg.logEnabled !== false;
  document.getElementById("set-module-dir").value = cfg.moduleDir || "";
  document.getElementById("set-module-enabled").checked = cfg.moduleEnabled !== false;
  document.getElementById("set-art-dir").value = cfg.artDir || "";
  document.getElementById("set-export-dir").value = cfg.exportDir || "";

  document.getElementById("set-show-backups").checked = Boolean(cfg.showBackups);
  document.getElementById("set-auto-watch").checked = cfg.autoWatch !== false;
  document.getElementById("set-open-export").checked = cfg.openExportAfter !== false;
  document.getElementById("set-default-kind").value = cfg.defaultKind || "character";
  document.getElementById("set-card-density").value = cfg.cardDensity || "normal";
  document.getElementById("set-click-outside").checked = cfg.clickOutsideClose !== false;
  document.getElementById("set-achievements-enabled").checked = cfg.achievementsEnabled !== false;

  applyTheme(getStoredTheme());
  switchSettingsTab(initialTab);
  document.getElementById("settings-dialog").showModal();
}

/* Bind UI Events */
function bindEvents() {
  // Sidebar kind nav + drag drop targets
  document.querySelectorAll(".nav-item[data-kind]").forEach((btn) => {
    const kind = btn.dataset.kind;
    btn.addEventListener("click", () => {
      if (state.filterKind !== kind) {
        state.filterKind = kind;
        state.filterTag = null;
      }
      saveUiState();
      renderAll();
    });

    if (kind === "character" || kind === "template" || kind === "other") {
      attachDropTarget(btn, async (ids) => {
        const externalIds = ids.filter((id) => id.startsWith("rb::") || id.startsWith("log::") || id.startsWith("mod::"));
        if (externalIds.length > 0) {
          await runMoveToBucket(ids, "cards");
        } else {
          await runBatchUpdate(ids, { kind }, `已将 ${ids.length} 项归为「${KIND_LABELS[kind]}」`);
        }
      });
    } else if (kind === "module") {
      attachDropTarget(btn, async (ids) => {
        await runMoveToBucket(ids, "modules");
      });
    } else if (kind === "rulebook") {
      attachDropTarget(btn, async (ids) => {
        await runMoveToBucket(ids, "rulebooks");
      });
    } else if (kind === "log") {
      attachDropTarget(btn, async (ids) => {
        await runMoveToBucket(ids, "logs");
      });
    } else if (kind === "starred") {
      attachDropTarget(btn, async (ids) => {
        await runBatchUpdate(ids, { starred: true }, `已收藏 ${ids.length} 项`);
      });
    }
  });

  // Search & filters
  document.getElementById("search-input").addEventListener("input", (e) => {
    state.search = e.target.value;
    renderCards();
  });

  document.getElementById("ext-filter").addEventListener("change", (e) => {
    state.filterExt = e.target.value;
    saveUiState();
    renderCards();
  });

  document.getElementById("ripped-filter").addEventListener("change", (e) => {
    state.filterRipped = e.target.value;
    saveUiState();
    renderCards();
  });

  document.getElementById("sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    saveUiState();
    renderCards();
  });

  // View toggle
  document.getElementById("view-grid").addEventListener("click", () => {
    state.view = "grid";
    syncViewButtons();
    saveUiState();
    renderCards();
  });

  document.getElementById("view-list").addEventListener("click", () => {
    state.view = "list";
    syncViewButtons();
    saveUiState();
    renderCards();
  });

  // Batch mode toggle & bar actions
  document.getElementById("btn-batch-mode").addEventListener("click", () => {
    setBatchMode(!state.batchMode);
  });

  document.getElementById("btn-batch-select-all").addEventListener("click", () => {
    getFilteredCards().forEach((c) => state.selectedIds.add(c.id));
    updateBatchBar();
    renderCards();
  });

  document.getElementById("btn-batch-clear").addEventListener("click", () => {
    setBatchMode(false);
  });

  document.getElementById("batch-system-select").addEventListener("change", async (e) => {
    const val = e.target.value;
    e.target.value = "";
    if (!val || state.selectedIds.size === 0) return;
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { system: val }, `已将 ${ids.length} 项移至「${val}」`);
  });

  document.getElementById("batch-kind-select").addEventListener("change", async (e) => {
    const val = e.target.value;
    e.target.value = "";
    if (!val || state.selectedIds.size === 0) return;
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { kind: val }, `已将 ${ids.length} 项改为「${KIND_LABELS[val]}」`);
  });

  const batchBucketSel = document.getElementById("batch-bucket-select");
  if (batchBucketSel) {
    batchBucketSel.addEventListener("change", async (e) => {
      const bucket = e.target.value;
      e.target.value = "";
      if (!bucket || state.selectedIds.size === 0) return;
      const ids = Array.from(state.selectedIds);
      await runMoveToBucket(ids, bucket);
    });
  }

  document.getElementById("btn-batch-rip").addEventListener("click", async () => {
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { ripped: true }, `已将 ${ids.length} 项标为已撕卡`);
  });

  document.getElementById("btn-batch-unrip").addEventListener("click", async () => {
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { ripped: false }, `已取消 ${ids.length} 项的撕卡标记`);
  });

  document.getElementById("btn-batch-star").addEventListener("click", async () => {
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { starred: true }, `已收藏 ${ids.length} 项`);
  });

  document.getElementById("btn-batch-unstar").addEventListener("click", async () => {
    const ids = Array.from(state.selectedIds);
    await runBatchUpdate(ids, { starred: false }, `已取消收藏 ${ids.length} 项`);
  });

  document.getElementById("btn-batch-delete").addEventListener("click", () => {
    const ids = Array.from(state.selectedIds);
    askDeleteFiles(ids);
  });

  document.getElementById("btn-batch-tag").addEventListener("click", () => {
    if (state.selectedIds.size === 0) return;
    document.getElementById("batch-tag-input").value = "";
    renderBatchCommonTags(getTagScope(state.filterKind, state.filterSystem || ""));
    document.getElementById("batch-tag-dialog").showModal();
  });

  const btnBatchMerge = document.getElementById("btn-batch-merge");
  if (btnBatchMerge) {
    btnBatchMerge.addEventListener("click", async () => {
      const ids = Array.from(state.selectedIds);
      if (ids.length < 2) {
        showToast("请至少勾选 2 张卡再合并为同卡", true);
        return;
      }
      const selectedCards = ids
        .map((id) => state.library.cards.find((c) => c.id === id))
        .filter(Boolean)
        .sort((a, b) => (b.starred ? 1 : 0) - (a.starred ? 1 : 0) || (b.mtime || 0) - (a.mtime || 0));
      const primary = selectedCards[0];
      const children = selectedCards.slice(1).map((c) => c.id);
      if (!window.confirm(`确定将选中的 ${selectedCards.length} 份文件合并为同一张卡（以「${primary.fileName}」为主卡，磁盘文件均保留）？`)) {
        return;
      }
      const res = await api().merge_cards(primary.id, children);
      if (res && res.ok) {
        state.library = res.library;
        state.selectedIds.clear();
        renderAll();
        showToast(`已将 ${selectedCards.length} 份文件合并为同一张卡`);
      } else {
        showToast((res && res.error) || "合并失败", true);
      }
    });
  }

  document.getElementById("batch-tag-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const picked = Array.from(document.querySelectorAll("#batch-common-tags .pick-chip.active"))
      .map((b) => b.dataset.tagVal)
      .filter(Boolean);
    const raw = document.getElementById("batch-tag-input").value;
    const extra = raw
      .split(/[,，、\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const tags = Array.from(new Set([...picked, ...extra]));
    if (tags.length === 0) {
      showToast("请点选常用标签或输入至少一个标签", true);
      return;
    }
    const ids = Array.from(state.selectedIds);
    document.getElementById("batch-tag-dialog").close();
    await runBatchUpdate(ids, { addTags: tags }, `已为 ${ids.length} 项添加标签`);
  });

  const btnAddSidebarCommonTag = document.getElementById("btn-add-common-tag");
  if (btnAddSidebarCommonTag) {
    btnAddSidebarCommonTag.addEventListener("click", async () => {
      const scope = getTagScope(state.filterKind, state.filterSystem || "");
      const label = getTagScopeLabel(scope);
      const val = window.prompt(`为「${label}」添加常用标签（可用逗号一次添加多个）：`);
      if (!val || !val.trim()) return;
      const added = val.split(/[,，、\n]/).map((s) => s.trim()).filter(Boolean);
      if (!added.length) return;
      const cur = getCommonTagsForScope(scope);
      const ok = await saveCommonTagsForScope(scope, [...cur, ...added]);
      if (ok) {
        renderAll();
        showToast(`已添加「${added.join("、")}」到${label}常用标签`);
      }
    });
  }

  const btnDetailAddCommonTag = document.getElementById("btn-detail-add-common-tag");
  if (btnDetailAddCommonTag) {
    btnDetailAddCommonTag.addEventListener("click", async () => {
      const picker = document.getElementById("detail-common-tags");
      const scope = (picker && picker.dataset.scope) || "character";
      const label = getTagScopeLabel(scope);
      const val = window.prompt(`为「${label}」新增常用标签（同时自动勾选到当前条目）：`);
      if (!val || !val.trim()) return;
      const added = val.split(/[,，、\n]/).map((s) => s.trim()).filter(Boolean);
      if (!added.length) return;
      const curSelected = getDetailSelectedTags();
      const curCommon = getCommonTagsForScope(scope);
      const ok = await saveCommonTagsForScope(scope, [...curCommon, ...added]);
      if (ok) {
        const curKind = document.getElementById("edit-kind").value || "character";
        const curSys = document.getElementById("edit-system").value || "";
        renderDetailTagEditor(curKind, [...curSelected, ...added], curSys);
        showToast(`已新增${label}常用标签：${added.join("、")}`);
      }
    });
  }

  async function handleCustomSystemSelect(selEl, onAfter) {
    if (!selEl) return;
    if (selEl.value === "__custom_sys__") {
      const name = window.prompt("请输入新规则名称（如 无限、克苏鲁、克苏鲁2020）：");
      if (name && name.trim()) {
        const clean = name.trim();
        const r = await api().add_custom_system(clean);
        if (r && r.ok) state.library = r.library;
        populateSystemSelect(selEl, clean, selEl.id === "new-log-system");
      } else {
        selEl.value = selEl.dataset.prevVal || "";
      }
    }
    selEl.dataset.prevVal = selEl.value;
    if (onAfter) onAfter();
  }

  const editKindSel = document.getElementById("edit-kind");
  const editSysSel = document.getElementById("edit-system");
  const newLogSysSel = document.getElementById("new-log-system");
  if (editKindSel) {
    editKindSel.addEventListener("change", () => {
      const curSelected = getDetailSelectedTags();
      renderDetailTagEditor(editKindSel.value || "character", curSelected, editSysSel ? editSysSel.value : "");
    });
  }
  if (editSysSel) {
    editSysSel.addEventListener("change", () => {
      handleCustomSystemSelect(editSysSel, () => {
        const curSelected = getDetailSelectedTags();
        const activeCard = state.library.cards.find((c) => c.id === state.activeCardId);
        const k = (activeCard && activeCard.kind) || (editKindSel ? editKindSel.value : "character");
        renderDetailTagEditor(k, curSelected, editSysSel.value || "");
      });
    });
  }
  if (newLogSysSel) {
    newLogSysSel.addEventListener("change", () => handleCustomSystemSelect(newLogSysSel));
  }

  // Duplicate Finder Modal
  let dupData = { exactGroups: [], similarGroups: [] };
  let dupTab = "exact";
  const dupSelected = new Set();

  function updateDupDeleteBtn() {
    const info = document.getElementById("dup-selected-info");
    const delBtn = document.getElementById("btn-dup-delete");
    if (info) info.textContent = `已勾选 ${dupSelected.size} 项（移入回收站，安全可找回）`;
    if (delBtn) delBtn.disabled = dupSelected.size === 0;
  }

  function renderDupBody() {
    const body = document.getElementById("dup-body");
    if (!body) return;
    const groups = dupTab === "exact" ? dupData.exactGroups || [] : dupData.similarGroups || [];
    if (!groups.length) {
      body.innerHTML = `<div class="mono-sub" style="text-align:center;padding:32px 0">🎉 当前分类下没有检测到重复卡片，档案馆非常整洁！</div>`;
      updateDupDeleteBtn();
      return;
    }
    body.innerHTML = groups
      .map(
        (g) => `<div class="dup-group">
          <div class="dup-group-head">
            <span>${escapeHtml(g.label)}</span>
            <div style="display:flex;align-items:center;gap:8px">
              <span class="mono-sub">${g.items.length} 份</span>
              ${
                dupTab === "similar"
                  ? `<button type="button" class="btn small primary" data-dup-merge="${escapeHtml(g.key)}" title="保留所有磁盘文件，合并收纳为同一张多格式卡片">🔗 合并为一张卡</button>`
                  : ""
              }
            </div>
          </div>
          ${g.items
            .map((it) => {
              const checked = dupSelected.has(it.id);
              const dt = it.mtime ? new Date(it.mtime * 1000).toLocaleString("zh-CN", { hour12: false }) : "";
              const sz = it.size >= 1048576 ? `${(it.size / 1048576).toFixed(2)} MB` : `${Math.max(1, Math.round(it.size / 1024))} KB`;
              return `<div class="dup-item-row">
                <input type="checkbox" data-dup-chk="${escapeHtml(it.id)}"${checked ? " checked" : ""} />
                <div class="dup-item-main">
                  <div class="dup-item-name" title="${escapeHtml(it.fileName)}">${escapeHtml(it.fileName)}</div>
                  <div class="dup-item-meta">${escapeHtml(KIND_LABELS[it.kind] || it.kind)} · ${escapeHtml(it.system)} · ${sz}${dt ? ` · ${dt}` : ""}</div>
                </div>
                ${it.recommended ? `<span class="dup-keep-badge">⭐ 推荐保留</span>` : ""}
                <button type="button" class="btn small ghost" data-dup-open="${escapeHtml(it.id)}">打开</button>
              </div>`;
            })
            .join("")}
        </div>`
      )
      .join("");

    body.querySelectorAll("[data-dup-chk]").forEach((chk) => {
      chk.addEventListener("change", () => {
        if (chk.checked) dupSelected.add(chk.dataset.dupChk);
        else dupSelected.delete(chk.dataset.dupChk);
        updateDupDeleteBtn();
      });
    });
    body.querySelectorAll("[data-dup-open]").forEach((btn) => {
      btn.addEventListener("click", () => handleOpenFile(btn.dataset.dupOpen));
    });
    body.querySelectorAll("[data-dup-merge]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const g = (dupData.similarGroups || []).find((x) => x.key === btn.dataset.dupMerge);
        if (!g || g.items.length < 2) return;
        const primary = g.items.find((x) => x.recommended) || g.items[0];
        const children = g.items.filter((x) => x.id !== primary.id).map((x) => x.id);
        btn.disabled = true;
        const res = await api().merge_cards(primary.id, children);
        btn.disabled = false;
        if (res && res.ok) {
          state.library = res.library;
          renderAll();
          showToast(`已将「${g.label}」的 ${g.items.length} 份文件合并为一张卡`);
          await openDuplicatesDialog();
        } else {
          showToast((res && res.error) || "合并失败", true);
        }
      });
    });
    updateDupDeleteBtn();
  }

  async function openDuplicatesDialog() {
    const dlg = document.getElementById("duplicates-dialog");
    const sumEl = document.getElementById("dup-summary");
    const body = document.getElementById("dup-body");
    if (!dlg) return;
    dupSelected.clear();
    dupTab = "exact";
    document.querySelectorAll("[data-dup-tab]").forEach((b) => b.classList.toggle("active", b.dataset.dupTab === "exact"));
    if (sumEl) sumEl.textContent = "正在计算文件哈希并比对同名版本…";
    if (body) body.innerHTML = `<div class="mono-sub" style="text-align:center;padding:32px 0">正在扫描全库文件…</div>`;
    if (!dlg.open) dlg.showModal();

    const res = await api().find_duplicates();
    if (!res || !res.ok) {
      if (body) body.innerHTML = `<div class="mono-sub" style="text-align:center;padding:24px">${escapeHtml((res && res.error) || "查重失败")}</div>`;
      return;
    }
    dupData = res;
    // Pre-select non-recommended exact duplicates for 1-click cleanup
    (res.exactGroups || []).forEach((g) => {
      g.items.forEach((it) => {
        if (!it.recommended) dupSelected.add(it.id);
      });
    });
    const exCnt = (res.exactGroups || []).length;
    const simCnt = (res.similarGroups || []).length;
    document.getElementById("dup-exact-cnt").textContent = String(exCnt);
    document.getElementById("dup-sim-cnt").textContent = String(simCnt);
    if (sumEl) sumEl.textContent = `已扫描 ${res.scannedCount} 份文件 · 发现 ${exCnt} 组完全相同，${simCnt} 组同名多版本`;
    if (exCnt === 0 && simCnt > 0) {
      dupTab = "similar";
      document.querySelectorAll("[data-dup-tab]").forEach((b) => b.classList.toggle("active", b.dataset.dupTab === "similar"));
    }
    renderDupBody();
  }

  document.querySelectorAll("[data-dup-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      dupTab = btn.dataset.dupTab;
      document.querySelectorAll("[data-dup-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      renderDupBody();
    });
  });
  const btnFindDups = document.getElementById("btn-find-duplicates");
  if (btnFindDups) {
    btnFindDups.addEventListener("click", () => {
      const setDlg = document.getElementById("settings-dialog");
      if (setDlg && setDlg.open) setDlg.close();
      openDuplicatesDialog();
    });
  }
  const btnDupDel = document.getElementById("btn-dup-delete");
  if (btnDupDel) {
    btnDupDel.addEventListener("click", async () => {
      const ids = Array.from(dupSelected);
      if (!ids.length) return;
      if (!window.confirm(`确定将勾选的 ${ids.length} 份重复文件移入 Windows 回收站吗？`)) return;
      btnDupDel.disabled = true;
      const res = await api().delete_files(ids);
      btnDupDel.disabled = false;
      if (res && res.ok) {
        state.library = res.library;
        renderAll();
        showToast(`已将 ${ids.length} 份重复文件移入回收站`);
        await openDuplicatesDialog();
      } else {
        showToast((res && res.error) || "清理失败", true);
      }
    });
  }

  document.getElementById("btn-clear-filters").addEventListener("click", (e) => {
    if (e.currentTarget.dataset.mode === "add-log") {
      openNewCardDialog("log");
      return;
    }
    state.filterSystem = null;
    state.filterTag = null;
    state.filterExt = "all";
    state.filterRipped = "all";
    state.search = "";
    document.getElementById("search-input").value = "";
    document.getElementById("ext-filter").value = "all";
    document.getElementById("ripped-filter").value = "all";
    saveUiState();
    renderAll();
  });

  document.getElementById("btn-refresh").addEventListener("click", () => loadLibrary(true));
  document.getElementById("btn-achievements").addEventListener("click", openAchievementsDialog);
  document.getElementById("btn-stats").addEventListener("click", openStatsDialog);
  document.getElementById("btn-open-dir").addEventListener("click", () => {
    const k =
      state.filterKind === "rulebook"
        ? "rulebookDir"
        : state.filterKind === "log"
          ? "logDir"
          : state.filterKind === "module"
            ? "moduleDir"
            : "sourceDir";
    api().open_directory(k);
  });
  document.getElementById("btn-settings").addEventListener("click", () => openSettingsDialog("dirs"));
  document.getElementById("btn-sidebar-profile").addEventListener("click", () => openSettingsDialog("profile"));
  document.getElementById("btn-new-card").addEventListener("click", () => {
    const tab = state.filterKind === "rulebook" ? "import" : state.filterKind === "log" ? "log" : "template";
    openNewCardDialog(tab);
  });

  // Unified Add Dialog tabs & import/text actions
  document.querySelectorAll("[data-add-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchAddTab(btn.dataset.addTab));
  });

  document.getElementById("btn-import-files").addEventListener("click", async () => {
    const res = await api().import_files("cards");
    if (res.ok) {
      state.library = res.library;
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已导入 ${res.count} 个文件到人物卡目录`);
    } else if (!res.cancelled) {
      showToast(res.error || "导入失败", true);
    }
  });

  document.getElementById("btn-import-rulebooks").addEventListener("click", async () => {
    const res = await api().import_files("rulebooks");
    if (res.ok) {
      state.library = res.library;
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已导入 ${res.count} 本规则书`);
    } else if (!res.cancelled) {
      showToast(res.error || "导入失败", true);
    }
  });

  document.getElementById("btn-import-logs").addEventListener("click", async () => {
    const res = await api().import_files("logs");
    if (res.ok) {
      state.library = res.library;
      state.filterKind = "log";
      saveUiState();
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已导入 ${res.count} 篇跑团 Log`);
    } else if (!res.cancelled) {
      showToast(res.error || "导入失败", true);
    }
  });

  document.getElementById("btn-import-modules").addEventListener("click", async () => {
    const res = await api().import_files("modules");
    if (res.ok) {
      state.library = res.library;
      state.filterKind = "module";
      saveUiState();
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已导入 ${res.count} 份跑团模组`);
    } else if (!res.cancelled) {
      showToast(res.error || "导入失败", true);
    }
  });

  document.getElementById("new-log-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = document.getElementById("new-log-title").value.trim();
    const sys = document.getElementById("new-log-system").value.trim();
    const content = document.getElementById("new-log-content").value;
    if (!title || !content.trim()) return;
    const res = await api().create_log_from_text(title, sys, content);
    if (res.ok) {
      state.library = res.library;
      state.filterKind = "log";
      saveUiState();
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已保存 Log「${res.fileName}」`);
    } else {
      showToast(res.error || "保存 Log 失败", true);
    }
  });

  // Log reader controls
  document.getElementById("log-search-input").addEventListener("input", renderLogEntries);
  document.getElementById("log-hide-ooc").addEventListener("change", renderLogEntries);
  document.getElementById("log-hide-dice").addEventListener("change", renderLogEntries);
  document.getElementById("btn-log-rename-title").addEventListener("click", async () => {
    if (!state.logReaderTargetId) return;
    const card = state.library.cards.find((c) => c.id === state.logReaderTargetId);
    const curName = (card && card.displayName) || "";
    const nextName = window.prompt("输入这篇跑团 Log 的显示名称（模组名）：", curName);
    if (nextName === null) return;
    const res = await api().update_card(state.logReaderTargetId, { displayName: nextName.trim() });
    if (res.ok) {
      state.library = res.library;
      document.getElementById("log-reader-title").textContent = `📜 ${nextName.trim() || (card && card.fileName) || ""}`;
      renderAll();
      showToast("已更新 Log 标题");
    }
  });
  document.getElementById("btn-log-edit-raw").addEventListener("click", () => {
    if (state.logReaderTargetId) {
      document.getElementById("log-reader-dialog").close();
      openTextEditor(state.logReaderTargetId);
    }
  });
  document.getElementById("btn-log-export-html").addEventListener("click", async () => {
    if (!state.logReaderTargetId) return;
    const hideOoc = document.getElementById("log-hide-ooc").checked;
    const res = await api().export_log_html(state.logReaderTargetId, hideOoc);
    if (res.ok) {
      showToast(`已导出染色 HTML：${res.fileName}`);
    } else {
      showToast(res.error || "导出失败", true);
    }
  });

  document.getElementById("new-text-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("new-text-name").value.trim();
    const content = document.getElementById("new-text-content").value;
    if (!name) return;
    const res = await api().create_text_file(name, content);
    if (res.ok) {
      state.library = res.library;
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已创建文本「${res.newId}」`);
    } else {
      showToast(res.error || "创建失败", true);
    }
  });

  // Text editor form + Ctrl+S
  async function submitTextEditor() {
    if (!state.textEditTargetId) return;
    const content = document.getElementById("text-editor-area").value;
    const res = await api().save_text_file(state.textEditTargetId, content);
    if (res.ok) {
      state.library = res.library;
      renderAll();
      showToast("文本文件已保存");
    } else {
      showToast(res.error || "保存失败", true);
    }
  }
  document.getElementById("text-editor-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await submitTextEditor();
  });
  document.getElementById("text-editor-area").addEventListener("keydown", async (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      await submitTextEditor();
    }
  });

  // Confirm delete button
  document.getElementById("btn-confirm-delete").addEventListener("click", async () => {
    const ids = state.pendingDeleteIds.slice();
    state.pendingDeleteIds = [];
    document.getElementById("confirm-delete-dialog").close();
    if (ids.length === 0) return;
    const res = await api().delete_files(ids);
    if (res.ok) {
      state.library = res.library;
      ids.forEach((id) => state.selectedIds.delete(id));
      const detailDlg = document.getElementById("detail-dialog");
      if (detailDlg.open && ids.includes(state.activeCardId)) {
        detailDlg.close();
      }
      renderAll();
      showToast(`已将 ${res.count} 个文件移入回收站`);
    } else {
      showToast(res.error || "移入回收站失败", true);
    }
  });

  // Art gallery search
  let artSearchTimer = null;
  document.getElementById("art-search-input").addEventListener("input", (e) => {
    clearTimeout(artSearchTimer);
    artSearchTimer = setTimeout(() => loadArtGallery(e.target.value), 180);
  });

  // Add custom system
  document.getElementById("btn-add-system").addEventListener("click", () => {
    document.getElementById("new-sys-input").value = "";
    document.getElementById("add-system-dialog").showModal();
  });
  document.getElementById("add-system-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("new-sys-input").value.trim();
    if (!name) return;
    const res = await api().add_custom_system(name);
    if (res.ok) {
      state.library = res.library;
      document.getElementById("add-system-dialog").close();
      showToast(`已添加规则分类「${name}」`);
      renderAll();
    } else {
      showToast(res.error || "添加失败", true);
    }
  });

  // Detail modal buttons
  document.getElementById("btn-detail-read-log").addEventListener("click", () => {
    if (state.activeCardId) {
      document.getElementById("detail-dialog").close();
      openLogReader(state.activeCardId);
    }
  });
  document.getElementById("btn-detail-export-html").addEventListener("click", async () => {
    if (!state.activeCardId) return;
    const res = await api().export_log_html(state.activeCardId, false);
    if (res.ok) showToast(`已导出染色 HTML：${res.fileName}`);
    else showToast(res.error || "导出失败", true);
  });
  document.getElementById("btn-detail-open").addEventListener("click", () => {
    if (state.activeCardId) handleOpenFile(state.activeCardId);
  });
  document.getElementById("btn-detail-export").addEventListener("click", () => {
    if (state.activeCardId) handleExportPng(state.activeCardId);
  });
  document.getElementById("edit-ripped").addEventListener("change", (e) => {
    document.getElementById("detail-cover-box").classList.toggle("ripped", e.target.checked);
    document.getElementById("detail-ripped-ribbon").hidden = !e.target.checked;
  });
  document.getElementById("btn-detail-edit-text").addEventListener("click", () => {
    if (state.activeCardId) openTextEditor(state.activeCardId);
  });
  document.getElementById("btn-detail-reveal").addEventListener("click", async () => {
    if (!state.activeCardId) return;
    const res = await api().reveal_file(state.activeCardId);
    if (!res.ok) showToast(res.error || "定位失败", true);
  });
  document.getElementById("btn-detail-duplicate").addEventListener("click", () => {
    if (state.activeCardId) handleDuplicateFile(state.activeCardId);
  });
  document.getElementById("btn-detail-rename").addEventListener("click", () => {
    if (state.activeCardId) openRenameDialog(state.activeCardId);
  });
  document.getElementById("btn-detail-delete").addEventListener("click", () => {
    if (state.activeCardId) askDeleteFiles([state.activeCardId]);
  });
  document.getElementById("btn-emb-cover").addEventListener("click", () => {
    if (state.activeCardId) openEmbeddedGallery(state.activeCardId);
  });
  document.getElementById("btn-art-cover").addEventListener("click", () => {
    if (state.activeCardId) openArtGallery(state.activeCardId);
  });
  document.getElementById("btn-pick-cover").addEventListener("click", async () => {
    if (!state.activeCardId) return;
    const res = await api().pick_cover_image(state.activeCardId);
    if (res.ok) {
      state.library = res.library;
      renderAll();
      openDetailDialog(state.activeCardId);
      showToast("已更新封面");
    } else if (!res.cancelled) {
      showToast(res.error || "更换封面失败", true);
    }
  });
  document.getElementById("btn-clear-cover").addEventListener("click", async () => {
    if (!state.activeCardId) return;
    const res = await api().clear_cover_image(state.activeCardId);
    if (res.ok) {
      state.library = res.library;
      renderAll();
      openDetailDialog(state.activeCardId);
      showToast("已还原默认封面");
    }
  });
  document.getElementById("btn-reset-meta").addEventListener("click", async () => {
    if (!state.activeCardId) return;
    const res = await api().reset_card_meta(state.activeCardId);
    if (res.ok) {
      state.library = res.library;
      document.getElementById("detail-dialog").close();
      renderAll();
      showToast("已恢复自动分类");
    }
  });

  const histLogSel = document.getElementById("hist-log-select");
  if (histLogSel) {
    histLogSel.addEventListener("change", () => {
      const lid = histLogSel.value;
      const modInp = document.getElementById("hist-module-input");
      if (lid && modInp && !modInp.value.trim()) {
        const linked = (state.library.cards || []).find((c) => c.id === lid);
        if (linked) modInp.value = linked.displayName || linked.fileName;
      }
    });
  }

  function appendPendingHistoryDraft() {
    let mod = document.getElementById("hist-module-input").value.trim();
    const date = document.getElementById("hist-date-input").value.trim();
    const summary = document.getElementById("hist-summary-input").value.trim();
    const logSel = document.getElementById("hist-log-select");
    const logId = logSel ? logSel.value : "";
    if (!mod && logId) {
      const linked = (state.library.cards || []).find((c) => c.id === logId);
      if (linked) mod = linked.displayName || linked.fileName;
    }
    if (!mod) return false;
    const entry = { module: mod, date, summary };
    if (logId) entry.logId = logId;
    state.draftHistory.unshift(entry);
    document.getElementById("hist-module-input").value = "";
    document.getElementById("hist-date-input").value = "";
    document.getElementById("hist-summary-input").value = "";
    if (logSel) logSel.value = "";
    renderDraftHistory();
    return true;
  }

  document.getElementById("btn-add-history").addEventListener("click", () => {
    if (!appendPendingHistoryDraft()) {
      showToast("请先输入模组名称或选择关联 Log", true);
    }
  });

  document.getElementById("detail-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.activeCardId) return;
    // Auto-commit pending history row if user picked a Log or typed module without clicking "＋ 添加"
    appendPendingHistoryDraft();
    const tags = getDetailSelectedTags();

    const activeCard = state.library.cards.find((c) => c.id === state.activeCardId);
    const isCardBucket = activeCard && activeCard.source !== "rulebooks" && activeCard.source !== "logs" && activeCard.source !== "modules";
    const isChar = activeCard && activeCard.kind === "character";
    const isModule = activeCard && activeCard.kind === "module";

    const patch = {
      displayName: document.getElementById("edit-name").value.trim(),
      system: document.getElementById("edit-system").value.trim() || null,
      starred: document.getElementById("edit-starred").checked,
      tags,
      note: document.getElementById("edit-note").value.trim(),
    };
    if (isCardBucket) {
      patch.kind = document.getElementById("edit-kind").value;
    }
    if (isChar) {
      patch.ripped = document.getElementById("edit-ripped").checked;
      patch.history = state.draftHistory;
    }
    if (isModule) {
      patch.playStatus = document.getElementById("edit-mod-status").value;
      patch.rating = Number(document.getElementById("edit-mod-rating").value || 0);
      patch.players = document.getElementById("edit-mod-players").value.trim();
      patch.duration = document.getElementById("edit-mod-duration").value.trim();
      patch.era = document.getElementById("edit-mod-era").value.trim();
    }
    const res = await api().update_card(state.activeCardId, patch);
    if (res.ok) {
      state.library = res.library;
      document.getElementById("detail-dialog").close();
      renderAll();
      showToast("已保存修改");
    } else {
      showToast(res.error || "保存失败", true);
    }
  });

  // Rename form
  document.getElementById("rename-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const targetId = state.renameTargetId;
    const newStem = document.getElementById("rename-stem-input").value.trim();
    const syncChk = document.getElementById("rename-sync-display");
    const syncDisplay = syncChk ? syncChk.checked : true;
    if (!targetId || !newStem) return;
    const res = await api().rename_file(targetId, newStem, syncDisplay);
    if (res.ok) {
      state.library = res.library;
      document.getElementById("rename-dialog").close();
      const detailDlg = document.getElementById("detail-dialog");
      if (detailDlg.open && state.activeCardId === targetId) {
        state.activeCardId = res.newId;
        openDetailDialog(res.newId);
      }
      renderAll();
      showToast(`已重命名为「${res.newId}」`);
    } else {
      showToast(res.error || "重命名失败", true);
    }
  });

  // Context menu actions
  document.querySelectorAll("#context-menu [data-ctx]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const act = btn.dataset.ctx;
      const cid = state.contextTargetId;
      hideContextMenu();
      if (!cid) return;
      if (act === "open") handleOpenFile(cid);
      else if (act === "read-log") openLogReader(cid);
      else if (act === "copy-st") copyStCommand(cid);
      else if (act === "export") handleExportPng(cid);
      else if (act === "export-html") {
        const res = await api().export_log_html(cid, false);
        if (res.ok) showToast(`已导出染色 HTML：${res.fileName}`);
        else showToast(res.error || "导出失败", true);
      }
      else if (act === "edit-text") openTextEditor(cid);
      else if (act === "reveal") {
        const res = await api().reveal_file(cid);
        if (!res.ok) showToast(res.error || "定位失败", true);
      } else if (act === "detail") openDetailDialog(cid);
      else if (act === "star") handleToggleStar(cid);
      else if (act === "rip") handleToggleRip(cid);
      else if (act === "duplicate") handleDuplicateFile(cid);
      else if (act === "rename") openRenameDialog(cid);
      else if (act === "delete") askDeleteFiles(getContextActionIds());
      else if (act === "cover") {
        const res = await api().pick_cover_image(cid);
        if (res.ok) {
          state.library = res.library;
          renderAll();
          showToast("已更新封面");
        } else if (!res.cancelled) {
          showToast(res.error || "更换封面失败", true);
        }
      }
    });
  });

  document.querySelectorAll("#context-menu [data-ctx-kind]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const kind = btn.dataset.ctxKind;
      const ids = getContextActionIds();
      hideContextMenu();
      await runBatchUpdate(ids, { kind }, `已将 ${ids.length} 项归为「${KIND_LABELS[kind]}」`);
    });
  });

  document.querySelectorAll("#context-menu [data-ctx-bucket]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const bucket = btn.dataset.ctxBucket;
      const ids = getContextActionIds();
      hideContextMenu();
      await runMoveToBucket(ids, bucket);
    });
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#context-menu")) hideContextMenu();
  });
  document.getElementById("content-scroll").addEventListener("scroll", hideContextMenu);

  // New card form
  document.getElementById("tpl-search").addEventListener("input", (e) => {
    renderTemplateOptions(e.target.value);
  });
  document.getElementById("btn-pin-template").addEventListener("click", async () => {
    const sel = document.getElementById("tpl-select");
    const tplId = sel.value;
    if (!tplId) return;
    const card = state.library.cards.find((c) => c.id === tplId);
    if (!card) return;
    const nextStar = !card.starred;
    const res = await api().update_card(tplId, { starred: nextStar });
    if (res.ok) {
      state.library = res.library;
      renderAll();
      renderTemplateOptions(document.getElementById("tpl-search").value);
      sel.value = tplId;
      showToast(nextStar ? "已置顶为常用模板" : "已取消模板置顶");
    }
  });
  document.getElementById("tpl-select").addEventListener("change", syncNewCardPrefix);
  document.getElementById("new-system").addEventListener("input", (e) => {
    e.target.dataset.touched = "1";
    updateNewFilenamePreview();
  });
  document.getElementById("new-char-name").addEventListener("input", updateNewFilenamePreview);

  document.getElementById("new-card-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const tplId = document.getElementById("tpl-select").value;
    const sys = document.getElementById("new-system").value.trim();
    const charName = document.getElementById("new-char-name").value.trim();
    const openAfter = document.getElementById("new-open-after").checked;
    if (!tplId || !charName) return;

    const res = await api().create_from_template(tplId, charName, sys, openAfter);
    if (res.ok) {
      state.library = res.library;
      state.filterKind = "character";
      saveUiState();
      document.getElementById("new-card-dialog").close();
      renderAll();
      showToast(`已创建「${res.newId}」`);
    } else {
      showToast(res.error || "创建失败", true);
    }
  });

  // Settings tabs, profile, directories & preferences
  document.querySelectorAll("[data-set-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchSettingsTab(btn.dataset.setTab));
  });

  // Multi-select chip toggles in profile settings
  document.querySelectorAll(".chip-picker .pick-chip").forEach((btn) => {
    btn.addEventListener("click", () => btn.classList.toggle("active"));
  });

  document.getElementById("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const patch = {
      nickname: document.getElementById("set-nickname").value.trim(),
      since: document.getElementById("set-since").value.trim(),
      roleTendency: document.getElementById("set-role-tendency").value,
      ripAttitude: document.getElementById("set-rip-attitude").value,
      bio: document.getElementById("set-bio").value.trim(),
      avoidNote: document.getElementById("set-avoid-note").value.trim(),
      formats: getChipGroupValues("formats"),
      platforms: getChipGroupValues("platforms"),
      schedule: getChipGroupValues("schedule"),
      focus: getChipGroupValues("focus"),
    };
    const res = await api().update_profile(patch);
    if (res.ok) {
      state.library = res.library;
      renderProfile();
      showToast("PL 个人简介已保存");
    }
  });

  document.getElementById("btn-export-pl-card").addEventListener("click", async () => {
    if (typeof api().preview_pl_card_png === "function") {
      await openPngPreviewModal("🖼️ PL 名片导出预览", api().preview_pl_card_png());
      return;
    }
    showToast("正在生成 PL 名片 PNG…");
    const res = await api().export_pl_card_png();
    if (res.ok) {
      showToast(`已导出 PL 名片：${res.fileName}`);
    } else {
      showToast(res.error || "导出失败", true);
    }
  });

  const pngPreviewImg = document.getElementById("png-preview-img");
  const pngPreviewStage = document.getElementById("png-preview-stage");
  if (pngPreviewImg && pngPreviewStage) {
    pngPreviewImg.addEventListener("click", () => {
      pngPreviewStage.classList.toggle("zoomed");
    });
  }

  async function doConfirmPreviewExport(mode) {
    if (!activePreviewFile) return;
    const btnMain = document.getElementById("btn-png-confirm-export");
    const btnAs = document.getElementById("btn-png-save-as");
    if (btnMain) btnMain.disabled = true;
    if (btnAs) btnAs.disabled = true;
    const res = await api().confirm_save_preview_png(activePreviewFile, mode);
    if (btnMain) btnMain.disabled = false;
    if (btnAs) btnAs.disabled = false;
    if (res && res.ok) {
      document.getElementById("png-preview-dialog").close();
      showToast(`已导出图片：${res.fileName}`);
    } else if (res && !res.cancelled) {
      showToast(res.error || "导出失败", true);
    }
  }

  const btnPngConfirm = document.getElementById("btn-png-confirm-export");
  if (btnPngConfirm) btnPngConfirm.addEventListener("click", () => doConfirmPreviewExport("default"));
  const btnPngSaveAs = document.getElementById("btn-png-save-as");
  if (btnPngSaveAs) btnPngSaveAs.addEventListener("click", () => doConfirmPreviewExport("save_as"));

  document.getElementById("btn-pick-avatar").addEventListener("click", async () => {
    const res = await api().pick_avatar_image();
    if (res.ok) {
      state.library = res.library;
      document.getElementById("set-avatar-preview").src = res.profile.avatar || "/icon.png";
      renderProfile();
      showToast("头像已更新");
    } else if (!res.cancelled) {
      showToast(res.error || "更换头像失败", true);
    }
  });

  document.getElementById("btn-clear-avatar").addEventListener("click", async () => {
    const res = await api().clear_avatar();
    if (res.ok) {
      state.library = res.library;
      document.getElementById("set-avatar-preview").src = "/icon.png";
      renderProfile();
      showToast("已还原默认头像");
    }
  });

  async function pickDirAndSync(configKey, inputId, toastText) {
    const res = await api().pick_directory(configKey);
    if (res.ok) {
      state.library = res.library;
      document.getElementById(inputId).value = res.dir;
      renderAll();
      showToast(toastText);
    }
  }
  document.getElementById("btn-pick-dir").addEventListener("click", () => pickDirAndSync("sourceDir", "set-source-dir", "已切换人物卡目录"));
  document.getElementById("btn-pick-rb-dir").addEventListener("click", () => pickDirAndSync("rulebookDir", "set-rulebook-dir", "已切换规则书目录"));
  document.getElementById("btn-pick-log-dir").addEventListener("click", () => pickDirAndSync("logDir", "set-log-dir", "已切换跑团 Log 目录"));
  document.getElementById("btn-pick-mod-dir").addEventListener("click", () => pickDirAndSync("moduleDir", "set-module-dir", "已切换跑团模组目录"));
  document.getElementById("btn-pick-art-dir").addEventListener("click", () => pickDirAndSync("artDir", "set-art-dir", "已切换跑团用图目录"));
  document.getElementById("btn-pick-export-dir").addEventListener("click", () => pickDirAndSync("exportDir", "set-export-dir", "已切换导出目录"));

  document.querySelectorAll("[data-open-dir]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await api().open_directory(btn.dataset.openDir);
      if (!res.ok) showToast(res.error || "打开目录失败", true);
    });
  });

  document.getElementById("set-rulebook-enabled").addEventListener("change", async (e) => {
    const res = await api().update_config({ rulebookEnabled: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      if (!e.target.checked && state.filterKind === "rulebook") state.filterKind = "character";
      renderAll();
    }
  });
  document.getElementById("set-log-enabled").addEventListener("change", async (e) => {
    const res = await api().update_config({ logEnabled: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      if (!e.target.checked && state.filterKind === "log") state.filterKind = "character";
      renderAll();
    }
  });
  document.getElementById("set-module-enabled").addEventListener("change", async (e) => {
    const res = await api().update_config({ moduleEnabled: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      if (!e.target.checked && state.filterKind === "module") state.filterKind = "character";
      renderAll();
    }
  });
  document.getElementById("set-show-backups").addEventListener("change", async (e) => {
    const res = await api().update_config({ showBackups: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      renderAll();
    }
  });
  document.getElementById("set-auto-watch").addEventListener("change", async (e) => {
    const res = await api().update_config({ autoWatch: e.target.checked });
    if (res.ok) state.library = res.library;
  });
  document.getElementById("set-open-export").addEventListener("change", async (e) => {
    const res = await api().update_config({ openExportAfter: e.target.checked });
    if (res.ok) state.library = res.library;
  });
  document.getElementById("set-default-kind").addEventListener("change", async (e) => {
    const res = await api().update_config({ defaultKind: e.target.value });
    if (res.ok) {
      state.library = res.library;
      showToast("已更新默认启动视图");
    }
  });
  document.getElementById("set-card-density").addEventListener("change", async (e) => {
    const res = await api().update_config({ cardDensity: e.target.value });
    if (res.ok) {
      state.library = res.library;
      renderProfile();
    }
  });
  document.getElementById("set-click-outside").addEventListener("change", async (e) => {
    const res = await api().update_config({ clickOutsideClose: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      applyDialogOutsideClose(e.target.checked);
    }
  });
  document.getElementById("set-achievements-enabled").addEventListener("change", async (e) => {
    const res = await api().update_config({ achievementsEnabled: e.target.checked });
    if (res.ok) {
      state.library = res.library;
      renderProfile();
    }
  });
  document.getElementById("btn-reset-achievements").addEventListener("click", async () => {
    const res = await api().reset_achievements();
    if (res.ok) {
      state.library = res.library;
      showToast("已按当前数据重新计算成就");
    }
  });
  document.getElementById("btn-clear-cache").addEventListener("click", async () => {
    showToast("正在清空缓存并重新解析…");
    const res = await api().clear_parse_cache();
    if (res.ok) {
      state.library = res.library;
      renderAll();
      showToast("缓存已重建完成");
    }
  });
  document.querySelectorAll('input[name="theme-mode"]').forEach((radio) => {
    radio.addEventListener("change", (e) => {
      applyTheme(e.target.value);
    });
  });

  window.addEventListener("storage", (e) => {
    if (e.key === "color-scheme") {
      applyTheme(e.newValue || "system");
    }
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const anyDialogOpen = Boolean(document.querySelector("dialog[open]"));
    const tag = (e.target && e.target.tagName) || "";
    const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "f" || e.key.toLowerCase() === "k")) {
      e.preventDefault();
      const input = document.getElementById("search-input");
      input.focus();
      input.select();
      return;
    }

    if (!anyDialogOpen && !inInput && e.key === "/") {
      e.preventDefault();
      const input = document.getElementById("search-input");
      input.focus();
      input.select();
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") {
      e.preventDefault();
      if (!anyDialogOpen) openNewCardDialog();
      return;
    }

    if (e.key === "F5" || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "r")) {
      e.preventDefault();
      loadLibrary(true);
      return;
    }

    if (e.key === "Escape") {
      const ctx = document.getElementById("context-menu");
      if (ctx && !ctx.hidden) {
        hideContextMenu();
        return;
      }
      if (!anyDialogOpen && state.batchMode) {
        setBatchMode(false);
      }
    }
  });
  // Bind LAN Share, Smart Drag & Drop Upload, Onboarding, Update Check, Dice Roller, Backup, Plugin Manager, Polish Extras, and Mobile Drawer events
  bindLanAndSmartUpload();
  bindOnboarding();
  bindUpdateChecker();
  bindDiceAndBackup();
  initPluginSystem();
  bindPolishExtras();
}

function bindPolishExtras() {
  // 1.彻底清除封面 (no cover, clean fallback)
  const removeCoverBtn = document.getElementById("btn-remove-cover");
  if (removeCoverBtn) {
    removeCoverBtn.addEventListener("click", async () => {
      if (!state.activeCardId) return;
      const res = await api().update_card(state.activeCardId, { customCover: "__none__" });
      if (res && res.ok) {
        state.library = res.library;
        renderAll();
        openDetailDialog(state.activeCardId);
        showToast("已清除封面（随时可点「还原默认」恢复）");
      }
    });
  }

  // 2. Preview Minecraft-style achievement popup
  const prevAchBtn = document.getElementById("btn-preview-mc-ach");
  if (prevAchBtn) {
    prevAchBtn.addEventListener("click", () => {
      const achs = (state.library && state.library.achievements) || [];
      const unlocked = achs.find((a) => a.unlocked) || {
        icon: "🎲",
        title: "初入克苏鲁神话",
        desc: "创建或收录你的第一张跑团人物卡",
      };
      enqueueMcAchievements([unlocked]);
    });
  }

  // 3. Back-to-top floating button
  const scrollEl = document.getElementById("content-scroll");
  const backTopBtn = document.getElementById("btn-back-top");
  if (scrollEl && backTopBtn) {
    scrollEl.addEventListener("scroll", () => {
      backTopBtn.hidden = scrollEl.scrollTop < 320;
    });
    backTopBtn.addEventListener("click", () => {
      scrollEl.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  // Fallback dismiss boot loader in case PIN dialog appears first
  setTimeout(dismissBootLoader, 3500);
}

/* ==================== Plugin SDK (window.TRPGPlugins) & Manager ==================== */
const _pluginRegistry = {
  toolbarButtons: [],
  settingsActions: [],
  cardActions: [],
  listeners: {},
  loadedIds: new Set(),
};

function renderPluginSettingsActions() {
  const row = document.getElementById("plugin-settings-row");
  const slot = document.getElementById("plugin-settings-slot");
  if (!row || !slot) return;
  slot.innerHTML = "";
  if (!_pluginRegistry.settingsActions.length) {
    row.hidden = true;
    return;
  }
  row.hidden = false;
  for (const cfg of _pluginRegistry.settingsActions) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn small ghost";
    btn.textContent = cfg.label || cfg.id;
    if (cfg.title) btn.title = cfg.title;
    btn.addEventListener("click", () => {
      const setDlg = document.getElementById("settings-dialog");
      if (setDlg && setDlg.open) setDlg.close();
      try {
        if (typeof cfg.onClick === "function") cfg.onClick();
      } catch (err) {
        showToast(`插件功能执行失败：${err}`, true);
      }
    });
    slot.appendChild(btn);
  }
}

function renderPluginToolbarButtons() {
  const slot = document.getElementById("plugin-toolbar-slot");
  if (!slot) return;
  slot.innerHTML = "";
  for (const cfg of _pluginRegistry.toolbarButtons) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn ghost";
    btn.dataset.pluginBtn = cfg.id;
    btn.textContent = cfg.label || cfg.id;
    if (cfg.title) btn.title = cfg.title;
    btn.addEventListener("click", () => {
      try {
        if (typeof cfg.onClick === "function") cfg.onClick();
      } catch (err) {
        showToast(`插件按钮执行失败：${err}`, true);
      }
    });
    slot.appendChild(btn);
  }
}

function renderPluginCardActions(card) {
  const slot = document.getElementById("plugin-card-actions-slot");
  if (!slot) return;
  slot.innerHTML = "";
  if (!card) return;
  for (const act of _pluginRegistry.cardActions) {
    if (Array.isArray(act.kinds) && act.kinds.length && !act.kinds.includes(card.kind)) continue;
    if (Array.isArray(act.systems) && act.systems.length && !act.systems.includes(card.system)) continue;
    if (Array.isArray(act.exts) && act.exts.length && !act.exts.includes(card.ext)) continue;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn ghost full";
    btn.textContent = act.label || act.id;
    btn.addEventListener("click", () => {
      try {
        if (typeof act.onClick === "function") act.onClick(card);
      } catch (err) {
        showToast(`插件动作执行失败：${err}`, true);
      }
    });
    slot.appendChild(btn);
  }
}

window.TRPGPlugins = {
  version: "1.0.0",
  registerToolbarButton(cfg) {
    if (!cfg || !cfg.id) return;
    _pluginRegistry.toolbarButtons = _pluginRegistry.toolbarButtons.filter((b) => b.id !== cfg.id);
    _pluginRegistry.toolbarButtons.push(cfg);
    renderPluginToolbarButtons();
  },
  unregisterToolbarButton(id) {
    _pluginRegistry.toolbarButtons = _pluginRegistry.toolbarButtons.filter((b) => b.id !== id);
    renderPluginToolbarButtons();
  },
  registerSettingsAction(cfg) {
    if (!cfg || !cfg.id) return;
    _pluginRegistry.settingsActions = _pluginRegistry.settingsActions.filter((a) => a.id !== cfg.id);
    _pluginRegistry.settingsActions.push(cfg);
    renderPluginSettingsActions();
  },
  unregisterSettingsAction(id) {
    _pluginRegistry.settingsActions = _pluginRegistry.settingsActions.filter((a) => a.id !== id);
    renderPluginSettingsActions();
  },
  registerCardAction(cfg) {
    if (!cfg || !cfg.id) return;
    _pluginRegistry.cardActions = _pluginRegistry.cardActions.filter((a) => a.id !== cfg.id);
    _pluginRegistry.cardActions.push(cfg);
  },
  unregisterCardAction(id) {
    _pluginRegistry.cardActions = _pluginRegistry.cardActions.filter((a) => a.id !== id);
  },
  openModal({ title = "插件窗口", html = "", wide = false, onMount = null } = {}) {
    const dlg = document.getElementById("plugin-modal-dialog");
    const titleEl = document.getElementById("plugin-modal-title");
    const bodyEl = document.getElementById("plugin-modal-body");
    if (!dlg || !titleEl || !bodyEl) return;
    dlg.classList.toggle("plugin-modal-wide", Boolean(wide));
    titleEl.textContent = title;
    bodyEl.innerHTML = html;
    if (!dlg.open) dlg.showModal();
    if (typeof onMount === "function") {
      try {
        onMount(bodyEl, dlg);
      } catch (err) {
        showToast(`插件弹窗渲染出错：${err}`, true);
      }
    }
  },
  closeModal() {
    const dlg = document.getElementById("plugin-modal-dialog");
    if (dlg && dlg.open) dlg.close();
  },
  setBackground({ type = "image", url = "", html = "", opacity = 1, blur = 0 } = {}) {
    const layer = document.getElementById("plugin-bg-layer");
    if (!layer) return;
    layer.innerHTML = "";
    layer.style.opacity = String(Math.max(0.05, Math.min(1, Number(opacity) || 1)));
    layer.style.filter = blur > 0 ? `blur(${Number(blur)}px)` : "";
    if (type === "video" && url) {
      const v = document.createElement("video");
      v.src = url;
      v.autoplay = true;
      v.loop = true;
      v.muted = true;
      v.playsInline = true;
      layer.appendChild(v);
    } else if (type === "image" && url) {
      const img = document.createElement("img");
      img.src = url;
      img.alt = "";
      layer.appendChild(img);
    } else if (type === "iframe" && url) {
      const ifr = document.createElement("iframe");
      ifr.src = url;
      ifr.sandbox = "allow-scripts allow-same-origin";
      layer.appendChild(ifr);
    } else if (type === "html" && html) {
      layer.innerHTML = html;
    } else {
      this.clearBackground();
      return;
    }
    layer.hidden = false;
    document.body.classList.add("has-plugin-bg");
  },
  clearBackground() {
    const layer = document.getElementById("plugin-bg-layer");
    if (layer) {
      layer.innerHTML = "";
      layer.hidden = true;
      layer.style.filter = "";
      layer.style.opacity = "";
    }
    document.body.classList.remove("has-plugin-bg");
  },
  on(event, handler) {
    if (!event || typeof handler !== "function") return;
    if (!_pluginRegistry.listeners[event]) _pluginRegistry.listeners[event] = [];
    _pluginRegistry.listeners[event].push(handler);
  },
  off(event, handler) {
    const list = _pluginRegistry.listeners[event];
    if (!list) return;
    _pluginRegistry.listeners[event] = list.filter((fn) => fn !== handler);
  },
  _emit(event, payload) {
    const list = _pluginRegistry.listeners[event] || [];
    for (const fn of list) {
      try {
        fn(payload);
      } catch (err) {
        console.error(`[TRPGPlugins] event ${event} error:`, err);
      }
    }
  },
  getCards() {
    return (state.library && state.library.cards) ? state.library.cards.slice() : [];
  },
  getProfile() {
    return (state.library && state.library.profile) ? { ...state.library.profile } : {};
  },
  getConfig() {
    return (state.library && state.library.config) ? { ...state.library.config } : {};
  },
  showToast(msg, isError = false) {
    showToast(msg, isError);
  },
  async refreshLibrary() {
    await loadLibrary(false);
    return state.library;
  },
  async callBackend(pluginId, action, payload = {}) {
    if (!isWebMode && api() && api().call_plugin_backend) {
      return await api().call_plugin_backend(pluginId, action, payload);
    }
    return await _webFetchJson(`/api/plugin/${encodeURIComponent(pluginId)}/${encodeURIComponent(action)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
  },
  getMediaUrl(pluginId, subpath, params = {}) {
    const q = new URLSearchParams(params);
    if (lanAuthToken) q.set("token", lanAuthToken);
    const qs = q.toString();
    return `/api/plugin-file/${encodeURIComponent(pluginId)}/${subpath}${qs ? `?${qs}` : ""}`;
  },
};

async function loadEnabledPlugins() {
  try {
    const res = await _webFetchJson("/api/plugins");
    if (!res || !res.ok || !Array.isArray(res.plugins)) return;
    for (const pl of res.plugins) {
      if (_pluginRegistry.loadedIds.has(pl.id)) continue;
      _pluginRegistry.loadedIds.add(pl.id);
      if (pl.style) {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = `/plugins/${encodeURIComponent(pl.id)}/${pl.style}?v=${encodeURIComponent(pl.version || "1")}`;
        link.dataset.pluginAsset = pl.id;
        document.head.appendChild(link);
      }
      if (pl.entry) {
        const script = document.createElement("script");
        script.src = `/plugins/${encodeURIComponent(pl.id)}/${pl.entry}?v=${encodeURIComponent(pl.version || "1")}`;
        script.dataset.pluginAsset = pl.id;
        script.onerror = () => showToast(`插件「${pl.name}」脚本加载失败`, true);
        document.body.appendChild(script);
      }
    }
  } catch (err) {
    console.error("[TRPGPlugins] load error:", err);
  }
}

async function renderPluginManagerList() {
  const host = document.getElementById("plugin-manager-list");
  const dirHint = document.getElementById("plugin-dir-hint");
  if (!host || isWebMode || !api() || !api().list_plugins) return;
  const res = await api().list_plugins();
  if (!res || !res.ok) return;
  if (dirHint && res.pluginsDir) {
    dirHint.textContent = `插件目录：${res.pluginsDir}`;
  }
  const items = res.plugins || [];
  if (!items.length) {
    host.innerHTML = `<div class="mono-sub" style="padding:18px 0;text-align:center">暂未安装任何插件。将插件放入 plugins/ 目录或点击上方「导入插件 (.zip)」即可扩展功能。</div>`;
    return;
  }
  host.innerHTML = items
    .map(
      (pl) => `<div class="plugin-item-card${pl.enabled ? "" : " disabled"}">
        <div class="plugin-item-info">
          <div class="plugin-item-title">
            <span>🧩 ${escapeHtml(pl.name)}</span>
            <span class="plugin-item-ver">v${escapeHtml(pl.version)}</span>
            ${pl.author ? `<span class="mono-sub">by ${escapeHtml(pl.author)}</span>` : ""}
          </div>
          <div class="plugin-item-desc">${escapeHtml(pl.description || "无简介")}</div>
        </div>
        <div class="plugin-item-actions">
          ${
            pl.enabled && _pluginRegistry.settingsActions.some((a) => a.pluginId === pl.id)
              ? `<button type="button" class="btn small primary" data-plugin-open="${escapeHtml(pl.id)}">打开设置</button>`
              : ""
          }
          <label class="toggle-line" style="padding:0">
            <input type="checkbox" data-plugin-toggle="${escapeHtml(pl.id)}"${pl.enabled ? " checked" : ""} />
            <span style="font-size:12.5px">${pl.enabled ? "已启用" : "已禁用"}</span>
          </label>
          <button type="button" class="btn small danger-text" data-plugin-remove="${escapeHtml(pl.id)}">卸载</button>
        </div>
      </div>`
    )
    .join("");

  host.querySelectorAll("[data-plugin-open]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pid = btn.dataset.pluginOpen;
      const act = _pluginRegistry.settingsActions.find((a) => a.pluginId === pid);
      if (act && typeof act.onClick === "function") {
        const setDlg = document.getElementById("settings-dialog");
        if (setDlg && setDlg.open) setDlg.close();
        act.onClick();
      }
    });
  });

  host.querySelectorAll("[data-plugin-toggle]").forEach((chk) => {
    chk.addEventListener("change", async () => {
      const pid = chk.dataset.pluginToggle;
      const r = await api().set_plugin_enabled(pid, chk.checked);
      if (r && r.ok) {
        await renderPluginManagerList();
        showToast(chk.checked ? "已启用插件（点「重载插件」或重启生效）" : "已禁用插件（重启或重载后生效）");
      } else {
        showToast((r && r.error) || "操作失败", true);
      }
    });
  });

  host.querySelectorAll("[data-plugin-remove]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const pid = btn.dataset.pluginRemove;
      const r = await api().remove_plugin(pid);
      if (r && r.ok) {
        await renderPluginManagerList();
        showToast("已卸载插件（重启或重载后彻底清理）");
      } else {
        showToast((r && r.error) || "卸载失败", true);
      }
    });
  });
}

function initPluginSystem() {
  const installBtn = document.getElementById("btn-plugin-install");
  const openDirBtn = document.getElementById("btn-plugin-open-dir");
  const reloadBtn = document.getElementById("btn-plugin-reload");
  const pluginsTabBtn = document.querySelector('[data-set-tab="plugins"]');

  if (pluginsTabBtn) {
    pluginsTabBtn.addEventListener("click", () => renderPluginManagerList());
  }
  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      const res = await api().install_plugin_zip();
      if (res && res.ok) {
        await renderPluginManagerList();
        await loadEnabledPlugins();
        showToast(`已安装插件：${res.pluginId}`);
      } else if (res && !res.cancelled) {
        showToast((res && res.error) || "安装失败", true);
      }
    });
  }
  if (openDirBtn) {
    openDirBtn.addEventListener("click", async () => {
      await api().open_plugins_dir();
    });
  }
  if (reloadBtn) {
    reloadBtn.addEventListener("click", () => {
      window.location.reload();
    });
  }

  // Load enabled plugins after initial UI is ready
  setTimeout(() => loadEnabledPlugins(), 200);
}

const diceHistory = [];

function _randInt(min, max) {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function evaluateDiceExpr(rawExpr) {
  const expr = String(rawExpr || "").trim().toLowerCase().replace(/\s+/g, "").replace(/×/g, "*");
  if (!expr) return null;

  // Bonus / Penalty dice: b1, b2, p1, p2
  const bpMatch = expr.match(/^([bp])([1-3])?$/);
  if (bpMatch) {
    const isBonus = bpMatch[1] === "b";
    const extra = Number(bpMatch[2] || 1);
    const units = _randInt(0, 9);
    const tensRolls = [];
    for (let i = 0; i <= extra; i++) tensRolls.push(_randInt(0, 9));
    const vals = tensRolls.map((t) => (t === 0 && units === 0 ? 100 : t * 10 + units));
    const finalVal = isBonus ? Math.min(...vals) : Math.max(...vals);
    const label = isBonus ? `奖励骰 b${extra}` : `惩罚骰 p${extra}`;
    return {
      expr: label,
      total: finalVal,
      detail: `${label}：候选 [${vals.join(", ")}] → 取 ${finalVal}`,
    };
  }

  // Standard NdM(+/-/*K)
  const stdMatch = expr.match(/^(\d{0,2})d(\d{1,4})([+\-*])?(\d{1,4})?$/);
  if (!stdMatch) return null;
  const count = Math.max(1, Math.min(50, Number(stdMatch[1] || 1)));
  const sides = Math.max(2, Math.min(10000, Number(stdMatch[2])));
  const op = stdMatch[3] || "";
  const mod = Number(stdMatch[4] || 0);
  const rolls = [];
  for (let i = 0; i < count; i++) rolls.push(_randInt(1, sides));
  const sum = rolls.reduce((a, b) => a + b, 0);
  let total = sum;
  if (op === "+") total = sum + mod;
  else if (op === "-") total = sum - mod;
  else if (op === "*") total = sum * mod;

  const rollsStr = count > 1 ? `[${rolls.join("+")}]` : `${sum}`;
  const tail = op ? ` ${op} ${mod}` : "";
  return {
    expr: `${count}d${sides}${op}${op ? mod : ""}`,
    total,
    detail: `${count}d${sides}${tail} = ${rollsStr}${tail} → ${total}`,
  };
}

function recordDiceRoll(label, total, detail) {
  diceHistory.unshift({ label, total, detail });
  if (diceHistory.length > 30) diceHistory.pop();
  const numEl = document.getElementById("dice-result-num");
  const detEl = document.getElementById("dice-result-detail");
  if (numEl) numEl.textContent = String(total);
  if (detEl) detEl.textContent = detail;
  renderDiceHistory();
  if (window.TRPGPlugins && window.TRPGPlugins._emit) {
    window.TRPGPlugins._emit("dice:rolled", { label, total, detail });
  }
}

function renderDiceHistory() {
  const host = document.getElementById("dice-history-list");
  if (!host) return;
  if (diceHistory.length === 0) {
    host.innerHTML = `<div class="mono-sub">暂无掷骰记录</div>`;
    return;
  }
  host.innerHTML = diceHistory
    .map(
      (it) => `<div class="dice-hist-item">
        <span>${escapeHtml(it.detail)}</span>
        <span class="dice-hist-val">${escapeHtml(it.total)}</span>
      </div>`
    )
    .join("");
}

function rollCocSkillCheck(skillName, skillVal) {
  const r = _randInt(1, 100);
  let verdict = "失败";
  if (r <= 5 && r <= skillVal) verdict = "✨ 大成功！";
  else if (r >= 96 && (skillVal < 50 || r === 100)) verdict = "💀 大失败！";
  else if (r <= Math.floor(skillVal / 5)) verdict = "极难成功";
  else if (r <= Math.floor(skillVal / 2)) verdict = "困难成功";
  else if (r <= skillVal) verdict = "成功";
  const detail = `【${skillName}】1d100 = ${r} / ${skillVal} → ${verdict}`;
  recordDiceRoll(`${skillName} 检定`, r, detail);
  showToast(`🎲 ${detail}`, verdict.includes("失败"));
}

function bindDiceAndBackup() {
  const diceBtn = document.getElementById("btn-dice-roller");
  if (diceBtn) {
    diceBtn.addEventListener("click", () => {
      renderDiceHistory();
      document.getElementById("dice-dialog").showModal();
    });
  }
  document.querySelectorAll("[data-dice-expr]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const res = evaluateDiceExpr(btn.dataset.diceExpr);
      if (res) recordDiceRoll(res.expr, res.total, res.detail);
    });
  });
  const diceForm = document.getElementById("dice-custom-form");
  if (diceForm) {
    diceForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const inp = document.getElementById("dice-expr-input");
      const res = evaluateDiceExpr(inp.value);
      if (!res) {
        showToast("表达式格式不支持，试试 1d100、3d6*5、2d8+3 或 b1/p1", true);
        return;
      }
      recordDiceRoll(res.expr, res.total, res.detail);
    });
  }
  const clearBtn = document.getElementById("btn-dice-clear");
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      diceHistory.length = 0;
      renderDiceHistory();
    });
  }
  const copyLastBtn = document.getElementById("btn-dice-copy-last");
  if (copyLastBtn) {
    copyLastBtn.addEventListener("click", async () => {
      if (!diceHistory.length) {
        showToast("还没有掷骰结果可复制", true);
        return;
      }
      const txt = diceHistory[0].detail;
      try {
        await navigator.clipboard.writeText(txt);
        showToast("已复制最近一次掷骰结果");
      } catch {
        showToast(txt);
      }
    });
  }

  // Backup Export & Import
  const expBtn = document.getElementById("btn-export-backup");
  if (expBtn) {
    expBtn.addEventListener("click", async () => {
      const res = await api().export_backup_zip();
      if (res && res.ok) {
        showToast(`已导出档案备份：${res.path}`);
      } else if (res && !res.cancelled) {
        showToast(res.error || "导出备份失败", true);
      }
    });
  }
  const impBtn = document.getElementById("btn-import-backup");
  if (impBtn) {
    impBtn.addEventListener("click", async () => {
      const res = await api().import_backup_zip();
      if (res && res.ok) {
        state.library = res.library;
        renderAll();
        showToast(`已成功还原：${res.summary}`);
      } else if (res && !res.cancelled) {
        showToast(res.error || "还原备份失败", true);
      }
    });
  }
}

let latestUpdateResult = null;

function renderUpdateDialog(res) {
  const card = document.getElementById("update-status-card");
  const titleEl = document.getElementById("update-status-title");
  const metaEl = document.getElementById("update-status-meta");
  const notesBox = document.getElementById("update-notes-box");
  const notesPre = document.getElementById("update-notes-pre");
  const pageBtn = document.getElementById("btn-update-open-page");
  const zipBtn = document.getElementById("btn-update-download-zip");
  const badgeBtn = document.getElementById("btn-update-badge");

  card.classList.remove("has-update");
  notesBox.hidden = true;
  pageBtn.hidden = true;
  zipBtn.hidden = true;

  if (!res) {
    titleEl.textContent = "正在连接 GitHub 检查最新版本…";
    return;
  }

  if (!res.ok) {
    titleEl.textContent = "检查更新失败";
    metaEl.textContent = res.error || "无法连接到 GitHub";
    if (res.releasesPageUrl) {
      pageBtn.hidden = false;
      pageBtn.dataset.url = res.releasesPageUrl;
    }
    return;
  }

  if (res.hasUpdate) {
    card.classList.add("has-update");
    titleEl.textContent = `✨ 发现新版本 v${res.latestVersion}`;
    metaEl.textContent = `当前版本：v${res.currentVersion} → 最新版本：v${res.latestVersion}${res.publishedAt ? `（发布于 ${res.publishedAt}）` : ""}`;
    if (res.notes) {
      notesBox.hidden = false;
      notesPre.textContent = res.notes;
    }
    if (res.htmlUrl) {
      pageBtn.hidden = false;
      pageBtn.dataset.url = res.htmlUrl;
    }
    if (res.downloadUrl) {
      zipBtn.hidden = false;
      zipBtn.dataset.url = res.downloadUrl;
    }
    if (badgeBtn) {
      badgeBtn.hidden = false;
      badgeBtn.textContent = `✨ 新版本 v${res.latestVersion}`;
    }
  } else {
    titleEl.textContent = `✅ 当前已是最新版本（v${res.currentVersion}）`;
    metaEl.textContent = res.latestVersion
      ? `GitHub 最新正式版：v${res.latestVersion}${res.publishedAt ? `（${res.publishedAt}）` : ""}`
      : "暂无更新";
    if (res.htmlUrl) {
      pageBtn.hidden = false;
      pageBtn.dataset.url = res.htmlUrl;
    }
    if (badgeBtn) badgeBtn.hidden = true;
  }
}

async function runUpdateCheck(silent = false) {
  if (isWebMode || !api() || !api().check_updates) return;
  if (!silent) {
    renderUpdateDialog(null);
    const dlg = document.getElementById("update-dialog");
    if (dlg && !dlg.open) dlg.showModal();
  }
  const res = await api().check_updates();
  latestUpdateResult = res;
  if (!silent) {
    renderUpdateDialog(res);
  } else if (res && res.ok && res.hasUpdate) {
    const badgeBtn = document.getElementById("btn-update-badge");
    if (badgeBtn) {
      badgeBtn.hidden = false;
      badgeBtn.textContent = `✨ 新版本 v${res.latestVersion}`;
    }
  }
}

function bindUpdateChecker() {
  const checkBtn = document.getElementById("btn-check-updates");
  const badgeBtn = document.getElementById("btn-update-badge");
  const recheckBtn = document.getElementById("btn-update-recheck");
  const pageBtn = document.getElementById("btn-update-open-page");
  const zipBtn = document.getElementById("btn-update-download-zip");

  if (checkBtn) {
    checkBtn.addEventListener("click", () => {
      const setDlg = document.getElementById("settings-dialog");
      if (setDlg && setDlg.open) setDlg.close();
      runUpdateCheck(false);
    });
  }
  if (badgeBtn) {
    badgeBtn.addEventListener("click", () => {
      if (latestUpdateResult) {
        renderUpdateDialog(latestUpdateResult);
        document.getElementById("update-dialog").showModal();
      } else {
        runUpdateCheck(false);
      }
    });
  }
  if (recheckBtn) recheckBtn.addEventListener("click", () => runUpdateCheck(false));
  if (pageBtn) {
    pageBtn.addEventListener("click", () => {
      if (pageBtn.dataset.url && api() && api().open_external_url) {
        api().open_external_url(pageBtn.dataset.url);
      }
    });
  }
  if (zipBtn) {
    zipBtn.addEventListener("click", () => {
      if (zipBtn.dataset.url && api() && api().open_external_url) {
        api().open_external_url(zipBtn.dataset.url);
        showToast("已开始在浏览器下载最新绿色版压缩包");
      }
    });
  }
}

let onboardingShownThisSession = false;

function openOnboardingDialog() {
  const dlg = document.getElementById("onboarding-dialog");
  if (!dlg) return;
  const cfg = (state.library && state.library.config) || {};
  const dirEl = document.getElementById("onboarding-default-dirs");
  if (dirEl && cfg.sourceDir) {
    dirEl.textContent = `当前人物卡目录：${cfg.sourceDir}`;
  }
  if (!dlg.open) dlg.showModal();
}

async function dismissOnboardingDialog() {
  const dlg = document.getElementById("onboarding-dialog");
  if (dlg && dlg.open) dlg.close();
  onboardingShownThisSession = true;
  if (!isWebMode && api() && api().update_config) {
    const res = await api().update_config({ onboardingDone: true });
    if (res && res.ok && res.library) {
      state.library = res.library;
    }
  }
}

function bindOnboarding() {
  const doneBtn = document.getElementById("btn-onboarding-done");
  const closeX = document.getElementById("btn-onboarding-close-x");
  const reopenBtn = document.getElementById("btn-open-onboarding");
  const pickDirBtn = document.getElementById("btn-onboard-pick-dir");
  const importBtn = document.getElementById("btn-onboard-import");

  if (doneBtn) doneBtn.addEventListener("click", dismissOnboardingDialog);
  if (closeX) closeX.addEventListener("click", dismissOnboardingDialog);
  if (reopenBtn) {
    reopenBtn.addEventListener("click", () => {
      const setDlg = document.getElementById("settings-dialog");
      if (setDlg && setDlg.open) setDlg.close();
      openOnboardingDialog();
    });
  }
  if (pickDirBtn) {
    pickDirBtn.addEventListener("click", async () => {
      if (isWebMode) return;
      const res = await api().pick_directory("sourceDir");
      if (res && res.ok) {
        state.library = res.library;
        renderAll();
        showToast("已切换到你的人物卡文件夹！");
        await dismissOnboardingDialog();
      }
    });
  }
  if (importBtn) {
    importBtn.addEventListener("click", async () => {
      await dismissOnboardingDialog();
      const inp = document.getElementById("smart-file-input");
      if (inp) inp.click();
    });
  }
}

function openLanAuthDialog() {
  const dlg = document.getElementById("lan-auth-dialog");
  if (!dlg || dlg.open) return;
  const inp = document.getElementById("lan-auth-pin-input");
  if (inp) inp.value = "";
  dlg.showModal();
}

function applyWebModeUi() {
  document.body.classList.add("web-mode");
  const hideIds = [
    "btn-batch-mode",
    "btn-lan-share",
    "btn-new-card",
    "btn-open-dir",
    "btn-settings",
    "btn-add-system",
    "btn-save-detail",
    "btn-reset-auto",
    "btn-pick-embedded",
    "btn-pick-art",
    "btn-pick-local",
    "btn-clear-cover",
    "btn-export-png",
    "btn-edit-text",
    "btn-reveal-file",
    "btn-dup-file",
    "btn-rename-file",
    "btn-del-file",
    "btn-log-export-html",
    "btn-log-rename-title",
  ];
  hideIds.forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.classList.add("desktop-only");
  });
  const openBtn = document.getElementById("btn-detail-open");
  if (openBtn) openBtn.textContent = "📥 预览 / 下载原文件";
  const uploadBtn = document.getElementById("btn-web-upload");
  if (uploadBtn) uploadBtn.hidden = !webAllowUpload;
}

function _arrayBufferToBase64(buf) {
  const bytes = new Uint8Array(buf);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

async function handleSmartFiles(fileList) {
  if (!fileList || fileList.length === 0) return;
  if (isWebMode && !webAllowUpload) {
    showToast("电脑端尚未开启局域网上传权限", true);
    return;
  }
  const files = Array.from(fileList);
  const dlg = document.getElementById("smart-import-dialog");
  const listEl = document.getElementById("smart-import-list");
  const summaryEl = document.getElementById("smart-import-summary");
  const confirmBtn = document.getElementById("btn-smart-confirm-upload");

  if (!dlg.open) {
    smartUploadQueue = [];
    listEl.innerHTML = "";
    summaryEl.textContent = `正在智能识别 ${files.length} 个文件…`;
    confirmBtn.disabled = true;
    dlg.showModal();
  } else {
    summaryEl.textContent = `正在追加识别 ${files.length} 个文件…`;
    confirmBtn.disabled = true;
  }

  const samples = [];
  for (const f of files) {
    const slice = f.slice(0, 65536);
    const buf = await slice.arrayBuffer();
    samples.push({ name: f.name, sampleB64: _arrayBufferToBase64(buf) });
  }

  const res = await _webFetchJson("/api/classify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ files: samples }),
  });

  if (!res || !res.ok) {
    showToast((res && res.error) || "智能识别失败", true);
    if (smartUploadQueue.length === 0) dlg.close();
    confirmBtn.disabled = false;
    return;
  }

  (res.results || []).forEach((info, i) => {
    const f = files[i];
    if (!f) return;
    smartUploadQueue.push({
      file: f,
      name: f.name,
      size: f.size,
      target: info.target || "cards",
      system: info.system || "",
      hint: info.hint || "待导入",
    });
  });

  renderSmartUploadQueue();
  confirmBtn.disabled = smartUploadQueue.length === 0;
}

function renderSmartUploadQueue() {
  const listEl = document.getElementById("smart-import-list");
  const summaryEl = document.getElementById("smart-import-summary");
  const confirmBtn = document.getElementById("btn-smart-confirm-upload");

  if (smartUploadQueue.length === 0) {
    listEl.innerHTML = `<p class="mono-sub" style="text-align:center;padding:18px 0">待导入列表为空</p>`;
    summaryEl.textContent = "已清空待导入文件";
    confirmBtn.disabled = true;
    return;
  }

  const counts = { cards: 0, rulebooks: 0, logs: 0, modules: 0 };
  smartUploadQueue.forEach((it) => {
    counts[it.target] = (counts[it.target] || 0) + 1;
  });
  summaryEl.textContent = `共 ${smartUploadQueue.length} 个文件（人物卡 ${counts.cards} · 规则书 ${counts.rulebooks} · Log ${counts.logs} · 模组 ${counts.modules}），可手动调整归属：`;
  confirmBtn.disabled = false;

  listEl.innerHTML = smartUploadQueue
    .map(
      (it, idx) => `
      <div class="smart-import-row" data-idx="${idx}">
        <div class="smart-import-meta">
          <div class="smart-import-name" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</div>
          <div class="smart-import-hint">${escapeHtml(it.hint)} · ${formatSize(it.size)}</div>
        </div>
        <select class="smart-import-target" data-smart-target="${idx}" aria-label="目标分类">
          <option value="cards"${it.target === "cards" ? " selected" : ""}>🎭 人物卡</option>
          <option value="rulebooks"${it.target === "rulebooks" ? " selected" : ""}>📚 规则书</option>
          <option value="logs"${it.target === "logs" ? " selected" : ""}>📜 跑团 Log</option>
          <option value="modules"${it.target === "modules" ? " selected" : ""}>🗺️ 跑团模组</option>
        </select>
        <button type="button" class="btn small ghost" data-smart-remove="${idx}" title="移除">✕</button>
      </div>`
    )
    .join("");

  listEl.querySelectorAll("[data-smart-target]").forEach((sel) => {
    sel.addEventListener("change", (e) => {
      const idx = Number(sel.dataset.smartTarget);
      if (smartUploadQueue[idx]) {
        smartUploadQueue[idx].target = e.target.value;
        renderSmartUploadQueue();
      }
    });
  });

  listEl.querySelectorAll("[data-smart-remove]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.smartRemove);
      smartUploadQueue.splice(idx, 1);
      renderSmartUploadQueue();
    });
  });
}

function updateLanShareDialogUi(status) {
  if (!status) return;
  const banner = document.getElementById("lan-status-banner");
  const statusText = document.getElementById("lan-status-text");
  const statusSub = document.getElementById("lan-status-sub");
  const toggleBtn = document.getElementById("btn-lan-toggle");
  const qrPanel = document.getElementById("lan-qr-panel");
  const topBtn = document.getElementById("btn-lan-share");
  const portInput = document.getElementById("lan-port-input");
  const pinInput = document.getElementById("lan-pin-input");
  const uploadChk = document.getElementById("lan-allow-upload");

  if (portInput) portInput.value = String(status.port || 18765);
  if (pinInput && document.activeElement !== pinInput) pinInput.value = status.pin || "";
  if (uploadChk) uploadChk.checked = Boolean(status.allowUpload);

  if (status.running) {
    banner.classList.add("active");
    statusText.textContent = `🟢 局域网共享运行中（端口 ${status.port}）`;
    statusSub.textContent = status.allowUpload
      ? "手机扫码可浏览并上传文件" + (status.pin ? "（已启用口令保护）" : "")
      : "手机扫码为只读浏览模式" + (status.pin ? "（已启用口令保护）" : "");
    toggleBtn.textContent = "停止共享";
    toggleBtn.classList.remove("primary");
    toggleBtn.classList.add("danger-solid");
    if (topBtn) {
      topBtn.classList.add("lan-active");
      topBtn.textContent = "📱 局域网 ●";
    }
    qrPanel.hidden = false;

    const urlSelect = document.getElementById("lan-url-select");
    const urlInput = document.getElementById("lan-url-input");
    const qrImg = document.getElementById("lan-qr-img");
    const urls = status.urls && status.urls.length ? status.urls : [status.primaryUrl];
    urlSelect.innerHTML = urls.map((u) => `<option value="${escapeHtml(u)}">${escapeHtml(u)}</option>`).join("");
    const activeUrl = urls[0];
    urlInput.value = activeUrl;
    qrImg.src = `/api/qr?text=${encodeURIComponent(activeUrl)}&t=${Date.now()}`;
  } else {
    banner.classList.remove("active");
    statusText.textContent = "局域网共享未开启";
    statusSub.textContent = "开启后，同一 Wi-Fi 下的手机/平板扫码即可浏览人物卡、阅读染色 Log 与复制 .st";
    toggleBtn.textContent = "开启共享";
    toggleBtn.classList.add("primary");
    toggleBtn.classList.remove("danger-solid");
    if (topBtn) {
      topBtn.classList.remove("lan-active");
      topBtn.textContent = "📱 局域网";
    }
    qrPanel.hidden = true;
  }
}

function bindLanAndSmartUpload() {
  // 1. Mobile sidebar drawer
  const mobileBtn = document.getElementById("btn-mobile-menu");
  const sidebarEl = document.querySelector(".sidebar");
  const backdrop = document.getElementById("mobile-backdrop");
  function closeMobileDrawer() {
    if (sidebarEl) sidebarEl.classList.remove("mobile-open");
    if (backdrop) backdrop.hidden = true;
  }
  if (mobileBtn) {
    mobileBtn.addEventListener("click", () => {
      if (!sidebarEl) return;
      const open = sidebarEl.classList.toggle("mobile-open");
      if (backdrop) backdrop.hidden = !open;
    });
  }
  if (backdrop) backdrop.addEventListener("click", closeMobileDrawer);
  if (sidebarEl) {
    sidebarEl.addEventListener("click", (e) => {
      if (window.innerWidth <= 820 && e.target.closest(".nav-item, .tag-chip")) {
        closeMobileDrawer();
      }
    });
  }

  // 2. Smart file picker triggers
  const fileInput = document.getElementById("smart-file-input");
  if (fileInput) {
    fileInput.addEventListener("change", async () => {
      if (fileInput.files && fileInput.files.length > 0) {
        const picked = Array.from(fileInput.files);
        fileInput.value = "";
        await handleSmartFiles(picked);
      }
    });
  }
  const smartPickBtn = document.getElementById("btn-smart-pick-files");
  if (smartPickBtn) {
    smartPickBtn.addEventListener("click", () => {
      const addDlg = document.getElementById("new-card-dialog");
      if (addDlg && addDlg.open) addDlg.close();
      fileInput && fileInput.click();
    });
  }
  const webUploadBtn = document.getElementById("btn-web-upload");
  if (webUploadBtn) webUploadBtn.addEventListener("click", () => fileInput && fileInput.click());
  const addMoreBtn = document.getElementById("btn-smart-add-more");
  if (addMoreBtn) addMoreBtn.addEventListener("click", () => fileInput && fileInput.click());

  // 3. Global external file Drag & Drop overlay
  let dragDepth = 0;
  const overlay = document.getElementById("drag-drop-overlay");
  function isExternalFileDrag(e) {
    if (state.dragIds.length > 0) return false;
    const dt = e.dataTransfer;
    return Boolean(dt && dt.types && Array.from(dt.types).includes("Files"));
  }
  window.addEventListener("dragenter", (e) => {
    if (!isExternalFileDrag(e)) return;
    if (isWebMode && !webAllowUpload) return;
    e.preventDefault();
    dragDepth += 1;
    if (overlay) overlay.hidden = false;
  });
  window.addEventListener("dragover", (e) => {
    if (!isExternalFileDrag(e)) return;
    if (isWebMode && !webAllowUpload) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });
  window.addEventListener("dragleave", (e) => {
    if (dragDepth <= 0) return;
    dragDepth -= 1;
    if (dragDepth <= 0 && overlay) {
      dragDepth = 0;
      overlay.hidden = true;
    }
  });
  window.addEventListener("drop", async (e) => {
    dragDepth = 0;
    if (overlay) overlay.hidden = true;
    if (!isExternalFileDrag(e)) return;
    if (isWebMode && !webAllowUpload) return;
    e.preventDefault();
    const files = e.dataTransfer && e.dataTransfer.files;
    if (files && files.length > 0) {
      const addDlg = document.getElementById("new-card-dialog");
      if (addDlg && addDlg.open) addDlg.close();
      await handleSmartFiles(files);
    }
  });

  // 4. Smart Upload Confirm button
  const confirmUploadBtn = document.getElementById("btn-smart-confirm-upload");
  if (confirmUploadBtn) {
    confirmUploadBtn.addEventListener("click", async () => {
      if (smartUploadQueue.length === 0) return;
      confirmUploadBtn.disabled = true;
      const oldText = confirmUploadBtn.textContent;
      confirmUploadBtn.textContent = "正在导入…";
      try {
        const payloadItems = [];
        for (const it of smartUploadQueue) {
          const buf = await it.file.arrayBuffer();
          payloadItems.push({
            name: it.name,
            target: it.target,
            dataB64: _arrayBufferToBase64(buf),
          });
        }
        const res = await _webFetchJson("/api/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ items: payloadItems }),
        });
        if (res && res.ok) {
          if (res.library) {
            state.library = res.library;
            renderAll();
          } else {
            await loadLibrary(true);
          }
          const dlg = document.getElementById("smart-import-dialog");
          if (dlg && dlg.open) dlg.close();
          smartUploadQueue = [];
          const errNote = res.errors && res.errors.length ? `（${res.errors.length} 个跳过：${res.errors[0]}）` : "";
          showToast(`已智能导入 ${res.count} 个文件${errNote}`);
        } else {
          const msg = (res && res.errors && res.errors[0]) || (res && res.error) || "导入失败";
          showToast(msg, true);
        }
      } catch (err) {
        showToast(`导入出错：${err}`, true);
      } finally {
        confirmUploadBtn.textContent = oldText;
        confirmUploadBtn.disabled = false;
      }
    });
  }

  // 5. LAN Share modal events (Desktop only)
  const lanBtn = document.getElementById("btn-lan-share");
  if (lanBtn) {
    lanBtn.addEventListener("click", async () => {
      if (isWebMode) return;
      const res = await api().get_lan_status();
      if (res && res.ok) updateLanShareDialogUi(res.status);
      document.getElementById("lan-share-dialog").showModal();
    });
  }
  const lanToggleBtn = document.getElementById("btn-lan-toggle");
  if (lanToggleBtn) {
    lanToggleBtn.addEventListener("click", async () => {
      if (isWebMode) return;
      const cur = await api().get_lan_status();
      if (cur && cur.ok && cur.status.running) {
        const res = await api().stop_lan_share();
        if (res && res.ok) {
          updateLanShareDialogUi(res.status);
          showToast("已停止局域网手机共享");
        }
      } else {
        const port = Number(document.getElementById("lan-port-input").value || 18765);
        const allowUpload = document.getElementById("lan-allow-upload").checked;
        const pin = document.getElementById("lan-pin-input").value.trim();
        const res = await api().start_lan_share(port, allowUpload, pin);
        if (res && res.ok) {
          updateLanShareDialogUi(res.status);
          showToast(`局域网共享已开启：${res.status.primaryUrl}`);
        } else {
          showToast((res && res.error) || "开启局域网共享失败", true);
        }
      }
    });
  }
  const lanUrlSelect = document.getElementById("lan-url-select");
  if (lanUrlSelect) {
    lanUrlSelect.addEventListener("change", (e) => {
      const url = e.target.value;
      document.getElementById("lan-url-input").value = url;
      document.getElementById("lan-qr-img").src = `/api/qr?text=${encodeURIComponent(url)}&t=${Date.now()}`;
    });
  }
  const lanCopyBtn = document.getElementById("btn-lan-copy");
  if (lanCopyBtn) {
    lanCopyBtn.addEventListener("click", async () => {
      const url = document.getElementById("lan-url-input").value;
      if (!url) return;
      try {
        await navigator.clipboard.writeText(url);
        showToast("已复制局域网访问链接");
      } catch {
        document.getElementById("lan-url-input").select();
        document.execCommand("copy");
        showToast("已复制局域网访问链接");
      }
    });
  }
  async function syncLanOptions() {
    if (isWebMode || !api() || !api().update_lan_options) return;
    const allowUpload = document.getElementById("lan-allow-upload").checked;
    const pin = document.getElementById("lan-pin-input").value.trim();
    const res = await api().update_lan_options(allowUpload, pin);
    if (res && res.ok) updateLanShareDialogUi(res.status);
  }
  const lanUploadChk = document.getElementById("lan-allow-upload");
  if (lanUploadChk) lanUploadChk.addEventListener("change", syncLanOptions);
  const lanPinInp = document.getElementById("lan-pin-input");
  if (lanPinInp) lanPinInp.addEventListener("change", syncLanOptions);

  // 6. LAN PIN Auth form (Web/Mobile mode)
  const authForm = document.getElementById("lan-auth-form");
  if (authForm) {
    authForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const pin = document.getElementById("lan-auth-pin-input").value.trim();
      const res = await _webFetchJson("/api/auth", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      if (res && res.ok) {
        lanAuthToken = res.token || "";
        sessionStorage.setItem(LAN_TOKEN_KEY, lanAuthToken);
        document.getElementById("lan-auth-dialog").close();
        await loadLibrary(false);
        showToast("验证成功，欢迎浏览！");
      } else {
        showToast((res && res.error) || "口令错误", true);
      }
    });
  }
}

async function initWebMode() {
  isWebMode = true;
  const info = await _webFetchJson("/api/info");
  webAllowUpload = Boolean(info && info.allowUpload);
  applyWebModeUi();
  if (info && info.pinRequired && !info.authenticated) {
    openLanAuthDialog();
  } else {
    await loadLibrary(false);
  }
}

function init() {
  setupDialogs();
  applyTheme(getStoredTheme());
  restoreUiState();
  bindEvents();

  if (window.pywebview && window.pywebview.api) {
    loadLibrary(false).then(() => {
      if (!onboardingShownThisSession && state.library && state.library.config && state.library.config.onboardingDone === false) {
        onboardingShownThisSession = true;
        openOnboardingDialog();
      }
      if (api().get_app_version) {
        api().get_app_version().then((v) => {
          const lbl = document.getElementById("app-version-label");
          if (lbl && v && v.version) lbl.textContent = `v${v.version}`;
        });
      }
      setTimeout(() => runUpdateCheck(true), 2500);
    });
    window.addEventListener("focus", checkDirChanges);
    setInterval(checkDirChanges, 6000);
  } else {
    let desktopReady = false;
    window.addEventListener("pywebviewready", () => {
      desktopReady = true;
      isWebMode = false;
      loadLibrary(false).then(() => {
        if (!onboardingShownThisSession && state.library && state.library.config && state.library.config.onboardingDone === false) {
          onboardingShownThisSession = true;
          openOnboardingDialog();
        }
        if (api().get_app_version) {
          api().get_app_version().then((v) => {
            const lbl = document.getElementById("app-version-label");
            if (lbl && v && v.version) lbl.textContent = `v${v.version}`;
          });
        }
        setTimeout(() => runUpdateCheck(true), 2500);
      });
      window.addEventListener("focus", checkDirChanges);
      setInterval(checkDirChanges, 6000);
    });
    setTimeout(() => {
      if (!desktopReady && !(window.pywebview && window.pywebview.api)) {
        initWebMode();
      }
    }, 350);
  }
}

document.addEventListener("DOMContentLoaded", init);
