"""Pass 1 tests: core services, workflows and the PDF suite."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pymupdf as fitz  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app import create_app  # noqa: E402
from core.ai import AIClient, split_text  # noqa: E402
from core.paths import is_inside, safe_filename, safe_suffix  # noqa: E402
from core.queue import JobQueue, ToolError  # noqa: E402
from core.settings import SettingsStore  # noqa: E402
from core.tools_detect import detect_tools  # noqa: E402
from routers._common import parse_groups, parse_pages  # noqa: E402
from routers._convert import prepare_html  # noqa: E402

INSTALLED = detect_tools()


def needs(tool: str):
    return pytest.mark.skipif(not INSTALLED[tool], reason=f"{tool} is not installed")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    base = tmp_path_factory.mktemp("hub")
    with TestClient(create_app(base / "data", base / "tmp")) as test_client:
        yield test_client


def make_pdf(*texts: str, rotation: int = 0) -> bytes:
    with fitz.open() as doc:
        for text in texts:
            page = doc.new_page(width=400, height=600)
            page.insert_text((50, 100), text, fontsize=16)
            if rotation:
                page.set_rotation(rotation)
        return doc.tobytes()


def make_image(size=(600, 800), kind="PNG") -> bytes:
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).rectangle((60, 60, 300, 200), fill="navy")
    buffer = io.BytesIO()
    image.save(buffer, kind)
    return buffer.getvalue()


def data_url() -> str:
    return "data:image/png;base64," + base64.b64encode(make_image((120, 40))).decode()


def finish(client, response) -> dict:
    assert response.status_code == 202, response.text
    job = response.json()
    deadline = time.time() + 180
    while job["status"] in {"queued", "running"}:
        assert time.time() < deadline, "job timed out"
        time.sleep(0.05)
        job = client.get(f"/api/jobs/{job['id']}").json()
    return job


def upload(files):
    return [("files", (name, body)) for name, body in files]


def run(client, tool, files, params=None) -> tuple[dict, list[bytes]]:
    parts = upload(files) + [("params", ("params.json", json.dumps(params or {})))]
    job = finish(client, client.post(f"/api/tools/{tool}", files=parts))
    assert job["status"] == "done", job["error"]
    return job, [client.get(item["url"]).content for item in job["files"]]


def texts(body: bytes) -> list[str]:
    with fitz.open(stream=body, filetype="pdf") as doc:
        return [page.get_text().strip() for page in doc]


# Core -----------------------------------------------------------------------

def test_health_and_tool_list(client):
    health = client.get("/api/health").json()
    assert health["module_errors"] == {}
    assert health["status"] == "ok"
    assert {"libreoffice", "ghostscript", "qpdf", "ocrmypdf", "tesseract", "ffmpeg"} <= set(
        health["tools"]
    )
    # 31 file tools here. The workflow builder is the 32nd tile.
    listed = client.get("/api/tools").json()
    assert health["tool_count"] == len(listed)
    assert {'sign', 'pdf-to-word', 'powerpoint-to-pdf', 'html-to-pdf', 'ai-translate', 'scan-to-pdf', 'forms', 'compare', 'protect', 'ai-summarize', 'repair', 'edit', 'merge', 'redact', 'unlock', 'page-numbers', 'pdf-to-jpg', 'pdf-to-pdfa', 'ocr', 'pdf-to-powerpoint', 'split', 'pdf-to-excel', 'watermark', 'rotate', 'organize', 'pdf-to-markdown', 'crop', 'jpg-to-pdf', 'compress', 'excel-to-pdf', 'word-to-pdf'} <= {t["id"] for t in listed}


def test_settings_vault_hides_secrets(client):
    account = {"type": "service_account", "client_email": "a@b.test", "private_key": "PRIVATE"}
    response = client.put("/api/settings", json={
        "ai_provider": "openrouter", "ai_api_key": "sk-very-secret-1234",
        "google_service_account_json": json.dumps(account),
    })
    assert response.status_code == 200
    shown = client.get("/api/settings")
    assert "very-secret" not in shown.text and "PRIVATE" not in shown.text
    assert shown.json()["ai_base_url"] == "https://openrouter.ai/api/v1"
    assert shown.json()["ai_api_key_hint"] == "...1234"
    assert shown.json()["google_service_account_email"] == "a@b.test"
    store = client.app.state.settings
    assert store.get("ai_api_key") == "sk-very-secret-1234"
    assert store.journal_mode() == "wal"
    client.put("/api/settings", json={"ai_model": "demo"})
    assert store.get("ai_api_key") == "sk-very-secret-1234"
    client.put("/api/settings", json={"ai_api_key": "", "google_service_account_json": ""})
    assert client.get("/api/settings").json()["ai_api_key_set"] is False


@pytest.mark.parametrize("body", [
    {"ai_base_url": "file:///etc/passwd"},
    {"ai_provider": "nobody"},
    {"google_service_account_json": "{}"},
    {"unknown": "x"},
])
def test_settings_reject_bad_values(client, body):
    assert client.put("/api/settings", json=body).status_code == 422


@pytest.mark.parametrize(("raw", "expected"), [
    ("../../etc/passwd", "passwd"),
    ("C:\\Windows\\win.ini", "win.ini"),
    ("a<b>:c?.pdf", "a_b__c_.pdf"),
    ("CON.pdf", "_CON.pdf"),
    ("..", "file"),
    (None, "file"),
    ("报告.pdf", "报告.pdf"),
])
def test_filenames_are_sanitised(raw, expected):
    assert safe_filename(raw) == expected


def test_path_helpers(tmp_path):
    assert len(safe_filename("x" * 400 + ".pdf")) == 120
    assert safe_suffix("photo.JPG") == ".jpg"
    assert safe_suffix("odd.p$f") == ".bin"
    assert is_inside(tmp_path, tmp_path / "a" / "b")
    assert not is_inside(tmp_path, tmp_path / ".." / "b")


def test_uploads_get_random_names(client):
    job, _ = run(client, "rotate", [("../../evil.pdf", make_pdf("a"))])
    folder = client.app.state.queue.scratch / job["id"]
    assert all(re.fullmatch(r"[0-9a-f]{32}\.pdf", path.name) for path in folder.iterdir())
    assert job["files"][0]["name"] == "evil-rotated.pdf"


def test_cross_site_requests_are_blocked(client):
    response = client.post("/api/tools/rotate", headers={"Origin": "https://evil.test"})
    assert response.status_code == 403


def test_wrong_file_type_and_unknown_ids(client):
    assert client.post("/api/tools/rotate", files=upload([("a.txt", b"x")])).status_code == 422
    assert client.post("/api/tools/nope").status_code == 404
    assert client.get("/api/jobs/nope").status_code == 404


def make_queue(tmp_path) -> JobQueue:
    return JobQueue(tmp_path / "tmp", SettingsStore(tmp_path / "data"), {})


def test_queue_runs_one_job_at_a_time(tmp_path):
    async def scenario():
        queue = make_queue(tmp_path)
        running, peak, order = 0, 0, []

        def runner(number):
            async def work(ctx):
                nonlocal running, peak
                running += 1
                peak = max(peak, running)
                await asyncio.sleep(0.02)
                order.append(number)
                running -= 1
            return work

        jobs = [queue.submit(*queue.new_folder(), "t", runner(n)) for n in range(4)]
        await asyncio.gather(*(job.task for job in jobs))
        assert peak == 1 and order == [0, 1, 2, 3]
        assert all(job.status == "done" and job.progress == 100 for job in jobs)

    asyncio.run(scenario())


def test_queue_cancels_and_recovers(tmp_path):
    async def scenario():
        queue = make_queue(tmp_path)

        async def slow(ctx):
            await ctx.run([sys.executable, "-c", "import time; time.sleep(60)"])

        async def quick(ctx):
            ctx.output("a.txt").write_text("ok")

        first = queue.submit(*queue.new_folder(), "slow", slow)
        waiting = queue.submit(*queue.new_folder(), "quick", quick)
        last = queue.submit(*queue.new_folder(), "quick", quick)
        await asyncio.sleep(0.5)
        assert first.status == "running" and queue.position(last) == 2
        queue.cancel(waiting)
        queue.cancel(first)
        await asyncio.wait_for(asyncio.gather(first.task, waiting.task, last.task), 20)
        assert [first.status, waiting.status, last.status] == ["cancelled", "cancelled", "done"]

    asyncio.run(scenario())


def test_subprocess_arguments_never_reach_a_shell(tmp_path):
    async def scenario():
        queue, seen = make_queue(tmp_path), []
        nasty = 'a & echo hacked > x; $(whoami) | "q"'

        async def work(ctx):
            seen.append(await ctx.run([sys.executable, "-c", "import sys; print(sys.argv[1])", nasty]))

        job = queue.submit(*queue.new_folder(), "t", work)
        await job.task
        assert job.status == "done", job.error
        assert seen[0].strip() == nasty
        assert list(job.folder.iterdir()) == []

    asyncio.run(scenario())
    # Assembled here so this check does not match its own text.
    banned = "shell" + "=True"
    for path in [ROOT / "app.py", *ROOT.glob("core/*.py"), *ROOT.glob("routers/*.py")]:
        assert banned not in path.read_text(encoding="utf-8")


def test_sweeper_removes_only_old_job_folders(tmp_path):
    async def scenario():
        queue = make_queue(tmp_path)
        _, old = queue.new_folder()
        _, fresh = queue.new_folder()
        other = queue.scratch / "my-own-folder"
        other.mkdir()
        past = time.time() - 31 * 60
        os.utime(old, (past, past))
        os.utime(other, (past, past))
        assert await queue.sweep() == 1
        assert not old.exists() and fresh.exists() and other.exists()

    asyncio.run(scenario())


def test_page_ranges():
    assert parse_pages("1-3, 5, 8-last", 9) == [0, 1, 2, 4, 7, 8]
    assert parse_pages("3 - 1", 3) == [2, 1, 0]
    assert parse_pages("", 2) == [0, 1]
    assert parse_groups("1-2,3", 3) == [[0, 1], [2]]
    for bad in ("0", "4", "x", "-"):
        with pytest.raises(ToolError):
            parse_pages(bad, 3)


# Workflow -------------------------------------------------------------------

def test_workflow_chains_steps(client):
    steps = [
        {"tool": "merge"},
        {"tool": "rotate", "params": {"angle": "90"}},
        {"tool": "page-numbers", "params": {"format": "No {n} of {total}"}},
    ]
    response = client.post(
        "/api/workflows", data={"steps": json.dumps(steps)},
        files=upload([("a.pdf", make_pdf("alpha")), ("b.pdf", make_pdf("beta"))]),
    )
    job = finish(client, response)
    assert job["status"] == "done", job["error"]
    assert len(job["files"]) == 1
    pages = texts(client.get(job["files"][0]["url"]).content)
    assert "alpha" in pages[0] and "No 1 of 2" in pages[0]
    assert "beta" in pages[1] and "No 2 of 2" in pages[1]


def test_workflow_fans_out_and_zips(client):
    steps = [{"tool": "split", "params": {"mode": "every", "every": 1}}, {"tool": "rotate"}]
    job = finish(client, client.post(
        "/api/workflows", data={"steps": json.dumps(steps)},
        files=upload([("a.pdf", make_pdf("1", "2", "3"))]),
    ))
    assert len(job["files"]) == 3
    assert client.get(f"/api/jobs/{job['id']}/zip").content[:2] == b"PK"


def test_workflow_reports_the_failing_step(client):
    steps = [{"tool": "rotate"}, {"tool": "split", "params": {"pages": "9"}}]
    job = finish(client, client.post(
        "/api/workflows", data={"steps": json.dumps(steps)},
        files=upload([("a.pdf", make_pdf("1"))]),
    ))
    assert job["status"] == "error" and job["error"].startswith("Step 2")
    bad = client.post("/api/workflows", data={"steps": '[{"tool": "nope"}]'})
    assert bad.status_code == 422


# PDF tools ------------------------------------------------------------------

def test_merge_split_organize(client):
    _, [merged] = run(client, "merge", [("a.pdf", make_pdf("one")), ("b.pdf", make_pdf("two", "three"))])
    assert texts(merged) == ["one", "two", "three"]
    _, parts = run(client, "split", [("m.pdf", merged)], {"pages": "1-2, 3"})
    assert [texts(part) for part in parts] == [["one", "two"], ["three"]]
    _, [ordered] = run(client, "organize", [("m.pdf", merged)], {"order": "3, blank, 1"})
    assert texts(ordered) == ["three", "", "one"]


def test_rotate_and_crop(client):
    _, [turned] = run(client, "rotate", [("a.pdf", make_pdf("a", "b"))], {"angle": "90", "pages": "2"})
    with fitz.open(stream=turned, filetype="pdf") as doc:
        assert [page.rotation for page in doc] == [0, 90]
    box = {"page": 1, "x": 0, "y": 0, "w": 0.5, "h": 0.25}
    for rotation, expected in ((0, (200, 150)), (90, (300, 100))):
        body = make_pdf("a", rotation=rotation)
        _, [cropped] = run(client, "crop", [("a.pdf", body)], {"boxes": [box]})
        with fitz.open(stream=cropped, filetype="pdf") as doc:
            size = (doc[0].rect.width, doc[0].rect.height)
            assert size == pytest.approx(expected, abs=1)


@pytest.mark.parametrize("rotation", [0, 90])
def test_numbers_and_watermark(client, rotation):
    body = make_pdf("a", rotation=rotation)
    _, [numbered] = run(client, "page-numbers", [("a.pdf", body)], {"format": "Page {n}"})
    with fitz.open(stream=numbered, filetype="pdf") as doc:
        spot = doc[0].search_for("Page 1")[0]
        assert spot.y0 > doc[0].rect.height * 0.85
    _, [marked] = run(client, "watermark", [("a.pdf", body)], {"text": "DRAFT", "angle": 0})
    assert "DRAFT" in texts(marked)[0]
    _, [stamped] = run(client, "watermark", [("a.pdf", body)], {"image": data_url()})
    with fitz.open(stream=stamped, filetype="pdf") as doc:
        assert doc[0].get_images()


def test_sign_and_edit(client):
    stamp = {"page": 1, "type": "image", "x": 0.5, "y": 0.7, "w": 0.3, "h": 0.1, "image": data_url()}
    _, [signed] = run(client, "sign", [("a.pdf", make_pdf("a"))], {"items": [stamp]})
    with fitz.open(stream=signed, filetype="pdf") as doc:
        area = doc[0].get_image_info()[0]["bbox"]
        assert area[0] >= 199 and area[1] >= 419
    items = [
        {"page": 1, "type": "text", "x": 0.1, "y": 0.5, "text": "Added", "size": 18, "color": "#ff0000"},
        {"page": 1, "type": "ink", "points": [[0.1, 0.1], [0.5, 0.5]], "width": 2, "color": "#00ff00"},
        {"page": 1, "type": "rect", "x": 0.1, "y": 0.2, "w": 0.2, "h": 0.1, "color": "#ffff00", "opacity": 0.4},
    ]
    _, [edited] = run(client, "edit", [("a.pdf", make_pdf("a"))], {"items": items})
    assert "Added" in texts(edited)[0]
    with fitz.open(stream=edited, filetype="pdf") as doc:
        assert len(doc[0].get_drawings()) >= 2


def form_pdf() -> bytes:
    with fitz.open() as doc:
        page = doc.new_page()
        for name, kind, top in (
            ("fullname", fitz.PDF_WIDGET_TYPE_TEXT, 100),
            ("agree", fitz.PDF_WIDGET_TYPE_CHECKBOX, 150),
        ):
            widget = fitz.Widget()
            widget.field_name, widget.field_type = name, kind
            widget.rect = fitz.Rect(50, top, 250, top + 20)
            page.add_widget(widget)
        return doc.tobytes()


def test_forms_detect_fill_flatten(client):
    preview = client.post("/api/preview", files={"file": ("f.pdf", form_pdf())}).json()
    assert {field["name"] for field in preview["fields"]} == {"fullname", "agree"}
    values = {"fullname": "Tanjiro", "agree": True}
    job, [filled] = run(client, "forms", [("f.pdf", form_pdf())], {"values": values})
    shown = {field["name"]: field["value"] for field in job["data"]["fields"]}
    assert shown == values
    _, [flat] = run(client, "forms", [("f.pdf", filled)], {"flatten": True})
    with fitz.open(stream=flat, filetype="pdf") as doc:
        assert not list(doc[0].widgets())
        assert "Tanjiro" in doc[0].get_text()


def test_redaction_really_removes_text(client):
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=600)
        page.insert_text((50, 100), "Keep this")
        page.insert_text((50, 200), "SECRET-4471")
        page.insert_text((50, 400), "Boxed words")
        doc.set_metadata({"title": "SECRET-4471"})
        source = doc.tobytes()
    box = {"page": 1, "x": 0, "y": 0.6, "w": 1, "h": 0.1}
    _, [clean] = run(client, "redact", [("a.pdf", source)], {"terms": "secret-4471", "boxes": [box]})
    with fitz.open(stream=clean, filetype="pdf") as doc:
        assert doc[0].get_text().split() == ["Keep", "this"]
        assert not doc.metadata["title"]
        streams = b"".join(
            doc.xref_stream(x) or b"" for x in range(1, doc.xref_length()) if doc.xref_is_stream(x)
        )
        assert b"4471" not in streams


def test_compare(client):
    job, outputs = run(client, "compare", [("a.pdf", make_pdf("same", "old")), ("b.pdf", make_pdf("same", "new"))])
    assert job["data"]["changed_pages"] == [2]
    assert len(texts(outputs[0])) == 2
    assert b"-old" in outputs[1] and b"+new" in outputs[1]


def test_repair(client):
    broken = make_pdf("still here")
    broken = broken[: broken.rfind(b"xref")]
    _, [fixed] = run(client, "repair", [("a.pdf", broken)])
    assert texts(fixed) == ["still here"]
    job = finish(client, client.post("/api/tools/repair", files=upload([("a.pdf", b"not a pdf")])))
    assert job["status"] == "error"


def test_protect_and_unlock(client):
    _, [locked] = run(client, "protect", [("a.pdf", make_pdf("private"))], {"password": "pass word"})
    with fitz.open(stream=locked, filetype="pdf") as doc:
        assert doc.needs_pass and doc.authenticate("pass word")
        assert "AES" in doc.metadata["encryption"] and "256" in doc.metadata["encryption"]
    wrong = client.post("/api/tools/unlock", data={"params": '{"password": "no"}'}, files=upload([("a.pdf", locked)]))
    assert finish(client, wrong)["status"] == "error"
    _, [opened] = run(client, "unlock", [("a.pdf", locked)], {"password": "pass word"})
    assert texts(opened) == ["private"]


def test_compress_never_grows_the_file(client):
    source = make_pdf("small")
    _, [small] = run(client, "compress", [("a.pdf", source)], {"level": "screen"})
    assert len(small) <= len(source) and texts(small) == ["small"]


# Conversions ----------------------------------------------------------------

def test_images_both_ways(client):
    _, pages = run(client, "pdf-to-jpg", [("a.pdf", make_pdf("a", "b"))], {"dpi": 72})
    assert len(pages) == 2 and Image.open(io.BytesIO(pages[0])).size == (400, 600)
    files = [("a.png", make_image()), ("b.jpg", make_image(kind="JPEG"))]
    _, [pdf] = run(client, "jpg-to-pdf", files, {"paper": "a4"})
    assert len(texts(pdf)) == 2


def test_scan_straightens_a_photo(client):
    photo = Image.new("RGB", (900, 1200), "#303030")
    ImageDraw.Draw(photo).polygon([(150, 120), (760, 180), (720, 1080), (110, 1010)], fill="white")
    buffer = io.BytesIO()
    photo.save(buffer, "PNG")
    job, [pdf] = run(client, "scan-to-pdf", [("p.png", buffer.getvalue())], {"look": "original"})
    assert "1 of 1" in job["data"]["text"]
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        area = fitz.Rect(doc[0].get_image_info()[0]["bbox"])
        middle = doc[0].get_pixmap(clip=area + (8, 8, -8, -8))
        assert min(middle.samples) > 200  # the dark desk is gone


def test_pdf_to_excel_keeps_formulas_as_text(client):
    from openpyxl import load_workbook

    with fitz.open() as doc:
        page = doc.new_page()
        cells = [["Item", "Price"], ["=1+1", "1,250.50"]]
        for r, row in enumerate(cells):
            for c, value in enumerate(row):
                area = fitz.Rect(50 + c * 120, 50 + r * 30, 170 + c * 120, 80 + r * 30)
                page.draw_rect(area)
                page.insert_text((area.x0 + 5, area.y1 - 10), value)
        source = doc.tobytes()
    job, [book] = run(client, "pdf-to-excel", [("a.pdf", source)])
    sheet = load_workbook(io.BytesIO(book)).active
    assert sheet["A2"].value == "=1+1" and sheet["A2"].data_type == "s"
    assert sheet["B2"].value == 1250.5
    assert "Item\tPrice" in job["data"]["tsv"]


def test_pdf_to_office_and_markdown(client):
    from docx import Document
    from pptx import Presentation

    source = [("a.pdf", make_pdf("Hello world"))]
    _, [word] = run(client, "pdf-to-word", source)
    document = Document(io.BytesIO(word))
    everything = [p.text for p in document.paragraphs]
    everything += [c.text for t in document.tables for row in t.rows for c in row.cells]
    assert "Hello world" in " ".join(everything)
    _, [deck] = run(client, "pdf-to-powerpoint", source)
    slide = Presentation(io.BytesIO(deck)).slides[0]
    assert "Hello world" in " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
    _, [markdown] = run(client, "pdf-to-markdown", source)
    assert "Hello world" in markdown.decode("utf-8")


def test_html_is_made_safe():
    page = prepare_html(b"<head><meta http-equiv='refresh' content='0;url=file:///x'></head>Hi")
    assert "refresh" not in page and "default-src 'none'" in page


def test_ai_tools_with_a_fake_model(client, monkeypatch):
    async def fake_chat(self, system, user, timeout=600):
        return user.replace("Hello", "Bonjour") if "Translate" in system else "A short summary"

    monkeypatch.setattr(AIClient, "chat", fake_chat)
    source = [("a.pdf", make_pdf("Hello world", "Hello again"))]
    job, [summary] = run(client, "ai-summarize", source)
    assert summary == b"A short summary" and job["data"]["text"] == "A short summary"
    _, [translated] = run(client, "ai-translate", source, {"language": "French"})
    pages = texts(translated)
    assert "Bonjour" in pages[0] and "Bonjour" in pages[1] and "Hello" not in "".join(pages)


def test_split_text_loses_nothing():
    text = "\n".join(f"line {n}" for n in range(500))
    parts = split_text(text, 300)
    assert all(len(part) <= 300 for part in parts)
    assert " ".join(parts).split() == text.split()


# Optional programs ----------------------------------------------------------

@needs("libreoffice")
def test_office_to_pdf(client):
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation

    document, book, deck = Document(), Workbook(), Presentation()
    document.add_paragraph("Hello Word")
    book.active["A1"] = "Hello Excel"
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "Hello Slides"
    for tool, name, item, expected in (
        ("word-to-pdf", "a.docx", document, "Hello Word"),
        ("excel-to-pdf", "a.xlsx", book, "Hello Excel"),
        ("powerpoint-to-pdf", "a.pptx", deck, "Hello Slides"),
    ):
        buffer = io.BytesIO()
        item.save(buffer)
        _, [pdf] = run(client, tool, [(name, buffer.getvalue())])
        assert expected in " ".join(texts(pdf)[0].split())


@needs("ghostscript")
def test_pdfa(client):
    _, [archive] = run(client, "pdf-to-pdfa", [("a.pdf", make_pdf("keep"))])
    with fitz.open(stream=archive, filetype="pdf") as doc:
        assert "pdfaid" in doc.get_xml_metadata()


@needs("tesseract")
def test_ocr(client):
    with fitz.open(stream=make_pdf("HELLO SCANNER"), filetype="pdf") as doc:
        picture = doc[0].get_pixmap(dpi=200).tobytes("png")
    _, outputs = run(client, "ocr", [("a.png", picture)], {"languages": "eng"})
    assert "HELLO" in texts(outputs[0])[0].upper()


def test_html_to_pdf(client):
    _, [pdf] = run(client, "html-to-pdf", [("a.html", b"<h1>Hello page</h1>")])
    assert "Hello page" in " ".join(texts(pdf)[0].split())


# Frontend -------------------------------------------------------------------

def test_frontend_is_served_without_external_assets(client):
    page = client.get("/")
    assert page.status_code == 200 and "General Purpose Tools" in page.text
    assert not re.search(r"(?:src|href)=[\"']https?://|url\(\s*[\"']?https?://|@import", page.text)
    manifest = client.get("/manifest.json").json()
    assert manifest["short_name"] == "GPT"
    for icon in manifest["icons"]:
        body = client.get(icon["src"]).content
        width = Image.open(io.BytesIO(body)).size[0]
        assert icon["sizes"] == f"{width}x{width}"
    assert client.get("/sw.js").status_code == 200


def test_frontend_knows_every_tool_and_field_type(client):
    page = client.get("/").text
    badges = page.split("const BADGES = {", 1)[1].split("};", 1)[0]
    known = set(re.findall(r"'?([a-z][a-z-]*)'?: '", badges))
    listed = client.get("/api/tools").json()
    assert known == {tool["id"] for tool in listed} | {"workflow"}
    assert {field["type"] for tool in listed for field in tool["fields"]} <= {
        "text", "number", "select", "checkbox", "textarea", "color", "password",
        "image", "pages", "canvas", "form",
    }


def test_preview(client):
    preview = client.post("/api/preview", files={"file": ("a.pdf", make_pdf("a", "b"))}).json()
    assert preview["pages"] == [[400, 600], [400, 600]]
    image = client.get(f"/api/preview/{preview['id']}/2.png?width=200")
    assert Image.open(io.BytesIO(image.content)).size[0] == 200
    assert client.get(f"/api/preview/{preview['id']}/3.png").status_code == 404
    assert client.get("/api/preview/nope/1.png").status_code == 404
    assert client.post("/api/preview", files={"file": ("a.pdf", b"junk")}).status_code == 422
