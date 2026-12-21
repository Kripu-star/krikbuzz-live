"""Krikbuzz Live API entry point.

Day 1: only the health check and a placeholder WebSocket, so the deploy
pipeline (Docker -> Lightsail -> Caddy HTTPS) can be proven end to end.
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="Krikbuzz Live")


@app.get("/api/health")
async def health() -> dict:
    # Contract from the brief: exactly {"status": "ok"}
    return {"status": "ok"}


@app.websocket("/ws")
async def match_socket(websocket: WebSocket, matchId: str = "demo", since: int = 0):
    # Placeholder: proves WebSockets survive the proxy in production.
    # Day 2 replaces this with replay-from-`since` + live fan-out.
    await websocket.accept()
    await websocket.send_json({"type": "hello", "matchId": matchId, "since": since})
    try:
        while True:
            text = await websocket.receive_text()
            await websocket.send_json({"type": "echo", "text": text})
    except WebSocketDisconnect:
        pass
