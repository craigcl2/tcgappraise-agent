"""python -m collection_agent.cli [--model NAME] [question ...]   (no question = interactive chat)"""
import argparse

from collection_agent.tools.context import ToolContext

from .loop import DEFAULT_MODEL, run_agent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--think", action="store_true", help="enable the model's reasoning mode")
    ap.add_argument("--max-iters", type=int, default=8)
    a = ap.parse_args()
    ctx = ToolContext.open()
    history = amounts = None
    qs = [" ".join(a.question)] if a.question else None
    while True:
        q = qs.pop(0) if qs else (input("you> ").strip() if a.question == [] else None)
        if not q:
            break
        r = run_agent(ctx, q, model=a.model, think=a.think, max_iters=a.max_iters, history=history,
                      known_amounts=amounts)
        history, amounts = r["messages"], r["amounts"]
        print(f"\n{r['answer']}\n[{r['seconds']}s, {r['tool_calls']} tool calls, {r['tool_errors']} errors, {r['guard_rejections']} rejected, {r['stopped']}]\n")
        if not qs and a.question:
            break


if __name__ == "__main__":
    main()
