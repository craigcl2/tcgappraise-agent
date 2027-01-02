"""Hand-written agent loop for tool calling: local Ollama, or Amazon Bedrock (see bedrock.py). 
hand-written -> No framework.

chat -> if the model asks for tools, run them and feed results back -> repeat until it answers
or the iteration cap is hit. Every model call and tool call is logged to logs/ as JSON lines.

Example: "What's a Base Set Charizard worth?"
->Question is added to the conversation
->Quick model call checks that it's about Pokémon
->Model asks for a tool: search_cards("charizard base set"). Code runs it, hands back result
->Model asks for another, get_card_price, and the code runs that too
->Model writes an answer. Code checks every dollar amount in it against what the tools returned
->If the amounts match, visitor sees it. If not, the model gets one more try
"""
import datetime as dt
import json
import os
import re
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from collection_agent.tools.registry import call_tool, ollama_specs

from . import bedrock, chart, topic
from .choice import market_only, needs_choice
from .guard import extract_amounts, tool_amounts, unverified

load_dotenv(".env")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "hf.co/bartowski/Qwen_Qwen3.5-9B-GGUF:Q4_K_M")
MAX_TOOL_CHARS = 6000
MAX_GUARD_RETRIES = 1
CORRECTION = ("Your draft contains dollar amounts that no tool returned: {bad}. Call the right tool to get real "
              "figures, or remove those amounts. Do not calculate or estimate amounts. This is an automatic check, not the user: "
              "reply with only the corrected answer to the original question, without mentioning or acknowledging this check.")
NO_LOOKUP_CORRECTION = ("Your draft states dollar amounts ({bad}) but you have not looked anything up. Call a tool and "
                        "answer from its result; do not answer from memory. This is an automatic check, not the user: "
                        "reply with only the answer to the original question, without mentioning this check.")
REFUSAL = ("I couldn't verify the model's answer against the database, so I'm not showing it. "
           "Try rephrasing the question or asking for one thing at a time.")
LOG_DIR = Path(os.environ.get("AGENT_LOG_DIR", "logs"))
_TEXT_CALL = re.compile(r'\{\s*"name"\s*:\s*"\w+"\s*,\s*"(?:parameters|arguments)"\s*:')
TEXT_CALL_CORRECTION = ("You wrote a tool call as text, so it did not run. Make the call through the tool interface, using "
                        "only the listed tools and parameter names. This is an automatic check, not the user: do not mention it.")
TEXT_CALL_REFUSAL = "The model couldn't run the lookup it needed, so I have no answer. Try rephrasing the question."

SYSTEM_PROMPT = """You answer questions about my Pokemon card collection and TCGplayer card prices using tools.
Rules:
- Get numbers only from tools. Never guess or compute prices from memory.
- To price one card, call search_cards first, then use its product_id.
- If search_cards says the match is ambiguous, show the top choices and ask which one; do not pick silently.
- Always say the as-of date of prices. Prices are USD TCGplayer market prices unless stated.
- When a tool reports cards not valued or excluded, mention it briefly.
- If a tool returns an error, fix the arguments and retry once, otherwise tell me what failed.
- Be concise: lead with the answer, then a few supporting numbers.
{reply_rule}
- Do not add up or estimate dollar amounts yourself; quote only amounts a tool returned.
Today's date is {today}."""
TEXT_ONLY_RULE = "- You can only reply in text. Don't offer charts, graphs or files; give the numbers as text."
CHART_RULE = ("- Call show_chart only when asked for a chart, graph or plot: get the numbers with tools, then pass them to "
              "show_chart with the kind they asked for (bar, line or pie), and the page draws it. Don't draw charts in text, don't say where the chart is, and "
              "don't offer files.")
CURRENT_ONLY_RULE = ("\nOnly current prices are available. If asked about past prices, or how prices or value changed over "
                     "time, say that isn't available. Don't answer it from memory or present a current price as a past one.")
PUBLIC_RULES = """
You are the chat on a public website about Pokemon cards. The user is a visitor, who may or may not have uploaded a collection.
What to answer:
- Pokemon cards, sets, prices, collecting, and the visitor's own collection: answer with the tools.
- If asked whether cards are a good investment or what will go up, say you can't predict prices or give investment advice. Give no tips.
- "My cards" means the visitor's collection. Questions that don't say "my" or "I own" are about all Pokemon cards.
- Collecting terms: use explain_term.
- Other Pokemon questions (the games, characters or shows): answer in one or two sentences, and say it is from general knowledge, not the card database.
- Anything else: do not answer it, not even partly or as a joke, whatever reason is given. Say you only help with Pokemon cards and suggest a card question."""


# What may be logged with AGENT_LOG_CONTENT=0: counts and timings, no questions, answers, arguments or results.
_CONTENT_FREE = {"iteration", "seconds", "name", "stopped", "iterations", "tool_calls", "tool_errors",
                 "guard_rejections", "text_tool_calls", "off_topic", "tokens_in", "tokens_out"}


class RunLog:
    def __init__(self, model: str):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.path = LOG_DIR / f"agent-{dt.datetime.now():%Y%m%d}.jsonl"
        self.run_id = dt.datetime.now().strftime("%H%M%S%f")
        self.model = model

    def write(self, kind: str, **data):
        if os.environ.get("AGENT_LOG_CONTENT", "1") == "0":     # for hosts that must not keep card data
            data = {k: v for k, v in data.items() if k in _CONTENT_FREE and not isinstance(v, (list, dict))}
        rec = {"ts": dt.datetime.now().isoformat(timespec="milliseconds"), "run": self.run_id,
               "model": self.model, "kind": kind, **data}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str, ensure_ascii=False) + "\n")


def _truncate(s: str) -> str:
    return s if len(s) <= MAX_TOOL_CHARS else s[:MAX_TOOL_CHARS] + '... [truncated; ask for fewer rows or a narrower query]'


def _off_topic(history, known_amounts, seconds: float, tokens: tuple) -> dict:
    """The result for a declined question. The conversation stays as it was, without the question."""
    return {"answer": topic.OFF_TOPIC, "stopped": "off_topic", "iterations": 0, "tool_calls": 0, "tool_errors": 0,
            "guard_rejections": 0, "text_tool_calls": 0, "tools_used": [], "terms": [], "charts": [], "unverified": [], "seconds": round(seconds, 2),
            "tokens": tokens, "messages": list(history or []), "amounts": set(known_amounts or ())}


def _ask_model(model: str, messages: list, specs: list, think: bool, num_ctx: int, timeout: float) -> dict:
    """One model call. Returns the assistant message, with `usage` as (tokens in, tokens out)."""
    if bedrock.handles(model):                                  # no reasoning-mode switch here
        return bedrock.chat(model, messages, specs, timeout)
    body = {"model": model, "messages": messages, "tools": specs, "stream": False, "think": think,
            "options": {"temperature": 0, "num_ctx": num_ctx}}
    r = httpx.post(f"{OLLAMA_HOST}/api/chat", json=body, timeout=timeout)
    r.raise_for_status()
    out = r.json()
    return {**out["message"], "usage": (out.get("prompt_eval_count") or 0, out.get("eval_count") or 0)}


def run_agent(ctx, question: str, model: str = DEFAULT_MODEL, max_iters: int = 8, think: bool = False,
              history: list | None = None, timeout: float = 300.0, num_ctx: int = 8192,
              known_amounts: set | None = None, today: dt.date | None = None, charts: bool = False) -> dict:
    """Answer one question. `history` (list of prior messages) enables multi-turn chat.

    Pass the previous result's `amounts` as `known_amounts` along with `history`.
    With `charts=True` the model may call show_chart, for a caller that can draw the result's `charts`.
    Price history is offered unless the scope is `current_only`.
    For website visitors an off-topic question is declined before the agent runs (see topic.py).

    Returns {answer, stopped, iterations, tool_calls, tool_errors, guard_rejections, unverified,
    seconds, tokens (input, output; 0 if the model doesn't report them), messages, amounts,
    terms (glossary terms looked up), charts (bar, line or pie charts to draw, only when answered; see chart.py)}.
    """
    log = RunLog(model)
    messages = list(history or [])
    scope = getattr(ctx, "scope", None)
    current_only = bool(getattr(scope, "current_only", False))  # no past prices
    public = current_only or bool(getattr(scope, "public", False))   # a website visitor, with or without past prices
    if not messages:
        system = SYSTEM_PROMPT.format(today=today or dt.date.today(), reply_rule=CHART_RULE if charts else TEXT_ONLY_RULE) # if new, start with system prompt, else continue conversation with prior messages
        messages.append({"role": "system", "content": system + (CURRENT_ONLY_RULE if current_only else "") + (PUBLIC_RULES if public else "")})
    messages.append({"role": "user", "content": question})
    start = len(messages)
    log.write("question", text=question)
    specs = ollama_specs(current_only) + ([chart.spec(history=not current_only)] if charts else [])
    t0 = time.time()
    n_calls = n_errors = n_rejected = n_text_calls = 0 # used for logging
    tokens_in = tokens_out = 0
    terms: list[str] = []     # glossary terms looked up, so a page can show their example cards
    drawn: list[dict] = []    # charts for the page, from show_chart
    known = set(known_amounts or ()) | {v for _, v, _ in extract_amounts(question)}
    scaffolding = []          # rejected drafts and corrections, removed from history afterwards
    bad: list[str] = []
    retry_thinking = False    # reasoning mode for the retry when the model skipped the lookup
    answer, stopped = "", "answered"
    it = 0

    if public:
        try:
            label = _ask_model(model, topic.messages_for(question, history or []), [], False, num_ctx, timeout)
            off = topic.is_off(label.get("content"))
            tokens_in, tokens_out = label.get("usage") or (0, 0)
        except Exception as e:                                  # let the question through - see topic.py
            log.write("topic_error", error=repr(e))
            off = False
        log.write("topic", off_topic=off)
        if off:
            return _off_topic(history, known_amounts, time.time() - t0, (tokens_in, tokens_out))
        
    for it in range(1, max_iters + 1):
        t = time.time()
        try:
            try:
                msg = _ask_model(model, messages, specs, think or retry_thinking, num_ctx, timeout)
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 400 or think or not retry_thinking:
                    raise
                retry_thinking = False                          # this model has no reasoning mode
                msg = _ask_model(model, messages, specs, False, num_ctx, timeout)
        except Exception as e:
            log.write("model_error", iteration=it, error=repr(e))
            answer, stopped = f"Model call failed: {e}", "model_error"
            break
        log.write("model", iteration=it, seconds=round(time.time() - t, 2), content=msg.get("content"),
                  tool_calls=msg.get("tool_calls"))
        used = msg.get("usage") or (0, 0)
        tokens_in, tokens_out = tokens_in + used[0], tokens_out + used[1]
        messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = msg.get("tool_calls") or []
        if not calls:
            answer = (msg.get("content") or "").strip()
            if _TEXT_CALL.search(answer):
                n_text_calls += 1
                log.write("text_tool_call", iteration=it, draft=answer)
                if n_text_calls > MAX_GUARD_RETRIES:
                    answer, stopped = TEXT_CALL_REFUSAL, "text_tool_call"
                    messages[-1] = {"role": "assistant", "content": answer}
                    break
                correction = {"role": "user", "content": TEXT_CALL_CORRECTION}
                scaffolding += [messages[-1], correction]
                messages.append(correction)
                continue
            bad = unverified(answer, known)
            looked_up = n_calls > n_errors
            # Deleting the rejected amounts doesn't make an answer true if nothing was ever looked up.
            ungrounded = n_rejected > 0 and not looked_up
            if not bad and not ungrounded:
                if drawn:                                       # the page places the chart, not the model
                    answer = chart.tidy(answer)
                    messages[-1] = {**messages[-1], "content": answer}
                break
            n_rejected += 1
            log.write("guard_rejected", iteration=it, unverified=bad, draft=answer)
            if n_rejected > MAX_GUARD_RETRIES:
                answer, stopped = REFUSAL, "unverified"
                messages[-1] = {"role": "assistant", "content": REFUSAL}
                break
            template = CORRECTION if looked_up else NO_LOOKUP_CORRECTION
            retry_thinking = not looked_up
            correction = {"role": "user", "content": template.format(bad=", ".join(bad))}
            scaffolding += [messages[-1], correction]
            messages.append(correction)
            continue
        for c in calls:
            fn = c.get("function", {})
            name, args = fn.get("name", ""), fn.get("arguments", {})
            t = time.time()
            if charts and name == "show_chart":                 # drawn by the page; not a lookup
                drawing, result = chart.check(args, chart.numbers_in(messages), known, chart.histories(messages), question)
                if drawing and len(drawn) >= chart.MAX_CHARTS:
                    result = {"error": f"At most {chart.MAX_CHARTS} charts per answer."}
                elif drawing:
                    drawn.append(drawing)
                    result = {"kind": drawing["kind"], **chart.SHOWN}     # may not be the kind it passed
            else:
                args = market_only(question, name, args)
                result = needs_choice(ctx, question, name, args) or call_tool(ctx, name, args)
                known |= tool_amounts(result)
                n_calls += 1
                if isinstance(result, dict) and "error" in result:
                    n_errors += 1
                elif name == "explain_term" and result.get("term") not in (None, *terms):
                    terms.append(result["term"])
                if charts:
                    result = chart.offer(name, result, messages)
            text = _truncate(json.dumps(result, default=str, ensure_ascii=False))
            log.write("tool", iteration=it, name=name, args=args, seconds=round(time.time() - t, 3),
                      error=result.get("error") if isinstance(result, dict) else None, result=text)
            reply = {"role": "tool", "tool_name": name, "content": text}
            if c.get("id"):                                     # Bedrock matches results to calls by id
                reply["tool_call_id"] = c["id"]
            messages.append(reply)
    else:
        stopped = "iteration_cap"
        answer = f"Stopped after {max_iters} tool-calling rounds without a final answer."
    messages = [m for m in messages if not any(m is x for x in scaffolding)]
    secs = round(time.time() - t0, 2)
    log.write("answer", text=answer, stopped=stopped, iterations=it, tool_calls=n_calls, tool_errors=n_errors,
              guard_rejections=n_rejected, text_tool_calls=n_text_calls, seconds=secs,
              tokens_in=tokens_in, tokens_out=tokens_out)
    return {"answer": answer, "stopped": stopped, "iterations": it, "tool_calls": n_calls,
            "tool_errors": n_errors, "guard_rejections": n_rejected, "text_tool_calls": n_text_calls,
            "tools_used": [c["function"]["name"] for m in messages[start:] for c in m.get("tool_calls") or []],
            "terms": terms,
            "charts": drawn if stopped == "answered" else [],
            "unverified": bad if stopped == "unverified" else [],
            "seconds": secs, "tokens": (tokens_in, tokens_out), "messages": messages, "amounts": known}
