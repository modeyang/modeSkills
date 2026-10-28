# to-ontology

合成示例不包含真实公司、研报、持仓或个人信息。运行：

```sh
uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
```

在浏览器打开 `examples/demo-ontology/dist/index.html`。图谱是静态结构，不含市场行情；仅供参考，不构成投资建议。
