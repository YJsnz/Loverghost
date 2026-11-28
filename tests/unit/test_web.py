from fastapi.testclient import TestClient

from app.main import create_app


def test_home_and_static_assets_are_served_without_authentication(tmp_path) -> None:
    client = TestClient(create_app(db_path=tmp_path / "unused.db"))

    page = client.get("/")
    assert page.status_code == 200
    assert "<html lang=\"zh-CN\">" in page.text
    assert 'id="runtime-model-label"' in page.text
    assert "id=\"login-form\"" in page.text
    assert "id=\"message-form\"" in page.text
    assert "id=\"memory-panel\"" in page.text
    assert "明确说“记住”才会生成候选" in page.text

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert "prefers-reduced-motion" in stylesheet.text
    assert "@media (max-width: 680px)" in stylesheet.text

    favicon = client.get("/static/mark.svg")
    assert favicon.status_code == 200
    assert "<svg" in favicon.text

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "content.textContent = item.content" in script.text
    assert "innerHTML" not in script.text
    assert '"/v1/deletions/preview"' in script.text
