"""
FastAPI application entry point.

Endpoints
---------
GET  /           → Serve frontend index.html
GET  /health     → Liveness probe for Cloud Run / load balancer
GET  /prompt     → Return current active system prompt
POST /prompt     → Update the global system prompt
WS   /ws         → Real-time voice session
"""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import settings
from .agent.prompts import get_system_prompt, set_system_prompt, reset_system_prompt
from .transport.websocket_handler import VoiceWebSocketHandler

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "Voice Agent starting — model=%s backend=%s",
        settings.agent_model,
        settings.adk_backend,
    )
    yield
    logger.info("Voice Agent shutting down")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Voice Agent API",
    version="1.0.0",
    description="Real-time bidirectional voice agent powered by Google ADK + Gemini Live.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Serve frontend assets under /static (index.html served separately at /)
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def root() -> HTMLResponse:
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Voice Agent API</h1><p>Connect via WebSocket at <code>/ws</code></p>")


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "model": settings.agent_model})


class PromptBody(BaseModel):
    prompt: str


@app.get("/prompt")
async def get_prompt() -> JSONResponse:
    return JSONResponse({"prompt": get_system_prompt()})


@app.post("/prompt")
async def update_prompt(body: PromptBody) -> JSONResponse:
    set_system_prompt(body.prompt)
    return JSONResponse({"status": "updated", "prompt": get_system_prompt()})


@app.delete("/prompt")
async def delete_prompt() -> JSONResponse:
    reset_system_prompt()
    return JSONResponse({"status": "reset", "prompt": get_system_prompt()})


# ---------------------------------------------------------------------------
# WebSocket endpoint
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    handler = VoiceWebSocketHandler(websocket)
    await handler.connect()
    await handler.handle()


# ---------------------------------------------------------------------------
# Dev entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        ws_ping_interval=settings.ws_ping_interval,
        ws_ping_timeout=settings.ws_ping_timeout,
        reload=os.getenv("ENV", "production") == "development",
    )
