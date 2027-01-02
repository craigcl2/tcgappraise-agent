# Collection Agent – Phase 1 Design

As of 2026-12-12. Based on the project brief, the downloader repo (`tcgplayer-prices`) and the structure of `PokemonTCG_v11.3.xlsm`.

## Goal

A hand-written agent, with no framework, that answers plain-English questions about my collection and card prices through narrow, read-only tools. It runs on a local Qwen model in Ollama or a hosted one on Amazon Bedrock. The same tools are exposed over MCP and power the chat on [tcgappraiser.com](https://tcgappraiser.com).

## What already exists

The downloader keeps everything in the local Postgres 18 database `tcg`, in three schemas.

### `tcgplayer` (raw layer)

- `sets` – `set_id` (TCGplayer groupId), `name`, `abbreviation`, `generation`, `release_date`.
- `cards` – one row per product: `product_id`, `set_id`, `name`, `clean_name`, `number` (e.g. `4/102`), `rarity`, `url`.
- `printings` – Normal, Holofoil, Reverse Holofoil, 1st Edition, and so on.
- `prices` – one row per `(product_id, printing_id, price_date)` with market, low, mid, high and direct low (the five price types). About 39M rows, history back to 2024-02-08.
- `sku_prices` (per-condition prices), `sealed_*` tables, view `current_prices`, and `import_runs` (latest loaded date).

#### Price volatility and confidence

The view `tcgplayer.current_sku_price_confidence` (defined in `sku_schema.sql`) rates how far to trust each latest-day condition price. It is calculated on request from the last 30 days of `sku_prices`; neither the volatility nor the rating is stored, and raw prices are unchanged.

**Volatility** (`volatility`) is the standard deviation of the daily market price divided by its average. 0.033 means about 3%. A steady rise or fall counts too.

| Flag | Raised when |
| --- | --- |
| Out of order | The price is higher than a better condition’s, same card and printing |
| Stale | The market price has not changed, with at least 20 days of data |
| Volatile | Volatility is above 0.10 |
| Sparse | Prices on fewer than 20 of the last 30 days |
| Wide gap | Low price under half or over 1.5 times market, and at least $1 away |

**Confidence** (`confidence`):

- **Low:** two or more flags, or a big inversion (at least 20% and $1 above a better condition).
- **Medium:** one flag, without a big inversion.
- **High:** no flags. This means no check fired, not that the price is verified.

`capped_price` is the market price, limited to the cheapest better condition’s price.

Limits:

- The thresholds are starting points, not tested against actual sales.
- The price data has no sales counts, so thin trading is inferred.
- Only the latest day is rated. Past ratings are not kept, though they could be recalculated from the raw prices.
- The collection totals and the agent’s tools do not use the view.
- Condition prices start on 2026-11-06 and have missing days, including 2026-12-03, 12-05 and 12-06.

On 2026-12-19, about 167,600 prices rated 57% High, 33% Medium and 11% Low.

### `collection` (built by the downloader from the workbook)

- `checklist_cards` – every card listed in the workbook.
- `card_matches` – each card and variant mapped to a `product_id` and `printing_id`, with a confidence rating (manual, high, medium, low, approximate, unmatched).
- `holdings` and `holdings_history` – what I own now and every change by day.
- `valuations` – daily collection totals.
- View `owned_cards` – holdings joined to current prices.
- Separate `dupe_*` tables for the duplicates workbook, and `sealed_holdings`.

### How a card is identified

A card is a `(product_id, printing_id)` pair. The `product_id` is the card within one set, so reprints get different IDs. The `printing_id` is the finish or edition.

## The workbook

`PokemonTCG_v11.3.xlsm` has 312 sheets: about 8 lookup sheets, one tab per set, and templates. Each set tab has Name, Set Name, Number, Type, HP, Stage and Rarity, then one column per variant (1st Edition, Shadowless, Unlimited, Rev Holo and so on). A `1` in a variant column means I own it.

**Decision: read Postgres, not the workbook.** The downloader already parses the workbook and does the matching. The tool layer reads `collection.*` and `tcgplayer.*` only. This also fits Phase 2, where an uploaded workbook would be loaded into the same shape per user.

## Architecture

- `collection_agent/tools/` – the only code that knows the schema. Plain Python functions, read-only. When the later ETL changes the schema, only this layer changes.
- `collection_agent/` – hand-written loop: call the model with the tool definitions, run the tool it asks for, return the result, repeat until it answers. It caps the rounds and logs every call. The model is configurable: Ollama on this machine or Bedrock. The website installs this folder as a package.
- `mcp_server.py` – exposes the same tools to Claude Desktop.
- `evals/` – 137 questions with expected answers computed straight from the database; a script reports accuracy, tool-call errors and speed per model.
- Database access through a read-only Postgres role (`tcg_agent`, `SELECT` on `tcgplayer` and `collection` only), so read-only is enforced by the database, not by code.

## Tools

| Tool | Purpose | On the website |
| --- | --- | --- |
| `search_cards(text, set?, limit?)` | Messy input (name, set, number, typos) to ranked candidate cards with `product_id` | Yes |
| `list_sets(text?, generation?, limit?)` | Find sets, their size and release date, and the newest one | Yes |
| `get_card_price(product_id, printing?, price_type?, date?)` | One card's prices per printing, latest by default | Yes, past dates if the site has past prices |
| `card_price_history(product_id, printing?, days?, price_types?)` | Price over time with first, last, low, high and change | If the site has past prices |
| `get_collection_value(date?, breakdown?)` | Total value, by generation or set if asked, with how many cards I own in each, plus how many cards could not be valued. By set it returns two lists: the 15 worth the most and the 15 with the most cards | Yes, past dates if the site has past prices |
| `collection_value_history(days?, points?)` | Value of today's holdings at past dates, back to 2024-02-08 | If the site has past prices |
| `top_movers(period?, n?, direction?, rank_by?)` | Owned cards that gained or lost the most | If the site has past prices |
| `owned_cards(sort_by?, direction?, limit?, set?)` | My cards ranked by price or total value | Yes |
| `missing_cards(set, limit?, sort_by?)` | Cards in a set not owned, with current price and total cost | Yes |
| `rank_all_cards(direction?, limit?, set?, generation?, rarity?, name?)` | The most or least expensive of all cards, whoever owns them | Yes |
| `count_cards(generation?, rarity?, name?)` | How many cards and sets there are | Yes |
| `explain_term(term)` | What a collecting term means, from a written glossary | Yes |

No general `run_sql` tool. The model only picks a tool and fills in parameters.

### Charts (`show_chart`)

`show_chart(title, labels, values, kind?, unit?)` is a display tool, not a data tool: it looks nothing up. It is offered only when the caller can draw (`run_agent(charts=True)`, which the website uses), so Claude Desktop does not get it. `kind` is `bar` (the default), `line` or `pie`; the numbers and the path are the same for all three. The path for "pie chart of cards per generation" on the website:

```mermaid
sequenceDiagram
    participant B as Browser<br/>index.html
    participant S as Site server<br/>ask()
    participant A as Agent<br/>run_agent()
    participant M as Bedrock<br/>Qwen3 32B
    participant D as PostgreSQL<br/>card data

    B->>S: POST /api/chat
    S->>A: question, charts=True
    A->>M: topic check
    M-->>A: ON
    A->>M: round 1: question + tools
    M-->>A: call count_cards
    A->>D: SQL query
    D-->>A: rows
    A->>M: round 2: + tool result
    M-->>A: call show_chart(kind, title, labels, values)
    Note over A: chart.check: every value must<br/>be one a tool returned
    A->>M: round 3: + "shown"
    M-->>A: text answer
    Note over A: dollar check
    A-->>S: answer + charts
    S-->>B: JSON {answer, charts, ...}
    Note over B: Chart.js draws the pie
```

- The model sends only data, and the page decides how the chart looks. The model never sees the drawn chart.
- `chart.check` also refuses a pie of more than 12 slices, card counts that aren't whole numbers, and a dollar chart titled as a count.
- If `chart.check` rejects a chart, the model gets an error it can act on and may try again, which adds a round.
- The site server and the agent are one process, so that hop is a function call. The browser and Bedrock hops are HTTPS.

## Rules the tools must follow

- Value uses the downloader's rule: count manual, high and medium matches only. Always report how many owned cards were left out.
- Prices are as of the latest successful `import_runs` date; every answer states the date.
- Return small, structured results (cap rows) so small models are not overwhelmed.
- Return clear errors and "did you mean" candidates rather than raising.
- Collection value history is computed, not read from `valuations` (which starts 2026-11-01). Prices are daily back to 2024-02-08, so value at any past date = today's holdings × that day's price. Output states this basis, because the workbook has no acquisition dates.
- `top_movers` and `get_collection_value(date)` use the same method, so they work for any date in the price history.

## `search_cards` design

1. Normalize: case, accents (Poké), punctuation, "&" vs "and", number formats (`4/102`, `004`, `SWSH001`).
2. Parse the query into name, set and number parts where present.
3. Score every distinct card name against the query with `rapidfuzz`, using a copy of the card list held in memory. No database query runs per search.
4. Rank by name similarity, set match, number match and variant words such as "reverse holo". Return the top few, and flag the result as ambiguous when they score about the same.
5. Test with fake fixtures: typos, partial names, wrong set, reprints, promos, ambiguous names.

## Guardrails

Code checks the model's work wherever it can, and prompt rules are the backup. A small model follows instructions most of the time, not every time, so a rule that matters should not depend on it.

### What each question goes through

| Stage | What the code checks | If it fails |
| --- | --- | --- |
| 1. Daily limits (website) | Questions per visitor and per internet address, and the $1 a day budget | The visitor is told to come back tomorrow |
| 2. Topic check (website) | A separate model call labels the question ON or OFF topic | Fixed reply; the agent never sees the question |
| 3. Tool call | Tool name, arguments, whose cards, current prices only, and which card is meant | The tool returns an error the model can act on |
| 4. Dollar check | Every dollar amount in the answer is a known one | One retry, then the answer is withheld |

The topic check and the per-address limit went live on 2026-12-12.

### Not returning wrong information

- **Dollar check (`guard.py`):** each dollar amount in an answer must match one a tool returned, one from earlier in the chat, or one the user typed. Rounding is allowed. Models sometimes answer without looking anything up, or add up numbers badly, and this catches both.
- **Tools do the maths:** totals, rankings, changes and counts come back already worked out.
- **Which card (`choice.py`):** when two cards in a set share a name, the price tools refuse until the user says which. The check reads the user's own words, because a model can add a card number the user never gave.
- **No stand-ins:** a website visitor who asks for a past price gets "not available", not today's price. With no collection uploaded, they are told to upload, not shown $0.
- **Written glossary (`glossary.py`):** collecting terms come from a list. In testing, the model defined "shadowless" wrongly from memory. Example card pictures come from the same list: the page adds them to the answer, not the model.
- **Prompt rules only:** state the price date, mention cards that could not be valued, use the glossary, and say when an answer is general knowledge.

### Retries

Automatic corrections are limited to one, so a confused model cannot loop or run up the bill. Rejected drafts are removed from the chat, so later answers cannot build on them.

| Problem | What happens |
| --- | --- |
| An amount no tool returned | One retry that names the bad amounts, then "I couldn't verify the model's answer" |
| Amounts given with no lookup at all | The same single retry, but it must look something up. Deleting the amounts does not pass. |
| A tool call written as plain text | One retry, then an apology |
| A tool error | The model sees the error. The prompt says to retry once; code does not enforce that. |
| Repeated tool calls | Stopped after 8 rounds |
| The hosted model is down | No retry. The visitor sees an error and the question is not counted. |

### Keeping the website on Pokémon (`topic.py`)

A prompt rule was tried first and answered 5 of 16 off-topic questions. It refused a plain request for a Python script, but wrote one "for my card shop website". So a separate model call now labels each question before the agent runs.

- **The code decides.** The labelling call has no tools and is asked for one word. On OFF, the code sends a fixed reply, so the question cannot talk the agent round.
- **Declined questions are left out of what the model sees,** so they cannot be brought back later.
- **Follow-ups work.** The labeller also sees the chat's last answer, so "the second one" counts as on topic.
- **If the label is unclear or the call fails, the question goes through.** Turning away a real card question is worse than one stray answer, and the prompt rule still applies.
- **Cost:** about 300 tokens and under half a second.

### Test results, 2026-12-12

| Measure | Qwen3 32B, Bedrock | Qwen3.5 9B, local |
| --- | --- | --- |
| Off-topic questions declined | 11 of 12 | 12 of 12 |
| Questions where the dollar check rejected a draft, of 130 | 1 | 9 |
| Answers withheld by the dollar check, of 130 | 0 | 2 |

The one miss asked about a Yu-Gi-Oh card, and the agent replied that it is not a Pokémon card. Run separately on Bedrock, the topic check blocked none of the 118 card questions in the set. Its first version blocked 3, which two added examples fixed, so that figure is partly tuned to these questions.

### What can still go wrong

- The dollar check proves an amount came from a tool, not that it is the right amount for the question.
- Counts, percentages, dates and card names are not checked.
- General Pokémon answers come from the model's memory. One test answer said Charizard evolves from Charmander, skipping Charmeleon.
- The topic check can be wrong either way. It once blocked "who made this site".

## Evaluation

137 questions (130 until January 2027) are scored against answers computed with separate SQL, never through the tools being tested. They cover prices, history, collection value, movers, owned and missing cards, and sets. Others check that the agent asks which card, says "not found", or declines. Each run reports accuracy by group, tool-call errors, dollar-check rejections and speed.

Results on 2026-12-12. Scores move by a few questions between runs.

| Measure | Qwen3 32B, Bedrock | Qwen3.5 9B, local |
| --- | --- | --- |
| Passed, of 130 | 124 | 114 |
| Questions about a collection and prices, of 103 | 98 | 90 |
| Open chat with no collection, of 15 | 15 | 12 |
| Off-topic questions, of 12 | 11 | 12 |
| Median answer time | 1.2 s | 10.4 s |

The local model's weakest group is set sizes and release dates (1 of 5), because it answers from memory instead of looking them up.

## Phase 2 – website version

- Every tool takes a user scope (`user_id`) resolved server-side; isolation is enforced in the tool code, never in the prompt.
- Uploaded workbook contents are untrusted text. Tools stay read-only and narrow, and results are treated as data.
- It runs on a small Python service with a hosted model, with daily limits and a spending cap.

### How it works

1. A visitor opens the site, with no account, and can look up a card's price or ask about Pokémon cards. Neither needs an upload.
2. To ask about their own cards, they upload their checklist workbook (`.xlsx` or `.xlsm`). The service parses it without running macros, matches each card with the downloader's rules, and stores the result under a random visitor ID.
3. The chat runs the website's tools, scoped to that visitor, with a hosted model.

### Parts

| Part | Choice | Why |
| --- | --- | --- |
| Page | Plain HTML served by the same Python service | One thing to deploy, and no second host to keep in step |
| API and ingestion | Python service (FastAPI) behind the Caddy web server | Matching, tools and agent loop are Python; Caddy gets the HTTPS certificate by itself |
| Data | Shared read-only catalog and prices; per-visitor holdings and matches keyed by `user_id` | One copy of prices for everyone |
| Model | Qwen3 32B on Amazon Bedrock | The laptop cannot serve a public site |
| DNS and visit counts | Cloudflare, DNS only, with its cookie-free analytics | Free, and the server keeps its own certificate |

### Security

- **Isolation:** `user_id` is a random number in the visitor's cookie, never something the model supplies. Every per-user query filters on it, and Postgres row-level security adds a second lock. Tests prove user A cannot see user B's data.
- **Untrusted files:** cap file size and row counts, reject zip bombs, and never run macros. Tools return structured fields only, and the page escapes everything it displays, so text in a cell cannot steer the model or the browser.
- **Cost:** daily limits per visitor, a $1 a day chat budget for everyone, a cap on how much of the chat the model sees (the last 6 exchanges) and a cap on tool rounds (8).
- **Answer checking and staying on topic:** see the Guardrails section above.

### Terms and privacy

- **TCGplayer terms:** reviewed by the owner on 2026-12-09. Keep the "not endorsed or certified by TCGplayer" notice and the links to product pages.
- **Privacy:** collections are personal data. A button deletes them straight away, spreadsheet contents stay out of the logs, and a privacy page says what is kept. Example card pictures load from TCGplayer, so it sees the visitor's internet address; the privacy page says so.

### Build order

The website lives in its own public repo, `tcgappraiser.com`, which installs the agent as a package. Each step ends with something that can be tried.

| Step | What gets built | Done when | Status on 2026-12-12 |
| --- | --- | --- | --- |
| 1. Website database | Separate database with the card catalog and newest prices, copied from the local one without changing it | The agent prices a card from the copy | Live |
| 2. Saving uploads | Upload, match and store the user's cards; re-upload replaces them; "delete my data" button | Results come from the database and one user cannot see another's cards | Live |
| 3. Chat | Chat box with example questions and the price date; conversation history kept on the server | A user can ask about an uploaded collection | Live |
| 4. Limits | Open access with no sign-in. A $1 a day spending cap on chat, plus daily limits per visitor on questions (30) and uploads (10) | Strangers cannot run up the bill | Live |
| 5. Go live | Hosting on AWS and a nightly price copy from the laptop | A friend can use it | Live since 2026-12-11 |
| 6. Price lookup and site pages | Card price search without an upload, plus contact and privacy pages | A visitor can price a card straight away | Live |
| 7. Open chat | Questions about any Pokémon card without an upload, the topic check, and a limit of 100 questions a day per internet address | A visitor can ask for the 10 most expensive cards | Live since 2026-12-12 |

Decisions made along the way:

- **Logs:** the website's agent logs hold counts and timings only.
- **Saved chats:** questions and answers are kept for 30 days to find mistakes, under the visitor's random number so that they can delete them. No internet address is saved with them, answers are left out for visitors with a saved collection, and the website's own database accounts cannot read them back.
- **Sign-in:** none for now. A browser cookie identifies each visitor. If abuse appears, add invite codes or a hosted sign-in service.
- **Internet addresses:** the per-address count is saved under a scrambled stand-in, made with a key that is never stored. The address itself is not saved with it.
- **Model credential:** a Bedrock key typed into the server's settings file, readable only by the site's account. A keyless AWS role was the first idea, but Lightsail servers cannot be given one.

### Decisions and cost

- **Audience:** free to users, expected to be tens of people.
- **Consequence:** users pay nothing, so the owner pays for hosting and model usage. Caps are not optional.

* **Version 1 scope:** current prices only, no price history. History was added in January 2027, see below.

#### Scope of version 1

The site uses the most recent import's prices. That is about 43,600 price rows for roughly 30,000 cards, a few tens of MB, so it fits easily on a small server.

| Tool | Example question |
| --- | --- |
| `missing_cards` | How much to finish Hidden Fates? |
| `owned_cards` | What are my top 10 cards by price? |
| `get_collection_value` | What is my collection worth? (today only) |
| `get_card_price` | How much is Base Set Charizard? (current price only) |
| `search_cards`, `list_sets` | Find a card or set |

Open chat adds three more: `rank_all_cards` (What are the 10 most expensive Pokémon cards?), `count_cards` (How many Pokémon cards are there?) and `explain_term` (What does shadowless mean?).

#### Past prices on the website

The website decides, when it makes a visitor's scope: `Scope.for_user(user_id, history=True)` once past prices are in its database. The visitor then also gets `card_price_history`, `collection_value_history` and `top_movers`, and past dates in `get_card_price` and `get_collection_value`. The topic check and the public rules apply either way.

**Charting a history:** when the page can draw charts, each history lookup comes back with a `chart_id`. The model passes that to `show_chart` as `history`, and the code draws every point with a title made from the lookup. It works for lookups from earlier in the chat too. If the question asks for bars the code draws bars, because the model tends to pass `line` anyway.

**Market prices only:** `card_price_history` can also return listing prices, and the model used to report the highest one as the card's highest price. The code now leaves them out unless the question mentions listings, sellers or asking prices.

**Without `history=True`, current prices only is enforced in the agent, not the website** (built 2026-12-10). It is off for my own collection. With it on, the three history tools are not offered and are refused if asked for, the past-date option on `get_card_price` and `get_collection_value` is removed and refused, and the model is told that past prices are not available.

**Remaining risk with current prices only:** the model could still present today's price as a past one, or describe a trend from memory without a dollar figure. The dollar check would catch neither, so the page shows the price date itself.

`owned_cards(sort_by, direction, limit, set?)` was the one tool added for version 1. It reads a user's holdings with current prices and sorts them by price or total value (price × quantity), highest or lowest first, optionally within one set. One parameterized tool covers top 10, top 5, bottom 10 and the cheapest card in a set, so no tool is needed per question. `get_card_price` and `missing_cards` cannot do this: the first prices one card at a time, and the second lists cards the user does not own.

#### Daily data feed

The downloader runs on the laptop at 5:00 AM. At 6:00 AM a Windows scheduled task copies the card catalog and the newest day's prices to the server through an encrypted SSH tunnel, adding to the days already there. It can wake the laptop and does not need anyone signed in. The copy is one-way, and the site never connects to the local database.

#### Sets with a companion subset

TCGplayer lists Hidden Fates as two sets: Hidden Fates (78 cards) and Hidden Fates: Shiny Vault (94 cards). Seven sets have a companion like this. "How much to finish Hidden Fates" should count both by default and show each part separately. This is not built: the answer covers only the main set.

#### Hosting

The site runs on one small AWS Lightsail server (2 GB, Ubuntu 24.04) that holds the website, its PostgreSQL database and Caddy. At tens of users, that is simpler and cheaper than Lambda and RDS.

The database accepts connections only from the server itself. The server makes a daily copy of visitors' saved cards and chats, and Lightsail snapshots are on. tcgappraise.com redirects to tcgappraiser.com.

Estimated cost at 10 visitors a day, 5 questions each: about $14 a month ($12 server, under $2 model). The model price comes from third-party listings and has not been checked against a real AWS bill.

#### Keeping the bill small

- Model usage is the variable cost. An open-chat question uses 5,000 to 7,000 tokens, roughly $0.001, so $1 covers about 1,000 questions.
- Each visitor gets 30 questions a day. With open chat, each internet address gets 100.
- A $1 a day limit for everyone switches chat off until the next day. Price search and uploads keep working. An AWS budget alert emails as a second check.
- Standardize on Qwen (decided 2026-12-09): Qwen3.5 9B locally, and on the website a hosted Qwen model that passes the same evaluation set.

## Constraints

- Keys, collection data and data-source details stay out of any public repo (`.env`, `.gitignore`, fixtures use fake data).
- The agent never writes to the database. The downloader and its staging schema are not modified.

## Open items

1. Glossary, "hyper rare": add that collectors also used the name for the older rainbow rares, and mention the "Mega Hyper Rare" rarity (from 2025).
2. Glossary, "ex, EX, GX, V": add Mega ex cards (from 2025).
3. Replace the Bedrock key before it expires, around December 2027.
4. Count companion subsets, such as Hidden Fates: Shiny Vault, with their main set.
5. Whole-set cost: `missing_cards` returns two totals, one for the whole set and one for the cards listed (50 at most), and the model sometimes seems to give the second as the set's cost. In one check, 1 of 5 answers for Jungle said $1,141.65 instead of $1,147.89. When the user owns none of the set, return only the whole-set total; otherwise label the smaller one more clearly. Test by asking many times.
6. Stop charts showing when nobody asked for one. qwen3-32b sometimes calls `show_chart` for questions such as "how many cards per generation", despite the rule to chart only when asked. The chart's numbers are right, but the text answer then tends to give fewer of them. Options: offer `show_chart` only when the question asks for a chart, graph or plot, or drop a chart the question didn't ask for. Test by asking many times.
