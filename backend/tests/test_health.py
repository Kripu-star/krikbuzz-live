from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_matches_contract():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_websocket_says_hello_with_query_params():
    with client.websocket_connect("/ws?matchId=demo&since=5") as ws:
        assert ws.receive_json() == {"type": "hello", "matchId": "demo", "since": 5}
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "echo", "text": "ping"}
