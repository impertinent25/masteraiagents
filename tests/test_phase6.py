from fastapi.testclient import TestClient
from app.main import app


def test_dashboard_served():
    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "MASTER AI" in r.text
        assert "Painel Operacional Local" in r.text
