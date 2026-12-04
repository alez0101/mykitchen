"""Stands in for Anthropic's API. What it answers depends on words in the last message. Logs every request to argv[2]."""
import asyncio, json, sys
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

LOG = open(sys.argv[2], "a", buffering=1)
GOOD = "sk-ant-api03-GOOD-test"
key = lambda req: req.headers.get("x-api-key") or req.headers.get("authorization", "").removeprefix("Bearer ")
err = lambda code, typ, msg: JSONResponse({"type": "error", "error": {"type": typ, "message": msg}}, code)

async def model(req):
    return JSONResponse({"id": "claude-opus-5-5", "type": "model", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"}) if key(req) == GOOD else err(401, "authentication_error", "invalid x-api-key")

async def count(req):
    k = key(req)
    if k.endswith("ORG"): return err(400, "invalid_request_error", "anthropic-workspace-id header is required for organization-scoped keys")
    if k.endswith("ROLE"): return err(403, "permission_error", "role")
    return JSONResponse({"input_tokens": 8}) if k in (GOOD, "sk-ant-usr-GOOD") else err(401, "authentication_error", "invalid x-api-key")

def plan(msgs):
    """-> list of blocks, stop_reason"""
    last = msgs[-1]["content"]
    if isinstance(last, list) and last[0]["type"] != "tool_result":  # photos, then words
        n = [b for b in last if b["type"] == "image"]; last = last[-1]["text"]
        if n and "draft" not in last: return [("text", f"I can see {len(n)} photo(s). {last}")], "end_turn"
        last = "chicken" if n else last
    if isinstance(last, list):  # tool results came back
        prev = [b for b in msgs[-2]["content"] if b["type"] == "tool_use"]
        ask = next(m["content"] for m in reversed(msgs) if m["role"] == "user" and isinstance(m["content"], str)) if any(isinstance(m["content"], str) for m in msgs) else ""
        if last[0].get("is_error"):
            return [("text", "It said: " + last[0]["content"])], "end_turn"
        if prev[0]["name"] == "get_recipe":
            r = json.loads(last[0]["content"])
            return [("tool", "propose_recipe", {"change_to": r["slug"], "why": "Doubled, for a crowd", "serves": "8", "ingredients": r["ingredients"].replace("2 tbsp", "4 tbsp") + "\nOne more carrot"})], "tool_use"
        if prev[0]["name"] == "propose_recipe":
            return [("text", "Here is a draft. Watch the simmer.")], "end_turn"
        return [("text", f"Found {len(json.loads(last[0]['content']))} of them.")], "end_turn"
    t = last.lower()
    if "double" in t: return [("text", "Let me read it."), ("tool", "get_recipe", {"slug": "italian-meatball-soup"})], "tool_use"
    if "blind" in t: return [("tool", "propose_recipe", {"change_to": "perfect-poached-egg", "why": "x", "serves": "9"})], "tool_use"
    if "badgear" in t: return [("tool", "propose_recipe", {"why": "x", "title": "T Rex", "kind": "dinner", "ingredients": "aa", "steps": "bb", "gear": ["flamethrower"]})], "tool_use"
    if "search" in t: return [("tool", "search_recipes", {"query": "egg"})], "tool_use"
    if "loop" in t: return [("tool", "search_recipes", {"query": ""})], "tool_use"
    if "refuse" in t: return [], "refusal"
    if "chicken" in t or "teriyaki" in t:
        return [("text", "On it."), ("tool", "propose_recipe", {"why": "Thirty minutes, one skillet", "title": "Skillet Chicken & Spinach" if "chicken" in t else "Teriyaki Bowl", "kind": "dinner", "description": "Quick <b>weeknight</b> dinner.",
            "serves": "4", "total_time": "30 min", "ingredients": "# Main\n2 lb chicken thighs\n5 oz spinach\nSalt and pepper" + ("\nTeriyaki sauce" if "teriyaki" in t else ""), "steps": "Sear 6 min a side, to 165°F.\nAdd spinach.", "next_time": "Check the sear.", "gear": ["cooktop"]})], "tool_use"
    return [("text", "Salt it <script>alert(1)</script> early.\n- It **helps**\n- It's cheap")], "end_turn"

async def messages(req):
    b = await req.json()
    LOG.write(json.dumps({"key": key(req), "beta": req.headers.get("anthropic-beta"), "body": b}) + "\n")
    if key(req) != GOOD: return err(401, "authentication_error", "invalid x-api-key")
    for m in b["messages"]:  # the trigger words below must not be found inside a picture
        for x in m["content"] if isinstance(m["content"], list) else []:
            if x["type"] == "image": x["source"] = {"type": "base64", "media_type": x["source"]["media_type"], "data": ""}
    last = b["messages"][-1]["content"]
    if "nocredit" in str(last): return err(400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API.")
    if any(k in b for k in ("temperature", "top_p")) or b.get("thinking", {}).get("type") == "disabled": return err(400, "invalid_request_error", "not supported for this model")
    for i, m in enumerate(b["messages"]):  # the real API insists every tool_use is answered in the next message
        ids = [x["id"] for x in m["content"] if x["type"] == "tool_use"] if isinstance(m["content"], list) and m["role"] == "assistant" else []
        if ids and [x["tool_use_id"] for x in b["messages"][i + 1]["content"]] != ids: return err(400, "invalid_request_error", "tool_use without tool_result")
    if "loop" in str(b["messages"][-3:]) or "loop" in str(b["messages"][0]["content"]): blocks, stop = [("tool", "search_recipes", {"query": ""})], "tool_use"
    else: blocks, stop = plan(b["messages"])
    async def out():
        ev = lambda t, **d: f"event: {t}\ndata: {json.dumps({'type': t, **d})}\n\n"
        n = len(b["messages"])
        yield ev("message_start", message={"id": f"msg_{n}", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1000, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 5000, "output_tokens": 1}})
        yield ev("content_block_start", index=0, content_block={"type": "thinking", "thinking": "", "signature": ""}); yield ev("content_block_delta", index=0, delta={"type": "signature_delta", "signature": f"sig{n}"}); yield ev("content_block_stop", index=0)
        for i, x in enumerate(blocks, 1):
            if x[0] == "text":
                yield ev("content_block_start", index=i, content_block={"type": "text", "text": ""})
                for k in range(0, len(x[1]), 12):
                    await asyncio.sleep(0.6 if "slow" in str(last) else 0.02); yield ev("content_block_delta", index=i, delta={"type": "text_delta", "text": x[1][k:k + 12]})
            else:
                yield ev("content_block_start", index=i, content_block={"type": "tool_use", "id": f"toolu_{n}_{i}", "name": x[1], "input": {}})
                j = json.dumps(x[2])
                for k in range(0, len(j), 60): yield ev("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": j[k:k + 60]})
            yield ev("content_block_stop", index=i)
            if "dropline" in str(last): return
        yield ev("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"input_tokens": 1000, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 5000, "output_tokens": 500}); yield ev("message_stop")
    return StreamingResponse(out(), media_type="text/event-stream", headers={"request-id": "req_test"})

uvicorn.run(Starlette(routes=[Route("/v1/messages/count_tokens", count, methods=["POST"]), Route("/v1/models/{m}", model), Route("/v1/messages", messages, methods=["POST"])]), port=int(sys.argv[1]), log_level="error")
