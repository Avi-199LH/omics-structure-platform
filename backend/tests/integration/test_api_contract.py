"""API contract tests.

These check the promises the frontend relies on: that health works, that the
capability report is honest, and above all that *every* failure comes back in
one error envelope. A second error shape leaking out is a real bug, because the
frontend decodes only one.

No network and no database are required. The capability endpoint is expected to
report things as unavailable here, and that is the point: it must report
truthfully rather than optimistically.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_health_is_ok():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_capabilities_reports_every_dependency():
    response = client.get("/api/v1/health/capabilities")
    assert response.status_code == 200
    body = response.json()

    for key in (
        "database",
        "cache",
        "docking_engine",
        "chemistry",
        "ligand_preparation",
        "structure_parsing",
    ):
        assert key in body, f"capability report is missing '{key}'"
        assert "available" in body[key]


def test_unavailable_capabilities_explain_themselves():
    """An unavailable dependency must carry a human-readable reason.

    A bare `{"available": false}` would leave the interface unable to tell the
    user anything useful, which is how features quietly appear broken instead
    of honestly unavailable.
    """
    body = client.get("/api/v1/health/capabilities").json()

    for key, entry in body.items():
        if isinstance(entry, dict) and entry.get("available") is False:
            assert entry.get("reason"), f"'{key}' is unavailable but gives no reason"
            assert len(entry["reason"]) > 20, f"'{key}' reason is too terse to help"


def test_unknown_route_uses_the_error_envelope():
    """Starlette's own 404 must be translated, not passed through.

    This is a regression test: the first run of the API returned
    `{"detail": "Not Found"}` here, which is a different shape from every other
    error the API produces.
    """
    response = client.get("/api/v1/definitely-not-a-route")
    assert response.status_code == 404

    body = response.json()
    assert "error" in body, f"expected the error envelope, got {body}"
    assert body["error"]["code"] == "not_found"
    assert body["error"]["retryable"] is False
    assert set(body["error"]) == {"code", "message", "detail", "retryable"}


def test_method_not_allowed_uses_the_error_envelope():
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def test_openapi_schema_is_generated():
    """The interactive docs are a deliverable, so they are tested."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/health" in schema["paths"]
