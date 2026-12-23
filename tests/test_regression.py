from core.settings import SettingsStore


def test_endpoint_change(tmp_path):
    store = SettingsStore(tmp_path)
    store.update({"ai_api_key": "old-key"})
    store.update({"ai_base_url": "https://example.org/v1"})
    assert not store.get("ai_api_key")


def test_private_access_and_invalid_secrets(tmp_path, monkeypatch):
    from app import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setenv("GPT_HUB_TAILSCALE_LOGIN", "user@example.org")
    with TestClient(create_app(tmp_path, tmp_path / "tmp")) as c:
        assert c.get("/api/jobs").status_code == 403
        c.headers["tailscale-user-login"] = "user@example.org"
        assert c.get("/api/jobs").status_code == 200
        r = c.put("/api/settings", json={"ai_api_key": {"secret": "do-not-return"}})
        assert r.status_code == 422 and "do-not-return" not in r.text
        assert c.get("/api/settings").headers["cache-control"] == "no-store"
        for url in ("https://user:pass@example.org", "https://example.org/?token=1"):
            assert c.put("/api/settings", json={"ai_base_url": url}).status_code == 422
