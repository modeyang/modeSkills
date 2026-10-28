# 新增行业：最小步骤

从技能目录运行以下命令；示例数据与公司均为虚构，图谱不含行情，仅供参考，不构成投资建议。

1. 复制一个示例，保留原示例：

   ```sh
   cp -R examples/demo-energy /tmp/my-industry
   rm -rf /tmp/my-industry/dist
   ```

2. 编辑 `/tmp/my-industry/ontology.yaml`：设置独立的 `id`、`root`、标题和副标题；按行业声明 `segments`、正交的 `facets` 和 `nodes`。每个节点 ID 必须以 `root.` 开头，格式如 `energy.store.battery`，且在本体内唯一；节点的 `segment` 和 `facets` 必须引用已声明的 ID。不同本体使用不同 root，避免节点串域。
3. 在 `paths` 中指定本体目录内的相对路径（不得使用绝对路径或 `..`）。填写概念卡和 `edges.json`，关系两端须引用已有节点，关系类型可用 `feeds`、`uses`、`processed_into`、`adjacent_to`、`competes_with`、`substitute_for`。按需修改公司卡：每条 exposure 指向已有节点和 facet，区分 `direct` / `adjacent`，填写日期、验证状态及存在的相对证据路径。删除不再适用的示例卡和证据；不要把虚构示例当成真实资料。
4. 校验并构建：

   ```sh
   uv run --with pyyaml python -m ontology.cli validate /tmp/my-industry
   uv run --with pyyaml python -m ontology.cli build /tmp/my-industry
   ```

   修正报错后重试；构建先校验，失败时不会写入新产物。默认输出到配置的 `paths.output/index.html`；也可用 `build /tmp/my-industry --out /tmp/my-industry.html` 指定单独文件。为不同本体使用不同输出路径。

参考 `examples/demo-ontology` 和 `examples/demo-energy` 的完整配置、公司卡和证据。新增或扩展行业只需编辑配置与内容，无需修改生成器。
