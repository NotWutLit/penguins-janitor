"""Desktop window for organize.py: pick folders, scan, review, apply, undo."""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import organize

ON, OFF = "☑", "☐"


class App:
    def __init__(self, root):
        self.root = root
        self.moves = {}  # tree row id -> (src, dst)
        self.dest_root = None  # destination folder of the shown scan
        self.queue = queue.SimpleQueue()  # work handed from background threads to the Tk thread
        root.title("Clean Folder — sort your uni files")
        root.geometry("1000x600")
        root.minsize(700, 400)

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        self.src = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.dest = tk.StringVar(value=str(Path.home() / "Documents" / "Uni"))
        for row, (label, var) in enumerate([("Messy folder:", self.src), ("Put sorted files in:", self.dest)]):
            ttk.Label(top, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Entry(top, textvariable=var).grid(row=row, column=1, sticky="ew", padx=6)
            ttk.Button(top, text="Browse…", command=lambda v=var: self.browse(v)).grid(row=row, column=2)
        top.columnconfigure(1, weight=1)

        bar = ttk.Frame(root, padding=(10, 0))
        bar.pack(fill="x")
        self.buttons = {
            "courses": ttk.Button(bar, text="Edit my courses", command=self.edit_courses),
            "scan": ttk.Button(bar, text="Scan", command=self.scan),
            "apply": ttk.Button(bar, text="Move ticked files", command=self.apply, state="disabled"),
            "undo": ttk.Button(bar, text="Undo last move", command=self.undo),
        }
        for b in self.buttons.values():
            b.pack(side="left", padx=(0, 6))

        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, columns=("ok", "from", "to"), show="headings", selectmode="none")
        for col, text, width in [("ok", "", 30), ("from", "File", 300), ("to", "Will move to", 600)]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, stretch=col != "ok", anchor="center" if col == "ok" else "w")
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self.toggle)
        self.tree.bind("<space>", self.toggle)
        self.tree.bind("<Double-1>", self.edit_row)

        bottom = ttk.Frame(root, padding=10)
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, length=200)
        self.progress.pack(side="right")
        self.status = tk.StringVar(value="Checking the AI model…")
        ttk.Label(bottom, textvariable=self.status).pack(side="left")

        self.busy(True)
        self.drain()
        self.background(self.check_model)

    # --- helpers ---------------------------------------------------------------
    def background(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def ui(self, fn, *args, **kw):
        self.queue.put(lambda: fn(*args, **kw))  # Tk is not thread-safe: only the Tk thread touches widgets

    def drain(self):
        try:
            while not self.queue.empty():
                self.queue.get()()
        finally:
            self.root.after(50, self.drain)

    def busy(self, on):
        for name, b in self.buttons.items():
            b.configure(state="disabled" if on or (name == "apply" and not self.moves) else "normal")

    def say(self, text):
        self.ui(self.status.set, text)

    def browse(self, var):
        folder = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if folder:
            var.set(folder)

    def edit_courses(self):
        organize.load_courses()  # creates the file from the template if missing
        if sys.platform == "win32":
            os.startfile(organize.COURSES_FILE)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(organize.COURSES_FILE)])
        messagebox.showinfo("Your courses", "Write one course per line, save the file, then press Scan.\n\n"
                            "Example:\nCSCI 1301 Intro to Programming | Java, loops, arrays")

    # --- model setup -----------------------------------------------------------
    def check_model(self):
        import ollama
        self.say("Starting the AI…")
        if not organize.ensure_ollama():
            self.ui(self.no_ollama)
            return
        names = {m.model for m in ollama.list().models}
        missing = [m for m in (organize.MODEL, organize.EMBED_MODEL) if m not in names and m + ":latest" not in names]
        if missing:
            self.ui(self.offer_download, missing)
        else:
            self.say("Ready. Pick your folders, then press Scan.")
            self.ui(self.busy, False)

    def no_ollama(self):
        self.status.set("Ollama is not running.")
        if messagebox.askyesno("Ollama needed", "Clean Folder uses Ollama to run the AI on your own computer.\n\n"
                               "Open the Ollama download page? Install it, then restart Clean Folder."):
            webbrowser.open("https://ollama.com/download")

    def offer_download(self, missing):
        size = "about 3.6 GB" if organize.MODEL in missing else "about 270 MB"
        if messagebox.askyesno("Download the AI model", f"Clean Folder needs {' and '.join(missing)} "
                               f"({size}, one time only). Download now?"):
            self.background(lambda: self.download_model(missing))
        else:
            self.status.set(f"Model missing. In a terminal run: ollama pull {missing[0]}")

    def download_model(self, missing):
        import ollama
        try:
            for model in missing:
                for part in ollama.pull(model, stream=True):
                    if part.total:
                        self.ui(self.progress.configure, value=100 * (part.completed or 0) / part.total)
                        self.say(f"Downloading {model}… {(part.completed or 0) >> 20} / {part.total >> 20} MB")
        except Exception as e:
            self.say(f"Download failed: {e}")
            return
        self.ui(self.progress.configure, value=0)
        self.say("Ready. Pick your folders, then press Scan.")
        self.ui(self.busy, False)

    # --- scan / apply / undo ---------------------------------------------------
    def scan(self):
        src, dest = Path(self.src.get()), Path(self.dest.get())
        if not src.is_dir():
            messagebox.showerror("Folder not found", f"This folder doesn't exist:\n{src}")
            return
        courses = organize.load_courses()
        if not courses:
            messagebox.showwarning("No courses", "Add your courses first (Edit my courses).")
            return
        self.tree.delete(*self.tree.get_children())
        self.moves = {}
        self.busy(True)
        self.background(lambda: self.run_scan(src.resolve(), dest.resolve(), courses))

    def run_scan(self, src, dest, courses):
        def progress(i, n, path):
            self.ui(self.progress.configure, value=100 * i / n)
            self.say(f"Reading {i}/{n}: {path.name}")
        try:
            moves, skipped = organize.plan(src, dest, courses, organize.MODEL, progress)
        except Exception as e:
            self.say(f"Scan failed: {e}")
            self.ui(self.busy, False)
            return
        self.ui(self.show, moves, skipped, src, dest)

    def show(self, moves, skipped, src, dest):
        self.dest_root = dest
        for s, d in moves:
            row = self.tree.insert("", "end", values=(ON, str(s.relative_to(src)), str(d.relative_to(dest))))
            self.moves[row] = (s, d)
        self.progress.configure(value=0)
        self.status.set(f"{len(moves)} files to move, {len(skipped)} left alone (code projects, duplicates, "
                        "unsupported types). Double-click a row to change where it goes, untick to skip it.")
        self.busy(False)

    def toggle(self, event):
        if event.type == tk.EventType.ButtonPress:
            if self.tree.identify_column(event.x) != "#1":
                return  # only the tick box toggles; double-click elsewhere edits
            row = self.tree.identify_row(event.y)
        else:
            row = self.tree.focus()
        if row in self.moves:
            self.tree.set(row, "ok", OFF if self.tree.set(row, "ok") == ON else ON)

    def edit_row(self, event):
        row = self.tree.identify_row(event.y)
        if row not in self.moves or self.tree.identify_column(event.x) == "#1":
            return
        src, dst = self.moves[row]
        course, category = (tk.StringVar(value=part) for part in dst.relative_to(self.dest_root).parts[:2])
        win = tk.Toplevel(self.root)
        win.title("Change where it goes")
        win.transient(self.root)
        win.grab_set()
        ttk.Label(win, text=src.name).grid(row=0, column=0, columnspan=2, padx=10, pady=(10, 6), sticky="w")
        courses = [c.split("|")[0].strip() for c in organize.load_courses()] + ["Personal", "Unsorted"]
        categories = organize.CATEGORIES + ["Code", "Photos", "Documents"]
        for r, (label, var, values) in enumerate([("Course:", course, courses), ("Category:", category, categories)], 1):
            ttk.Label(win, text=label).grid(row=r, column=0, padx=10, sticky="w")
            box = ttk.Combobox(win, textvariable=var, values=values, width=45)
            box.grid(row=r, column=1, padx=10, pady=2)
            if r == 1:
                box.focus_set()  # so Enter saves straight away

        def save():
            taken = {d for other, (_, d) in self.moves.items() if other != row}
            new = organize.unique(self.dest_root / organize.folder_name(course.get())
                                  / organize.folder_name(category.get()) / dst.name, taken)
            self.moves[row] = (src, new)
            self.tree.set(row, "to", str(new.relative_to(self.dest_root)))
            self.tree.set(row, "ok", ON)
            win.destroy()

        ttk.Button(win, text="OK", command=save).grid(row=3, column=1, sticky="e", padx=10, pady=10)
        win.bind("<Return>", lambda e: save())
        win.bind("<Escape>", lambda e: win.destroy())

    def apply(self):
        chosen = [m for row, m in self.moves.items() if self.tree.set(row, "ok") == ON]
        if not chosen or not messagebox.askyesno("Move files", f"Move {len(chosen)} files? You can undo this."):
            return
        try:
            organize.apply(chosen)
        except Exception as e:  # moves done before the error are logged, so undo still works
            messagebox.showerror("Move stopped", f"{e}\n\nFiles already moved can be undone.")
        self.tree.delete(*self.tree.get_children())
        self.moves = {}
        self.status.set(f"Moved {len(chosen)} files. Press Undo to put them back.")
        self.busy(False)

    def undo(self):
        if not messagebox.askyesno("Undo", "Put the files from the last move back where they were?"):
            return
        restored, problems = organize.undo()
        self.status.set(f"Put back {restored} files." + (f" {problems} could not be restored." if problems else "")
                        if restored or problems else "Nothing to undo.")


if __name__ == "__main__":
    try:  # sharp text on high-DPI laptop screens instead of blurry upscaling
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass  # not Windows
    root = tk.Tk()
    App(root)
    root.mainloop()
