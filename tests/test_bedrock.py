"""The Bedrock translation layer, with a fake HTTP call. No network, no real key."""
import json

from collection_agent import bedrock, loop


class Reply:
    status_code = 200
    text = ""

    def __init__(self, message):
        self.message = message

    def json(self):
        return {"choices": [{"message": self.message}], "usage": {"prompt_tokens": 100, "completion_tokens": 7}}


def test_tool_round_trip(monkeypatch, tmp_path):
    sent = []
    replies = iter([
        {"content": None, "tool_calls": [{"id": "call_1", "type": "function",
                                          "function": {"name": "get_card_price", "arguments": '{"product_id": 1}'}}]},
        {"content": "<think>hmm $9.00</think>It is $5.00."},
    ])

    def post(url, **kw):
        sent.append((url, kw))
        return Reply(next(replies))

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "fake-key")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(bedrock.httpx, "post", post)
    monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: {"market_value_usd": 5.0})
    r = loop.run_agent(None, "Price?", model="bedrock:some.model")

    assert r["answer"] == "It is $5.00." and r["tools_used"] == ["get_card_price"]
    assert r["tokens"] == (200, 14)                              # two model calls
    url, kw = sent[1]
    assert url == "https://bedrock-mantle.us-west-2.api.aws/v1/chat/completions"
    assert kw["headers"] == {"Authorization": "Bearer fake-key"}
    assert kw["json"]["model"] == "some.model"
    call, result = kw["json"]["messages"][-2:]
    assert call["tool_calls"][0]["function"]["arguments"] == '{"product_id": 1}'
    assert result["tool_call_id"] == "call_1" and json.loads(result["content"]) == {"market_value_usd": 5.0}
    assert "fake-key" not in next(tmp_path.iterdir()).read_text(encoding="utf-8")


def test_error_is_reported(monkeypatch, tmp_path):
    class Denied(Reply):
        status_code = 403
        text = "not authorized"

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "fake-key")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(bedrock.httpx, "post", lambda *a, **k: Denied({}))
    r = loop.run_agent(None, "Price?", model="bedrock:some.model")
    assert r["stopped"] == "model_error" and "403" in r["answer"] and "fake-key" not in r["answer"]
