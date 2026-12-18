"""Haggle arena + negotiation API on http://127.0.0.1:8116 (loopback only)."""

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
from haggle import engine  # noqa: E402

SESS = {}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory="static"))


@app.middleware("http")
async def guard(request: Request, call_next):
    h = request.headers
    if h.get("sec-fetch-site") in {"cross-site", "same-site"} or (
        "origin" in h and h["origin"] != "http://" + h["host"]
    ):
        return PlainTextResponse("Only same-origin requests are accepted.", 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
    )
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


class Run(BaseModel):
    scenario: str = "laptops"
    buyer: str = "balanced"
    seller: str = "balanced"
    deadline: int = 12


class Open(BaseModel):
    scenario: str = "laptops"
    house_role: str = "seller"
    style: str = "balanced"
    deadline: int = 12


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "pages" / "index.html").read_text(encoding="utf-8")


@app.get("/api/scenarios")
def scenarios():
    return {k: v["item"] for k, v in engine.SCENARIOS.items()} | {"_styles": engine.STYLES}


@app.post("/api/run")
def run(r: Run):
    if r.scenario not in engine.SCENARIOS:
        raise HTTPException(404)
    res = engine.run_scenario(r.scenario, r.buyer, r.seller, max(3, min(r.deadline, 40)))
    res["verified"] = engine.verify(res["transcript"])
    return res


@app.post("/api/tournament")
def tour(r: Run):
    return engine.tournament(r.scenario, max(3, min(r.deadline, 40)))


@app.post("/v1/sessions")
def open_session(o: Open):
    s = engine.Session(o.scenario, o.house_role, o.style, o.deadline)
    SESS[s.id] = s
    return s.state()


@app.post("/v1/sessions/{sid}/offer")
def offer(sid: str, terms: dict):
    s = SESS.get(sid)
    if not s:
        raise HTTPException(404)
    return s.offer({k: float(v) for k, v in terms.items()})


@app.get("/v1/sessions/{sid}")
def session(sid: str):
    s = SESS.get(sid)
    if not s:
        raise HTTPException(404)
    return s.state()


if __name__ == "__main__":
    print("Haggle → http://127.0.0.1:8116")
    uvicorn.run(
        app, host="127.0.0.1", port=int(os.environ.get("HAGGLE_PORT", "8116")), log_level="warning"
    )
