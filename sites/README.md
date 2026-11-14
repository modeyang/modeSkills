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