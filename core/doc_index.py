"""Per-installation FTS5 document search. No vector service required."""

import io
import re
import time
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

from .queue import ToolError


def sections(filename, raw):
    kind = Path(filename).suffix.lower()
    if kind == ".pdf":
        import pymupdf

        from routers._common import FITZ_LOCK

        with FITZ_LOCK, pymupdf.open(stream=raw, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) > 2000:
                raise ValueError
            for i, p in enumerate(pdf, 1):
                yield f"Page {i}", p.get_text()
    elif kind == ".docx":
        import docx

        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(e.file_size for e in z.infolist()) > 64000000:
                raise ValueError
        doc = docx.Document(io.BytesIO(raw))
        yield "Document", "\n".join(p.text for p in doc.paragraphs)
        for i, t in enumerate(doc.tables, 1):
            yield f"Table {i}", "\n".join(c.text for row in t.rows for c in row.cells)
    elif kind in {".txt", ".md"}:
        yield "Document", raw.decode("utf-8-sig")
    else:
        raise ValueError


class DocIndex:
    def __init__(self, store):
        self.store = store
        with closing(store._connect()) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(doc_id UNINDEXED,filename UNINDEXED,page_or_section UNINDEXED,chunk_index UNINDEXED,content,created_at UNINDEXED)"
            )

    def add(self, name, raw):
        key = uuid.uuid4().hex
        now = time.time()
        chunks = []
        try:
            for label, text in sections(name, raw):
                for i in range(0, len(text), 960):
                    part = text[i : i + 1100].strip()
                    if part:
                        chunks.append((key, name, label, len(chunks), part, now))
                    if len(chunks) > 10000:
                        raise ValueError
                    if i + 1100 >= len(text):
                        break
        except Exception as exc:
            raise ToolError(
                "Cannot index this document. Check its format and size."
            ) from exc
        if not chunks:
            raise ToolError("No text found. Run OCR first.")
        with closing(self.store._connect()) as db, db:
            db.executemany("INSERT INTO docs VALUES(?,?,?,?,?,?)", chunks)
        return dict(doc_id=key, filename=name, chunks=len(chunks), created_at=now)

    def list(self):
        with closing(self.store._connect()) as db:
            return [
                dict(doc_id=k, filename=n, chunks=c, created_at=t)
                for k, n, c, t in db.execute(
                    "SELECT doc_id,filename,count(*),created_at FROM docs GROUP BY doc_id ORDER BY created_at DESC"
                )
            ]

    def delete(self, key):
        with closing(self.store._connect()) as db, db:
            return db.execute("DELETE FROM docs WHERE doc_id=?", (key,)).rowcount

    def search(self, q, ids=None):
        words = list(dict.fromkeys(re.findall(r"\w+", q)))[:40]
        if not words or ids == []:
            return []
        sql = "SELECT doc_id,filename,page_or_section,content,snippet(docs,4,'','',' … ',42) FROM docs WHERE docs MATCH ?"
        args = [" OR ".join('"' + w + '"' for w in words)]
        if ids:
            sql += " AND doc_id IN (" + ",".join("?" for _ in ids) + ")"
            args.extend(ids)
        with closing(self.store._connect()) as db:
            return [
                dict(doc_id=k, filename=n, page_or_section=p, content=c, snippet=s)
                for k, n, p, c, s in db.execute(
                    sql + " ORDER BY bm25(docs) LIMIT 6", args
                )
            ]
