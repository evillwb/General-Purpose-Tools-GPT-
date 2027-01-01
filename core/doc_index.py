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
        for encoding in ("utf-8-sig", "gb18030", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                pass
        else:
            text = raw.decode("utf-8", errors="replace")
        yield "Document", text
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
        return self.add_many([(name, raw)])[0]

    def add_many(self, documents):
        results = []
        with closing(self.store._connect()) as db, db:
            for name, raw in documents:
                results.append(self._insert(db, name, raw))
        return results

    def _insert(self, db, name, raw):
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
        stop = set(
            "a an and are as at be by do does for from how i in is it of on or that the this to was were what when where which who why with".split()
        )
        words = list(
            dict.fromkeys(w for w in re.findall(r"\w+", q.lower()) if w not in stop)
        )[:40]
        if not words or ids == []:
            return []
        args = list(ids or [])
        scope = " AND doc_id IN (" + ",".join("?" for _ in args) + ")" if args else ""
        cjk = any(re.search(r"[\u3040-\u30ff\u3400-\u9fff]", w) for w in words)
        rows = {}
        with closing(self.store._connect()) as db:
            for join in (" AND ", " OR "):
                if cjk:
                    terms = list(
                        dict.fromkeys(
                            pair
                            for w in words
                            for pair in (
                                [w]
                                if join == " AND " or len(w) < 3 or w.isascii()
                                else [w[i : i + 2] for i in range(len(w) - 1)]
                            )
                        )
                    )[:64]
                    hits = "+".join(["(instr(lower(content),?)>0)"] * len(terms))
                    query = f"SELECT rowid,doc_id,filename,page_or_section,content,content,({hits}) AS hits FROM docs WHERE hits>=?{scope} ORDER BY hits DESC LIMIT 6"
                    values = [*terms, len(terms) if join == " AND " else 1, *args]
                else:
                    query = f"SELECT rowid,doc_id,filename,page_or_section,content,snippet(docs,4,'','',' … ',42),bm25(docs) FROM docs WHERE docs MATCH ?{scope} ORDER BY bm25(docs) LIMIT 6"
                    values = [join.join('"' + w + '"' for w in words), *args]
                for key, k, n, p, c, s, _ in db.execute(query, values):
                    if cjk:
                        i = max(
                            0,
                            min(c.lower().index(t) for t in terms if t in c.lower())
                            - 65,
                        )
                        s = c[i : i + 240]
                    rows[key] = dict(
                        doc_id=k, filename=n, page_or_section=p, content=c, snippet=s
                    )
                if len(rows) >= 3:
                    break
        return list(rows.values())[:6]
