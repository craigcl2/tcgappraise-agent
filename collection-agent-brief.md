# Collection Agent – Project Brief

## Context

- I have a Python daily downloader (private GitHub repo) that pulls TCGplayer Pokémon prices into a staging relational database. It keeps all five TCGplayer price types and the full daily history. A later ETL will reshape this into a final schema once the needs are clearer.
- My collection is tracked in a MasterEmerald checklist workbook (.xlsx). I have an existing tool that estimates the collection's value.
- I also have an ML time-series price prediction model and a Card Lot Appraiser (photo of many cards → list of cards). Neither is in scope here, but `price_trend` may wrap the prediction model later.
- Hardware: ASUS G14, RTX 4070 mobile (8 GB VRAM), running Ollama with 7–8B Q4 models.
- Purpose: a useful tool, and a hands-on project for my agentic-systems learning (tool calling, MCP, local vs frontier models).

## Goal

An agent that answers natural-language questions about my collection and card prices, such as:
- What is my collection worth today, and how has that changed over the last 30 days?
- Which of my cards gained or lost the most this month?
- What is the price history of [card] across price types?
- Which cards in [set] am I missing, and what would they cost?

## Phase 1 – Local agent (build this first)

1. **Tool layer (plain Python functions, read-only)**
   - Start with 5–8 narrow tools, e.g. `search_cards(text)`, `get_card_price(card_id, price_type, date)`, `card_price_history(card_id, days)`, `get_collection_value(date)`, `top_movers(period, n, direction)`, `missing_cards(set)`.
   - No general `run_sql` tool. Small models are unreliable at writing SQL against an unfamiliar schema, so the tools do the hard work and the model only picks a tool and fills in parameters.
   - `search_cards` matters most. It must match messy input (name, set, number, typos) to a canonical card ID. It will be reused by later projects, so make it solid and test it well.
   - Collection data source: read the MasterEmerald workbook directly, or load it into a table first. Decide after looking at the workbook's structure.
2. **Agent loop (written by hand, no framework)**
   - Call Ollama's chat API with tool definitions → run the requested tool → return the result → repeat until the model answers. Cap the number of iterations.
   - Log every tool call and result so failures can be diagnosed.
   - The model is configurable. Compare two or three Ollama models with native tool-calling support (Qwen and Llama 3.1 in the 7–8B range are candidates).
3. **MCP server**
   - Expose the same tool layer as an MCP server so Claude Desktop can use it too. That lets me compare local and frontier answers on the same questions.
4. **Evaluation**
   - 20–30 test questions with known correct answers, computed directly from the database.
   - A script that runs them against each model and reports accuracy, tool-call errors and latency.

## Phase 2 – tcgappraise.com version (later; design Phase 1 so it carries over)

- The same tool layer, scoped to one user's uploaded checklist workbook instead of my collection.
- Isolation: enforce per-user data access in the tool code, never in the prompt.
- Uploaded spreadsheets are untrusted input. A cell could contain text written to steer the model, so keep the tools read-only and narrow.
- Hosting: the site is planned for Cloudflare (static), so the agent needs a backend (e.g. Workers or a small API service) and probably a hosted model rather than the G14.
- Add per-user rate limits and conversation-length caps to control cost.

## Constraints

- Keep keys, my collection inventory and data-source details out of anything that might go to a public repo. Use `.env`, `.gitignore` and config files.
- Read-only access to the price database. The agent never writes to it.
- Don't modify the downloader or its staging schema. Build against them as they are, and keep the tool layer as the single place that knows the schema, so the later ETL only requires changes there.

## First steps for Claude Code

1. Read the downloader repo and the staging schema. Summarize the tables, keys and how a card is identified.
2. Look at the MasterEmerald workbook's structure and propose how to join it to card IDs in the database.
3. Propose the final tool list with signatures, then implement and test `search_cards` before anything else.
