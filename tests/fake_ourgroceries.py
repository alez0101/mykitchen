"""Stands in for OurGroceries' private web API. python tests/fake_ourgroceries.py <port>. GET /state shows the lists."""
import itertools, sys
import uvicorn
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Route

ids = itertools.count(100)
LISTS = {"L1": {"name": "Groceries", "items": [{"id": "i1", "value": "Milk", "crossedOff": False}]},
         "L2": {"name": "Costco", "items": [{"id": "i2", "value": "Paper towels", "crossedOff": True}, {"id": "i3", "value": "Eggs (2 dozen)", "crossedOff": False}]}}


async def sign_in(req):
    f = await req.form()
    r = PlainTextResponse("", 302, headers={"location": "/your-lists/"})
    if f.get("emailAddress") == "cook@example.com" and f.get("password") == "right" and f.get("action") == "sign-in":
        r.set_cookie("ourgroceries-auth", "abc")
    return r


async def lists(req):
    if req.cookies.get("ourgroceries-auth") != "abc":
        return PlainTextResponse("", 302, headers={"location": "/sign-in"})
    if req.method == "GET":
        return HTMLResponse('<script>var g_teamId = "T1";</script>')
    b = await req.json()
    if b.get("teamId") != "T1":
        return JSONResponse({}, 400)
    c = b["command"]
    if c == "getLists":
        return JSONResponse({"lists": [{"id": k, "name": v["name"], "listType": "SHOPPING"} for k, v in LISTS.items()] + [{"id": "R1", "name": "Soup", "listType": "RECIPES"}]})
    if c == "getList":
        return JSONResponse({"list": {"id": b["listId"], "items": LISTS[b["listId"]]["items"]}})
    if c == "getItemCategory":
        return JSONResponse({"categoryId": "C-" + b["itemName"][:1].lower()})
    if c == "insertItem":
        LISTS[b["listId"]]["items"].append({"id": f"i{next(ids)}", "value": b["value"], "note": b.get("note", ""), "categoryId": b.get("categoryId"), "crossedOff": False})
        return JSONResponse({})
    if c == "setItemCrossedOff":
        next(i for i in LISTS[b["listId"]]["items"] if i["id"] == b["itemId"])["crossedOff"] = b["crossedOff"]
        return JSONResponse({})
    return JSONResponse({}, 400)


async def state(req):
    return JSONResponse(LISTS)

app = Starlette(routes=[Route("/sign-in", sign_in, methods=["POST"]), Route("/your-lists/", lists, methods=["GET", "POST"]), Route("/state", state)])
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
