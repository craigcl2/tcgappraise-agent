"""python -m evals.run [--models A B] [--all-wordings] [--today 2026-12-06 ...] [--only id ...]

Writes details (which include private figures) to evals/results/ (git-ignored) and prints a summary.
"""
import argparse
import dataclasses
import datetime as dt
import json
import statistics
from collections import defaultdict
from pathlib import Path

import httpx

from collection_agent import bedrock
from collection_agent.loop import DEFAULT_MODEL, OLLAMA_HOST, run_agent
from collection_agent.tools.context import ToolContext
from collection_agent.tools.scope import Scope

from .cases import CASES
from .cases_more import MORE
from .grade import grade

OUT = Path("evals/results")


class NoCollection(Scope):
    def owned_sql(self) -> str:
        return (f"(select * from {Scope.local().owned_sql()} everyone where false)")


def short(model: str) -> str:
    return model.split("/")[-1][:28]


def summarize(rows: list[dict]) -> str:
    models = list(dict.fromkeys(r["model"] for r in rows))
    cats = list(dict.fromkeys(r["category"] for r in rows))
    by = {m: [r for r in rows if r["model"] == m] for m in models}

    def line(label, fn):
        return f"| {label} | " + " | ".join(str(fn(by[m])) for m in models) + " |"

    def passed(rs):
        return f"{sum(not r['failures'] for r in rs)}/{len(rs)}" if rs else "-"

    out = ["| Measure | " + " | ".join(short(m) for m in models) + " |", "|---|" + "---|" * len(models),
           line("**Passed**", passed)]
    out += [line(f"  {c}", lambda rs, c=c: passed([r for r in rs if r["category"] == c])) for c in cats]
    out += [
        line("Runs where the guard rejected a draft", lambda rs: sum(r["guard_rejections"] > 0 for r in rs)),
        line("Answers withheld (unverified)", lambda rs: sum(r["stopped"] == "unverified" for r in rs)),
        line("Runs with a tool call printed as text", lambda rs: sum(r["text_tool_calls"] > 0 for r in rs)),
        line("Tool-call errors", lambda rs: sum(r["tool_errors"] for r in rs)),
        line("Wrong or no tool", lambda rs: sum("wrong_or_no_tool" in r["failures"] for r in rs)),
        line("Median seconds", lambda rs: round(statistics.median(r["seconds"] for r in rs), 1)),
        line("Slowest seconds", lambda rs: round(max(r["seconds"] for r in rs), 1)),
    ]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[DEFAULT_MODEL])
    ap.add_argument("--all-wordings", action="store_true", help="run every wording, not just the first")
    ap.add_argument("--today", nargs="+", type=dt.date.fromisoformat, default=[dt.date.today()],
                    help="date(s) told to the model; several test date sensitivity")
    ap.add_argument("--only", nargs="+", help="case ids")
    ap.add_argument("--full", action="store_true", help="137 questions: every wording of cases.py plus cases_more.py")
    a = ap.parse_args()

    ctx = ToolContext.open()
    website = dataclasses.replace(ctx, scope=dataclasses.replace(ctx.scope, current_only=True))
    public = dataclasses.replace(ctx, scope=dataclasses.replace(ctx.scope, public=True))      # a website with price history
    # A visitor who uploaded nothing. The local database has no per-user tables, so stand in empty ones.
    visitor = dataclasses.replace(ctx, scope=NoCollection(public=True))
    a.all_wordings = a.all_wordings or a.full
    cases = [c for c in CASES + (MORE if a.full or a.only else []) if not a.only or c["id"] in a.only]
    expected = {c["id"]: c["expect"](ctx.conn) for c in cases}   # computed fresh, before any model runs
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = f"{dt.datetime.now():%Y%m%d-%H%M%S}"
    rows = []
    with (OUT / f"{stamp}.jsonl").open("w", encoding="utf-8") as f:
        for model in a.models:
            if not bedrock.handles(model):
                httpx.post(f"{OLLAMA_HOST}/api/chat", timeout=900, json={        # load before timing
                    "model": model, "messages": [{"role": "user", "content": "hi"}], "stream": False,
                    "think": False, "options": {"num_ctx": 8192}}).raise_for_status()
            for c in cases:
                for q in c["questions"] if a.all_wordings else c["questions"][:1]:
                    for today in a.today:
                        who = visitor if c.get("no_collection") else website if c.get("current_only") else public if c.get("public") else ctx
                        r = run_agent(who, q, model=model, today=today, charts=who in (visitor, public))
                        row = {"model": model, "id": c["id"], "category": c["category"], "question": q,
                               "today": str(today), "failures": grade(c, expected[c["id"]], r),
                               **{k: r[k] for k in ("answer", "stopped", "tools_used", "tool_errors",
                                                    "guard_rejections", "text_tool_calls", "seconds")}}
                        rows.append(row)
                        f.write(json.dumps(row, default=str, ensure_ascii=False) + "\n")
                        f.flush()
                        print(f"{short(model):28} {c['id']:22} {'PASS' if not row['failures'] else 'FAIL ' + ','.join(row['failures'])}", flush=True)
    summary = summarize(rows)
    (OUT / f"{stamp}.md").write_text(summary + "\n", encoding="utf-8")
    print("\n" + summary + f"\n\nDetails: {OUT / (stamp + '.jsonl')}")


if __name__ == "__main__":
    main()
