# to-ontology

合成示例不包含真实公司、研报、持仓或个人信息。运行：

```sh
uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
```

在浏览器打开 `examples/demo-ontology/dist/index.html`。图谱是静态结构，不含市场行情；仅供参考，不构成投资建议。

第二套合成示例位于 `examples/demo-energy`；参见 [新增行业的最小步骤](ADD-INDUSTRY.md)。

接入其他知识库的路径、字段和错误处理见 [adapter 契约](ADAPTER.md)；`adapter: investrag` 可复用既有 INVESTRAG 目录与 legacy chain 字段。

从模板创建新的合成本体：

```sh
uv run --with pyyaml python -m ontology.cli init my-ontology --name my-industry --title "行业图谱"
uv run --with pyyaml python -m ontology.cli validate my-ontology
uv run --with pyyaml python -m ontology.cli build my-ontology
```

目标非空时默认拒绝；`--force` 只补充缺失的模板文件，保留已有文件。生成的公司、来源和证据都是开源合成占位内容，需在实际研究中替换和核验。
