from starlette.responses import HTMLResponse
from starlette.requests import Request



async def serve_panel(r: Request):
    with open(r"C:\Users\Xellu\Desktop\Projects\af\webpanel\build\index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())