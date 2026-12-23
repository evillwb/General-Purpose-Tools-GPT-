import io, zipfile, sqlite3
from test_pass1 import client as client
from test_pass1 import run, finish, upload


def test_shuttle(client):
    url = "/api/shuttle"
    assert client.put(url + "/clipboard", json={"text": "phone"}).is_success
    item = client.post(
        url + "/files", files={"file": ("../../test.txt", b"test")}
    ).json()
    data = client.get(url).json()
    assert data["text"] == "phone" and data["files"][0]["name"] == "test.txt"
    link = url + "/files/" + item["id"]
    assert client.get(link).content == b"test"
    assert client.delete(link).is_success and client.get(link).status_code == 404
    with sqlite3.connect(client.app.state.settings.path) as db:
        db.execute("UPDATE shelf SET expires=0")
    db.close()
    assert client.get(url).json()["text"] == ""


def test_archives(client):
    _, [bundle] = run(
        client, "pack", [("hello.txt", b"a"), ("world.txt", b"b")], {"password": "demo"}
    )
    _, contents = run(client, "extract", [("bundle.7z", bundle)], {"password": "demo"})
    assert sorted(contents) == [b"a", b"b"]
    for name in ["../outside.txt", "a.txt"]:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(name, b"x")
        job = finish(
            client,
            client.post(
                "/api/tools/extract", files=upload([("a.zip", buf.getvalue())])
            ),
        )
        assert job["status"] == ("error" if ".." in name else "done")


def test_cookie_vault(client):
    path = "/api/settings/cookies"
    assert client.put(path, files={"file": ("cookies.txt", b"no")}).status_code == 422
    assert client.put(
        path, files={"file": ("cookies.txt", b"# Netscape HTTP Cookie File\n")}
    ).json() == {"saved": True}
    assert client.delete(path).json() == {"saved": False}


def test_receipt_review(client, monkeypatch):
    from core.queue import JobContext
    from core.ai import AIClient
    from pathlib import Path
    from test_pass1 import make_image

    async def fake_run(self, args):
        Path(str(args[2]) + ".txt").write_text("Total: 4.50")

    async def fake_chat(self, system, user):
        assert "4.50" in user
        return '{"merchant":"=TEST","tax":0,"total":"4.50"}'

    monkeypatch.setitem(client.app.state.queue.tools, "tesseract", "test")
    monkeypatch.setattr(JobContext, "run", fake_run)
    monkeypatch.setattr(AIClient, "chat", fake_chat)
    job, [data] = run(client, "receipt", [("a.png", make_image())])
    assert b"'=TEST" in data and b",0,4.50" in data
    assert "sheet_url" not in job["data"]
