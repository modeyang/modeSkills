# 验收参考：覆盖清单、失败模式与检查命令

本文件是「本体算不算做完」的定义，配合 [ACCEPTANCE.md](../ACCEPTANCE.md) 的逐 ticket 证据使用。

## 覆盖清单（`coverage --json`）

```sh
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
```

| 字段 | 含义 | 出现时怎么办 |
| --- | --- | --- |
| `unmappedNodes` | 没有任何公司 exposure 指向的节点 | 补公司映射，或明确记为本轮缺口 |
| `unresolved` | 边或 exposure 引用了不存在的节点 | 改 ID 或补节点声明 |
| `staleAssignments` | legacy `chain_nodes`/`chain_adjacent` 里多出的节点 | 双写对账后删除或用 exposure 表达 |
| `missingAssignments` | exposure 有、legacy 字段没跟上的节点 | 补齐 legacy 字段或完成迁移 |
| `invalidEvidence` | 证据路径不存在、越界或为绝对路径 | 恢复文件或改路径，别删证据 |
| `unmigratedCards` | 只有 legacy 字段、没有 exposure 的公司卡 | 只读可用；迁移后从清单消失 |
| `unquantifiedExposures` | 直接业务未填写 `revenue_exposure_pct` | 补有证据的占比区间；仍未知就保留为缺口，不填 0 |
| `errors` | 配置、节点、边、exposure 校验错误 | 先修错误再构建 |

退出码：`0` 无错误，`1` 有校验错误（清单照常输出），`2` 使用或内部错误。`validate` 同语义；`build` 先校验，失败不写产物。

## 常见失败模式

| 失败模式 | 症状 | 根因 | 修法 |
| --- | --- | --- | --- |
| 陈旧快照 | 图谱里公司映射比知识库旧 | 读了旧的生成产物而非源卡片 | 从 `companies/`/`edges.json` 重新 `build`，不要手改 HTML |
| 缺公司来源配置 | 新公司没出现在图上 | `paths.companies` 指错或被静默跳过 | `validate` 先跑；路径必须存在且在本体目录内 |
| 未知节点前缀 | 节点被静默丢弃 | ID 不以配置 `root.` 开头 | 按 `root.segment.node` 改名，`validate` 会点名 |
| 双写冲突 | 同一公司 direct/adjacent 与 legacy 字段不一致 | 迁移期两边各改一半 | 以 exposure 为准补齐 legacy，或删 legacy 字段 |
| 越界证据 | 构建报错，点名公司卡与路径 | 证据链接指向本体目录外 | 把证据移进本体目录并用相对路径 |
| 看起来成功但缺映射 | `build` 成功却没有公司 | 把 `build` 当验收 | 以 `coverage` 的 `unmappedNodes` 为准 |
| 拿结构当结论 | 用 `feeds` 推导涨价传导 | 拓扑被当成因果 | 回到 [method.md](method.md) 第 7 节，逐条标 `confidence` 并补证据 |

## 交付前检查

```sh
cd skills-unified/01-investment/to-ontology

# 1. 单元与 CLI 测试（含 fixture 级 adapter、init、覆盖回归）
uv run --with pyyaml python -m unittest discover -s tests -v

# 2. 两套示例：校验 + 构建 + 覆盖
for demo in examples/demo-ontology examples/demo-energy; do
  uv run --with pyyaml python -m ontology.cli validate "$demo"
  uv run --with pyyaml python -m ontology.cli build "$demo"
  uv run --with pyyaml python -m ontology.cli coverage "$demo" --json
done

# 3. 产物安全检查（无外部资源、无绝对路径）
# 路径前缀写成字符集形式，免得本文件被自己的检查命中
grep -nE '<script[^>]+src=|<link[^>]+href=|https?://|/Us[e]rs/|/ho[m]e/|/tm[p]/' examples/*/dist/index.html

# 4. 发布包自检（文档齐全、产物干净、示例可构建）
python3 scripts/acceptance.py

# 5. 仓库控制平面（在仓库根目录）
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check

# 6. 提交前空白与范围
git diff --check
```

以上命令全部通过，才算本轮本体工作完成；`coverage` 里的缺口可以存在，但必须被显式记录，不得用「图谱看起来完整」代替。
