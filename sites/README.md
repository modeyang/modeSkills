# sites — 站点画像（site.md）

按 [Kaze Issue #62](https://github.com/jackwener/Kaze/issues/62) 的公共 sites 仓库约定组织：一个域名一个目录，画像文件为 `site.md`。

```text
sites/
└── <domain>/
    └── site.md
```

`site.md` 使用 Kaze 站点画像（site profile）的正文结构，便于与 Kaze / Kite 的本地学习结果直接合并：

- `## Overview` — 站点用途、是否需登录、限制。
- `## Page map` — 关键页面与 URL / hash 路由模式。
- `## How to` — 每个任务的最佳路径（API → 命令 → 点击），先写首选再写兜底。
- `## Endpoints` — 方法、路径、必要参数、返回结构、是否要登录。
- `## Where the data is` — 数据在 JSON / `window.__INITIAL_STATE__` / DOM 的哪里。
- `## Pitfalls` — 踩过的坑与替代做法。

每行以 `(✓ YYYY-MM-DD)` 结尾，表示最近一次被真实运行确认的日期；未经实测的内容要显式标注。画像只写站点级知识，不写用户数据、账户 ID、额度、凭据或一次性令牌。

## 现有画像

| 域名 | 用途 | 来源 |
|---|---|---|
| [tzzb.10jqka.com.cn](tzzb.10jqka.com.cn/site.md) | 同花顺投资账本：账户、持仓、流水、清仓、自选 | Kaze 浏览器实测 + opencli `tzzb` 适配器 |
| [robo.datayes.com](robo.datayes.com/site.md) | 萝卜投研：研报检索、大盘预测、宏观与行业指标库、财务分析 | Kaze 浏览器实测 + OpenCLI `robo` 适配器 |
| [iwencai.com](iwencai.com/site.md) | 同花顺问财：自然语言AI选股、股票诊断、智能搜索、投研库与策略 | Kaze 浏览器实测 + OpenCLI `iwencai` 适配器 |
| [x.com](x.com/site.md) | X / Twitter：时间线流、推文搜索、长文Article、线程对话、发帖与互动 | Kaze 浏览器实测 + OpenCLI / BrowserMCP `twitter` 适配器 |
| [cls.cn](cls.cn/site.md) | 财联社：7x24 电报增量轮询、历史分页回溯、签名算法、盯盘与投研 | Kaze 浏览器实测 + Kaze SSO/缓存接口 |
| [xueqiu.com](xueqiu.com/site.md) | 雪球：跨市场自选与批量行情、分时/K线、F10、热帖与 7x24 快讯 | Kaze 浏览器实测 + 行情/社区中台 JSON 接口 |
