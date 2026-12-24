"""Short ids for the packing model, and JSON mode (2026-12-23).

A real id is "itm-" + a UUID. Copied into every pack entry and every planned slot,
51 of them ran the reply out of max_tokens on both attempts, and the trip came back
generic with the whole wardrobe unticked. The model now sees p1, p2, … and the
server maps them back.
"""
import asyncio

import llm
import packlist
from test_packing_round import BOTTOMS, days

LONG = [{**BOTTOMS[0], "id": "itm-6f1d2c3a-0b4e-4c5d-9e8f-123456789abc"},
        {**BOTTOMS[1], "id": "itm-0a9b8c7d-6e5f-4a3b-8c2d-fedcba987654"}]


def _run_packing(reply_for):
    seen = {}

    async def fake_chat(messages, max_tokens, timeout=45, **kw):
        seen["prompt"], seen["kw"] = messages[0]["content"], kw
        return reply_for(seen["prompt"])
    orig = llm._chat
    llm._chat = fake_chat
    try:
        summ = {"nDays": 3, "loMin": 14, "hiMax": 22, "rainDays": 0, "mode": "forecast"}
        r = asyncio.run(packlist.packing_list(days(3), summ, packlist.Trip("man", ("casual",), "vacation"), LONG))
    finally:
        llm._chat = orig
    return r, seen


def test_the_model_sees_short_ids_and_never_the_phones():
    _, seen = _run_packing(lambda p: '{"pack": [{"id": "p1", "qty": 1, "why": "a"}], "bullets": ["x"]}')
    assert "p1 | bottoms" in seen["prompt"] and "p2 | bottoms" in seen["prompt"]
    assert "itm-" not in seen["prompt"]


def test_short_ids_come_back_as_the_phones_in_pack_and_plan():
    r, _ = _run_packing(lambda p: '{"pack": [{"id": "p2", "qty": 1, "why": "a"}], "bullets": ["x"], '
                                  '"plan": [{"bottoms": "p2", "base": "p9"}]}')
    assert [x["id"] for x in r["pack"]] == [LONG[1]["id"]]
    assert r["plan"][0]["bottoms"] == LONG[1]["id"]
    assert r["plan"][0]["base"] == "p9", "an unknown alias is left for validate_plan to refuse"


def test_an_alias_that_was_never_listed_is_a_bad_id():
    replies = iter(['{"pack": [{"id": "p7", "qty": 1, "why": "a"}], "bullets": ["x"]}',
                    '{"pack": [{"id": "p1", "qty": 1, "why": "a"}], "bullets": ["x"]}'])
    prompts = []

    def reply(p):
        prompts.append(p)
        return next(replies)
    r, _ = _run_packing(reply)
    assert "ids not in the wardrobe: ['p7']" in prompts[1]
    assert [x["id"] for x in r["pack"]] == [LONG[0]["id"]]


def test_packing_asks_the_model_for_json_by_construction():
    _, seen = _run_packing(lambda p: '{"pack": [{"id": "p1", "qty": 1, "why": "a"}], "bullets": ["x"]}')
    assert seen["kw"].get("json_only") is True


def test_json_only_sets_the_response_format(monkeypatch):
    sent = {}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json):
            sent["body"] = json
            return FakeResp()
    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(llm.local_llm, "endpoint", lambda: ("http://x", "m"))
    asyncio.run(llm._chat([{"role": "user", "content": "x"}], 10, json_only=True))
    assert sent["body"]["response_format"] == {"type": "json_object"}
    asyncio.run(llm._chat([{"role": "user", "content": "x"}], 10))
    assert "response_format" not in sent["body"]
