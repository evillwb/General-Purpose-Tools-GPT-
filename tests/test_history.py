import io
import zipfile
from datetime import date, timedelta

from fastapi.testclient import TestClient
from test_pass1 import run

from app import create_app


def sample(client):
    async def handler(ctx, files, params):
        for i in range(2):
            ctx.output(f"clip{i}.mp4").write_bytes(bytes([i]))

    client.app.state.registry.tools["download"].handler = handler
    return run(client, "download", [], {"url": "https://example.org/private"})[0]


url = "/api/download-history"


def test_individual(tmp_path):
    with TestClient(create_app(tmp_path, tmp_path / "tmp")) as c:
        job = sample(c)
        first, second = job["files"]
        rows = c.get(url).json()
        assert len(rows) == 2 and "example.org" not in str(rows)
        result = c.delete(url, params={"entry": first["history_id"]}).json()
        assert result["removed"] == [first["history_id"]]
        assert c.get(first["url"]).status_code == 404
        assert c.get(second["url"]).content == bytes([1])
        assert c.get("/api/jobs/" + job["id"]).json()["files"] == [second]
        with zipfile.ZipFile(
            io.BytesIO(c.get("/api/jobs/" + job["id"] + "/zip").content)
        ) as z:
            assert z.namelist() == ["clip1.mp4"]
        c.delete(url, params={"entry": second["history_id"]})
        assert c.get("/api/jobs/" + job["id"]).status_code == 404


def test_restart_and_calendar(tmp_path):
    scratch = tmp_path / "tmp"
    with TestClient(create_app(tmp_path, scratch)) as c:
        old = sample(c)
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        db = c.app.state.settings._connect()
        with db:
            db.execute("UPDATE downloads SET day=?", (yesterday,))
        db.close()
    with TestClient(create_app(tmp_path, scratch)) as c:
        rows = c.get(url, params={"day": yesterday}).json()
        assert len(rows) == 2
        assert c.get(f"{url}/{rows[0]['id']}/file").content == bytes([1])
        sample(c)
        assert c.delete(url).status_code == 422
        assert c.delete(url, params={"day": "bad", "before": 100}).status_code == 422
        assert (
            c.delete(url, params={"day": yesterday, "before": 100}).status_code == 200
        )
        assert all(x["job"] != old["id"] for x in c.get(url).json())
        current = c.get(url).json()
        assert len(current) == 2
        sample(c)
        assert (
            c.delete(
                url, params={"all_dates": True, "before": current[0]["id"]}
            ).status_code
            == 200
        )
        assert len(c.get(url).json()) == 2
        assert (
            c.delete(url, params={"all_dates": True, "before": 100}).status_code == 200
        )
        assert c.get(url).json() == []


def test_desktop_destinations():
    import pytest

    from direct_media import guard

    for host, port in [
        ("127.0.0.1", 80),
        ("192.168.0.1", 443),
        ("::1", 443),
        ("8.8.8.8", 25),
    ]:
        with pytest.raises(PermissionError):
            guard("socket.connect", (None, (host, port)))
    with pytest.raises(PermissionError):
        guard("socket.bind", (None, ("127.0.0.1", 0)))
    guard("socket.connect", (None, ("8.8.8.8", 443)))


def test_expired_file_and_record(tmp_path):
    with TestClient(create_app(tmp_path, tmp_path / "tmp")) as c:
        sample(c)
        row = c.get(url).json()[0]
        filename = c.app.state.queue.history.file(row["id"])[0]
        filename.unlink()
        assert not c.get(url).json()[0]["available"]
        assert c.get(f"{url}/{row['id']}/file").status_code == 404
        assert c.delete(url, params={"entry": row["id"]}).status_code == 200
        assert len(c.get(url).json()) == 1
