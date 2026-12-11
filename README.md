# Collection Agent

A tool-calling agent that answers questions about a Pokémon card collection and TCGplayer card prices, in plain English. The agent loop is hand-written in Python, with no agent framework.

> This product uses TCGplayer data but is not endorsed or certified by TCGplayer.

## What you can ask

- What is my collection worth?
- What are my 10 most valuable cards?
- Which of my cards gained the most this month?
- What am I missing from a set, and what would it cost?
- How has the price of a card changed over the last year?

## How it works

```
question -> model -> asks for a tool -> agent runs it against Postgres -> result back to model
                 \-> final answer -> dollar check -> you
```

- **The model never touches the database.** It can only ask for one of nine tools, and the code runs them. There is no general SQL tool.
- **Tools are read-only**, and the database role the agent uses can only read.
- **The code does the arithmetic.** Totals, changes and rankings come back from the tools already worked out.
- **Which card:** if two cards in a set share a name and the question gives no number, the price tools refuse until it does.
- **Dollar check:** every dollar amount in an answer must match one a tool returned. If not, the model gets one retry, then the answer is withheld.
- **Two ways to run a model:** locally with Ollama, or hosted on Amazon Bedrock.
- **MCP server:** the same tools work in Claude Desktop.
- **Per-user isolation**, ready for a website: each user sees only their own cards, enforced in code and by Postgres row-level security. Website users also get current prices only.

## Evaluation

Questions are scored against answers computed straight from the database with separate SQL.

| 101 questions, 2026-12-10 | Qwen3.5 9B, local | Qwen3 32B, Bedrock |
|---|---|---|
| **Passed** | **85** | **96** |
| Collection value | 16 / 17 | 17 / 17 |
| Card prices | 16 / 16 | 16 / 16 |
| Price history | 8 / 10 | 8 / 10 |
| Biggest movers | 10 / 11 | 11 / 11 |
| Cards owned | 9 / 9 | 8 / 9 |
| Cards missing from a set | 11 / 11 | 10 / 11 |
| Set sizes and release dates | 0 / 5 | 5 / 5 |
| Should ask which card | 6 / 8 | 8 / 8 |
| Card that does not exist | 3 / 4 | 3 / 4 |
| Rewordings of earlier failures | 1 / 3 | 3 / 3 |
| Website mode, should decline history | 5 / 7 | 7 / 7 |
| Median answer time | 10.8 s | 1.4 s |

The local model ran on a laptop with an 8 GB RTX 4070. Scores can move by a question or two between runs. The question set has since grown to 102.

## Known limits

- The dollar check shows that an amount came from a tool, not that it is the right one. A model can still quote a real figure for the wrong thing.
- Counts, percentages and card names are not checked.
- The local model answers set sizes and release dates from memory instead of looking them up, and often gets them wrong.
- When cards with the same name are in different sets, a model sometimes picks one instead of asking which you meant.
- "Low" listing prices are sometimes reported as the lowest the card has been worth.
- The website is not built yet.

## Running it

This needs a PostgreSQL database of cards, prices and holdings that is built by a separate downloader, so it will not run from this repository alone.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env    # then fill it in
.venv\Scripts\python -m collection_agent.cli
```

Create the read-only database role with `collection_agent/sql/create_readonly_role.sql`.

Tests use made-up data. The isolation tests start a throwaway PostgreSQL server, so they need the PostgreSQL binaries installed:

```powershell
.venv\Scripts\python -m pytest
```

The evaluation needs the real database. `--full` runs the whole question set:

```powershell
.venv\Scripts\python -m evals.run --full
```

## Using it from another project

The agent installs as a package, `collection_agent`:

```powershell
pip install git+https://github.com/craigcl2/tcgappraise-agent.git
```

```python
from collection_agent import Scope, ToolContext, run_agent

ctx = ToolContext.open(database_url, scope=Scope.for_user(user_id))
with ctx.session():
    answer = run_agent(ctx, question, model="bedrock:qwen.qwen3-32b")["answer"]
```

The per-user tables are in `collection_agent/sql/app_schema.sql`. Logs, which include questions and answers, go to `AGENT_LOG_DIR` (default `logs/`). Set `AGENT_LOG_CONTENT=0` to log only counts and timings.

## Layout

| Folder | Contents |
|---|---|
| `collection_agent/` | the loop, the dollar check, the Bedrock connector, the command-line chat |
| `collection_agent/tools/` | the tools, and the only code that knows the database layout |
| `collection_agent/sql/` | database roles and the per-user tables |
| `evals/` | questions, ground-truth queries and grading |
| `tests/` | unit and isolation tests |
| `mcp_server.py` | the MCP server |
