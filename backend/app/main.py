"""Krikbuzz Live API entry point."""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from app.routes_matches import router as matches_router

app = FastAPI(title="Krikbuzz Live")
app.include_router(matches_router)


@app.get("/api/health")
async def health() -> dict:
    # Contract from the brief: exactly {"status": "ok"}
    return {"status": "ok"}


@app.websocket("/ws")
async def match_socket(websocket: WebSocket, matchId: str = "demo", since: int = 0):
    # Placeholder: proves WebSockets survive the proxy in production.
    # The next step replaces this with replay-from-`since` + live fan-out.
    await websocket.accept()
    await websocket.send_json({"type": "hello", "matchId": matchId, "since": since})
    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_json({"type": "echo", "text": text})
    except WebSocketDisconnect:
        pass
