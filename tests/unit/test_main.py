from fastapi.testclient import TestClient

from app.main import create_app
def test_healthz_reports_only_liveness() -> None:
    client = TestClient(create_app())

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_local_workspace_serves_cognition_panel_and_assets() -> None:
    client = TestClient(create_app())

    page = client.get("/")
    script = client.get("/static/app.js")
    styles = client.get("/static/app.css")

    assert page.status_code == 200
    assert 'id="cognition-panel"' in page.text
    assert 'id="cognition-tab"' in page.text
    assert 'id="runtime-model-label"' in page.text
    assert script.status_code == 200
    assert 'async function loadCognition()' in script.text
    assert styles.status_code == 200
    assert ".cognition-grid" in styles.text
