# WeChat industry/material article ingest pattern

Use this reference when a WeChat article contains industry-chain research and the user asks to put it into INVESTRAG plus analyze investable materials/companies.

## Trigger

- User sends a `mp.weixin.qq.com/s/...` URL and asks for INVESTRAG入库 / 投资知识库工作流 / industry or material-chain analysis.
- Article is not just news; it contains process details, supply constraints, materials/equipment nodes, representative companies, or 3-6 month verification points.

## Recommended flow

1. **Fast URL-content verification**
   - Open the article and compare title/first paragraphs with the user's requested topic.
   - If mismatch, stop and ask whether to analyze the actual article.

2. **Extract article content**
   - Prefer the WeChat article skill/CLI when available.
   - Reliable fallback: browser console extraction from `#js_content`:
     ```js
     (() => {
       const title = document.querySelector('#activity-name')?.innerText?.trim()
         || document.querySelector('h1')?.innerText?.trim()
         || document.title;
       const author = document.querySelector('#js_name')?.innerText?.trim() || '未知';
       const date = document.querySelector('#publish_time')?.innerText?.trim() || '';
       const paras = [...document.querySelectorAll('#js_content p, #js_content section, #js_content h1, #js_content h2, #js_content h3')]
         .map(e => e.innerText.trim()).filter(Boolean);
       return {title, author, date, text: paras.join('\n\n')};
     })()
     ```

3. **Research split for material-chain articles**
   - Workstream A: process/technology delta versus incumbent process.
   - Workstream B: incremental materials/equipment/chemicals and value-rank ordering.
   - Workstream C: representative companies across A股/台股/海外 and local INVESTRAG prior context.
   - For long work, use subagents in parallel when the user expects a full analysis.

4. **Knowledge writes**
   - Always write raw article under `01_sources/raw/articles/`.
   - Write extracted card under `01_sources/extracted/` with rating and evidence strength.
   - Write source index under `01_sources/source_index/`.
   - If the topic reveals a missing reusable node, create/update a theme card, e.g. `theme_PCB湿法工艺与电镀药水.md` rather than burying it only inside company cards.
   - Update relevant chain cards and company cards with short dated appendices.
   - Create Signal when there is a 3-6 month window, expected-difference, and observable triggers.
   - Save the user-facing report under `~/INVESTMENT/YYYY-MM-DD/<分类>/`.
   - Append `INVESTRAG/log.md`.

5. **Verification**
   - After writing, run a lightweight existence/content check for every promised file.
   - If a script reports a transient post-write error but files were written, do not assume success; perform a second explicit verification pass and report both the write and verification result.

## Analysis template for process/material upgrades

- One-line thesis.
- Process delta: why the new process is needed and where incumbent process fails.
- Incremental material/equipment ranking: `value × scarcity × substitution optionality`.
- Representative companies in tiers:
  - T1 direct incremental bottleneck, high elasticity, high validation risk.
  - T2 broader material upgrade, higher certainty but lower purity.
  - T3 downstream manufacturing/industry validation layer.
- Evidence strength: strong / medium / weak.
- 3-6 month validation signals.
- Trading view: separate “logic is right” from “current price is buyable”; flag crowding/valuation when行情 shows high turnover/high valuation.