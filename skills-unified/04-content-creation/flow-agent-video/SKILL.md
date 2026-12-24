---
name: flow-agent-video
description: "用 ego-browser 在 Google Flow（flow.google.com）把分镜做成多镜头成片。用户要 Flow 视频、多镜头成片、自媒体视频生成、分镜生成视频、Flow 智能体或深度思考时使用。标准模式只列分镜或单镜头；完整成片必须在智能体设置切到深度思考。预览视觉参考图不花 credits，点「生成完整视频」才花钱，且须用户当次明确同意。能力是否可用问 aigc-doctor；本技能只跑网页流程。不要用非官方 gflow-cli。"
---

# Flow 多镜头成片

Google Flow 没有官方 API/CLI/MCP。`aigc-doctor` 把通道标成 `manual_web_only`。本技能用已登录的 ego-browser 走网页。每次开浏览器前先跑 `ego-browser skill`，只使用它打印的 TaskSpace/Page API。

## 何时停

- 用户没点名 Flow，或点名了别的视频通道：不要把任务改到 Flow。
- `aigc-doctor` 的 `channels.google-flow.blockers` 含 `unofficial_gflow_cli_risk`：忽略 `gflow-cli`，仍只走网页。
- 页面不是已登录、地区不可用、或套餐不是 Ultra：停下并说明，不要代登录、不要读凭据。
- 用户没有**当次明确同意**「生成完整视频」：停在预览。失败、超时、不满意都不要自行重试或重新生成。

## 流程

### 1. 体检

```bash
aigc-doctor --json
```

完成标准：`channels.google-flow.status` 为 `manual_web_only`，`details.url` 为 `https://flow.google.com`，`details.ego_browser_available` 为 true。doctor 不查 Ultra、地区、登录态，那三项在下一步页面上确认。

### 2. 打开 Flow

一个目标一个 space。页面内容在 shadow DOM 里，`snapshot()` 经常是空的，用下面的读法。

```bash
ego-browser nodejs <<'EOF'
const task = await createTaskSpace("flow-agent-video");
const page = task.page("p1");
await page.goto("https://flow.google.com");
const text = await page.evaluate(() => {
  const parts = [];
  const walk = (node) => {
    if (!node) return;
    if (node.nodeType === 3) {
      const t = node.textContent.trim();
      if (t) parts.push(t);
      return;
    }
    if (node.shadowRoot) walk(node.shadowRoot);
    for (const child of node.childNodes) walk(child);
  };
  walk(document.documentElement);
  return parts.join("\n");
});
console.log(text.slice(0, 4000));
EOF
```

完成标准：文本里能同时确认已登录、地区可打开 Flow、套餐为 Ultra。引导层显示「1/5」时，先按技术坑点掉「跳过」，再做别的点击。

### 3. 列分镜

标准模式只负责分镜列表或单镜头。把用户文案填进 `contenteditable`（见技术坑），不要在这一步点「生成完整视频」。

完成标准：页面列出分镜，且尚未进入完整视频生成。

### 4. 切到深度思考

在「智能体设置」切到「深度思考」。找不到这两个原文就停，不要猜别的开关。

完成标准：页面状态显示深度思考，而不是标准模式。

### 5. 答问卷并提交

深度思考会弹出互动问卷（实测一例是 3 题：视觉风格、猫外形、光线音乐；题数和题目随文案变）。用 shadow 文本读出全部题目，按用户原话作答；原话盖不住的题先问用户。答完点「提交」。

完成标准：问卷关闭，进入「预览视觉参考图」，不是完整视频。

### 6. 预览

「预览视觉参考图」为 0 credits。把预览描述或截图交给用户。只有用户明确同意后，才点「生成完整视频」。

完成标准：用户同意之前，页面停在预览。

### 7. 下载

成片出现后从 `<video>.src` 取签名 CDN 地址，在本机 curl。地址会过期，不要写进仓库或记忆。

```bash
ego-browser nodejs <<'EOF'
const task = await useTaskSpace("flow-agent-video");
const page = task.page("p1");
const src = await page.evaluate(() => {
  const urls = [];
  const walk = (node) => {
    if (!node) return;
    if (node.tagName === "VIDEO" && node.src) urls.push(node.src);
    if (node.shadowRoot) walk(node.shadowRoot);
    for (const child of node.children || []) walk(child);
  };
  walk(document.documentElement);
  return urls;
});
console.log(JSON.stringify(src));
EOF
```

```bash
curl -L --fail -C - --connect-timeout 30 --max-time 1800 \
  -o "$HOME/Downloads/flow-agent-video.mp4" "$SIGNED_URL"
```

CDN 会限速。中断后用同一命令再跑，`-C -` 续传。不要回到页面重新生成。

完成标准：文件非空落盘。

### 8. 验尸后交付

```bash
media-verify --modality video --channel google-flow \
  --cost-tier subscription --require-audio \
  "$HOME/Downloads/flow-agent-video.mp4"
```

完成标准：退出码 0。把本地路径交给用户。公开链接只在用户要求时走已有分享方式，本技能不上传。

实测参照（不是每条成片的规格合同）：24 秒、1280×720、H264+AAC、约 7.3MB；项目 `f43092ae-3dac-4beb-8e2c-84fe569d4ac1`。

## 技术坑

1. Angular 内容在 shadow DOM。`page.snapshot()` 抓不到时，用 `page.evaluate` 递归 `shadowRoot` 读文本，不要改用 Playwright。
2. 引导弹窗（1/5）会挡住点击。先点「跳过」。
3. `contenteditable` 必须 `focus()` 后用 `page.keyboard.type()`。`document.execCommand` 只改 DOM，不进 Angular 状态。
4. `page.click` 被 overlay 拦住时，在 `evaluate` 里找到文本节点的父级 `button`（没有就用元素自身）并调用 DOM `.click()`，绕过命中测试。

```bash
ego-browser nodejs <<'EOF'
const task = await useTaskSpace("flow-agent-video");
const page = task.page("p1");
await page.evaluate((label) => {
  let hit = null;
  const walk = (node) => {
    if (!node || hit) return;
    if (node.nodeType === 1) {
      const own = [...node.childNodes]
        .filter((n) => n.nodeType === 3)
        .map((n) => n.textContent.trim())
        .join("");
      if (own === label) hit = node;
      if (node.shadowRoot) walk(node.shadowRoot);
      for (const child of node.children) walk(child);
    }
  };
  walk(document.documentElement);
  const btn = hit?.closest?.("button") || hit;
  if (!btn) throw new Error("missing " + label);
  btn.click();
}, "跳过");
EOF
```

输入框同样先在页面里 `focus()`，再在 Node 侧 `await page.keyboard.type(text)`。

5. 下载走 `<video>.src` 的签名 URL 加 `curl -L --fail -C -` 和长 `--max-time`。不要依赖浏览器下载事件，不要重新生成来「刷新」地址；地址失效就停下来问用户。

## 和 aigc-doctor 的分工

`aigc-doctor`（`agent_tech/scripts/aigc_toolkit/doctor.py` 的 `evaluate_google_flow`）只做零费用探测：无官方 CLI/API、是否装了有风险的 `gflow-cli`、本机有没有 ego-browser。它不打开 Flow，不花 credits。

本技能只在探测通过后执行网页流程。产物是否真的是视频，用 `media-verify` 看文件，不看页面文案。设计约束见 `agent_tech/Wiki/projects/local-aigc-toolkit/design.md`：Flow 保持 `web_manual`，不造 API 网关，不把这条通道写进自动路由。
