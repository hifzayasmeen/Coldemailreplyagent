import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

from config import settings
from services.email_store import company_to_dict, store, thread_to_dict
from services.reply_service import process_incoming_email


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=1)
    contact_email: EmailStr
    industry: str = ""
    notes: str = ""
    your_name: str = ""
    your_role: str = ""
    your_company: str = ""


class EmailPasteRequest(BaseModel):
    company_id: str
    subject: str = Field(..., min_length=1)
    incoming_body: str = Field(..., min_length=1)
    tone: str = "professional and warm"
    extra_context: str = ""
    auto_send: bool = False


class ReplyGenerateRequest(BaseModel):
    company_id: str
    subject: str = Field(..., min_length=1)
    incoming_body: str = Field(..., min_length=1)
    tone: str = "professional and warm"
    extra_context: str = ""


class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:
            self.active.remove(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        payload = json.dumps(message)
        dead: list[WebSocket] = []
        for ws in self.active:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(
    title="Cold Email Replier API",
    description="Real-time API to paste cold emails and get AI-generated replies",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Cold Email Replier API",
        "docs": "/docs",
        "websocket": "/ws/realtime",
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/companies")
def list_companies() -> list[dict]:
    return [company_to_dict(c) for c in store.list_companies()]


@app.post("/api/companies", status_code=201)
def create_company(body: CompanyCreate) -> dict:
    company = store.add_company(
        name=body.name,
        contact_email=str(body.contact_email),
        industry=body.industry,
        notes=body.notes,
        your_name=body.your_name,
        your_role=body.your_role,
        your_company=body.your_company,
    )
    return company_to_dict(company)


@app.get("/api/companies/{company_id}")
def get_company(company_id: str) -> dict:
    company = store.get_company(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return company_to_dict(company)


@app.delete("/api/companies/{company_id}")
def delete_company(company_id: str) -> dict:
    if not store.delete_company(company_id):
        raise HTTPException(status_code=404, detail="Company not found")
    return {"deleted": True, "company_id": company_id}


@app.get("/api/threads")
def list_threads(company_id: str | None = None, limit: int = 50) -> list[dict]:
    return [thread_to_dict(t) for t in store.list_threads(company_id=company_id, limit=limit)]


@app.post("/api/email/paste")
async def paste_email(body: EmailPasteRequest) -> dict:
    """Paste an incoming cold email and generate (optionally send) a reply."""
    try:
        result = await asyncio.to_thread(
            process_incoming_email,
            company_id=body.company_id,
            subject=body.subject,
            incoming_body=body.incoming_body,
            tone=body.tone,
            extra_context=body.extra_context,
            auto_send=body.auto_send,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    await manager.broadcast({"event": "email_replied", "data": result})
    return result


@app.post("/api/reply/generate")
async def generate_reply(body: ReplyGenerateRequest) -> dict:
    """Generate a reply without saving to thread history (preview mode)."""
    company = store.get_company(body.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    from services.reply_service import generate_reply_for_company

    try:
        reply = await asyncio.to_thread(
            generate_reply_for_company,
            company=company,
            subject=body.subject,
            incoming_body=body.incoming_body,
            tone=body.tone,
            extra_context=body.extra_context,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    payload = {
        "company_id": body.company_id,
        "subject": body.subject,
        "reply": reply,
    }
    await manager.broadcast({"event": "reply_generated", "data": payload})
    return payload


@app.websocket("/ws/realtime")
async def websocket_realtime(websocket: WebSocket) -> None:
    """
    WebSocket for real-time updates.

    Send JSON:
      {"action": "paste", "company_id": "...", "subject": "...", "incoming_body": "...", "auto_send": false}
      {"action": "ping"}
    """
    await manager.connect(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({"event": "error", "detail": "Invalid JSON"}))
                continue

            action = msg.get("action", "paste")

            if action == "ping":
                await websocket.send_text(json.dumps({"event": "pong"}))
                continue

            if action == "paste":
                required = ("company_id", "subject", "incoming_body")
                if not all(msg.get(k) for k in required):
                    await websocket.send_text(
                        json.dumps({"event": "error", "detail": f"Missing fields: {required}"})
                    )
                    continue

                try:
                    result = await asyncio.to_thread(
                        process_incoming_email,
                        company_id=msg["company_id"],
                        subject=msg["subject"],
                        incoming_body=msg["incoming_body"],
                        tone=msg.get("tone", "professional and warm"),
                        extra_context=msg.get("extra_context", ""),
                        auto_send=msg.get("auto_send", False),
                    )
                    await websocket.send_text(json.dumps({"event": "email_replied", "data": result}))
                    await manager.broadcast({"event": "email_replied", "data": result})
                except Exception as exc:
                    await websocket.send_text(json.dumps({"event": "error", "detail": str(exc)}))
                continue

            await websocket.send_text(json.dumps({"event": "error", "detail": f"Unknown action: {action}"}))
    except WebSocketDisconnect:
        manager.disconnect(websocket)


def run() -> None:
    import uvicorn

    uvicorn.run(
        "api:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    run()
