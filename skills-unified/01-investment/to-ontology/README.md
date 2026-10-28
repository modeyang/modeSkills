# to-ontology

合成示例不包含真实公司、研报、持仓或个人信息。运行：

```sh
uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
```

在浏览器打开 `examples/demo-ontology/dist/index.html`。图谱是静态结构，不含市场行情；仅供参考，不构成投资建议。

第二套合成示例位于 `examples/demo-energy`；参见 [新增行业的最小步骤](ADD-INDUSTRY.md)。

接入其他知识库的路径、字段和错误处理见 [通用 adapter 契约](ADAPTER.md)。
