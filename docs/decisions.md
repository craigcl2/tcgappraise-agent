# Decisions

What was decided, when and why, newest first. The pull request has the details. How the agent works now is in [design.md](design.md).

- **2026-12-30 – Price history charts are not built yet.** TCGplayer's terms allow them and the server has room. The website still has only the newest day's prices, so the full history would have to be copied there first. (no code)
- **2026-12-30 – "Chart" on its own means bars.** Lines and pies are drawn when asked for. (PR 6)
- **2026-12-30 – Pies stop at 12 slices.** More colors than that are hard to tell apart, so bigger breakdowns are drawn as bars. (PR 6)
- **2026-12-30 – A breakdown by set returns two lists: the sets worth the most and the sets with the most cards.** A setting to choose between them was tried, but the model didn't use it reliably. (PR 6)
- **2026-12-25 – Charts nobody asked for are left as an open item.** Their numbers are right; two possible fixes are in the design doc. (PR 5)
- **2026-12-25 – Code removes "the chart is above" from answers.** A prompt rule didn't stop the model from saying it. (PR 4)
- **2026-12-25 – Every value in a chart must be a number a tool returned.** The model can't chart figures it made up. (PR 3)
- **2026-12-12 – A separate, small model call decides whether a visitor's question is on topic.** Off-topic questions never reach the agent. (commit "Answer questions about any card, with a topic check")
- **2026-12-10 – The agent is an installable package.** The website can then depend on it. (commit "Package the agent as collection_agent")
- **2026-12-10 – Website visitors get current prices only.** (commit "Add Bedrock backend, current-prices-only mode and a 100-question eval")
- **2026-12-09 – Standardize on Qwen**, locally and on the website. (design doc)
