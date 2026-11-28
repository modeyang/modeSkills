# Kimi-k2.6 / Volcengine Vision OCR for INVESTRAG Assets

Use this when replacing `mmx vision describe` for investment image OCR, especially images under `~/INVESTRAG/01_sources/raw/assets/`.

## Verified pattern

Configure Hermes auxiliary vision to the same provider/model used by the main session, but disable thinking for OCR:

```bash
hermes config set auxiliary.vision.provider volcengine-coding-plan
hermes config set auxiliary.vision.model kimi-k2.6
hermes config set auxiliary.vision.timeout 90
hermes config set auxiliary.vision.extra_body '{"thinking":{"type":"disabled"}}'
```

Then run OCR in a fresh Hermes subprocess so the vision tool reads the updated config:

```bash
hermes chat -q "使用 vision_analyze 工具分析本地图片 /ABS/PATH/image.jpeg。只处理这一张。请输出：1 原文OCR；2 公司/股票代码/产业环节；3 投资含义；4 不确定项。不要长篇推理。" --toolsets vision -Q > /ABS/PATH/output.md
```

## Important pitfall

If `auxiliary.vision.provider=auto` routes to a provider/model that does not know `kimi-k2.6`, `vision_analyze` can fail with:

```text
Error code: 400 - {'error': {'code': '1211', 'message': 'Unknown Model, please check the model code.'}}
```

Do not conclude that Kimi vision is unavailable. Verify with a fresh Hermes subprocess after setting `auxiliary.vision.provider=volcengine-coding-plan`, `model=kimi-k2.6`, and disabling thinking.

## Why disable thinking

For OCR, reasoning tokens can consume the whole completion budget and return empty `message.content` with `finish_reason=length`. Add:

```json
{"thinking":{"type":"disabled"}}
```

or otherwise request low/no reasoning for the vision call.

## Batch workflow recommendation

Avoid one large multi-image prompt. Use single-image jobs:

1. Scan image assets.
2. For each new image, run one `hermes chat -q ... --toolsets vision -Q` subprocess.
3. Save one Markdown file per image immediately.
4. Merge Markdown files after all single-image outputs exist.
5. Fallback to system OCR or `mmx vision describe` only for failed images.

This avoids long-context/multi-image timeouts and preserves partial progress.

## Output location convention

For user-facing investment OCR reports, save under:

```text
~/INVESTMENT/YYYY-MM-DD/OCR/
```

Example outputs from the verified test:

```text
~/INVESTMENT/2026-06-09/OCR/rubin1_kimi_vision_ocr.md
~/INVESTMENT/2026-06-09/OCR/rubin2_kimi_vision_ocr.md
~/INVESTMENT/2026-06-09/OCR/光模块上游材料设备_kimi_vision_ocr.md
~/INVESTMENT/2026-06-09/OCR/kimi_vision_ocr_test.md
```

## Prompt template

```text
使用 vision_analyze 工具分析本地图片 {image_path}。只处理这一张。请输出：
1 原文OCR；
2 公司/股票代码/产业环节；
3 投资含义；
4 不确定项。
不要长篇推理。
```

For investment images, preserve uncertain text rather than silently correcting it. Put suspected OCR uncertainty under “不确定项”.
