async def test_health_matches_contract(api):
    res = await api.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
