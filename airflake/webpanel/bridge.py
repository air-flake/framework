from starlette.websockets import WebSocket

async def ws_bridge(ws: WebSocket):
    await ws.accept()

    await ws.send_json({"id": "hello"})