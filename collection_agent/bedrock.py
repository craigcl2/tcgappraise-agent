"""Amazon Bedrock backend for the agent loop (OpenAI-compatible Chat Completions on bedrock-mantle).

Models are named "bedrock:<model id>", e.g. bedrock:qwen.qwen3-32b. The loop keeps its messages in
Ollama's shape; this module translates on the way out and back. Needs AWS_BEARER_TOKEN_BEDROCK and
AWS_REGION in the environment (.env). Everything in `messages`, including tool results, is sent to AWS.
"""
import json
import os
import re

import httpx

PREFIX = "bedrock:"
_THINK = re.compile(r"<think>.*?(</think>|\Z)", re.S)


def handles(model: str) -> bool:
    return model.startswith(PREFIX)


def _outgoing(m: dict) -> dict:
    if m["role"] == "tool":
        return {"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]}
    out = {"role": m["role"], "content": m.get("content") or ""}
    if m.get("tool_calls"):
        out["tool_calls"] = []
        for c in m["tool_calls"]:
            args = c["function"].get("arguments") or {}
            out["tool_calls"].append({"id": c["id"], "type": "function", "function": {
                "name": c["function"]["name"], "arguments": args if isinstance(args, str) else json.dumps(args)}})
    return out


def chat(model: str, messages: list[dict], specs: list[dict], timeout: float) -> dict:
    """One model call. Returns an Ollama-shaped assistant message."""
    key = os.environ.get("AWS_BEARER_TOKEN_BEDROCK")
    region = os.environ.get("AWS_REGION")
    if not key or not region:
        raise RuntimeError("Set AWS_BEARER_TOKEN_BEDROCK and AWS_REGION in .env.")
    r = httpx.post(f"https://bedrock-mantle.{region}.api.aws/v1/chat/completions",
                   headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
                   json={"model": model.removeprefix(PREFIX), "messages": [_outgoing(m) for m in messages],
                         **({"tools": specs} if specs else {}), "temperature": 0, "max_tokens": 2048})
    if r.status_code >= 400:
        raise RuntimeError(f"Bedrock returned {r.status_code}: {r.text[:500]}")
    msg = r.json()["choices"][0]["message"]
    out = {"role": "assistant", "content": _THINK.sub("", msg.get("content") or "").strip()}
    usage = r.json().get("usage") or {}
    out["usage"] = (usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0)
    if msg.get("tool_calls"):
        # Arguments stay a JSON string; call_tool parses it and reports bad JSON back to the model.
        out["tool_calls"] = [{"id": c["id"], "function": {"name": c["function"]["name"],
                                                         "arguments": c["function"].get("arguments") or "{}"}}
                             for c in msg["tool_calls"]]
    return out
