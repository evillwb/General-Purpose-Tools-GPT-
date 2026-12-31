"""Windows desktop client. Uses the in-process queue, never an HTTP server."""

import asyncio
import ctypes
import io
import re
import shutil
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pymupdf
from PIL import Image, ImageTk

from core.version import VERSION
from core.icons import icon_png
from core.paths import safe_filename, safe_suffix
from core.queue import FileRef, ToolError
from core.settings import BASE_DIR

BG, PANEL, TILE, INK, DIM, LILAC, GREEN, RED = (
    "#10121a",
    "#191c28",
    "#252939",
    "#f3f4ff",
    "#a7afc7",
    "#b8a5ff",
    "#69e2c0",
    "#ff9ba9",
)
FONT = "Segoe UI"


def label(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        font=(FONT, size, "bold" if bold else "normal"),
        bg=parent["bg"],
        fg=color,
        anchor="w",
        justify="left",
        **kw,
    )


def button(parent, text, fn, color=INK, bg=TILE, **kw):
    return tk.Button(
        parent,
        text=text,
        command=fn,
        relief="flat",
        bd=0,
        bg=bg,
        fg=color,
        activebackground="#433965",
        activeforeground="white",
        cursor="hand2",
        anchor="w",
        font=(FONT, 10, "bold"),
        padx=13,
        pady=8,
        **kw,
    )


def field(parent, **kw):
    return tk.Entry(
        parent,
        relief="flat",
        bg=TILE,
        fg=INK,
        insertbackground=INK,
        font=(FONT, 11),
        highlightthickness=1,
        highlightbackground="#363a4c",
        highlightcolor=LILAC,
        **kw,
    )


def scroll(parent, bg):
    area = tk.Frame(parent, bg=bg)
    area.pack(fill="both", expand=True)
    canvas = tk.Canvas(area, bg=bg, highlightthickness=0)
    bar = ttk.Scrollbar(area, orient="vertical", command=canvas.yview)
    bar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    canvas.configure(yscrollcommand=bar.set)
    inner = tk.Frame(canvas, bg=bg)
    handle = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(handle, width=e.width))
    inner.bind(
        "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    inner.canvas = canvas
    return inner


def tool_icons(tools):
    html = (BASE_DIR / "static/index.html").read_text(encoding="utf8")
    paths = dict(
        re.findall(
            r"'?([a-z-]+)'?: '([^']+)'",
            html.split("const BADGES = {")[1].split("};")[0],
        )
    )
    colors = [GREEN, "#ffa0c6", "#c4a4ff", "#78beff", "#ffc477", "#ff96a3"]
    groups = {}
    images = {}
    for t in tools:
        color = colors[groups.setdefault(t.category, len(groups)) % len(colors)]
        badge = paths.get(t.id, "M4 4h16v16H4z")
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24"><path fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="{badge}"/></svg>'
        with pymupdf.open(stream=svg.encode(), filetype="svg") as doc:
            pix = doc[0].get_pixmap(alpha=True)
            images[t.id] = ImageTk.PhotoImage(
                Image.open(io.BytesIO(pix.tobytes("png")))
            )
    return images


class Desktop:
    def __init__(self, root, app, loop):
        self.root = root
        self.loop = loop
        self.queue = app.state.queue
        self.tools = app.state.registry.tools
        self.exitcode = None
        self.current = None
        self.files = []
        self.controls = {}
        root.title("GPT  //  General Purpose Tools    " + VERSION)
        root.geometry("1100x770")
        root.minsize(840, 560)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.logo = ImageTk.PhotoImage(
            Image.open(io.BytesIO(icon_png(180))).resize((44, 44))
        )
        root.iconphoto(True, self.logo)
        self.icons = tool_icons(self.tools.values())
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            foreground=INK,
            background=TILE,
            arrowcolor=INK,
            fieldbackground=TILE,
            padding=6,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", TILE)],
            foreground=[("readonly", INK)],
            selectbackground=[("readonly", TILE)],
            selectforeground=[("readonly", INK)],
        )
        style.configure(
            "Vertical.TScrollbar",
            background=TILE,
            troughcolor=PANEL,
            bordercolor=PANEL,
            arrowcolor=DIM,
            arrowsize=11,
        )
        style.configure(
            "Horizontal.TProgressbar",
            background=LILAC,
            troughcolor=TILE,
            bordercolor=TILE,
        )
        self.left = tk.Frame(root, bg=PANEL, width=286)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)
        brand = label(
            self.left,
            "   GPT   /   Tools",
            15,
            INK,
            True,
            image=self.logo,
            compound="left",
        )
        brand.pack(fill="x", padx=15, pady=14)
        button(self.left, "Download history", self.history, LILAC).pack(
            fill="x", padx=13, pady=3
        )
        button(self.left, "Jobs and results", self.jobs, GREEN).pack(
            fill="x", padx=13, pady=3
        )
        button(self.left, "Web dashboard & sharing", lambda: self.close(20), DIM).pack(
            side="bottom", fill="x", padx=13, pady=14
        )
        label(self.left, "FIND A TOOL     /     CTRL + K", 9, DIM, True).pack(
            anchor="w", padx=16, pady=(18, 6)
        )
        self.search = field(self.left)
        self.search.pack(fill="x", padx=13, ipady=6, pady=(0, 10))
        self.search.bind("<KeyRelease>", lambda e: self.filter())
        root.bind(
            "<Control-k>",
            lambda e: (self.search.focus_set(), self.search.select_range(0, "end")),
        )
        self.nav = scroll(self.left, PANEL)
        self.filter()
        footer = tk.Frame(root, bg=PANEL)
        footer.pack(side="bottom", fill="x")
        self.status = button(footer, "Ready", self.jobs, GREEN, PANEL)
        self.status.pack(fill="x", padx=10, pady=5)
        self.progress = ttk.Progressbar(footer, maximum=100)
        self.progress.pack(fill="x")
        self.body = scroll(root, BG)
        root.bind_all("<MouseWheel>", self.wheel)
        self.open(self.tools["download"])
        self.snapshot = None

    def wheel(self, event):
        if isinstance(event.widget, (tk.Text, ttk.Combobox)):
            return
        target = (
            self.nav
            if event.x_root < self.left.winfo_rootx() + self.left.winfo_width()
            else self.body
        )
        if target.winfo_height() > target.canvas.winfo_height():
            target.canvas.yview_scroll(-int(event.delta / 120) * 2, "units")

    def filter(self):
        for c in self.nav.winfo_children():
            c.destroy()
        last = None
        q = self.search.get().lower().strip()
        for t in self.tools.values():
            if q not in (t.name + " " + t.category + " " + t.description).lower():
                continue
            if t.category != last:
                label(self.nav, t.category.upper(), 9, DIM, True).pack(
                    anchor="w", padx=17, pady=(12, 4)
                )
                last = t.category
            button(
                self.nav,
                "   " + t.name,
                lambda tool=t: self.open(tool),
                INK,
                PANEL,
                image=self.icons[t.id],
                compound="left",
            ).pack(fill="x", padx=6)
        self.nav.canvas.yview_moveto(0)

    def page(self, name, description, mode):
        self.mode = mode
        for c in self.body.winfo_children():
            c.destroy()
        self.body.canvas.yview_moveto(0)
        panel = tk.Frame(self.body, bg=BG)
        panel.pack(fill="x", padx=30, pady=23)
        label(panel, "GPT    /    DESKTOP", 9, LILAC, True).pack(fill="x")
        label(panel, name, 21, INK, True).pack(fill="x", pady=(3, 4))
        label(panel, description, 10, DIM, wraplength=485).pack(fill="x", pady=(0, 20))
        return panel

    def open(self, t):
        self.current = t
        self.files = []
        self.controls = {}
        p = self.page(t.name, t.description, "tool")
        if any(
            f["type"] in ("form", "canvas")
            and (f.get("required") or f["type"] == "form")
            for f in t.fields
        ):
            label(
                p, "This tool uses the visual editor in the web dashboard.", 11, DIM
            ).pack(anchor="w")
            button(p, "Open dashboard", lambda: self.close(20), LILAC).pack(
                anchor="w", pady=10
            )
            return
        if any(f["type"] in ("image", "canvas") for f in t.fields):
            label(
                p,
                "For image overlays and drawing, open the web dashboard.",
                10,
                DIM,
                wraplength=475,
            ).pack(anchor="w", pady=6)
        if t.accept:
            caption = label(p, "No files selected", 10, DIM, wraplength=480)

            def pick():
                paths = filedialog.askopenfilenames(
                    filetypes=[
                        ("Supported files", " ".join("*" + s for s in t.accept)),
                        ("All files", "*.*"),
                    ]
                )
                if paths:
                    self.files = list(map(Path, paths))
                    caption.config(text=", ".join(f.name for f in self.files))

            button(
                p, "Select files" if t.multiple else "Select file", pick, LILAC
            ).pack(anchor="w")
            caption.pack(fill="x", pady=7)
        for f in t.fields:
            kind = f["type"]
            if kind in ("canvas", "image"):
                continue
            if kind != "checkbox":
                label(p, f["label"], 10, INK, True).pack(fill="x", pady=(9, 4))
            if kind == "select":
                pairs = f["options"]
                box = ttk.Combobox(
                    p, values=[v for k, v in pairs], state="readonly", font=(FONT, 10)
                )
                box.current(
                    next((i for i, (k, v) in enumerate(pairs) if k == f["default"]), 0)
                )
                box.bind("<MouseWheel>", lambda e: "break")
                get = lambda b=box, a=pairs: a[b.current()][0]
            elif kind == "checkbox":
                val = tk.BooleanVar(value=bool(f["default"]))
                box = tk.Checkbutton(
                    p,
                    text=f["label"],
                    variable=val,
                    font=(FONT, 10),
                    bg=BG,
                    fg=INK,
                    activebackground=BG,
                    activeforeground=INK,
                    selectcolor=TILE,
                    anchor="w",
                )
                get = val.get
            elif kind == "textarea":
                box = tk.Text(
                    p,
                    height=4,
                    width=35,
                    wrap="word",
                    bg=TILE,
                    fg=INK,
                    insertbackground=INK,
                    relief="flat",
                    font=(FONT, 11),
                    padx=10,
                    pady=7,
                )
                box.insert("1.0", str(f["default"]))
                get = lambda b=box: b.get("1.0", "end-1c")
            else:
                box = field(p, show="*" if kind == "password" else "")
                box.insert(0, str(f["default"]))
                get = box.get
            box.pack(fill="x", ipady=4, pady=(0, 5))
            self.controls[f["name"]] = get
            if f.get("help"):
                label(p, f["help"], 9, DIM, wraplength=480).pack(fill="x")
        if t.id == "html-to-pdf":
            label(
                p,
                "For a live URL, use the web dashboard. Desktop accepts saved HTML.",
                10,
                DIM,
                wraplength=490,
            ).pack(anchor="w")
        button(
            p,
            "Start download" if t.id == "download" else "Search episodes" if t.id == "anime" else "Run tool",
            self.submit,
            BG,
            LILAC,
        ).pack(anchor="w", pady=17)
        label(
            p,
            "Results appear in Jobs and results. Save copies within 30 minutes.",
            10,
            DIM,
            wraplength=470,
        ).pack(fill="x")

    def submit(self):
        tool = self.current
        params = {key: get() for key, get in self.controls.items()}
        paths = self.files[:]
        if tool.id == "html-to-pdf" and not paths:
            messagebox.showinfo(
                "HTML input",
                "Choose a saved page or use Web dashboard & sharing for URLs.",
            )
            return
        if tool.id == "download" and not params["url"].strip():
            messagebox.showinfo("Downloader", "Paste a public media link first.")
            return
        try:
            tool.check_files([FileRef(f, f.name) for f in paths])
            if len(paths) > 200 or sum(f.stat().st_size for f in paths) > 500 * 1024**2:
                raise ToolError("Choose at most 200 files totaling up to 500 MB.")
        except (OSError, ToolError) as e:
            messagebox.showerror("Check selection", str(e))
            return

        self.enqueue(tool, paths, params)

    def enqueue(self, tool, paths, params):
        async def run(ctx):
            files = []
            for src in paths:
                tmp = ctx.temp(safe_suffix(src.name))
                await ctx.thread(shutil.copyfile, src, tmp)
                files.append(FileRef(tmp, safe_filename(src.name)))
            await tool.handler(ctx, files, params)

        async def submit():
            key, folder = self.queue.new_folder()
            self.queue.submit(key, folder, tool.id, run)
            self.jobs()

        self.loop.create_task(submit())

    def card(self, parent, name, detail):
        card = tk.Frame(parent, bg=PANEL, padx=16, pady=13)
        card.pack(fill="x", pady=5)
        label(card, name, 11, INK, True, wraplength=460).pack(fill="x")
        label(card, detail, 10, DIM, wraplength=460).pack(fill="x", pady=4)
        return card

    def file(self, card, path, name, entry=None):
        line = tk.Frame(card, bg=PANEL)
        line.pack(fill="x", pady=4)
        if entry:
            button(
                line, "Delete", lambda: self.erase("this download", entry=entry), RED
            ).pack(side="right", padx=3)
        if path:
            button(line, "Save as…", lambda: self.save(path, name), GREEN).pack(
                side="right", padx=3
            )
        label(
            line, name if path else "Temporary copy expired", 10, DIM, wraplength=275
        ).pack(fill="x")

    def save(self, path, name):
        dest = filedialog.asksaveasfilename(
            initialfile=name, defaultextension=Path(name).suffix
        )
        if not dest:
            return
        try:
            shutil.copyfile(path, dest)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc))

    def jobs(self):
        p = self.page(
            "Jobs and results",
            "Save files before their 30-minute expiry. You can run another tool while jobs are queued.",
            "jobs",
        )
        for job in reversed(list(self.queue.jobs.values())):
            card = self.card(p, self.tools[job.tool].name, job.error or job.message)
            if job.active:
                button(card, "Cancel", lambda j=job: self.queue.cancel(j), RED).pack(
                    anchor="w"
                )
            if job.status == "done" and "anime" in job.data:
                results = job.data["anime"]
                for episode in results["choices"]:
                    params = {**results["options"], "selected": episode["id"], "episode":episode["episode"],"last":0}
                    label(card, episode["source"] + " · " + episode["title"], 10, DIM, wraplength=460).pack(fill="x")
                    button(card, "Download", lambda opts=params: self.enqueue(self.tools["anime"], [], opts), LILAC).pack(anchor="w")
            text = job.data.get("text", "")
            if text and not job.active:
                label(card, text[:1200], 10, DIM, wraplength=460).pack(fill="x")
            for item in job.files:
                if not item.deleted:
                    self.file(card, item.path, item.name, item.history_id)
        if not self.queue.jobs:
            label(p, "No jobs yet.", 11, DIM).pack(anchor="w")

    def history(self, day="All dates"):
        p = self.page(
            "Download history",
            "Delete individual downloads or clear a calendar day. Files saved outside the Hub are kept.",
            "history",
        )
        rows = self.queue.history.list()
        days = list(dict.fromkeys(r["day"] for r in rows))
        if day not in days:
            day = "All dates"
        self.day = day
        controls = tk.Frame(p, bg=BG)
        controls.pack(fill="x", pady=5)
        dates = ttk.Combobox(
            controls,
            values=["All dates"] + days,
            state="readonly",
            width=15,
            font=(FONT, 10),
        )
        dates.set(day)
        dates.pack(side="left")
        dates.bind("<<ComboboxSelected>>", lambda e: self.history(dates.get()))
        limit = rows[0]["id"] if rows else 0
        if day != "All dates":
            button(
                controls,
                "Delete date",
                lambda: self.erase("downloads for " + day, day=day, before=limit),
                RED,
            ).pack(side="left", padx=8)
        if rows:
            button(
                controls,
                "Clear all history",
                lambda: self.erase(
                    "all downloads across every date", all_dates=True, before=limit
                ),
                RED,
            ).pack(side="right")
        else:
            label(p, "No completed downloads yet.", 11, DIM).pack(anchor="w", pady=14)
        for r in rows:
            if day != "All dates" and day != r["day"]:
                continue
            detail = datetime.fromtimestamp(r["completed"]).strftime(
                "%Y-%m-%d   %H:%M"
            ) + "    ·    %.2f MB" % (r["size"] / 1048576)
            card = self.card(p, r["name"], detail)
            path = None
            if r["available"]:
                from fastapi import HTTPException

                try:
                    path = self.queue.history.file(r["id"])[0]
                except HTTPException:
                    pass
            self.file(card, path, r["name"], r["id"])

    def erase(self, what, **params):
        if not messagebox.askyesno(
            "Delete downloads",
            "Delete "
            + what
            + " and temporary copies? Saved files outside the Hub are kept.",
            default="no",
        ):
            return
        result = self.queue.history.remove(self.queue, **params)
        if result["failed"]:
            messagebox.showwarning("File in use", "Close the file and try again.")
        if self.mode == "jobs":
            self.jobs()
        else:
            self.history(self.day)

    def tick(self):
        # Drain a few I/O completions per frame to keep transfers responsive.
        for _ in range(4):
            self.loop.call_soon(self.loop.stop)
            self.loop.run_forever()
        jobs = list(self.queue.jobs.values())
        state = [(j.id, j.status) for j in jobs]
        if self.snapshot != state:
            self.snapshot = state
            if self.mode == "jobs":
                self.jobs()
            elif self.mode == "history":
                self.history(self.day)
        busy = [j for j in jobs if j.active]
        if busy:
            j = busy[0]
            note = f"{j.progress}%    {j.message}    ·    {len(busy)} active / queued"
        else:
            note = f"Jobs    /    {len(jobs)} recent    ·    Desktop mode"
        self.status.config(text=note)
        self.progress["value"] = busy[0].progress if busy else 0
        if self.exitcode is None:
            self.root.after(12 if busy else 65, self.tick)
        else:
            self.root.quit()

    def close(self, code=0):
        if any(j.active for j in self.queue.jobs.values()) and not messagebox.askyesno(
            "Stop active jobs?",
            "Leaving desktop mode stops queued and active jobs. Continue?",
            default="no",
        ):
            return
        if code and not messagebox.askyesno(
            "Web dashboard",
            "Switch to the browser interface? This starts a localhost server. Phone access remains off until you enable it. Save any unsaved job results first.",
            default="no",
        ):
            return
        self.exitcode = code


def main(app, check=False):
    if sys.platform == "win32":
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    if check:
        root.withdraw()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    lifespan = app.router.lifespan_context(app)
    loop.run_until_complete(lifespan.__aenter__())
    try:
        ui = Desktop(root, app, loop)
        if check:
            assert len(ui.icons) == len(ui.tools)
            assert ui.controls["preset"]() == "best"
            for tool in ui.tools.values():
                ui.open(tool)
            ui.jobs()
            ui.history()
            root.update_idletasks()
            print("DESKTOP OK - native tools, jobs and download history", flush=True)
            return 0
        ui.tick()
        root.mainloop()
        return ui.exitcode or 0
    finally:
        loop.run_until_complete(lifespan.__aexit__(None, None, None))
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()
        root.destroy()
