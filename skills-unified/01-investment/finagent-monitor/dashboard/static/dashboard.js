/* FinAgent Dashboard — Vanilla JS */

const POLL_INTERVAL_MS = 60000;
const FEED_PAGE_SIZE = 50;
const FEED_SCROLL_PRELOAD_PX = 120;
const THEME_STORAGE_KEY = "finagent-dashboard-theme";
const THEME_OPTIONS = new Set(["system", "light", "dark"]);

const feedListEl = document.getElementById("feed-list");
const feedCountEl = document.getElementById("feed-count");
const feedUpdatedEl = document.getElementById("feed-updated");
const feedLoadingEl = document.getElementById("feed-loading");
const feedErrorEl = document.getElementById("feed-error");
const newContentHintEl = document.getElementById("new-content-hint");
const traceDetailEl = document.getElementById("trace-detail");
const traceMetaEl = document.getElementById("trace-meta");
const detailPanelEl = document.querySelector(".detail-panel");

const filterSourceEl = document.getElementById("filter-source");
const filterAuthorEl = document.getElementById("filter-author");
const filterTimeEl = document.getElementById("filter-time");
const filterTimeReviewEl = document.getElementById("filter-time-review");
const filterSignalEl = document.getElementById("filter-signal");
const filterMinScoreEl = document.getElementById("filter-min-score");
const filterMaxScoreEl = document.getElementById("filter-max-score");
const filterBloggerSearchEl = document.getElementById("filter-blogger-search");
const filterBloggerMinPostsEl = document.getElementById("filter-blogger-min-posts");
const filterBloggerSortEl = document.getElementById("filter-blogger-sort");
const feedGenreStatsEl = document.getElementById("feed-genre-stats");
const viewInvestEl = document.getElementById("view-invest");
const viewReviewEl = document.getElementById("view-review");
const viewBloggerEl = document.getElementById("view-blogger");
const viewSectorEl = document.getElementById("view-sector");
const panelInvestFiltersEl = document.getElementById("panel-invest-filters");
const panelReviewFiltersEl = document.getElementById("panel-review-filters");
const panelBloggerFiltersEl = document.getElementById("panel-blogger-filters");
const panelSectorFiltersEl = document.getElementById("panel-sector-filters");
const viewContractEl = document.getElementById("view-contract");
const filterTimeSectorEl = document.getElementById("filter-time-sector");
const filterMinScoreSectorEl = document.getElementById("filter-min-score-sector");
const filterHighQualityEl = document.getElementById("filter-high-quality");
const detailTitleEl = document.getElementById("detail-title");
const detailSubtitleEl = document.getElementById("detail-subtitle");
const healthDotEl = document.getElementById("health-dot");
const healthStatusEl = document.getElementById("health-status");
const healthItemCountEl = document.getElementById("health-item-count");
const healthSignalCountEl = document.getElementById("health-signal-count");
const healthEventCountEl = document.getElementById("health-event-count");
const healthLatestItemEl = document.getElementById("health-latest-item");
const healthLatestSignalEl = document.getElementById("health-latest-signal");
const panelTitleEl = document.querySelector(".feed-panel h1");
const panelSubtitleEl = document.querySelector(".feed-panel .panel-subtitle");
const themeOptionEls = document.querySelectorAll("[data-theme-option]");
const taskButtonEls = document.querySelectorAll("[data-task]");

let activeTask = "latest";
let selectedRawEventId = null;
let selectedReportName = null;
let selectedBloggerUsername = null;
let feedItems = [];
let reportItems = [];
let bloggerItems = [];
let bloggerMeta = null;
let sectorItems = [];
let sectorDataSource = "signal_entities";
let latestFeedIds = [];
let hasMoreFeed = true;
let loadingMore = false;
let bloggerFilterDebounce = null;
/** @type {"invest"|"review"|"blogger"|"sector"} */
let viewMode = "invest";
/** @type {""|"flash"|"news"|"essay"} */
let activeGenre = "";
/** @type {""|"premarket"|"intraday"|"eod"} */
let activeReportMode = "";
/** Sector drill-down carried from the sector board into the invest feed. */
let activeSector = "";

/* ---- Theme ---- */
function resolveTheme(preference) {
  if (preference === "light" || preference === "dark") return preference;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function getThemePreference() {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    return THEME_OPTIONS.has(saved) ? saved : "system";
  } catch (_) {
    return "system";
  }
}

function applyTheme(preference, persist = false) {
  const nextPreference = THEME_OPTIONS.has(preference) ? preference : "system";
  const resolved = resolveTheme(nextPreference);
  document.body.dataset.themePreference = nextPreference;
  document.body.dataset.theme = resolved;
  document.documentElement.style.colorScheme = resolved;
  themeOptionEls.forEach((button) => {
    const selected = button.dataset.themeOption === nextPreference;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
  });
  if (persist) {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, nextPreference);
    } catch (_) {}
  }
}

// Per-tab filter snapshot so switching tabs restores that tab's conditions
const tabState = {
  invest: {
    source: "",
    author: "",
    time: "24",
    signal: "",
    minScore: "",
    maxScore: "",
    genre: "",
    selectedId: null,
  },
  review: {
    time: "72",
    mode: "",
    selectedFilename: null,
  },
  blogger: {
    search: "",
    minPosts: "1",
    sort: "professionalism",
    selectedUsername: null,
  },
  sector: {
    time: "24",
    minScore: "0",
  },
};

/* ---- Fetch ---- */
async function fetchJSON(url, options = {}) {
  const res = await fetch(url, {
    ...options,
    headers: { Accept: "application/json", ...(options.headers || {}) },
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function formatTimestamp(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

const HEALTH_LABELS = {
  ok: "正常",
  empty: "暂无数据",
  degraded: "降级",
  unavailable: "不可用",
  error: "读取失败",
};

function renderHealth(payload) {
  const state = String(payload?.status || "error");
  const label = HEALTH_LABELS[state] || HEALTH_LABELS.error;
  healthStatusEl.textContent = label;
  healthDotEl.className = `health-dot health-${state}`;
  const counts = payload?.counts || {};
  healthItemCountEl.textContent = counts.items ?? "-";
  healthSignalCountEl.textContent = counts.signals ?? "-";
  healthEventCountEl.textContent = counts.events ?? "-";
  healthLatestItemEl.textContent = formatTimestamp(payload?.latest_item_at);
  healthLatestSignalEl.textContent = formatTimestamp(payload?.latest_signal_at);
}

async function refreshHealth() {
  try {
    const payload = await fetchJSON("/api/health");
    renderHealth(payload);
  } catch (err) {
    renderHealth({ status: "error" });
  }
}

/* ---- Feed / Report URLs ---- */
function feedUrl(offset, limit = FEED_PAGE_SIZE) {
  const p = new URLSearchParams();
  p.set("offset", String(offset));
  p.set("limit", String(limit));
  const src = filterSourceEl.value;
  const aut = filterAuthorEl.value;
  const tm = filterTimeEl.value;
  const sg = filterSignalEl.value;
  const minScore = filterMinScoreEl.value;
  const maxScore = filterMaxScoreEl.value;
  if (activeTask) p.set("task", activeTask);
  if (src) p.set("source", src);
  if (aut) p.set("author", aut);
  if (tm && tm !== "0") p.set("time_window", tm);
  if (sg) p.set("has_signal", sg);
  if (minScore) p.set("min_score", minScore);
  if (maxScore) p.set("max_score", maxScore);
  if (activeGenre) p.set("content_genre", activeGenre);
  if (activeSector) p.set("sector", activeSector);
  if (filterHighQualityEl && filterHighQualityEl.checked) p.set("high_quality_only", "1");
  // The default signal view stays ranked by scored content. Explicit "全部"
  // and "无 Signal" selections retain their literal filter semantics.
  if (sg === "1") p.set("invest_only", "1");
  return `/api/feed?${p.toString()}`;
}

function reportsUrl(offset, limit = FEED_PAGE_SIZE) {
  const p = new URLSearchParams();
  p.set("offset", String(offset));
  p.set("limit", String(limit));
  const tm = filterTimeReviewEl ? filterTimeReviewEl.value : "72";
  if (tm && tm !== "0") p.set("time_window", tm);
  if (activeReportMode) p.set("mode", activeReportMode);
  return `/api/reports?${p.toString()}`;
}

function bloggersUrl(offset, limit = FEED_PAGE_SIZE) {
  const p = new URLSearchParams();
  p.set("offset", String(offset));
  p.set("limit", String(limit));
  const search = filterBloggerSearchEl ? filterBloggerSearchEl.value.trim() : "";
  const minPosts = filterBloggerMinPostsEl ? filterBloggerMinPostsEl.value.trim() : "";
  const sortBy = filterBloggerSortEl ? filterBloggerSortEl.value : "professionalism";
  if (search) p.set("search", search);
  if (minPosts) p.set("min_posts", minPosts);
  if (sortBy) p.set("sort", sortBy);
  return `/api/bloggers?${p.toString()}`;
}

function sectorsUrl(limit = 30) {
  const p = new URLSearchParams();
  p.set("limit", String(limit));
  const tm = filterTimeSectorEl ? filterTimeSectorEl.value : "24";
  const minScore = filterMinScoreSectorEl ? filterMinScoreSectorEl.value.trim() : "";
  if (tm && tm !== "0") p.set("time_window", tm);
  if (minScore) p.set("min_score", minScore);
  return `/api/sectors?${p.toString()}`;
}

function bloggerDetailUrl(username) {
  const p = new URLSearchParams();
  p.set("history_limit", "30");
  return `/api/blogger/${encodeURIComponent(username)}?${p.toString()}`;
}

function formatNumber(value, digits = 1) {
  if (value === null || value === undefined || value === "") return "-";
  const num = Number(value);
  if (!Number.isFinite(num)) return escapeHtml(value);
  return num.toFixed(digits);
}

function formatPercent(value, digits = 0) {
  if (value === null || value === undefined || value === "") return "-";
  const num = Number(value);
  if (!Number.isFinite(num)) return escapeHtml(value);
  return `${num.toFixed(digits)}%`;
}

function severityLabel(level) {
  if (level === "high") return "高优先";
  if (level === "medium") return "中优先";
  return "健康/低优先";
}

function safeExternalUrl(url) {
  const value = String(url || "").trim();
  if (!value) return "";
  try {
    const parsed = new URL(value);
    if ((parsed.protocol === "http:" || parsed.protocol === "https:") && !parsed.username && !parsed.password) {
      return parsed.href;
    }
  } catch (_) {}
  return "";
}

function genreLabel(item) {
  const g = item.content_genre || "flash";
  const map = { flash: "消息", news: "新闻", essay: "小作文" };
  return item.content_genre_label || map[g] || g;
}

function saveActiveTabState() {
  if (viewMode === "invest") {
    tabState.invest = {
      source: filterSourceEl ? filterSourceEl.value : "",
      author: filterAuthorEl ? filterAuthorEl.value : "",
      time: filterTimeEl ? filterTimeEl.value : "24",
      signal: filterSignalEl ? filterSignalEl.value : "",
      minScore: filterMinScoreEl ? filterMinScoreEl.value : "",
      maxScore: filterMaxScoreEl ? filterMaxScoreEl.value : "",
      genre: activeGenre,
      selectedId: selectedRawEventId,
    };
  } else if (viewMode === "review") {
    tabState.review = {
      time: filterTimeReviewEl ? filterTimeReviewEl.value : "72",
      mode: activeReportMode,
      selectedFilename: selectedReportName,
    };
  } else if (viewMode === "sector") {
    tabState.sector = {
      time: filterTimeSectorEl ? filterTimeSectorEl.value : "24",
      minScore: filterMinScoreSectorEl ? filterMinScoreSectorEl.value : "0",
    };
  } else {
    tabState.blogger = {
      search: filterBloggerSearchEl ? filterBloggerSearchEl.value : "",
      minPosts: filterBloggerMinPostsEl ? filterBloggerMinPostsEl.value : "1",
      sort: filterBloggerSortEl ? filterBloggerSortEl.value : "professionalism",
      selectedUsername: selectedBloggerUsername,
    };
  }
}

function restoreTabState(mode) {
  if (mode === "invest") {
    const s = tabState.invest;
    if (filterSourceEl) filterSourceEl.value = s.source || "";
    if (filterAuthorEl) filterAuthorEl.value = s.author || "";
    if (filterTimeEl) filterTimeEl.value = s.time || "24";
    if (filterSignalEl) filterSignalEl.value = s.signal ?? "";
    if (filterMinScoreEl) filterMinScoreEl.value = s.minScore ?? "";
    if (filterMaxScoreEl) filterMaxScoreEl.value = s.maxScore || "";
    activeGenre = s.genre || "";
    selectedRawEventId = s.selectedId;
    selectedReportName = null;
    document.querySelectorAll("#genre-tabs .genre-tab").forEach((btn) => {
      const g = btn.getAttribute("data-genre") || "";
      btn.classList.toggle("active", g === activeGenre);
    });
  } else if (mode === "review") {
    const s = tabState.review;
    if (filterTimeReviewEl) filterTimeReviewEl.value = s.time || "72";
    activeReportMode = s.mode || "";
    selectedReportName = s.selectedFilename;
    selectedRawEventId = null;
    document.querySelectorAll("#report-mode-tabs .genre-tab").forEach((btn) => {
      const m = btn.getAttribute("data-report-mode") || "";
      btn.classList.toggle("active", m === activeReportMode);
    });
  } else if (mode === "sector") {
    const s = tabState.sector;
    if (filterTimeSectorEl) filterTimeSectorEl.value = s.time || "24";
    if (filterMinScoreSectorEl) filterMinScoreSectorEl.value = s.minScore || "0";
    selectedRawEventId = null;
    selectedReportName = null;
    selectedBloggerUsername = null;
  } else {
    const s = tabState.blogger;
    if (filterBloggerSearchEl) filterBloggerSearchEl.value = s.search || "";
    if (filterBloggerMinPostsEl) filterBloggerMinPostsEl.value = s.minPosts || "1";
    if (filterBloggerSortEl) filterBloggerSortEl.value = s.sort || "professionalism";
    selectedBloggerUsername = s.selectedUsername;
    selectedRawEventId = null;
    selectedReportName = null;
  }
}

function applyViewChrome() {
  const isInvest = viewMode === "invest";
  const isReview = viewMode === "review";
  const isBlogger = viewMode === "blogger";
  const isSector = viewMode === "sector";
  if (viewInvestEl) viewInvestEl.classList.toggle("active", isInvest);
  if (viewReviewEl) viewReviewEl.classList.toggle("active", isReview);
  if (viewBloggerEl) viewBloggerEl.classList.toggle("active", isBlogger);
  if (viewSectorEl) viewSectorEl.classList.toggle("active", isSector);

  // Show only the filter panel that belongs to the active tab
  const advancedFilters = document.getElementById("invest-advanced-filters");
  if (advancedFilters) advancedFilters.hidden = !isInvest;
  if (panelInvestFiltersEl) {
    panelInvestFiltersEl.classList.toggle("is-active", isInvest);
  }
  if (panelReviewFiltersEl) {
    panelReviewFiltersEl.classList.toggle("is-active", isReview);
  }
  if (panelBloggerFiltersEl) {
    panelBloggerFiltersEl.classList.toggle("is-active", isBlogger);
  }
  if (panelSectorFiltersEl) {
    panelSectorFiltersEl.classList.toggle("is-active", isSector);
  }

  if (panelTitleEl) {
    panelTitleEl.textContent = isInvest
      ? "投资讯息"
      : isReview
        ? "分析复盘"
        : isBlogger
          ? "博主管理"
          : "板块";
  }
  if (panelSubtitleEl) {
    panelSubtitleEl.textContent = isInvest
      ? "flash · news · essay · 60s 自动刷新"
      : isReview
        ? "盘前 · 盘中 · 盘后复盘 · 60s 自动刷新"
        : isBlogger
          ? "作者画像 · 聚类主题 · 覆盖缺口 · 60s 自动刷新"
          : "板块热度 · 多空净额 · 代表帖 · 60s 自动刷新";
  }
  if (taskButtonEls.length) taskButtonEls.forEach((button) => button.classList.toggle("active", button.dataset.task === activeTask));
  const taskLabel = { latest: "最新相关情报", bloggers: "重点博主最近相关观点", research: "公司/产业研报（按报告日期优先）", market: "市场主张与分歧（逐条保留来源，不计转发共识）" };
  if (panelSubtitleEl && viewMode === "invest" && activeTask) panelSubtitleEl.textContent = `${taskLabel[activeTask]} · 作者 / 时间 / 来源 / 证据状态`;
  if (viewContractEl) {
    const taskLabel = { latest: "最新相关情报", bloggers: "重点博主最近相关观点", research: "公司/产业研报（按报告日期优先）", market: "市场主张与分歧（逐条保留来源，不计转发共识）" };
    viewContractEl.style.cursor = isInvest && activeSector ? "pointer" : "default";
    viewContractEl.style.textDecoration = isInvest && activeSector ? "underline" : "none";
    viewContractEl.textContent = isInvest
      ? `${activeTask ? `当前任务：${taskLabel[activeTask]} · ` : "管理视图："}${activeSector ? `板块「${activeSector}」· 点击此处清除筛选 · ` : ""}${activeTask ? "未评分但内容相关亦可见" : "按筛选条件查看全部采集内容"}`
      : isReview
        ? "当前视图：分析报告（盘前 / 盘中 / 盘后复盘）"
        : isBlogger
          ? "当前视图：已观测作者画像（专业度 · 聚类主题 · 采集缺口）"
          : "当前视图：板块热度榜（L1 语义抽取 · 多空净额 · 代表帖）";
  }
  if (detailTitleEl) {
    detailTitleEl.textContent = isInvest
      ? "内容原文与证据"
      : isReview
        ? "分析报告"
        : isBlogger
          ? "博主画像"
          : "板块详情";
  }
  if (detailSubtitleEl) {
    detailSubtitleEl.textContent = isInvest
      ? "先读原文；处理链路按需展开"
      : isReview
        ? "盘前 · 盘中 · 盘后复盘"
        : isBlogger
          ? "历史内容聚类 · 投资专业度 · 采集缺口审计"
          : "点击板块查看该板块下的内容";
  }
}

function selectTask(task) {
  if (!new Set(["latest", "bloggers", "research", "market"]).has(task)) return;
  if (viewMode !== "invest") {
    saveActiveTabState();
    viewMode = "invest";
  }
  activeTask = task;
  filterSignalEl.value = "";
  filterMinScoreEl.value = "";
  filterMaxScoreEl.value = "";
  latestFeedIds = [];
  hasMoreFeed = true;
  selectedRawEventId = null;
  detailPanelEl.dataset.selectedId = "";
  applyViewChrome();
  renderTracePlaceholder();
  void refreshFeed();
}

function setViewMode(mode) {
  const next =
    mode === "review"
      ? "review"
      : mode === "blogger"
        ? "blogger"
        : mode === "sector"
          ? "sector"
          : "invest";
  if (next === viewMode) return;
  // Persist current tab filters, then switch and restore the other tab's filters
  saveActiveTabState();
  if (next === "invest") activeTask = "";
  viewMode = next;
  restoreTabState(viewMode);
  applyViewChrome();
  // Reload list for the target tab using its own filters (do not wipe the other tab's state)
  latestFeedIds = [];
  hasMoreFeed = true;
  newContentHintEl.hidden = true;
  detailPanelEl.dataset.selectedId = "";
  if (viewMode === "invest") {
    reportItems = [];
    renderTracePlaceholder();
  } else if (viewMode === "review") {
    feedItems = [];
    renderTracePlaceholder();
  } else {
    feedItems = [];
    reportItems = [];
    bloggerItems = [];
    renderTracePlaceholder();
  }
  void refreshFeed();
}

function setGenre(genre) {
  activeGenre = genre || "";
  tabState.invest.genre = activeGenre;
  document.querySelectorAll("#genre-tabs .genre-tab").forEach((btn) => {
    const g = btn.getAttribute("data-genre") || "";
    btn.classList.toggle("active", g === activeGenre);
  });
  onInvestFilterChanged();
}

function setReportMode(mode) {
  activeReportMode = mode || "";
  tabState.review.mode = activeReportMode;
  document.querySelectorAll("#report-mode-tabs .genre-tab").forEach((btn) => {
    const m = btn.getAttribute("data-report-mode") || "";
    btn.classList.toggle("active", m === activeReportMode);
  });
  onReviewFilterChanged();
}

async function loadAuthors() {
  try {
    const res = await fetchJSON("/api/authors");
    const authors = Array.isArray(res.authors) ? res.authors : [];
    const cur = filterAuthorEl.value;
    filterAuthorEl.innerHTML = '<option value="">全部博主</option>';
    for (const a of authors) {
      const opt = document.createElement("option");
      opt.value = a.key;
      opt.textContent = a.label;
      filterAuthorEl.appendChild(opt);
    }
    filterAuthorEl.value = cur;
  } catch (_) {}
}

/* ---- Render Feed ---- */
function renderGenreStats(items) {
  if (!feedGenreStatsEl) return;
  if (viewMode === "review") {
    const counts = { premarket: 0, intraday: 0, eod: 0 };
    for (const it of items) {
      const m = it.mode || "";
      if (counts[m] != null) counts[m] += 1;
    }
    feedGenreStatsEl.textContent =
      `盘前 ${counts.premarket} · 盘中 ${counts.intraday} · 盘后 ${counts.eod} · 分析复盘`;
    return;
  }
  if (viewMode === "blogger") {
    const grades = { A: 0, B: 0, C: 0, D: 0, E: 0 };
    let highGap = 0;
    let mediumGap = 0;
    for (const it of items) {
      const grade = String(it?.professionalism?.grade || "").toUpperCase();
      if (grades[grade] != null) grades[grade] += 1;
      if (it.gap_severity === "high") highGap += 1;
      else if (it.gap_severity === "medium") mediumGap += 1;
    }
    const scope = bloggerMeta?.scope_note || "画像基于 FinAgent List 与手动同步内容";
    feedGenreStatsEl.textContent =
      `A/B ${grades.A + grades.B} · 高缺口 ${highGap} · 中缺口 ${mediumGap} · ${scope}`;
    return;
  }
  const counts = { flash: 0, news: 0, essay: 0 };
  for (const it of items) {
    const g = it.content_genre || "flash";
    if (counts[g] != null) counts[g] += 1;
  }
  feedGenreStatsEl.textContent =
    `消息 ${counts.flash} · 新闻 ${counts.news} · 小作文 ${counts.essay} · 投资讯息`;
}

function renderReports(items, preserveScroll = true) {
  const prevScroll = feedListEl.scrollTop;
  feedListEl.innerHTML = "";
  if (items.length === 0) {
    feedListEl.innerHTML =
      '<div class="feed-empty">暂无分析复盘报告<br/><span class="dim">可放宽时间窗口，或先跑 scheduler 生成盘前/盘中/盘后报告</span></div>';
    feedCountEl.textContent = "0";
    renderGenreStats([]);
    return;
  }
  for (const item of items) {
    const btn = document.createElement("button");
    const mode = item.mode || "premarket";
    btn.className =
      "feed-item report-item mode-" + mode +
      (item.filename === selectedReportName ? " selected" : "");
    btn.type = "button";
    btn.dataset.filename = item.filename;
    const modeChip = `<span class="genre-chip mode-${mode}">${escapeHtml(item.mode_label || mode)}</span>`;
    btn.innerHTML = `
      <div class="card-topline">
        ${modeChip}
        <span class="source-badge">report</span>
      </div>
      <div class="card-meta">
        <span class="author">${escapeHtml(item.title || item.filename)}</span>
        <span class="sep">·</span>
        <span class="time">${escapeHtml(item.display_when || "-")}</span>
      </div>
      <p class="card-excerpt">${escapeHtml(item.excerpt || item.filename)}</p>
    `;
    btn.addEventListener("click", () => selectReport(item.filename));
    feedListEl.appendChild(btn);
  }
  if (preserveScroll) feedListEl.scrollTop = prevScroll;
  feedCountEl.textContent = `${items.length}${hasMoreFeed ? "+" : ""}`;
  renderGenreStats(items);
}

function renderBloggers(items, preserveScroll = true) {
  const prevScroll = feedListEl.scrollTop;
  feedListEl.innerHTML = "";
  if (items.length === 0) {
    feedListEl.innerHTML =
      '<div class="feed-empty">暂无符合条件的博主画像<br/><span class="dim">可放宽样本量或搜索条件，画像范围基于 FinAgent List 与手动同步内容</span></div>';
    feedCountEl.textContent = "0";
    renderGenreStats([]);
    return;
  }
  for (const item of items) {
    const username = String(item.username || "");
    const grade = escapeHtml(item?.professionalism?.grade || "-");
    const score = formatNumber(item?.professionalism?.score, 1);
    const sampleLevel = escapeHtml(item?.sample_confidence?.label || "");
    const severity = String(item.gap_severity || "low");
    const archetype = escapeHtml(item.archetype || "-");
    const lastSeen = formatTimestamp(item.last_seen_at);
    const topClusterHtml = (Array.isArray(item.top_clusters) ? item.top_clusters : [])
      .slice(0, 2)
      .map((cluster) => {
        const label = escapeHtml(cluster.label || cluster.key || "未分类");
        const share = formatPercent(cluster.share, 0);
        return `<span class="tag-chip cluster">${label} ${share}</span>`;
      })
      .join("");
    const sampleBadge = item?.professionalism?.sample_adjusted
      ? '<span class="quality-chip quality-chip-sample">样本校准</span>'
      : "";
    const gapBadge = item.gap_count
      ? `<span class="quality-chip severity-${escapeHtml(severity)}">缺口 ${escapeHtml(String(item.gap_count))}</span>`
      : '<span class="quality-chip severity-low">覆盖健康</span>';

    const btn = document.createElement("button");
    btn.className =
      `feed-item blogger-item ${selectedBloggerUsername === username ? "selected" : ""}`;
    btn.type = "button";
    btn.dataset.username = username;
    btn.innerHTML = `
      <div class="card-topline">
        <span class="grade-badge grade-${grade}">Grade ${grade}</span>
        <span class="source-badge">author</span>
      </div>
      <div class="blogger-card-head">
        <div class="blogger-card-title">
          <strong>${escapeHtml(item.display_name || username)}</strong>
          <span class="blogger-card-handle">@${escapeHtml(username)}</span>
        </div>
        <div class="blogger-score-pill">
          <span class="score-value-mini">${score}</span>
          <span class="confidence-label">专业度</span>
        </div>
      </div>
      <div class="quality-chip-row">
        <span class="quality-chip">样本 ${escapeHtml(String(item.post_count || 0))}</span>
        <span class="quality-chip">信号率 ${formatPercent(item.signal_rate, 0)}</span>
        <span class="quality-chip">均分 ${formatNumber(item.avg_score, 1)}</span>
        ${sampleBadge}
        ${gapBadge}
      </div>
      <div class="card-meta blogger-card-meta">
        <span class="author">${archetype}</span>
        <span class="sep">·</span>
        <span class="time">${escapeHtml(lastSeen)}</span>
      </div>
      ${topClusterHtml ? `<div class="tag-row compact">${topClusterHtml}</div>` : ""}
      <p class="card-excerpt">${sampleLevel || "画像基于当前入库样本"}</p>
    `;
    btn.addEventListener("click", () => selectBlogger(username));
    feedListEl.appendChild(btn);
  }
  if (preserveScroll) feedListEl.scrollTop = prevScroll;
  feedCountEl.textContent = `${items.length}${hasMoreFeed ? "+" : ""}`;
  renderGenreStats(items);
}

function renderSectors(items, preserveScroll = true) {
  const prevScroll = feedListEl.scrollTop;
  feedListEl.innerHTML = "";
  if (items.length === 0) {
    feedListEl.innerHTML =
      '<div class="feed-empty">暂无板块数据<br/><span class="dim">板块来自 L1 语义抽取，需先运行 scripts/finagent-entity-extract.py</span></div>';
    feedCountEl.textContent = "0";
    if (feedGenreStatsEl) {
      feedGenreStatsEl.textContent = sectorDataSource === "fact_signal_impact_fallback"
        ? "L1 语义实体暂无近期开采，当前显示 fact_signal 板块影响回退"
        : "";
    }
    return;
  }
  for (const item of items) {
    const sector = String(item.sector || "");
    const bull = Number(item.bullish_count || 0);
    const bear = Number(item.bearish_count || 0);
    const net = bull - bear;
    const netClass = net > 0 ? "bull" : net < 0 ? "bear" : "flat";
    const top = item.top_post || null;
    const btn = document.createElement("button");
    btn.className = "feed-item sector-item";
    btn.type = "button";
    btn.dataset.sector = sector;
    btn.innerHTML = `
      <div class="sector-card-head">
        <div class="sector-card-title">
          <strong>${escapeHtml(sector)}</strong>
          <span class="sector-card-count">${escapeHtml(String(item.post_count || 0))} 条</span>
        </div>
        <div class="sector-sentiment ${netClass}">
          <span class="sector-sentiment-value">${net > 0 ? "+" : ""}${net}</span>
          <span class="sector-sentiment-label">多空净额</span>
        </div>
      </div>
      <div class="quality-chip-row">
        <span class="quality-chip">博主 ${escapeHtml(String(item.author_count || 0))}</span>
        <span class="quality-chip score">均分 ${formatNumber(item.avg_score, 1)}</span>
        <span class="quality-chip bull">看多 ${escapeHtml(String(bull))}</span>
        <span class="quality-chip bear">看空 ${escapeHtml(String(bear))}</span>
        ${item.essay_count ? `<span class="quality-chip essay-meta">小作文 ${escapeHtml(String(item.essay_count))}</span>` : ""}
      </div>
      ${
        top
          ? `<p class="card-excerpt">${escapeHtml(String(top.excerpt || ""))}</p>
             <div class="card-meta">
               <span class="author">@${escapeHtml(String(top.author_username || "unknown"))}</span>
               <span class="sep">·</span>
               <span class="time">${escapeHtml(formatTimestamp(top.created_at))}</span>
             </div>`
          : ""
      }
    `;
    btn.addEventListener("click", () => openSector(sector));
    feedListEl.appendChild(btn);
  }
  if (preserveScroll) feedListEl.scrollTop = prevScroll;
  feedCountEl.textContent = `${items.length}`;
  if (feedGenreStatsEl) {
    feedGenreStatsEl.textContent = sectorDataSource === "fact_signal_impact_fallback"
      ? "L1 语义实体暂无近期开采，当前显示 fact_signal 板块影响回退"
      : "";
  }
}

function openSector(sector) {
  if (!sector) return;
  activeSector = sector;
  tabState.invest.sector = sector;
  if (viewMode === "invest") {
    onInvestFilterChanged();
    return;
  }
  setViewMode("invest");
}

function renderFeed(items, preserveScroll = true) {
  const prevScroll = feedListEl.scrollTop;
  feedListEl.innerHTML = "";
  if (items.length === 0) {
    feedListEl.innerHTML = '<div class="feed-empty">暂无符合条件的投资讯息<br/><span class="dim">可切换「分析复盘」查看盘前/盘中/盘后，或放宽分数/时间</span></div>';
    feedCountEl.textContent = "0";
    renderGenreStats([]);
    return;
  }
  const displayItems = activeTask === "market"
    ? [...items].sort((a, b) => String(a.market_topic || "整体市场").localeCompare(String(b.market_topic || "整体市场")) || String(b.created_at).localeCompare(String(a.created_at)))
    : items;
  let marketTopic = null;
  for (const item of displayItems) {
    if (activeTask === "market" && item.market_topic !== marketTopic) {
      marketTopic = item.market_topic || "整体市场";
      const heading = document.createElement("div");
      heading.className = "market-topic-summary";
      heading.textContent = `${marketTopic} · 观点对照，逐条保留来源，不按条数判断共识`;
      feedListEl.appendChild(heading);
    }
    const genre = ["flash", "news", "essay"].includes(item.content_genre) ? item.content_genre : "flash";
    const activeTaskMode = viewMode === "invest" && activeTask;
    const card = document.createElement("article");
    card.className = `feed-item genre-${genre}${item.raw_event_id === selectedRawEventId ? " selected" : ""}`;
    card.dataset.id = String(item.raw_event_id);
    const purposeLabel = { research: "产业/公司研究", industry_view: "产业/事件观点", market_view: "市场观点", market_data: "行情数值", noise: "其他" }[item.purpose] || "用途待审";
    const eligibility = { accepted: "研究候选，尚非正式知识", pending: "待审", rejected: "不自动入库" }[item.assessment?.gate] || "待审";
    const summary = item.summary || item.raw_excerpt || "（原文暂不可用）";
    const entities = Array.isArray(item.entities) && item.entities.length
      ? item.entities
      : [...(item.impact_tickers || []), ...(item.impact_sectors || [])];
    const entitiesHtml = entities.slice(0, 5).map((entity) => `<span class="tag-chip sector">${escapeHtml(entity)}</span>`).join("");
    const sourceUrl = safeExternalUrl(item.tweet_url || item.assessment?.source_url);
    const claim = Array.isArray(item.claims) ? item.claims[0] : null;
    const claimsHtml = activeTaskMode === "market" && claim
      ? `<p class="card-excerpt"><strong>作者主张：</strong>${escapeHtml(claim.claim || "")}</p><p class="dim">个人观点，未作为事实核验；此处不以转载数量计共识</p>`
      : "";
    const reportDate = activeTask === "research"
      ? `<span class="quality-chip">研究日期 ${escapeHtml(item.report_date || "未识别")}</span><span class="dim">研究资格 ${escapeHtml(eligibility)} · 发布于 ${escapeHtml(formatTimestamp(item.created_at))}</span>`
      : "";
    const authorQuality = item.author_professionalism == null ? "" : `<span class="quality-chip">博主专业度 ${Number(item.author_professionalism).toFixed(1)}</span>`;
    const score = item.latest_signal_score == null ? "未评分" : `score ${Number(item.latest_signal_score).toFixed(1)}`;
    const summaryKind = item.summary_kind === "synthesized" ? "作者观点摘要" : "原文摘录 · 待分析";
    const feedbackHtml = `<div class="feedback-actions" data-feedback-for="${Number(item.raw_event_id)}"><button type="button" data-feedback="useful">有用</button><button type="button" data-feedback="useless">无用</button><button type="button" data-feedback="neutral">中性</button><span class="feedback-status" aria-live="polite"></span></div>`;
    card.innerHTML = `
      <div class="card-topline">
        <span class="genre-chip genre-${genre}">${escapeHtml(purposeLabel)}</span>
        <span class="source-badge">${escapeHtml(item.source || "来源未知")}</span>
        <span class="status-chip">${escapeHtml(item.evidence_state || (item.has_signal ? "模型评分，事实未核验" : "未评分"))}</span>
      </div>
      <p class="card-summary"><span class="dim">${summaryKind}</span> ${escapeHtml(summary)}</p>
      ${claimsHtml}
      ${entitiesHtml ? `<div class="tag-row compact">${entitiesHtml}</div>` : `<div class="dim">对象未识别</div>`}
      <div class="card-meta"><span class="author">${escapeHtml(item.author || item.author_username || "作者未知")}</span><span class="sep">·</span><span class="time">${escapeHtml(formatTimestamp(item.created_at))}</span><span class="sep">·</span><span>${escapeHtml(score)}</span>${authorQuality}${reportDate}</div>
      <div class="card-source-row">${sourceUrl ? `<a class="card-source" href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer">打开原文 ↗</a>` : "<span class=\"dim\">来源链接缺失</span>"}<span class="dim">${item.assessment?.cached ? "评估缓存" : "待评估"}</span></div>
      ${feedbackHtml}
      <details class="trace-inline"><summary>处理详情 · Trace</summary><button type="button" class="trace-open">打开完整 Trace</button></details>
    `;
    card.addEventListener("click", (event) => {
      if (event.target.closest("a,button")) return;
      selectItem(item.raw_event_id);
    });
    card.querySelector(".trace-open").addEventListener("click", () => selectItem(item.raw_event_id));
    card.querySelectorAll("[data-feedback]").forEach((button) => button.addEventListener("click", async (event) => {
      event.stopPropagation();
      const status = card.querySelector(".feedback-status");
      button.disabled = true;
      try {
        await fetchJSON("/api/feedback", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ raw_event_id: Number(item.raw_event_id), label: button.dataset.feedback }) });
        status.textContent = "已记录";
      } catch (_) {
        status.textContent = "保存失败";
        button.disabled = false;
      }
    }));
    feedListEl.appendChild(card);
  }
  if (preserveScroll) feedListEl.scrollTop = prevScroll;
  feedCountEl.textContent = `${items.length}${hasMoreFeed ? "+" : ""}`;
  renderGenreStats(items);
}

function renderFeedError(msg) {
  feedErrorEl.textContent = `Feed 读取失败: ${msg}`;
  feedErrorEl.hidden = false;
}

function hideFeedError() {
  feedErrorEl.hidden = true;
}

/* ---- Render Trace Detail ---- */
function renderTraceStage(title, data, complete) {
  const badgeHtml = complete
    ? `<span class="stage-badge done">✓ 已完成</span>`
    : `<span class="stage-badge pending">✗ 未到达</span>`;

  let bodyHtml = "";
  for (const [key, value] of Object.entries(data)) {
    if (value === null || value === undefined || value === "") continue;
    if (typeof value === "object" && !Array.isArray(value)) continue;
    bodyHtml += `<div class="kv-row">
      <span class="kv-key">${key}</span>
      <span class="kv-value mono">${String(value)}</span>
    </div>`;
  }
  if (!bodyHtml) {
    bodyHtml = `<div class="kv-row"><span class="kv-value dim">—</span></div>`;
  }

  return `<div class="trace-stage">
    <div class="trace-stage-header">
      <span class="trace-stage-title">${title}</span>
      ${badgeHtml}
    </div>
    <div class="trace-stage-body">${bodyHtml}</div>
  </div>`;
}

function renderTraceLinkList(links) {
  if (!links || links.length === 0) return `<div class="kv-row"><span class="kv-value dim">无链接摘要</span></div>`;
  return links.map((l) => {
    const url = safeExternalUrl(l.url || l.link_url || "");
    const domain = l.domain || "";
    const status = l.status || "";
    const errMsg = l.error || "";
    const lq = l.low_quality_summary ? '<span class="link-lq">⚠ 低质量摘要</span>' : "";
    const linkTitle = l.title || (domain ? `🔗 ${domain}` : "链接");
    const isSkipped = status === "skipped";
    const isError = status === "error";
    const statusBadge = isSkipped
      ? '<span class="link-lq">skipped</span>'
      : isError
        ? `<span class="link-lq" style="color:var(--accent-red)">${errMsg.slice(0, 60) || "error"}</span>`
        : "";
    const linkHtml = url
      ? `<a class="link-title" href="${url}" target="_blank" rel="noopener">${linkTitle}${lq}</a>`
      : `<span class="link-title">${linkTitle}${lq}</span>`;
    return `<div class="link-item">
      ${linkHtml}
      ${statusBadge ? `<div class="link-summary">${statusBadge}</div>` : ""}
    </div>`;
  }).join("");
}

function renderTraceOcr(ocrList) {
  if (!ocrList || ocrList.length === 0) return "";
  return ocrList.map((o) =>
    typeof o === "string"
      ? `<div class="ocr-text">${o}</div>`
      : `<div class="ocr-text">${o.text || o.content || JSON.stringify(o)}</div>`
  ).join("");
}

function renderTraceDetail(detail) {
  const s = JSON.parse(JSON.stringify(detail.stages || {}), (_key, value) =>
    typeof value === "string" ? escapeHtml(value) : value);
  const inp = s.input || {};
  const norm = s.normalized || {};
  const enr = s.enrichment || {};
  const cmp = s.completeness || {};
  const res = s.result || {};

  // Input stage — structured with JSON block for raw_payload
  const inputRows = [
    ["source", inp.source],
    ["source_post_id", inp.source_post_id],
    ["author", inp.author],
    ["created_at", formatTimestamp(inp.created_at)],
    ["fetched_at", formatTimestamp(inp.fetched_at)],
    ["raw_text", inp.raw_text],
    ["links/images/videos", `${inp.raw_link_count || 0} / ${inp.raw_image_count || 0} / ${inp.raw_video_count || 0}`],
  ].filter(([, v]) => v).map(([k, v]) =>
    `<div class="kv-row"><span class="kv-key">${k}</span><span class="kv-value">${v}</span></div>`
  ).join("");

  let inputHtml = inputRows;
  if (inp.raw_payload_summary) {
    inputHtml += `<div class="json-block"><pre>${inp.raw_payload_summary}</pre></div>`;
  }

  const normRows = [
    ["canonical_text", norm.canonical_text],
    ["text_hash", norm.normalized_text_hash],
    ["links", norm.links?.length ? `${norm.links.length} 个链接` : null],
    ["images", norm.image_urls?.length ? `${norm.image_urls.length} 张图` : null],
    ["videos", norm.video_urls?.length ? `${norm.video_urls.length} 个视频` : null],
    ["reply", norm.is_reply ? "是" : null],
    ["repost", norm.is_repost ? "是" : null],
  ].filter(([, v]) => v !== null && v !== undefined).map(([k, v]) =>
    `<div class="kv-row"><span class="kv-key">${k}</span><span class="kv-value">${v}</span></div>`
  ).join("");

  const enrStatus = enr.complete
    ? (() => {
        const rawStatus = enr.status || "";
        const isUnavailable = rawStatus.includes("unavailable") || rawStatus.includes("pytesseract");
        if (isUnavailable) {
          return `<div class="kv-row"><span class="kv-key">status</span><span class="kv-value dim">依赖缺失（pytesseract/pillow 未安装）</span></div>`;
        }
        return `<div class="kv-row"><span class="kv-key">status</span><span class="kv-value mono">${rawStatus || "-"}</span></div>
          ${enr.error_text && !enr.error_text.includes("unavailable") ? `<div class="kv-row"><span class="kv-key">error</span><span class="kv-value" style="color:var(--accent-red)">${enr.error_text}</span></div>` : ""}`;
      })()
    : `<div class="kv-row"><span class="kv-value dim">富化尚未执行或执行失败</span></div>`;

  const enrLinkHtml = enr.complete ? renderTraceLinkList(enr.link_meta) : "";
  const enrOcrHtml = enr.complete ? renderTraceOcr(enr.image_ocr) : "";
  const resolution = enr.content_resolution || {};
  const resolutionSources = (resolution.sources || []).map((item) => item.source).filter(Boolean).join(", ");
  const resolutionHtml = resolution.text
    ? `<div class="kv-row"><span class="kv-key">已解析正文</span><span class="kv-value">${resolution.text}</span></div><div class="kv-row"><span class="kv-key">来源</span><span class="kv-value mono">${resolutionSources || "-"}</span></div>`
    : resolution.text_state
      ? `<div class="kv-row"><span class="kv-key">正文状态</span><span class="kv-value mono">${resolution.text_state}</span></div>`
      : "";

  const coverage = cmp.coverage || {};
  const coverageText = ["links", "images", "videos"].map((key) => {
    const item = coverage[key] || {};
    return `${key}:${item.covered ?? 0}/${item.expected ?? 0}`;
  }).join(" · ");
  const missingReasons = (cmp.missing_reasons || []).length
    ? (cmp.missing_reasons || []).join(", ")
    : "无";
  const cmpBody = cmp.complete
    ? `
      <div class="result-signal-row">
        <span class="score-value">${cmp.score != null ? Number(cmp.score).toFixed(0) : "—"}</span>
        <span class="confidence-label">内容完整性</span>
      </div>
      <div class="kv-row"><span class="kv-key">coverage</span><span class="kv-value mono">${coverageText}</span></div>
      <div class="kv-row"><span class="kv-key">missing</span><span class="kv-value mono">${missingReasons}</span></div>
    `
    : `<div class="kv-row"><span class="kv-value dim">完整性尚未计算</span></div>`;

  // Result stage
  let resultBody = "";
  if (res.complete) {
    const tagChips = (res.tags || []).slice(0, 10).map((t) =>
      `<span class="tag-chip">${t}</span>`
    ).join("");
    const catChips = (res.categories || []).slice(0, 10).map((c) =>
      `<span class="tag-chip" style="background:var(--accent-purple-dim);color:var(--accent-purple)">${c}</span>`
    ).join("");

    const reportBadge = (res.report_modes || []).map((m) =>
      `<span class="report-chip">${m}</span>`
    ).join("");

    const genre = res.content_genre || "flash";
    const genreBadge = `<span class="genre-chip genre-${genre}">${res.content_genre_label || genre}</span>`;
    const lf = res.longform || {};
    const longformBlock =
      genre === "essay" || lf.body_excerpt
        ? `<div class="longform-block">
            <div class="kv-row"><span class="kv-key">小作文</span><span class="kv-value mono">${lf.essay_kind || "essay"} · ${lf.status || "—"} · ${lf.backend || ""} · body ${lf.body_len || 0}</span></div>
            ${lf.title ? `<div class="kv-row"><span class="kv-key">title</span><span class="kv-value">${lf.title}</span></div>` : ""}
            ${lf.body_excerpt ? `<div class="longform-body">${lf.body_excerpt}</div>` : ""}
          </div>`
        : "";
    const impactSectors = (res.impact_sectors || []).map((s) => `<span class="tag-chip sector">${s}</span>`).join("");
    const impactTickers = (res.impact_tickers || []).map((s) => `<span class="tag-chip ticker">${s}</span>`).join("");
    const tweetUrl = safeExternalUrl(res.tweet_url);
    const tweetLink = tweetUrl
      ? `<div class="kv-row"><span class="kv-key">原文</span><span class="kv-value"><a href="${tweetUrl}" target="_blank" rel="noopener">${res.tweet_url}</a></span></div>`
      : "";

    resultBody = `
      <div class="result-summary">
        <div class="kv-row"><span class="kv-key">类型</span><div class="kv-value">${genreBadge}</div></div>
        ${res.has_signal ? `
          <div class="result-signal-row">
            <span class="signal-type-badge">${res.signal_type || "—"}</span>
            <span class="score-value">${res.score != null ? res.score.toFixed(1) : "—"}</span>
            <span class="confidence-label">置信 ${res.confidence != null ? (res.confidence * 100).toFixed(0) + "%" : "—"}</span>
          </div>
          <div class="kv-row"><span class="kv-key">sentiment</span><span class="kv-value mono">${res.sentiment || "-"}</span></div>
          <div class="kv-row"><span class="kv-key">event_key</span><span class="kv-value mono">${res.event_key || "(独立)"}</span></div>
          <div class="kv-row"><span class="kv-key">packet_status</span><span class="kv-value mono">${res.packet_status || "not_queued"}</span></div>
          ${(res.evidence_refs || []).length ? `<div class="kv-row"><span class="kv-key">evidence_refs</span><span class="kv-value mono">${res.evidence_refs.join(", ")}</span></div>` : ""}
          ${res.packet_error_text ? `<div class="kv-row"><span class="kv-key">packet_error</span><span class="kv-value" style="color:var(--accent-red)">${res.packet_error_text}</span></div>` : ""}
          ${res.event_title ? `<div class="kv-row"><span class="kv-key">event_title</span><span class="kv-value">${res.event_title}</span></div>` : ""}
          ${impactSectors || impactTickers ? `<div class="kv-row"><span class="kv-key">影响</span><div class="kv-value"><div class="tag-row">${impactSectors}${impactTickers}</div></div></div>` : ""}
          ${catChips ? `<div class="kv-row"><span class="kv-key">categories</span><div class="kv-value">${catChips}</div></div>` : ""}
          ${tagChips ? `<div class="kv-row"><span class="kv-key">tags</span><div class="kv-value"><div class="tag-row">${tagChips}</div></div></div>` : ""}
          ${tweetLink}
          ${longformBlock}
        ` : `<div class="kv-row"><span class="kv-value dim">未生成 signal</span></div>`}
        ${reportBadge ? `<div class="kv-row"><span class="kv-key">reports</span><div class="kv-value"><div class="report-chips">${reportBadge}</div></div></div>` : ""}
      </div>
    `;
  } else {
    resultBody = `
      <div class="stopped-notice">
        ⏸ 停在此步 · 状态: <strong>${res.stopped_at || "unknown"}</strong>
      </div>
    `;
  }

  const readingText = detail.stages?.enrichment?.content_resolution?.text || detail.stages?.normalized?.canonical_text || detail.stages?.input?.raw_text || "正文尚未恢复";
  traceDetailEl.innerHTML = `<section class="reading-body"><h2>已采集正文</h2>${formatPostContent(readingText)}</section>
    <details class="trace-details"><summary>处理详情 · Trace（展开查看原有链路）</summary>
    <div class="trace-stage">
      <div class="trace-stage-header">
        <span class="trace-stage-title">步骤 1 · 输入</span>
        <span class="stage-badge done">✓ 已完成</span>
      </div>
      <div class="trace-stage-body">${inputHtml}</div>
    </div>
    <div class="trace-stage">
      <div class="trace-stage-header">
        <span class="trace-stage-title">步骤 2 · 标准化</span>
        ${norm.complete ? `<span class="stage-badge done">✓ 已完成</span>` : `<span class="stage-badge pending">✗ 未到达</span>`}
      </div>
      <div class="trace-stage-body">${norm.complete ? normRows : `<div class="kv-row"><span class="kv-value dim">标准化尚未执行</span></div>`}</div>
    </div>
    <div class="trace-stage">
      <div class="trace-stage-header">
        <span class="trace-stage-title">步骤 3 · 内容富化</span>
        ${enr.complete ? `<span class="stage-badge done">✓ 已完成</span>` : `<span class="stage-badge pending">✗ 未到达</span>`}
      </div>
      <div class="trace-stage-body">${enrStatus}${resolutionHtml}${enrLinkHtml ? `<div class="kv-row"><span class="kv-key">links</span><div class="kv-value">${enrLinkHtml}</div></div>` : ""}${enrOcrHtml ? `<div class="kv-row"><span class="kv-key">ocr</span><div class="kv-value">${enrOcrHtml}</div></div>` : ""}</div>
    </div>
    <div class="trace-stage">
      <div class="trace-stage-header">
        <span class="trace-stage-title">步骤 4 · 内容完整性</span>
        ${cmp.complete ? `<span class="stage-badge done">✓ 已完成</span>` : `<span class="stage-badge pending">✗ 未到达</span>`}
      </div>
      <div class="trace-stage-body">${cmpBody}</div>
    </div>
    <div class="trace-stage">
      <div class="trace-stage-header">
        <span class="trace-stage-title">步骤 5 · 结果映射</span>
        ${res.complete ? `<span class="stage-badge done">✓ 已完成</span>` : `<span class="stage-badge pending">✗ 未到达</span>`}
      </div>
      <div class="trace-stage-body">${resultBody}</div>
    </div>
  </details>`;
}

function renderTracePlaceholder() {
  const tip = viewMode === "review"
    ? "选择左侧一份分析报告<br/>查看盘前 / 盘中 / 盘后复盘正文"
    : viewMode === "blogger"
      ? "选择左侧一位博主<br/>查看历史聚类、专业度拆解与采集缺口"
      : "选择左侧一条内容<br/>查看完整处理链路";
  traceDetailEl.innerHTML = `
    <div class="trace-placeholder">
      <div class="placeholder-icon">
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
          <polyline points="14 2 14 8 20 8"/>
          <line x1="16" y1="13" x2="8" y2="13"/>
          <line x1="16" y1="17" x2="8" y2="17"/>
          <polyline points="10 9 9 9 8 9"/>
        </svg>
      </div>
      <p>${tip}</p>
    </div>
  `;
  traceMetaEl.textContent = "";
}

function escapeHtml(text) {
  return String(text || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatPostContent(text) {
  const escaped = escapeHtml(text || "");
  return escaped
    .split(/\n{2,}/)
    .map((paragraph) => `<p>${paragraph.replace(/\n/g, "<br>")}</p>`)
    .join("");
}

function renderReportDetail(detail) {
  const mode = detail.mode || "";
  const body = escapeHtml(detail.content || "");
  traceDetailEl.innerHTML = `
    <div class="report-detail">
      <div class="result-signal-row" style="margin-bottom:12px">
        <span class="genre-chip mode-${mode}">${escapeHtml(detail.mode_label || mode)}</span>
        <span class="confidence-label">${escapeHtml(detail.filename || "")}</span>
      </div>
      <pre class="report-markdown">${body}</pre>
    </div>
  `;
}

function renderBloggerDetail(detail) {
  const identity = detail.identity || {};
  const professionalism = detail.professionalism || {};
  const components = professionalism.components || {};
  const genreMix = detail.genre_mix || {};
  const coverage = detail.coverage_audit || {};
  const pipeline = coverage.pipeline || {};
  const recommendations = Array.isArray(coverage.recommendations) ? coverage.recommendations : [];
  const clusters = Array.isArray(detail.clusters) ? detail.clusters : [];
  const recentPosts = Array.isArray(detail.recent_posts) ? detail.recent_posts : [];
  const opinion = detail.opinion_summary || {};
  const profileUrl = safeExternalUrl(identity.profile_url || detail.profile_url);
  const syncUsername = String(identity.username || detail.username || "").trim();
  const syncUrl = `/api/blogger/${encodeURIComponent(syncUsername)}/sync`;

  const componentRows = Object.entries(components).map(([key, value]) => {
    const num = Number(value);
    const width = Number.isFinite(num) ? Math.max(0, Math.min(100, num)) : 0;
    const labelMap = {
      investment_relevance: "投资相关性",
      evidence_quality: "证据质量",
      analytical_depth: "分析深度",
      risk_discipline: "风险纪律",
    };
    return `
      <div class="score-component">
        <div class="score-component-head">
          <span>${escapeHtml(labelMap[key] || key)}</span>
          <strong>${formatPercent(value, 0)}</strong>
        </div>
        <div class="score-bar"><span style="width:${width}%"></span></div>
      </div>
    `;
  }).join("");

  const genreCards = ["flash", "news", "essay"].map((genre) => {
    const item = genreMix[genre] || {};
    const labelMap = { flash: "消息", news: "新闻", essay: "小作文" };
    return `
      <div class="mini-stat">
        <span class="mini-stat-label">${labelMap[genre]}</span>
        <strong>${escapeHtml(String(item.count || 0))}</strong>
        <span class="mini-stat-note">${formatPercent(item.share, 0)}</span>
      </div>
    `;
  }).join("");

  const compactTopics = (Array.isArray(opinion.top_topics) ? opinion.top_topics : [])
    .map((topic) => `<span class="tag-chip cluster">${escapeHtml(topic.label || topic.key || "未分类")} ${escapeHtml(String(topic.count || 0))}</span>`)
    .join("");
  const clusterSummary = clusters.length
    ? `历史上主要覆盖 ${clusters.slice(0, 3).map((item) => `${item.label || item.key}（${formatPercent(item.share, 0)}）`).join("、")}。`
    : "暂无足够样本形成主题摘要。";

  const clusterCards = clusters.length
    ? clusters.slice(0, 3).map((cluster) => {
        const examples = (Array.isArray(cluster.examples) ? cluster.examples : []).slice(0, 1).map((example) => {
          const excerpt = escapeHtml(example.excerpt || "");
          return `
            <li>
              <div class="cluster-example-line">
                <span>${escapeHtml(formatTimestamp(example.created_at))}</span>
                <span>score ${formatNumber(example.score, 1)}</span>
              </div>
              <p>${excerpt || "（无摘要）"}</p>
            </li>
          `;
        }).join("");
        return `
          <article class="cluster-card">
            <div class="cluster-card-head">
              <div>
                <h4>${escapeHtml(cluster.label || cluster.key || "未分类")}</h4>
                <p>${escapeHtml(String(cluster.count || 0))} 条 · 占比 ${formatPercent(cluster.share, 0)}</p>
              </div>
              <div class="cluster-score">
                <strong>${formatNumber(cluster.avg_score, 1)}</strong>
                <span>signal ${formatPercent(cluster.signal_rate, 0)}</span>
              </div>
            </div>
            ${examples ? `<ul class="cluster-example-list">${examples}</ul>` : ""}
          </article>
        `;
      }).join("")
    : '<div class="trace-stage"><div class="trace-stage-body"><span class="dim">暂无可聚类样本</span></div></div>';

  const missingReasons = Object.entries(pipeline.missing_reasons || {}).map(([key, value]) =>
    `<span class="tag-chip">${escapeHtml(key)} × ${escapeHtml(String(value))}</span>`
  ).join("");

  const recommendationHtml = recommendations.map((item) => `
    <article class="recommendation-card severity-${escapeHtml(item.severity || "low")}">
      <div class="recommendation-head">
        <strong>${escapeHtml(item.title || item.code || "建议")}</strong>
        <span>${escapeHtml(severityLabel(item.severity))}</span>
      </div>
      <p>${escapeHtml(item.detail || "")}</p>
    </article>
  `).join("");

  const visibleRecentPosts = recentPosts.slice(0, 10);
  const hasExpandablePosts = visibleRecentPosts.some(
    (post) => String(post.content || post.excerpt || "").length > String(post.excerpt || "").length
  );
  const recentPostHtml = recentPosts.length
    ? visibleRecentPosts.map((post, index) => {
        const postUrl = safeExternalUrl(post.tweet_url);
        const fullContent = String(post.content || post.excerpt || "").trim();
        const preview = String(post.excerpt || fullContent).trim();
        const genreKey = String(post.genre || "flash");
        const genreText = genreKey === "news" ? "新闻" : genreKey === "essay" ? "小作文" : "消息";
        const sentimentKey = String(post.sentiment || "").toLowerCase();
        const sentimentText = ["bullish", "positive"].includes(sentimentKey)
          ? "看多"
          : ["bearish", "negative"].includes(sentimentKey)
            ? "看空"
            : "中性";
        const sentimentClass = ["bullish", "positive"].includes(sentimentKey)
          ? "bull"
          : ["bearish", "negative"].includes(sentimentKey)
            ? "bear"
            : "neutral";
        const entityChips = (Array.isArray(post.entities) ? post.entities : [])
          .slice(0, 4)
          .map((entity) => `<span class="tag-chip ${entity.type === "ticker" ? "ticker" : "sector"}">${escapeHtml(entity.value || "")}</span>`)
          .join("");
        const contentHtml = formatPostContent(fullContent);
        const linkHtml = postUrl
          ? `<a class="profile-link inline-link" href="${escapeHtml(postUrl)}" target="_blank" rel="noopener">X 原帖</a>`
          : "";
        return `
          <article class="recent-post-card">
            <div class="recent-post-meta">
              <span class="genre-chip genre-${escapeHtml(genreKey)}">${genreText}</span>
              <span class="tag-chip">${escapeHtml(post.topic_label || post.topic || "未分类")}</span>
              <span>${escapeHtml(formatTimestamp(post.created_at))}</span>
              <span>score ${formatNumber(post.score, 1)}</span>
              <span class="opinion-chip ${sentimentClass}">${sentimentText}</span>
            </div>
            ${entityChips ? `<div class="tag-row compact">${entityChips}</div>` : ""}
            <div class="post-content-wrap" data-post-index="${index}">
              <div class="post-content-preview">${formatPostContent(preview)}</div>
              <div class="post-content-full" hidden>${contentHtml}</div>
              ${fullContent.length > preview.length ? `<button type="button" class="post-expand-btn" data-post-index="${index}">展开完整内容</button>` : ""}
            </div>
            ${linkHtml}
          </article>
        `;
      }).join("")
    : '<div class="trace-stage"><div class="trace-stage-body"><span class="dim">暂无近 30 条历史内容</span></div></div>';

  traceDetailEl.innerHTML = `
    <section class="profile-shell">
      <div class="profile-header">
        <div>
          <div class="profile-kicker">FinAgent List 已观测作者 · 含同步内容</div>
          <h2>${escapeHtml(identity.display_name || detail.display_name || detail.username || "-")}</h2>
          <div class="profile-handle-row">
            <span>@${escapeHtml(identity.username || detail.username || "-")}</span>
            <span>${escapeHtml(detail.archetype || "综合观察型")}</span>
            <span>${escapeHtml(detail?.sample_confidence?.label || "")}</span>
          </div>
        </div>
        <div class="profile-header-actions">
          <div class="profile-score-hero">
            <span class="grade-badge grade-${escapeHtml(professionalism.grade || "E")}">Grade ${escapeHtml(professionalism.grade || "E")}</span>
            <strong>${formatNumber(professionalism.score, 1)}</strong>
            <span>专业度</span>
          </div>
          <div class="profile-sync-actions">
            <button type="button" class="profile-link sync-blogger-action" id="sync-blogger-btn">同步最新推文</button>
            <span class="sync-blogger-status" id="sync-blogger-status" role="status"></span>
          </div>
          ${profileUrl ? `<a class="profile-link" href="${escapeHtml(profileUrl)}" target="_blank" rel="noopener">打开 X 主页</a>` : ""}
        </div>
      </div>

      <section class="opinion-hero opinion-${escapeHtml(String(opinion.stance || "mixed"))}">
        <div class="opinion-hero-head">
          <div>
            <div class="profile-kicker">最新观点</div>
            <h3>${escapeHtml(opinion.stance_label || "近期观点")}</h3>
          </div>
          <div class="opinion-counts">
            <span class="opinion-chip bull">看多 ${escapeHtml(String(opinion.bullish_count || 0))}</span>
            <span class="opinion-chip bear">看空 ${escapeHtml(String(opinion.bearish_count || 0))}</span>
            <span class="opinion-chip neutral">中性 ${escapeHtml(String(opinion.neutral_count || 0))}</span>
          </div>
        </div>
        <p class="opinion-summary">${escapeHtml(opinion.text || "暂无最新观点摘要")}</p>
        ${compactTopics ? `<div class="tag-row compact">${compactTopics}</div>` : ""}
      </section>

      <section class="profile-section latest-posts-section">
        <div class="section-title-row">
          <h3>最新内容与观点</h3>
          <div class="section-title-actions">
            <span class="confidence-label">最近 ${escapeHtml(String(Math.min(recentPosts.length, 10)))} 条</span>
            ${hasExpandablePosts ? '<button type="button" class="post-expand-all" id="expand-all-posts" data-expanded="0">全部展开</button>' : ''}
          </div>
        </div>
        <div class="recent-post-list">${recentPostHtml}</div>
      </section>

      <details class="profile-more">
        <summary>展开更多画像（专业度、覆盖审计、历史主题）</summary>
        <div class="profile-grid">
        <section class="profile-card">
          <div class="section-title-row">
            <h3>画像总览</h3>
            <span class="confidence-label">${escapeHtml(detail?.sample_confidence?.note || "")}</span>
          </div>
          <div class="profile-metrics">
            <div class="metric-card">
              <span>样本量</span>
              <strong>${escapeHtml(String(detail.post_count || 0))}</strong>
              <small>${escapeHtml(formatTimestamp(detail.first_seen_at))} 起</small>
            </div>
            <div class="metric-card">
              <span>Signal 命中</span>
              <strong>${escapeHtml(String(detail.signal_count || 0))}</strong>
              <small>${formatPercent(detail.signal_rate, 0)}</small>
            </div>
            <div class="metric-card">
              <span>平均分</span>
              <strong>${formatNumber(detail.avg_score, 1)}</strong>
              <small>置信 ${formatPercent(detail.avg_confidence, 0)}</small>
            </div>
            <div class="metric-card">
              <span>覆盖缺口</span>
              <strong>${escapeHtml(String(detail.gap_count || 0))}</strong>
              <small>${escapeHtml(severityLabel(detail.gap_severity))}</small>
            </div>
          </div>
        </section>

        <section class="profile-card">
          <div class="section-title-row">
            <h3>专业度拆解</h3>
            <span class="confidence-label">${escapeHtml(professionalism.formula || "")}</span>
          </div>
          <div class="score-summary-row">
            <div class="score-callout">
              <span>样本修正后</span>
              <strong>${formatNumber(professionalism.score, 1)}</strong>
            </div>
            <div class="score-callout subdued">
              <span>原始计算</span>
              <strong>${formatNumber(professionalism.raw_score, 1)}</strong>
            </div>
            <div class="score-callout subdued">
              <span>样本处理</span>
              <strong>${professionalism.sample_adjusted ? "已回归中性" : "稳定"}</strong>
            </div>
          </div>
          <div class="score-components">${componentRows}</div>
        </section>

        <section class="profile-card">
          <div class="section-title-row">
            <h3>内容结构</h3>
            <span class="confidence-label">flash / news / essay</span>
          </div>
          <div class="mini-stat-grid">${genreCards}</div>
        </section>

        <section class="profile-card">
          <div class="section-title-row">
            <h3>覆盖审计</h3>
            <span class="confidence-label">${escapeHtml(coverage.observed_scope || "")}</span>
          </div>
          <div class="audit-grid">
            <div class="audit-item"><span>历史跨度</span><strong>${escapeHtml(String(coverage.history_days || 0))} 天</strong></div>
            <div class="audit-item"><span>活跃天数</span><strong>${escapeHtml(String(coverage.active_days || 0))}</strong></div>
            <div class="audit-item"><span>活跃日频</span><strong>${formatNumber(coverage.posts_per_active_day, 1)}</strong></div>
            <div class="audit-item"><span>惯常断更</span><strong>${coverage.usual_gap_days == null ? "-" : `${formatNumber(coverage.usual_gap_days, 1)} 天`}</strong></div>
            <div class="audit-item"><span>当前滞后</span><strong>${coverage.stale_days == null ? "-" : `${formatNumber(coverage.stale_days, 1)} 天`}</strong></div>
            <div class="audit-item"><span>最后入库</span><strong>${escapeHtml(formatTimestamp(coverage.last_seen_at || detail.last_seen_at))}</strong></div>
          </div>
          <div class="pipeline-strip">
            <span class="quality-chip">标准化 ${formatPercent(pipeline.normalized_rate, 0)}</span>
            <span class="quality-chip">富化 ${formatPercent(pipeline.enrichment_rate, 0)}</span>
            <span class="quality-chip">Signal ${formatPercent(pipeline.signal_rate, 0)}</span>
          </div>
          ${missingReasons ? `<div class="tag-row">${missingReasons}</div>` : ""}
        </section>
      </div>

      <section class="profile-section compact-history-section">
        <div class="section-title-row">
          <h3>历史主题摘要</h3>
          <span class="confidence-label">简略版</span>
        </div>
        <p class="compact-cluster-summary">${escapeHtml(clusterSummary)}</p>
        <div class="cluster-grid compact-cluster-grid">${clusterCards}</div>
      </section>

      <section class="profile-section">
        <div class="section-title-row">
          <h3>查漏补缺建议</h3>
          <span class="confidence-label">次要信息</span>
        </div>
        <div class="recommendation-list">${recommendationHtml}</div>
      </section>
        </div>
      </details>
    </section>
  `;

  traceDetailEl.querySelectorAll(".post-expand-btn").forEach((button) => {
    button.addEventListener("click", () => {
      const wrap = button.closest(".post-content-wrap");
      if (!wrap) return;
      const previewEl = wrap.querySelector(".post-content-preview");
      const fullEl = wrap.querySelector(".post-content-full");
      const expanded = !fullEl.hidden;
      previewEl.hidden = !expanded;
      fullEl.hidden = expanded;
      button.textContent = expanded ? "展开完整内容" : "收起内容";
      wrap.classList.toggle("is-expanded", !expanded);
    });
  });

  const syncButton = document.getElementById("sync-blogger-btn");
  const syncStatus = document.getElementById("sync-blogger-status");
  if (syncButton && syncUsername) {
    syncButton.addEventListener("click", () => syncBlogger(syncUsername, syncUrl, syncButton, syncStatus));
  }

  const expandAll = document.getElementById("expand-all-posts");
  if (expandAll) {
    expandAll.addEventListener("click", () => {
      const buttons = traceDetailEl.querySelectorAll(".post-expand-btn");
      const shouldExpand = expandAll.dataset.expanded !== "1";
      buttons.forEach((button) => {
        const wrap = button.closest(".post-content-wrap");
        if (!wrap) return;
        const previewEl = wrap.querySelector(".post-content-preview");
        const fullEl = wrap.querySelector(".post-content-full");
        previewEl.hidden = shouldExpand;
        fullEl.hidden = !shouldExpand;
        button.textContent = shouldExpand ? "收起内容" : "展开完整内容";
        wrap.classList.toggle("is-expanded", shouldExpand);
      });
      expandAll.dataset.expanded = shouldExpand ? "1" : "0";
      expandAll.textContent = shouldExpand ? "全部收起" : "全部展开";
    });
  }
}

/* ---- Actions ---- */
function selectItem(rawEventId) {
  if (selectedRawEventId === rawEventId) return;
  selectedRawEventId = rawEventId;
  selectedReportName = null;
  tabState.invest.selectedId = rawEventId;
  detailPanelEl.dataset.selectedId = String(rawEventId);
  renderFeed(feedItems, true);
  void refreshTraceDetail();
}

function selectReport(filename) {
  if (selectedReportName === filename) return;
  selectedReportName = filename;
  selectedRawEventId = null;
  tabState.review.selectedFilename = filename;
  detailPanelEl.dataset.selectedId = String(filename);
  renderReports(reportItems, true);
  void refreshReportDetail();
}

function selectBlogger(username) {
  if (selectedBloggerUsername === username) return;
  selectedBloggerUsername = username;
  selectedRawEventId = null;
  selectedReportName = null;
  tabState.blogger.selectedUsername = username;
  detailPanelEl.dataset.selectedId = String(username);
  renderBloggers(bloggerItems, true);
  void refreshBloggerDetail();
}

async function refreshTraceDetail() {
  if (viewMode !== "invest") return;
  if (selectedRawEventId === null) {
    renderTracePlaceholder();
    return;
  }
  try {
    const detail = await fetchJSON(`/api/trace/${selectedRawEventId}`);
    const item = feedItems.find((i) => i.raw_event_id === selectedRawEventId);
    const gLabel = item ? genreLabel(item) : (detail.content_genre || "");
    traceMetaEl.textContent = item
      ? `#${selectedRawEventId} · ${gLabel} · @${item.author_username || item.author} · ${item.source} · ${formatTimestamp(item.created_at)}`
      : `#${selectedRawEventId}`;
    renderTraceDetail(detail);
  } catch (err) {
    traceDetailEl.innerHTML = `<div class="feed-error">Trace 读取失败: ${String(err)}</div>`;
  }
}

async function refreshReportDetail() {
  if (viewMode !== "review") return;
  if (!selectedReportName) {
    renderTracePlaceholder();
    return;
  }
  try {
    const detail = await fetchJSON(`/api/report/${encodeURIComponent(selectedReportName)}`);
    const item = reportItems.find((i) => i.filename === selectedReportName);
    traceMetaEl.textContent = item
      ? `${item.mode_label || item.mode} · ${item.display_when || ""} · ${item.filename}`
      : selectedReportName;
    renderReportDetail(detail);
  } catch (err) {
    traceDetailEl.innerHTML = `<div class="feed-error">报告读取失败: ${String(err)}</div>`;
  }
}

async function refreshBloggerDetail() {
  if (viewMode !== "blogger") return;
  if (!selectedBloggerUsername) {
    renderTracePlaceholder();
    return;
  }
  try {
    const detail = await fetchJSON(bloggerDetailUrl(selectedBloggerUsername));
    traceMetaEl.textContent =
      `@${detail.username || selectedBloggerUsername} · ${detail.archetype || "作者画像"} · 最近入库 ${formatTimestamp(detail.last_seen_at)}`;
    renderBloggerDetail(detail);
  } catch (err) {
    traceDetailEl.innerHTML = `<div class="feed-error">博主画像读取失败: ${escapeHtml(String(err))}</div>`;
  }
}

async function syncBlogger(username, syncUrl, button, statusEl) {
  button.disabled = true;
  statusEl.textContent = "排队中…";
  statusEl.className = "sync-blogger-status is-running";
  try {
    const started = await fetchJSON(syncUrl, { method: "POST" });
    const jobId = started?.job?.id;
    if (!jobId) throw new Error("同步任务未创建");

    for (let attempt = 0; attempt < 600; attempt += 1) {
      await sleep(1000);
      const payload = await fetchJSON(`${syncUrl}?job_id=${encodeURIComponent(jobId)}`);
      const job = payload.job || {};
      if (job.status === "queued" || job.status === "running") {
        statusEl.textContent = job.status === "queued" ? "排队中…" : "同步中…";
        continue;
      }
      if (job.status !== "completed") {
        const tail = String(job.output || "").trim().split("\n").slice(-1)[0];
        throw new Error(tail || "同步失败");
      }
      const run = job.run || {};
      const inserted = run.inserted_raw_count == null ? "-" : run.inserted_raw_count;
      const fetched = run.fetched_count == null ? "-" : run.fetched_count;
      statusEl.textContent = `完成：新增 ${inserted} / 获取 ${fetched}`;
      statusEl.className = "sync-blogger-status is-done";
      await refreshHealth();
      await refreshFeed();
      return;
    }
    throw new Error("同步超时");
  } catch (err) {
    statusEl.textContent = `失败：${String(err).replace(/^Error:\s*/, "")}`;
    statusEl.className = "sync-blogger-status is-error";
  } finally {
    button.disabled = false;
  }
}

async function refreshFeed() {
  feedLoadingEl.hidden = false;
  hideFeedError();
  try {
    if (viewMode === "review") {
      const payload = await fetchJSON(reportsUrl(0));
      const fresh = Array.isArray(payload.items) ? payload.items : [];
      const nextIds = fresh.map((i) => i.filename);
      const hasNew = latestFeedIds.length > 0 && nextIds[0] !== latestFeedIds[0];
      latestFeedIds = nextIds;
      hasMoreFeed = fresh.length === FEED_PAGE_SIZE;
      reportItems = fresh;
      feedItems = [];
      feedLoadingEl.hidden = true;
      renderReports(reportItems);
      feedUpdatedEl.textContent = new Date().toLocaleTimeString("zh-CN");
      if (hasNew) {
        newContentHintEl.hidden = false;
        setTimeout(() => { newContentHintEl.hidden = true; }, 3000);
      }
      if (selectedReportName && !reportItems.some((i) => i.filename === selectedReportName)) {
        selectedReportName = null;
        tabState.review.selectedFilename = null;
        detailPanelEl.dataset.selectedId = "";
        renderTracePlaceholder();
      }
      if (!selectedReportName && reportItems.length > 0) {
        selectReport(reportItems[0].filename);
      } else if (selectedReportName) {
        await refreshReportDetail();
      } else {
        renderTracePlaceholder();
      }
      return;
    }

    if (viewMode === "blogger") {
      const payload = await fetchJSON(bloggersUrl(0));
      const fresh = Array.isArray(payload.items) ? payload.items : [];
      bloggerMeta = payload.meta || null;
      const nextIds = fresh.map((i) => i.username);
      const hasNew = latestFeedIds.length > 0 && nextIds[0] !== latestFeedIds[0];
      latestFeedIds = nextIds;
      hasMoreFeed = fresh.length === FEED_PAGE_SIZE;
      bloggerItems = fresh;
      feedItems = [];
      reportItems = [];
      feedLoadingEl.hidden = true;
      renderBloggers(bloggerItems);
      feedUpdatedEl.textContent = new Date().toLocaleTimeString("zh-CN");
      if (hasNew) {
        newContentHintEl.hidden = false;
        setTimeout(() => { newContentHintEl.hidden = true; }, 3000);
      }
      if (
        selectedBloggerUsername &&
        !bloggerItems.some((item) => item.username === selectedBloggerUsername)
      ) {
        selectedBloggerUsername = null;
        tabState.blogger.selectedUsername = null;
        detailPanelEl.dataset.selectedId = "";
        renderTracePlaceholder();
      }
      if (!selectedBloggerUsername && bloggerItems.length > 0) {
        selectBlogger(bloggerItems[0].username);
      } else if (selectedBloggerUsername) {
        await refreshBloggerDetail();
      } else {
        renderTracePlaceholder();
      }
      return;
    }

    if (viewMode === "sector") {
      const payload = await fetchJSON(sectorsUrl(30));
      const fresh = Array.isArray(payload.items) ? payload.items : [];
      latestFeedIds = fresh.map((i) => i.sector);
      hasMoreFeed = false;
      sectorDataSource = payload.source || "signal_entities";
      sectorItems = fresh;
      feedItems = [];
      reportItems = [];
      feedLoadingEl.hidden = true;
      renderSectors(sectorItems);
      feedUpdatedEl.textContent = new Date().toLocaleTimeString("zh-CN");
      renderTracePlaceholder();
      return;
    }

    const payload = await fetchJSON(feedUrl(0));
    const fresh = Array.isArray(payload.items) ? payload.items : [];

    const nextIds = fresh.map((i) => i.raw_event_id);
    const hasNew = latestFeedIds.length > 0 && nextIds[0] !== latestFeedIds[0];
    latestFeedIds = nextIds;

    hasMoreFeed = fresh.length === FEED_PAGE_SIZE;
    feedItems = fresh;
    reportItems = [];
    feedLoadingEl.hidden = true;
    renderFeed(feedItems);
    feedUpdatedEl.textContent = new Date().toLocaleTimeString("zh-CN");

    if (hasNew) {
      newContentHintEl.hidden = false;
      setTimeout(() => { newContentHintEl.hidden = true; }, 3000);
    }

    if (selectedRawEventId !== null && !feedItems.some((i) => i.raw_event_id === selectedRawEventId)) {
      selectedRawEventId = null;
      tabState.invest.selectedId = null;
      detailPanelEl.dataset.selectedId = "";
      renderTracePlaceholder();
    }

    if (selectedRawEventId === null && feedItems.length > 0) {
      selectItem(feedItems[0].raw_event_id);
    } else if (selectedRawEventId !== null) {
      await refreshTraceDetail();
    } else {
      renderTracePlaceholder();
    }
  } catch (err) {
    feedLoadingEl.hidden = true;
    renderFeedError(String(err));
  }
}

async function loadMoreFeed() {
  if (loadingMore || !hasMoreFeed) return;
  loadingMore = true;
  try {
    if (viewMode === "review") {
      const payload = await fetchJSON(reportsUrl(reportItems.length));
      const older = Array.isArray(payload.items) ? payload.items : [];
      hasMoreFeed = older.length === FEED_PAGE_SIZE;
      reportItems = [...reportItems, ...older];
      renderReports(reportItems);
    } else if (viewMode === "blogger") {
      const payload = await fetchJSON(bloggersUrl(bloggerItems.length));
      const older = Array.isArray(payload.items) ? payload.items : [];
      hasMoreFeed = older.length === FEED_PAGE_SIZE;
      bloggerItems = [...bloggerItems, ...older];
      renderBloggers(bloggerItems);
    } else {
      const payload = await fetchJSON(feedUrl(feedItems.length));
      const older = Array.isArray(payload.items) ? payload.items : [];
      hasMoreFeed = older.length === FEED_PAGE_SIZE;
      feedItems = [...feedItems, ...older];
      renderFeed(feedItems);
    }
  } catch (_) {
    hasMoreFeed = false;
  } finally {
    loadingMore = false;
  }
}

/* ---- Events ---- */
function onInvestFilterChanged() {
  if (viewMode !== "invest") return;
  selectedRawEventId = null;
  tabState.invest.selectedId = null;
  saveActiveTabState();
  latestFeedIds = [];
  feedItems = [];
  hasMoreFeed = true;
  newContentHintEl.hidden = true;
  detailPanelEl.dataset.selectedId = "";
  renderTracePlaceholder();
  void refreshFeed();
}

function onReviewFilterChanged() {
  if (viewMode !== "review") return;
  selectedReportName = null;
  tabState.review.selectedFilename = null;
  saveActiveTabState();
  latestFeedIds = [];
  reportItems = [];
  hasMoreFeed = true;
  newContentHintEl.hidden = true;
  detailPanelEl.dataset.selectedId = "";
  renderTracePlaceholder();
  void refreshFeed();
}

function onBloggerFilterChanged() {
  if (viewMode !== "blogger") return;
  selectedBloggerUsername = null;
  tabState.blogger.selectedUsername = null;
  saveActiveTabState();
  latestFeedIds = [];
  bloggerItems = [];
  bloggerMeta = null;
  hasMoreFeed = true;
  newContentHintEl.hidden = true;
  detailPanelEl.dataset.selectedId = "";
  renderTracePlaceholder();
  void refreshFeed();
}

feedListEl.addEventListener("scroll", () => {
  const rem = feedListEl.scrollHeight - feedListEl.scrollTop - feedListEl.clientHeight;
  if (rem <= FEED_SCROLL_PRELOAD_PX) void loadMoreFeed();
});

// Invest filters only affect invest tab
if (filterSourceEl) filterSourceEl.addEventListener("change", onInvestFilterChanged);
if (filterAuthorEl) filterAuthorEl.addEventListener("change", onInvestFilterChanged);
if (filterTimeEl) filterTimeEl.addEventListener("change", onInvestFilterChanged);
if (filterSignalEl) filterSignalEl.addEventListener("change", onInvestFilterChanged);
if (filterMinScoreEl) filterMinScoreEl.addEventListener("change", onInvestFilterChanged);
if (filterMaxScoreEl) filterMaxScoreEl.addEventListener("change", onInvestFilterChanged);
if (filterBloggerSearchEl) {
  filterBloggerSearchEl.addEventListener("input", () => {
    if (bloggerFilterDebounce) window.clearTimeout(bloggerFilterDebounce);
    bloggerFilterDebounce = window.setTimeout(() => {
      bloggerFilterDebounce = null;
      onBloggerFilterChanged();
    }, 220);
  });
}
if (filterBloggerMinPostsEl) {
  filterBloggerMinPostsEl.addEventListener("input", () => {
    if (bloggerFilterDebounce) window.clearTimeout(bloggerFilterDebounce);
    bloggerFilterDebounce = window.setTimeout(() => {
      bloggerFilterDebounce = null;
      onBloggerFilterChanged();
    }, 220);
  });
}
if (filterBloggerSortEl) filterBloggerSortEl.addEventListener("change", onBloggerFilterChanged);

// Review filters only affect review tab
if (filterTimeReviewEl) filterTimeReviewEl.addEventListener("change", onReviewFilterChanged);

if (viewInvestEl) viewInvestEl.addEventListener("click", () => setViewMode("invest"));
for (const button of taskButtonEls) button.addEventListener("click", () => selectTask(button.dataset.task));
if (viewReviewEl) viewReviewEl.addEventListener("click", () => setViewMode("review"));
if (viewBloggerEl) viewBloggerEl.addEventListener("click", () => setViewMode("blogger"));
if (viewSectorEl) viewSectorEl.addEventListener("click", () => setViewMode("sector"));
if (filterTimeSectorEl) filterTimeSectorEl.addEventListener("change", () => void refreshFeed());
if (filterMinScoreSectorEl)
  filterMinScoreSectorEl.addEventListener("change", () => void refreshFeed());
if (filterHighQualityEl)
  filterHighQualityEl.addEventListener("change", () => {
    if (viewMode === "invest") onInvestFilterChanged();
  });
if (viewContractEl)
  viewContractEl.addEventListener("click", () => {
    if (viewMode !== "invest" || !activeSector) return;
    activeSector = "";
    tabState.invest.sector = "";
    applyViewChrome();
    onInvestFilterChanged();
  });
document.querySelectorAll("#genre-tabs .genre-tab").forEach((btn) => {
  btn.addEventListener("click", () => setGenre(btn.getAttribute("data-genre") || ""));
});
document.querySelectorAll("#report-mode-tabs .genre-tab").forEach((btn) => {
  btn.addEventListener("click", () => setReportMode(btn.getAttribute("data-report-mode") || ""));
});
themeOptionEls.forEach((button) => {
  button.addEventListener("click", () => applyTheme(button.dataset.themeOption, true));
});

const systemThemeMedia = window.matchMedia("(prefers-color-scheme: dark)");
const handleSystemThemeChange = () => {
  if (document.body.dataset.themePreference === "system") applyTheme("system");
};
if (systemThemeMedia.addEventListener) {
  systemThemeMedia.addEventListener("change", handleSystemThemeChange);
} else {
  systemThemeMedia.addListener(handleSystemThemeChange);
}

newContentHintEl.addEventListener("click", () => {
  newContentHintEl.hidden = true;
  void refreshFeed();
});

/* ---- Boot ---- */
applyTheme(getThemePreference());
if (filterSignalEl && !filterSignalEl.value) filterSignalEl.value = "1";
restoreTabState("invest");
applyViewChrome();
setInterval(() => {
  void refreshHealth();
  void refreshFeed();
}, POLL_INTERVAL_MS);
void loadAuthors();
void refreshHealth();
void refreshFeed();
