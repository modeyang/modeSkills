"use strict";

const PAGE_SIZE = 24;
const state = {
  bloggers: [],
  stats: null,
  selectedBloggerId: "",
  selectedTag: "",
  startDate: "",
  endDate: "",
  offset: 0,
  totalVideos: 0,
  scanTimer: null,
  videoRequestVersion: 0,
  videoAbortController: null,
  summaryHours: 24,
  summaryPayload: null,
  summaryRequestVersion: 0,
  summaryAbortController: null,
  digestRequestVersion: 0,
  digestPollTimer: null,
  aiRequestVersion: 0,
  aiPollTimer: null,
  aiLoaded: false,
  activeTab: "invest",
};

function byId(id) {
  return document.getElementById(id);
}

function element(tagName, className, text) {
  const node = document.createElement(tagName);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function clear(node) {
  node.replaceChildren();
}

function errorMessage(data, fallback) {
  if (data && data.detail && typeof data.detail.message === "string") return data.detail.message;
  if (data && typeof data.detail === "string") return data.detail;
  if (data && typeof data.message === "string") return data.message;
  return fallback;
}

async function request(path, options = {}) {
  if (!path.startsWith("/")) throw new Error("只允许同源请求。");
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = null;
  }
  if (!response.ok) throw new Error(errorMessage(data, `请求失败（${response.status}）`));
  return data;
}

function parseTags(value) {
  return value.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean);
}

function showNotice(target, kind, message) {
  target.className = `notice ${kind}`;
  target.textContent = message;
}

let toastTimer = null;
function showToast(message, isError = false) {
  const toast = byId("toast");
  toast.className = isError ? "toast error show" : "toast show";
  toast.textContent = message;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 3500);
}

function initTheme() {
  const root = document.documentElement;
  const saved = localStorage.getItem("douyin-monitor-theme");
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;
  const toggle = byId("theme-toggle");
  const updateLabel = () => {
    toggle.setAttribute("aria-label", root.dataset.theme === "dark" ? "切换到浅色主题" : "切换到深色主题");
  };
  updateLabel();
  toggle.addEventListener("click", () => {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    localStorage.setItem("douyin-monitor-theme", next);
    updateLabel();
  });
}

async function loadBloggers() {
  const data = await request("/api/bloggers");
  state.bloggers = Array.isArray(data.bloggers) ? data.bloggers : [];
  renderBloggerList();
  renderManagerList();
}

async function loadStats() {
  state.stats = await request("/api/stats");
  byId("stat-bloggers").textContent = String(state.stats.total_bloggers || 0);
  byId("stat-videos").textContent = String(state.stats.total_videos || 0);
  byId("stat-recent").textContent = String(state.stats.recent_videos || 0);
  byId("tab-count-library").textContent = String(state.stats.total_videos || 0);
  renderTagFilter(Array.isArray(state.stats.tag_stats) ? state.stats.tag_stats : []);
}

async function refreshDashboard() {
  showNotice(byId("page-status"), "loading", "正在加载数据…");
  try {
    await Promise.all([loadBloggers(), loadStats()]);
    await loadVideos();
    await loadContentSummary();
  } catch (error) {
    showNotice(byId("page-status"), "error", error.message || "加载失败，请稍后重试。");
  }
}

function renderTagFilter(tagStats) {
  const select = byId("tag-filter");
  clear(select);
  const all = element("option", "", "全部标签");
  all.value = "";
  select.append(all);
  tagStats.forEach((item) => {
    const option = element("option", "", `${item.tag}（${item.video_count || 0}）`);
    option.value = String(item.tag || "");
    option.selected = option.value === state.selectedTag;
    select.append(option);
  });
}

function renderBloggerList() {
  const container = byId("blogger-list");
  clear(container);
  const query = byId("blogger-search").value.trim().toLocaleLowerCase();
  const totalCount = state.bloggers.reduce((sum, blogger) => sum + Number(blogger.video_count || 0), 0);
  container.append(bloggerButton(null, "全部博主", totalCount));
  const filtered = state.bloggers.filter((blogger) => String(blogger.alias || "").toLocaleLowerCase().includes(query));
  filtered.forEach((blogger) => container.append(bloggerButton(blogger.blogger_id, blogger.alias, blogger.video_count)));
  if (filtered.length === 0 && query) container.append(element("p", "muted", "没有匹配的博主。"));
}

function bloggerButton(bloggerId, alias, count) {
  const button = element("button", "blogger-button");
  button.type = "button";
  if ((bloggerId || "") === state.selectedBloggerId) button.classList.add("active");
  button.append(element("span", "", alias || "未命名博主"), element("span", "", count || 0));
  button.addEventListener("click", () => {
    state.selectedBloggerId = bloggerId || "";
    state.offset = 0;
    const selected = state.bloggers.find((item) => item.blogger_id === bloggerId);
    byId("video-heading").textContent = selected ? selected.alias : "全部视频";
    renderBloggerList();
    loadBloggerProfile();
    loadContentSummary();
    loadVideos().catch((error) => showNotice(byId("page-status"), "error", error.message));
  });
  return button;
}

async function loadBloggerProfile() {
  const container = byId("blogger-profile");
  if (!state.selectedBloggerId) {
    container.classList.add("hidden");
    clear(container);
    return;
  }
  try {
    const data = await request(`/api/blogger/${encodeURIComponent(state.selectedBloggerId)}`);
    renderBloggerProfile(data.blogger);
  } catch (_error) {
    container.classList.add("hidden");
    clear(container);
  }
}

function renderBloggerProfile(blogger) {
  const container = byId("blogger-profile");
  clear(container);

  const info = element("div", "profile-info");
  const nameRow = element("div", "profile-name-row");
  nameRow.append(element("h3", "profile-name", blogger.alias || "未命名博主"));
  const statusDot = element("span", blogger.enabled ? "enabled-dot on" : "enabled-dot");
  statusDot.title = blogger.enabled ? "监听中" : "已停用";
  nameRow.append(statusDot);
  info.append(nameRow);

  const tagRow = element("div", "profile-tags");
  (Array.isArray(blogger.tags) ? blogger.tags : []).forEach((tag) => tagRow.append(element("span", "tag", tag)));
  if (tagRow.childElementCount === 0) tagRow.append(element("span", "muted", "暂无风格标签"));
  info.append(tagRow);

  // 博主介绍（作品风格与内容方向）
  const descBlock = element("div", "profile-desc");
  const descText = element("p", "profile-desc-text");
  descText.textContent = blogger.description || "";
  if (!blogger.description) descText.classList.add("muted");
  descText.textContent = blogger.description || "暂无介绍，点击编辑补充作品风格与内容方向";
  const descEditBtn = element("button", "button small", "编辑介绍");
  descEditBtn.type = "button";
  descEditBtn.addEventListener("click", () => openDescEditor(blogger));
  descBlock.append(descText, descEditBtn);
  info.append(descBlock);

  const meta = element("p", "profile-meta");
  const addedDate = (blogger.added_at || "").slice(0, 10);
  meta.textContent = addedDate ? `添加于 ${addedDate}` : "";
  info.append(meta);

  const stats = element("div", "profile-stats");
  const total = Number(blogger.video_count || 0);
  const processed = Number(blogger.processed_count || 0);
  const unprocessed = Number(blogger.unprocessed_count || 0);
  const items = [
    { label: "已收录", value: total },
    { label: "已提取", value: processed },
    { label: "待提取", value: unprocessed },
  ];
  items.forEach((item) => {
    const cell = element("div", "profile-stat");
    cell.append(element("strong", "", item.value), element("span", "", item.label));
    stats.append(cell);
  });

  const completeness = element("div", "profile-completeness");
  const pct = total > 0 ? Math.round((processed / total) * 100) : 0;
  const bar = element("div", "completeness-bar");
  const fill = element("div", "completeness-fill");
  fill.style.width = `${pct}%`;
  bar.append(fill);
  completeness.append(bar, element("span", "completeness-label", `提取覆盖率 ${pct}%`));

  const actions = element("div", "profile-actions");
  const homeLink = element("a", "button primary", "抖音主页");
  homeLink.href = blogger.home_url || `https://www.douyin.com/user/${encodeURIComponent(blogger.blogger_id)}`;
  homeLink.target = "_blank";
  homeLink.rel = "noopener noreferrer";
  homeLink.title = "在抖音打开博主主页，核实视频完整性";
  const syncBtn = element("button", "button", "同步最新");
  syncBtn.type = "button";
  syncBtn.addEventListener("click", () => syncOne(blogger.blogger_id));
  actions.append(homeLink, syncBtn);

  container.append(info, stats, completeness, actions);
  container.classList.remove("hidden");
}

function openDescEditor(blogger) {
  const overlay = element("div", "modal-overlay");
  const modal = element("div", "modal-box");
  modal.append(element("h3", "", "编辑博主介绍"));
  const hint = element("p", "muted hint-text", "重点描述作品风格和内容方向，例如：硬核技术解析 | 案例驱动型讲解 | 科技政策解读");
  const textarea = element("textarea", "desc-textarea");
  textarea.rows = 5;
  textarea.placeholder = "作品风格、内容方向、受众定位…";
  textarea.value = blogger.description || "";
  const btnRow = element("div", "modal-actions");
  const saveBtn = element("button", "button primary", "保存");
  saveBtn.type = "button";
  const cancelBtn = element("button", "button", "取消");
  cancelBtn.type = "button";
  cancelBtn.addEventListener("click", () => overlay.remove());
  saveBtn.addEventListener("click", async () => {
    try {
      await request(`/api/blogger/${encodeURIComponent(blogger.blogger_id)}`, {
        method: "PATCH",
        body: JSON.stringify({ description: textarea.value.trim() }),
      });
      overlay.remove();
      showToast("博主介绍已更新。");
      await loadBloggerProfile();
    } catch (err) {
      showToast(err.message || "保存失败", true);
    }
  });
  btnRow.append(saveBtn, cancelBtn);
  modal.append(hint, textarea, btnRow);
  overlay.append(modal);
  overlay.addEventListener("click", (e) => { if (e.target === overlay) overlay.remove(); });
  document.body.append(overlay);
  textarea.focus();
}

const TABS = ["invest", "ai", "library"];

function switchTab(name, options = {}) {
  const target = TABS.includes(name) ? name : "invest";
  state.activeTab = target;
  TABS.forEach((tabName) => {
    const button = byId(`tab-${tabName}`);
    const panel = byId(`panel-${tabName}`);
    const active = tabName === target;
    if (button) {
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
      if (active && options.focus) button.focus();
    }
    if (panel) panel.classList.toggle("hidden", !active);
  });
  try {
    localStorage.setItem("douyin-monitor-tab", target);
  } catch (_error) {
    /* storage unavailable: tab still switches for this session */
  }
  if (target === "ai" && !state.aiLoaded) loadAiSummary();
}

function bindTabKeys() {
  TABS.forEach((tabName, index) => {
    const button = byId(`tab-${tabName}`);
    if (!button) return;
    button.addEventListener("click", () => switchTab(tabName));
    button.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      const step = event.key === "ArrowRight" ? 1 : -1;
      switchTab(TABS[(index + step + TABS.length) % TABS.length], { focus: true });
    });
  });
}

function summaryQueryParams() {
  const params = new URLSearchParams({ hours: String(state.summaryHours) });
  if (state.selectedBloggerId) params.set("blogger_id", state.selectedBloggerId);
  if (state.selectedTag) params.set("tag", state.selectedTag);
  return params;
}

async function loadContentSummary() {
  const requestVersion = ++state.summaryRequestVersion;
  if (state.summaryAbortController) state.summaryAbortController.abort();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.summaryAbortController = controller;
  const status = byId("summary-status");
  status.className = "summary-status muted";
  status.textContent = "正在加载近时段内容…";
  try {
    const options = controller ? { signal: controller.signal } : {};
    const data = await request(`/api/content-summary?${summaryQueryParams().toString()}`, options);
    if (requestVersion !== state.summaryRequestVersion) return;
    state.summaryPayload = data;
    renderContentSummary(data);
    loadInvestDigest();
    if (state.aiLoaded) loadAiSummary();
  } catch (error) {
    if (error.name === "AbortError" || requestVersion !== state.summaryRequestVersion) return;
    status.className = "summary-status error";
    status.textContent = error.message || "汇总加载失败。";
    clear(byId("summary-stats"));
    clear(byId("summary-groups"));
  } finally {
    if (requestVersion === state.summaryRequestVersion) state.summaryAbortController = null;
  }
}

function renderContentSummary(payload) {
  const status = byId("summary-status");
  const total = Number(payload.total_videos || 0);
  const degraded = Number(payload.degraded_count || 0);
  const pending = Array.isArray(payload.pending_ids) ? payload.pending_ids.length : 0;
  byId("summary-hours").value = String(payload.hours || state.summaryHours);
  byId("tab-count-invest").textContent = String(total);
  if (!total) {
    status.className = "summary-status muted";
    status.textContent = "近时段暂无新内容。";
  } else if (payload.analysis_availability === "degraded") {
    status.className = "summary-status degraded";
    status.textContent = "分析降级为本地截取（LLM 不可用或尚未生成）。";
  } else if (degraded) {
    status.className = "summary-status degraded";
    status.textContent = `已汇总 ${total} 条，${degraded} 条使用本地截取。`;
  } else {
    status.className = "summary-status success";
    status.textContent = `已汇总 ${total} 条，LLM 分析已缓存。`;
  }
  clear(byId("summary-stats"));
  [
    ["内容", total],
    ["LLM 分析", Number(payload.analysis_count || 0)],
    ["待提取", pending],
    ["方向", Array.isArray(payload.topics) ? payload.topics.length : 0],
  ].forEach(([label, value]) => {
    const cell = element("div", "summary-stat");
    cell.append(element("strong", "", value), element("span", "", label));
    byId("summary-stats").append(cell);
  });
  clear(byId("summary-groups"));
  (Array.isArray(payload.groups) ? payload.groups : []).forEach((group) => {
    byId("summary-groups").append(renderSummaryGroup(group));
  });
  if (!total) byId("summary-groups").append(element("p", "muted", "同步后会在这里显示投资与技术内容。"));
}

function renderSummaryGroup(group) {
  const section = element("section", "summary-group");
  const heading = element("div", "summary-group-heading");
  const label = (group.topic && group.topic.label) || (group.form && group.form.label) || "其他";
  const title = element("h4", "", label);
  const count = element("span", "summary-group-count", `${group.count || 0} 条`);
  heading.append(title, count);
  const cards = element("div", "summary-items");
  (Array.isArray(group.items) ? group.items : []).forEach((item) => cards.append(renderSummaryItem(item)));
  section.append(heading, cards);
  return section;
}

const SIGNAL_CLASSES = { "偏多": "bullish", "偏空": "bearish", "风险": "risk", "中性": "neutral" };

function renderSummaryItem(item) {
  const card = element("article", "summary-item");

  const header = element("div", "summary-item-header");
  const who = element("div", "summary-item-who");
  who.append(element("span", "summary-blogger", item.blogger_alias || "未知博主"));
  who.append(element("span", "summary-time", item.create_time_str || ""));
  const tags = element("div", "summary-tags");
  if (item.form && item.form.label) tags.append(element("span", "summary-form-tag", item.form.label));
  (Array.isArray(item.topics) ? item.topics : []).forEach((topic) => {
    tags.append(element("span", "summary-topic-tag", topic.label || topic.id));
  });
  header.append(who, tags);

  const title = element("h5", "summary-title", item.title || "无标题内容");

  const body = element("div", "summary-body");
  body.append(element("p", "summary-verdict", item.verdict || "尚未提取口播文本"));
  const points = Array.isArray(item.points) ? item.points : [];
  if (points.length) {
    const list = element("ul", "summary-points");
    points.forEach((point) => list.append(element("li", "", point)));
    body.append(list);
  }

  const footer = element("div", "summary-item-footer");
  const facts = element("div", "summary-facts");
  (Array.isArray(item.entities) ? item.entities : []).slice(0, 4).forEach((entity) => {
    facts.append(element("span", "summary-entity", entity));
  });
  if (item.signal) {
    const signal = element("span", `summary-signal ${SIGNAL_CLASSES[item.signal] || "neutral"}`, `信号 ${item.signal}`);
    facts.append(signal);
  }
  const sourceLabel = item.needs_extraction
    ? "待提取"
    : (item.analysis_source === "llm" ? "LLM 分析" : "本地截取");
  facts.append(
    element("span", item.analysis_source === "llm" ? "summary-source llm" : "summary-source", sourceLabel)
  );
  const action = element("button", "text-button", item.needs_extraction ? "去提取" : "查看全文");
  action.type = "button";
  action.addEventListener("click", () => openPreview(item));
  footer.append(facts, action);

  card.append(header, title, body, footer);
  return card;
}

const STRENGTH_CLASSES = { "高": "high", "中": "mid", "低": "low" };

function digestRow(label, content) {
  const row = element("div", "digest-row");
  row.append(element("div", "digest-label", label));
  row.append(content);
  return row;
}

// Show the full date next to the clock, so a stale digest cannot be mistaken
// for one generated today; append how old it is once it crosses an hour.
function formatDigestTime(value) {
  const raw = String(value || "").trim();
  const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
  if (!match) return raw;
  const stamp = `${match[1]}-${match[2]}-${match[3]} ${match[4]}:${match[5]}`;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return stamp;
  const hours = (Date.now() - parsed.getTime()) / 3600000;
  if (hours < 1) return stamp;
  if (hours < 24) return `${stamp} · ${Math.floor(hours)} 小时前`;
  return `${stamp} · ${Math.floor(hours / 24)} 天前`;
}

function renderInvestDigest(payload) {
  const container = byId("invest-digest");
  clear(container);
  const digest = payload && payload.digest;

  const card = element("section", "digest-card");
  const head = element("div", "digest-head");
  const titleBox = element("div", "");
  titleBox.append(element("p", "eyebrow", "INVESTMENT VIEW"));
  titleBox.append(element("h3", "digest-title", "投资综述"));
  const meta = element("div", "digest-meta");
  meta.append(element("span", "", `近 ${(payload && payload.hours) || state.summaryHours} 小时`));
  if (payload && payload.analyzed_count) {
    meta.append(element("span", "", `${payload.analyzed_count} 条已分析`));
  }
  if (digest && digest.generated_at) {
    meta.append(element("span", "", `生成于 ${formatDigestTime(digest.generated_at)}`));
  }
  if (digest && digest.confidence) {
    meta.append(element("span", "", `置信度 ${digest.confidence}`));
  }
  head.append(titleBox, meta);
  card.append(head);

  if (!digest) {
    card.append(
      element("p", "digest-message", (payload && payload.digest_message) || "综述暂不可用。")
    );
    const topics = element("div", "digest-topic-fallback");
    ((payload && payload.topics) || []).forEach((topic) => {
      topics.append(element("span", "summary-topic-tag", `${topic.label} ${topic.count}`));
    });
    if (topics.childElementCount) card.append(topics);
    container.append(card);
    return;
  }

  const rows = element("div", "digest-rows");
  if (digest.market) rows.append(digestRow("市场行情", element("p", "digest-text", digest.market)));

  const directions = Array.isArray(digest.directions) ? digest.directions : [];
  if (directions.length) {
    const box = element("div", "digest-directions");
    directions.forEach((entry) => {
      const item = element("div", "digest-direction");
      const line = element("div", "digest-direction-line");
      line.append(
        element("span", `digest-strength ${STRENGTH_CLASSES[entry.strength] || "mid"}`, `强度 ${entry.strength || "中"}`)
      );
      line.append(element("strong", "digest-direction-topic", entry.topic || ""));
      if (entry.view) line.append(element("span", "digest-direction-view", entry.view));
      item.append(line);
      const facts = element("div", "digest-facts");
      (entry.catalysts || []).forEach((value) => facts.append(element("span", "digest-catalyst", `催化 ${value}`)));
      (entry.risks || []).forEach((value) => facts.append(element("span", "digest-risk", `风险 ${value}`)));
      if (facts.childElementCount) item.append(facts);
      box.append(item);
    });
    rows.append(digestRow("投资方向", box));
  }

  const strategy = Array.isArray(digest.strategy) ? digest.strategy : [];
  if (strategy.length) {
    const list = element("ol", "digest-strategy");
    strategy.forEach((value) => list.append(element("li", "", value)));
    rows.append(digestRow("策略要点", list));
  }
  if (digest.divergence) {
    rows.append(digestRow("分歧与风险", element("p", "digest-text", digest.divergence)));
  }
  card.append(rows);

  const footer = element("div", "digest-footer");
  footer.append(element("span", "digest-chip", digest.source === "llm" ? "LLM 综述" : "本地生成"));
  if (payload.digest_status === "cached") footer.append(element("span", "digest-chip", "缓存"));
  card.append(footer);

  container.append(card);
}

function digestLoadingCard(eyebrow, title) {
  const card = element("section", "digest-card digest-loading");
  const head = element("div", "digest-head");
  const titleBox = element("div", "");
  titleBox.append(element("p", "eyebrow", eyebrow || "INVESTMENT VIEW"));
  titleBox.append(element("h3", "digest-title", title || "投资综述"));
  head.append(titleBox);
  card.append(head);
  card.append(element("p", "digest-message", "正在生成综述…"));
  card.append(element("p", "digest-hint", "首次生成需要一点时间，之后直接读取缓存。"));
  return card;
}

const MATURITY_CLASSES = { "商用": "high", "导入期": "mid", "概念期": "low" };

function renderAiDigest(payload) {
  const container = byId("ai-digest");
  clear(container);
  const digest = payload && payload.digest;

  const card = element("section", "digest-card");
  const head = element("div", "digest-head");
  const box = element("div", "");
  box.append(element("p", "eyebrow", "TECH RADAR"));
  box.append(element("h3", "digest-title", "AI 技术综述"));
  const meta = element("div", "digest-meta");
  meta.append(element("span", "", `近 ${(payload && payload.hours) || state.summaryHours} 小时`));
  if (payload && payload.ai_total) {
    meta.append(element("span", "", `${payload.ai_total} 条 AI 内容`));
  }
  if (payload && payload.analyzed_count) {
    meta.append(element("span", "", `${payload.analyzed_count} 条已分析`));
  }
  if (digest && digest.generated_at) {
    meta.append(element("span", "", `生成于 ${formatDigestTime(digest.generated_at)}`));
  }
  if (digest && digest.confidence) {
    meta.append(element("span", "", `置信度 ${digest.confidence}`));
  }
  head.append(box, meta);
  card.append(head);

  if (!digest) {
    card.append(
      element("p", "digest-message", (payload && payload.digest_message) || "技术综述暂不可用。")
    );
    const domains = element("div", "digest-topic-fallback");
    ((payload && payload.domains) || []).forEach((entry) => {
      domains.append(element("span", "summary-topic-tag", `${entry.label} ${entry.count}`));
    });
    if (domains.childElementCount) card.append(domains);
    container.append(card);
    return;
  }

  const rows = element("div", "digest-rows");
  if (digest.progress) rows.append(digestRow("技术进展", element("p", "digest-text", digest.progress)));

  const directions = Array.isArray(digest.directions) ? digest.directions : [];
  if (directions.length) {
    const wrap = element("div", "digest-directions");
    directions.forEach((entry) => {
      const item = element("div", "digest-direction");
      const line = element("div", "digest-direction-line");
      line.append(
        element("span", `digest-strength ${STRENGTH_CLASSES[entry.strength] || "mid"}`, `强度 ${entry.strength || "中"}`)
      );
      line.append(
        element("span", `digest-strength ${MATURITY_CLASSES[entry.maturity] || "mid"}`, `成熟度 ${entry.maturity || "导入期"}`)
      );
      line.append(element("strong", "digest-direction-topic", entry.domain || ""));
      if (entry.view) line.append(element("span", "digest-direction-view", entry.view));
      item.append(line);
      const watch = element("div", "digest-facts");
      (entry.watch || []).forEach((value) => watch.append(element("span", "digest-catalyst", `跟踪 ${value}`)));
      if (watch.childElementCount) item.append(watch);
      wrap.append(item);
    });
    rows.append(digestRow("关注方向", wrap));
  }
  if (digest.investment_link) {
    rows.append(digestRow("对投资的影响", element("p", "digest-text", digest.investment_link)));
  }
  card.append(rows);

  const footer = element("div", "digest-footer");
  footer.append(element("span", "digest-chip", digest.source === "llm" ? "LLM 综述" : "本地生成"));
  if (payload.digest_status === "cached") footer.append(element("span", "digest-chip", "缓存"));
  card.append(footer);

  container.append(card);
}

async function loadAiSummary() {
  const requestVersion = ++state.aiRequestVersion;
  const status = byId("ai-status");
  const groups = byId("ai-groups");
  if (state.aiPollTimer) window.clearTimeout(state.aiPollTimer);
  const deadline = Date.now() + 120000;
  status.className = "summary-status muted";
  status.textContent = "正在加载 AI 技术内容…";
  byId("ai-digest").replaceChildren(digestLoadingCard("TECH RADAR", "AI 技术综述"));

  const poll = async () => {
    if (requestVersion !== state.aiRequestVersion) return;
    try {
      const data = await request(`/api/content-summary/ai?${summaryQueryParams().toString()}`);
      if (requestVersion !== state.aiRequestVersion) return;
      state.aiLoaded = true;
      const total = Number(data.ai_total || 0);
      byId("tab-count-ai").textContent = String(total);
      status.className = total ? "summary-status success" : "summary-status muted";
      status.textContent = total
        ? `近时段 ${total} 条 AI 技术内容，${Number(data.analyzed_count || 0)} 条已分析。`
        : "近时段暂无 AI 技术相关内容。";
      clear(groups);
      (Array.isArray(data.groups) ? data.groups : []).forEach((group) => {
        groups.append(renderSummaryGroup({ topic: group.domain, form: group.domain, count: group.count, items: group.items }));
      });
      if (data.digest_status === "generating" && Date.now() < deadline) {
        status.textContent = total ? `${status.textContent} 技术综述后台生成中…` : status.textContent;
        state.aiPollTimer = window.setTimeout(poll, 3000);
        return;
      }
      renderAiDigest(data);
    } catch (error) {
      if (requestVersion !== state.aiRequestVersion) return;
      status.className = "summary-status error";
      status.textContent = error.message || "AI 技术内容加载失败。";
      const fallback = element("section", "digest-card digest-error");
      fallback.append(element("h3", "digest-title", "AI 技术综述"), element("p", "digest-message", "综述暂时不可用，已保留可见的 AI 内容分组。"));
      clear(byId("ai-digest"));
      byId("ai-digest").append(fallback);
    }
  };
  await poll();
}

async function loadInvestDigest() {
  const requestVersion = ++state.digestRequestVersion;
  const container = byId("invest-digest");
  if (state.digestPollTimer) window.clearTimeout(state.digestPollTimer);
  const deadline = Date.now() + 120000;
  container.replaceChildren(digestLoadingCard("INVESTMENT VIEW", "投资综述"));

  const poll = async () => {
    if (requestVersion !== state.digestRequestVersion) return;
    try {
      const data = await request(`/api/content-summary/digest?${summaryQueryParams().toString()}`);
      if (requestVersion !== state.digestRequestVersion) return;
      if (data.digest_status === "generating" && Date.now() < deadline) {
        const message = container.querySelector(".digest-message");
        if (message) message.textContent = "后台生成中，投资内容已先展示；完成后会自动更新。";
        state.digestPollTimer = window.setTimeout(poll, 3000);
        return;
      }
      renderInvestDigest(data);
    } catch (error) {
      if (requestVersion !== state.digestRequestVersion) return;
      const fallback = element("section", "digest-card digest-error");
      fallback.append(
        element("p", "eyebrow", "INVESTMENT VIEW"),
        element("h3", "digest-title", "投资综述"),
        element("p", "digest-message", error.message || "综述暂时不可用，已保留可见的投资内容分组。"),
      );
      container.replaceChildren(fallback);
    }
  };
  await poll();
}

async function refreshContentSummary() {
  const button = byId("summary-refresh");
  button.disabled = true;
  button.textContent = "刷新中…";
  try {
    const refreshPayload = { hours: state.summaryHours };
    if (state.selectedBloggerId) refreshPayload.blogger_id = state.selectedBloggerId;
    if (state.selectedTag) refreshPayload.tag = state.selectedTag;
    const result = await request("/api/content-summary/refresh", {
      method: "POST",
      body: JSON.stringify(refreshPayload),
    });
    if (result && result.analysis_availability === "degraded") {
      showToast("分析服务不可用，已保留本地截取。", true);
    } else {
      showToast("近时段分析已刷新。");
    }
    await loadContentSummary();
  } catch (error) {
    showToast(error.message || "分析刷新失败。", true);
    await loadContentSummary();
  } finally {
    button.disabled = false;
    button.textContent = "刷新分析";
  }
}

async function loadVideos() {
  const requestVersion = ++state.videoRequestVersion;
  if (state.videoAbortController) state.videoAbortController.abort();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.videoAbortController = controller;
  showNotice(byId("page-status"), "loading", "正在加载视频…");
  clear(byId("video-grid"));
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(state.offset) });
  if (state.selectedBloggerId) params.set("blogger_id", state.selectedBloggerId);
  if (state.startDate) params.set("start_date", state.startDate);
  if (state.endDate) params.set("end_date", state.endDate);
  if (state.selectedTag) params.set("tag", state.selectedTag);
  try {
    const options = controller ? { signal: controller.signal } : {};
    const data = await request(`/api/videos?${params.toString()}`, options);
    if (requestVersion !== state.videoRequestVersion) return;
    state.totalVideos = Number(data.total || 0);
    renderVideos(Array.isArray(data.videos) ? data.videos : []);
  } catch (error) {
    if (error.name === "AbortError" || requestVersion !== state.videoRequestVersion) return;
    showNotice(byId("page-status"), "error", error.message || "视频加载失败。");
    renderPagination();
  } finally {
    if (requestVersion === state.videoRequestVersion) state.videoAbortController = null;
  }
}

function renderVideos(videos) {
  const grid = byId("video-grid");
  clear(grid);
  byId("video-count").textContent = `共 ${state.totalVideos} 个视频`;
  if (videos.length === 0) {
    showNotice(byId("page-status"), "empty", "当前筛选条件下没有视频。请调整日期、标签或博主。 ");
  } else {
    byId("page-status").className = "notice hidden";
    videos.forEach((video) => grid.append(videoCard(video)));
  }
  renderPagination();
}

function videoCard(video) {
  const card = element("article", "video-card");
  const cover = element("div", "video-cover");
  if (video.cover && /^https?:\/\//.test(video.cover)) {
    cover.style.backgroundImage = `url(${video.cover})`;
    cover.style.backgroundSize = "cover";
    cover.style.backgroundPosition = "center";
  } else {
    cover.textContent = "▶";
  }
  if (video.processed) {
    const badge = element("span", "processed-badge", "已提取");
    cover.append(badge);
  }
  const body = element("div", "video-body");
  const title = element("h3", "video-title", video.title || "无标题");
  const meta = element("div", "video-meta");
  meta.append(element("span", "", video.blogger_alias || "未知博主"), element("span", "", video.create_time_str || ""));
  const tags = element("div", "tag-row");
  (Array.isArray(video.blogger_tags) ? video.blogger_tags : []).forEach((tag) => tags.append(element("span", "tag", tag)));
  const actions = element("div", "card-actions");
  const preview = element("button", "button", "预览");
  preview.type = "button";
  preview.addEventListener("click", () => openPreview(video));
  const extract = element("button", "button", video.processed ? "已提取" : "提取");
  extract.type = "button";
  if (video.processed) extract.disabled = true;
  extract.addEventListener("click", () => extractVideo(video, extract));
  actions.append(preview, extract);
  body.append(title, meta, tags, actions);
  card.append(cover, body);
  return card;
}

function renderPagination() {
  const page = Math.floor(state.offset / PAGE_SIZE) + 1;
  const pages = Math.max(1, Math.ceil(state.totalVideos / PAGE_SIZE));
  byId("page-number").textContent = `第 ${page} / ${pages} 页`;
  byId("previous-page").disabled = state.offset === 0;
  byId("next-page").disabled = state.offset + PAGE_SIZE >= state.totalVideos;
}

function renderManagerList() {
  const container = byId("manager-list");
  clear(container);
  byId("manager-count").textContent = `${state.bloggers.length} 位`;
  if (state.bloggers.length === 0) {
    container.append(element("p", "notice empty", "尚未添加博主。"));
    return;
  }
  state.bloggers.forEach((blogger) => container.append(managerRow(blogger)));
}

function managerRow(blogger) {
  const row = element("div", "manager-row");
  const dot = element("span", blogger.enabled ? "enabled-dot on" : "enabled-dot");
  dot.title = blogger.enabled ? "已启用" : "已停用";
  const alias = element("input");
  alias.value = blogger.alias || "";
  alias.setAttribute("aria-label", `${blogger.alias || "博主"}的别名`);
  const tags = element("input");
  tags.value = Array.isArray(blogger.tags) ? blogger.tags.join(", ") : "";
  tags.setAttribute("aria-label", `${blogger.alias || "博主"}的标签`);
  const actions = element("div", "manager-actions");
  const save = actionButton("保存", () => updateBlogger(blogger.blogger_id, { alias: alias.value.trim(), tags: parseTags(tags.value) }));
  const toggle = actionButton(blogger.enabled ? "停用" : "启用", () => updateBlogger(blogger.blogger_id, { enabled: !blogger.enabled }));
  const sync = actionButton("同步", () => syncOne(blogger.blogger_id));
  const remove = actionButton("删除", () => deleteBlogger(blogger), "danger");
  actions.append(save, toggle, sync, remove);
  row.append(dot, alias, tags, actions);
  return row;
}

function actionButton(label, action, extraClass = "") {
  const button = element("button", `button ${extraClass}`.trim(), label);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

async function mutateBlogger(path, options, successMessage) {
  showNotice(byId("manager-status"), "loading", "正在保存…");
  try {
    await request(path, options);
    byId("manager-status").className = "notice hidden";
    showToast(successMessage);
    await Promise.all([loadBloggers(), loadStats()]);
    await loadVideos();
  } catch (error) {
    showNotice(byId("manager-status"), "error", error.message || "操作失败。");
  }
}

async function updateBlogger(bloggerId, payload) {
  if (Object.hasOwn(payload, "alias") && !payload.alias) {
    showNotice(byId("manager-status"), "error", "别名不能为空。");
    return;
  }
  await mutateBlogger(`/api/blogger/${encodeURIComponent(bloggerId)}`, { method: "PUT", body: JSON.stringify(payload) }, "博主信息已更新。");
}

async function deleteBlogger(blogger) {
  const confirmed = window.confirm(`确定删除“${blogger.alias || blogger.blogger_id}”吗？相关视频也会被删除。`);
  if (!confirmed) return;
  if (state.selectedBloggerId === blogger.blogger_id) state.selectedBloggerId = "";
  await mutateBlogger(`/api/blogger/${encodeURIComponent(blogger.blogger_id)}`, { method: "DELETE" }, "博主已删除。");
}

function getGlobalSyncDays() {
  const el = byId("global-sync-days");
  const val = parseInt(el ? el.value : "7", 10);
  return Math.max(1, Math.min(365, val || 7));
}

async function syncOne(bloggerId) {
  const days = getGlobalSyncDays();
  try {
    await request("/api/blogger/" + encodeURIComponent(bloggerId) + "/sync?days=" + days, { method: "POST" });
    showToast(`单个博主同步已启动（${days} 天）。`);
    beginScanPolling();
  } catch (error) {
    showToast(error.message || "无法启动同步。", true);
  }
}

async function syncAll() {
  const days = getGlobalSyncDays();
  try {
    await request("/api/scan?days=" + days, { method: "POST" });
    showToast(`全部同步已启动（${days} 天）。`);
    beginScanPolling();
  } catch (error) {
    showToast(error.message || "无法启动同步。", true);
    await loadScanStatus();
  }
}

async function loadScanStatus() {
  try {
    const scan = await request("/api/scan/status");
    const label = byId("scan-status");
    label.classList.toggle("running", scan.status === "running");
    label.textContent = scan.status === "running" ? "扫描状态：运行中" : "扫描状态：空闲";
    if (scan.status !== "running" && state.scanTimer) {
      window.clearInterval(state.scanTimer);
      state.scanTimer = null;
      await Promise.all([loadBloggers(), loadStats(), loadVideos()]);
    }
    return scan.status;
  } catch (error) {
    byId("scan-status").textContent = "扫描状态：不可用";
    return "error";
  }
}

function beginScanPolling() {
  loadScanStatus();
  if (!state.scanTimer) state.scanTimer = window.setInterval(loadScanStatus, 2000);
}

async function openPreview(video) {
  const dialog = byId("video-dialog");
  byId("preview-title").textContent = video.title || "无标题";
  byId("preview-blogger").textContent = video.blogger_alias || "未知博主";
  clear(byId("preview-player"));
  clear(byId("preview-transcript"));
  byId("transcript-status").textContent = "";
  byId("preview-share-link").classList.add("hidden");
  showNotice(byId("preview-state"), "loading", "正在获取视频…");
  dialog.showModal();
  loadTranscript(video);
  try {
    await request(`/api/video_preview/${encodeURIComponent(video.video_id)}`);
    const player = element("video");
    player.controls = true;
    player.playsInline = true;
    player.preload = "metadata";
    player.src = "/api/video_stream/" + encodeURIComponent(video.video_id);
    player.addEventListener("error", () => showNotice(byId("preview-state"), "error", "视频加载失败，可尝试在抖音打开。"));
    byId("preview-player").append(player);
    byId("preview-state").className = "notice hidden";
    if (typeof video.share_url === "string" && /^https:\/\//.test(video.share_url)) {
      const share = byId("preview-share-link");
      share.href = video.share_url;
      share.classList.remove("hidden");
    }
  } catch (error) {
    showNotice(byId("preview-state"), "error", error.message || "无法预览视频。");
  }
}

async function loadTranscript(video) {
  const container = byId("preview-transcript");
  const statusLabel = byId("transcript-status");
  try {
    const data = await request(`/api/video/${encodeURIComponent(video.video_id)}/transcript`);
    if (byId("video-dialog").open && data.transcript) {
      clear(container);
      container.append(element("p", "transcript-text", data.transcript));
      statusLabel.textContent = "已提取";
    }
  } catch (_error) {
    if (byId("video-dialog").open) {
      clear(container);
      container.append(element("p", "muted", "暂无口播文本。可点击视频卡片上的「提取」按钮获取。"));
      statusLabel.textContent = "未提取";
    }
  }
}

function closeDialog(dialog) {
  if (dialog.id === "video-dialog") {
    const video = dialog.querySelector("video");
    if (video) {
      video.pause();
      video.removeAttribute("src");
      video.load();
    }
    clear(byId("preview-player"));
    clear(byId("preview-transcript"));
    byId("transcript-status").textContent = "";
  }
  dialog.close();
}

async function extractVideo(video, button) {
  button.disabled = true;
  button.textContent = "提取中…";
  try {
    const result = await request(`/api/video/${encodeURIComponent(video.video_id)}/extract`, { method: "POST" });
    if (result.status === "success" || result.status === "partial_success") {
      button.textContent = "已提取";
      showToast(`视频内容已提取：${result.title || video.video_id}`);
    } else {
      button.textContent = "提取失败";
      button.disabled = false;
      showToast(result.error || "提取失败。", true);
    }
  } catch (error) {
    button.textContent = "提取";
    button.disabled = false;
    showToast(error.message || "提取失败。", true);
  }
}

async function extractBatch() {
  const limit = 5;
  try {
    showToast("批量提取已启动…");
    const result = await request(`/api/extract?limit=${limit}`, { method: "POST" });
    showToast(`提取完成：成功 ${result.succeeded}，失败 ${result.failed}。`);
    await Promise.all([loadStats(), loadVideos()]);
  } catch (error) {
    showToast(error.message || "批量提取失败。", true);
  }
}

function bindEvents() {
  byId("open-manager").addEventListener("click", () => byId("manager-dialog").showModal());
  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => closeDialog(byId(button.dataset.closeDialog)));
  });
  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeDialog(dialog);
    });
  });
  byId("blogger-search").addEventListener("input", renderBloggerList);
  byId("start-date").addEventListener("change", (event) => { state.startDate = event.target.value; state.offset = 0; loadVideos(); });
  byId("end-date").addEventListener("change", (event) => { state.endDate = event.target.value; state.offset = 0; loadVideos(); });
  byId("tag-filter").addEventListener("change", (event) => { state.selectedTag = event.target.value; state.offset = 0; loadVideos(); loadContentSummary(); });
  byId("clear-filters").addEventListener("click", () => {
    state.startDate = "";
    state.endDate = "";
    state.selectedTag = "";
    state.offset = 0;
    byId("start-date").value = "";
    byId("end-date").value = "";
    byId("tag-filter").value = "";
    loadVideos();
    loadContentSummary();
  });
  byId("previous-page").addEventListener("click", () => { state.offset = Math.max(0, state.offset - PAGE_SIZE); loadVideos(); });
  byId("next-page").addEventListener("click", () => { state.offset += PAGE_SIZE; loadVideos(); });
  byId("summary-hours").addEventListener("change", (event) => {
    state.summaryHours = Number(event.target.value) || 24;
    loadContentSummary();
  });
  byId("summary-refresh").addEventListener("click", refreshContentSummary);
  bindTabKeys();
  byId("sync-all").addEventListener("click", syncAll);
  byId("extract-batch").addEventListener("click", extractBatch);
  byId("add-blogger-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      ref: byId("blogger-ref").value.trim(),
      alias: byId("blogger-alias").value.trim() || null,
      tags: parseTags(byId("blogger-tags").value),
      sync_days: parseInt(byId("blogger-sync-days").value, 10) || 0,
    };
    await mutateBlogger("/api/blogger", { method: "POST", body: JSON.stringify(payload) }, "博主已添加。");
    event.target.reset();
  });
}

async function init() {
  initTheme();
  bindEvents();
  let savedTab = "invest";
  try {
    savedTab = localStorage.getItem("douyin-monitor-tab") || "invest";
  } catch (_error) {
    savedTab = "invest";
  }
  switchTab(savedTab);
  await Promise.all([refreshDashboard(), loadScanStatus()]);
}

document.addEventListener("DOMContentLoaded", init);
