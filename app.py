"""Penguin's Janitor desktop window: pick folders, scan, review, move, undo. The sorting is in organize.py."""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import sv_ttk

import organize

APP = "Penguin's Janitor"
ON, OFF = "☑", "☐"


def dark_mode():
    """Follow the Windows app theme (Settings > Personalization > Colors)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


def dark_title_bar(window):
    """Windows 10/11 draws a white title bar unless asked; harmless no-op elsewhere."""
    try:
        import ctypes
        window.update()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
    except (AttributeError, OSError):
        pass


class App:
    def __init__(self, root):
        self.root = root
        self.moves = {}  # tree row id -> (src, dst)
        self.skipped = []  # (path, reason) from the last scan
        self.src_root = self.dest_root = None  # folders of the shown scan
        self.queue = queue.SimpleQueue()  # work handed from background threads to the Tk thread
        self.dark = dark_mode()
        sv_ttk.set_theme("dark" if self.dark else "light")
        if self.dark:
            dark_title_bar(root)
        muted = "#a0a0a0" if self.dark else "#5f6368"
        style = ttk.Style()
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 20))
        style.configure("Muted.TLabel", foreground=muted)
        style.configure("Empty.TLabel", foreground=muted, font=("Segoe UI", 12))
        style.configure("Treeview", rowheight=30)

        root.title(APP)
        try:  # bundled next to the code, or inside the .exe's unpack folder
            root.iconbitmap(default=str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "penguin.ico"))
        except tk.TclError:
            pass  # not Windows, or icon missing: keep Tk's default
        root.geometry("1150x700")
        root.minsize(820, 500)
        page = ttk.Frame(root, padding=(24, 18, 24, 16))
        page.pack(fill="both", expand=True)

        # header
        ttk.Label(page, text=f"🐧 {APP}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(page, text="Sorts your messy uni files into course folders with clean names. The AI runs on "
                  "this computer, so nothing is uploaded.", style="Muted.TLabel").pack(anchor="w", pady=(2, 14))

        # folders
        card = ttk.Frame(page, style="Card.TFrame", padding=(16, 12))
        card.pack(fill="x")
        self.src = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.dest = tk.StringVar(value=str(Path.home() / "Documents" / "Uni"))
        for row, (label, var) in enumerate([("Messy folder", self.src), ("Put sorted files in", self.dest)]):
            ttk.Label(card, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            ttk.Entry(card, textvariable=var).grid(row=row, column=1, sticky="ew", pady=4)
            ttk.Button(card, text="Browse…", command=lambda v=var: self.browse(v)).grid(row=row, column=2, padx=(8, 0))
        card.columnconfigure(1, weight=1)

        # actions
        bar = ttk.Frame(page)
        bar.pack(fill="x", pady=(14, 10))
        self.buttons = {
            "scan": ttk.Button(bar, text="Scan", style="Accent.TButton", width=12, command=self.scan),
            "courses": ttk.Button(bar, text="Edit my courses", command=self.edit_courses),
            "undo": ttk.Button(bar, text="Undo last move", command=self.undo),
            "skipped": ttk.Button(bar, text="Skipped files", command=self.show_skipped),
        }
        self.buttons["scan"].pack(side="left")
        self.buttons["courses"].pack(side="left", padx=8)
        self.buttons["undo"].pack(side="right")
        self.buttons["skipped"].pack(side="right", padx=8)

        # the list
        frame = ttk.Frame(page)
        frame.pack(fill="both", expand=True)
        cols = [("ok", "", 44), ("file", "File", 420), ("category", "Category", 120), ("name", "New name", 420)]
        self.tree = ttk.Treeview(frame, columns=[c for c, *_ in cols], show="headings", selectmode="browse")
        for col, text, width in cols:
            self.tree.heading(col, text=text, anchor="w" if col != "ok" else "center")
            self.tree.column(col, width=width, minwidth=40, stretch=col not in ("ok", "category"),
                             anchor="center" if col == "ok" else "w")
        self.tree.tag_configure("off", foreground=muted)
        self.tree.tag_configure("group", font=("Segoe UI Semibold", 10))
        self.groups = {}  # course folder name -> its heading row in the list
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self.toggle)
        self.tree.bind("<space>", self.toggle)
        self.tree.bind("<Double-1>", self.edit_row)
        self.tree.bind("<Return>", self.edit_row)
        self.empty = ttk.Label(frame, style="Empty.TLabel", justify="center",
                               text="Press Scan to see where each file would go.\nNothing moves until you say so.")
        self.empty.place(relx=0.5, rely=0.5, anchor="center")

        # status + main action
        bottom = ttk.Frame(page)
        bottom.pack(fill="x", pady=(12, 0))
        self.buttons["apply"] = ttk.Button(bottom, text="Move ticked files", style="Accent.TButton",
                                           command=self.apply)
        self.buttons["apply"].pack(side="right")
        self.progress = ttk.Progressbar(bottom, length=180)
        self.status = tk.StringVar(value="Starting the AI…")
        ttk.Label(bottom, textvariable=self.status, style="Muted.TLabel").pack(side="left", fill="x", expand=True)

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
        idle_off = {"apply": not self.moves, "skipped": not self.skipped}
        for name, b in self.buttons.items():
            b.configure(state="disabled" if on or idle_off.get(name) else "normal")

    def say(self, text):
        self.ui(self.status.set, text)

    def set_progress(self, percent):
        """Show the bar only while something is running."""
        if not percent:
            self.progress.pack_forget()
            return
        if not self.progress.winfo_ismapped():
            self.progress.pack(side="right", padx=12)
        self.progress.configure(value=percent)

    def browse(self, var):
        folder = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if folder:
            var.set(str(Path(folder)))  # Windows-style backslashes

    def edit_courses(self):
        organize.load_courses()  # creates the file from the template if missing
        if sys.platform == "win32":
            os.startfile(organize.COURSES_FILE)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(organize.COURSES_FILE)])
        messagebox.showinfo("Your courses", "Write one course per line, save the file, then press Scan.\n\n"
                            "Example:\nCSCI 1301 Intro to Programming | Java, loops, arrays\n\n"
                            "The words after | help tell similar courses apart.")

    # --- model setup -----------------------------------------------------------
    def check_model(self):
        import ollama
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
        self.status.set("Ollama is needed to run the AI.")
        if messagebox.askyesno("Ollama needed", f"{APP} uses Ollama to run the AI on your own computer.\n\n"
                               f"Open the Ollama download page? Install it, then open {APP} again."):
            webbrowser.open("https://ollama.com/download")

    def offer_download(self, missing):
        size = "about 3.6 GB" if organize.MODEL in missing else "about 270 MB"
        if messagebox.askyesno("Download the AI", f"{APP} needs to download its AI ({size}, one time only). "
                               "Download now?"):
            self.background(lambda: self.download_model(missing))
        else:
            self.status.set(f"AI not downloaded. In a terminal run: ollama pull {missing[0]}")

    def download_model(self, missing):
        import ollama
        try:
            for model in missing:
                for part in ollama.pull(model, stream=True):
                    if part.total:
                        self.ui(self.set_progress, 100 * (part.completed or 0) / part.total)
                        self.say(f"Downloading the AI… {(part.completed or 0) >> 20} / {part.total >> 20} MB")
        except Exception as e:
            self.say(f"Download failed: {e}")
            return
        self.ui(self.set_progress, 0)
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
        self.clear()
        self.skipped = []
        self.empty.configure(text="Reading your files…")
        self.busy(True)
        self.background(lambda: self.run_scan(src.resolve(), dest.resolve(), courses))

    def run_scan(self, src, dest, courses):
        def progress(i, n, path):
            self.ui(self.set_progress, 100 * i / n)
            self.say(f"Reading {i} of {n}: {path.name}")
        try:
            moves, skipped = organize.plan(src, dest, courses, organize.MODEL, progress)
        except Exception as e:
            self.say(f"Scan failed: {e}")
            self.ui(self.set_progress, 0)
            self.ui(self.busy, False)
            return
        self.ui(self.show, moves, skipped, src, dest)

    def clear(self):
        self.tree.delete(*self.tree.get_children())
        self.moves, self.groups = {}, {}

    def row_values(self, tick, src, dst):
        _, category, name = dst.relative_to(self.dest_root).parts
        return tick, str(src.relative_to(self.src_root)), category, name

    def group(self, course):
        """Heading row for a course, created in alphabetical place if it's new."""
        if course not in self.groups:
            names = sorted([*self.groups, course])
            self.groups[course] = self.tree.insert("", names.index(course), open=True, tags=("group",),
                                                   values=(ON, course, "", ""))
        return self.groups[course]

    def relabel_groups(self):
        """File counts on the headings; drop headings left empty after an edit."""
        for course, g in list(self.groups.items()):
            rows = self.tree.get_children(g)
            if not rows:
                self.tree.delete(g)
                del self.groups[course]
                continue
            on = sum(self.tree.set(r, "ok") == ON for r in rows)
            self.tree.item(g, values=(ON if on else OFF, f"{course}  ·  {len(rows)} file{'s' * (len(rows) > 1)}", "", ""))

    def show(self, moves, skipped, src, dest):
        self.src_root, self.dest_root, self.skipped = src, dest, skipped
        for s, d in sorted(moves, key=lambda m: m[1]):  # by course, then category, then name
            course = d.relative_to(dest).parts[0]
            self.moves[self.tree.insert(self.group(course), "end", values=self.row_values(ON, s, d))] = (s, d)
        self.relabel_groups()
        self.set_progress(0)
        if moves:
            self.empty.place_forget()
        else:
            self.empty.configure(text="Nothing to sort in this folder.")
        self.status.set(f"{len(moves)} files to sort, {len(skipped)} skipped. Click ☑ to leave a file where it is, "
                        "double-click a row to change its course.")
        self.busy(False)

    def toggle(self, event):
        if event.type == tk.EventType.ButtonPress:
            if self.tree.identify_column(event.x) != "#1":
                return  # only the tick box toggles; double-click elsewhere edits
            row = self.tree.identify_row(event.y)
        else:
            row = self.tree.focus()
        if row in self.moves or row in self.groups.values():
            on = self.tree.set(row, "ok") == OFF
            for r in self.tree.get_children(row) or [row]:  # a heading ticks its whole course
                self.tree.set(r, "ok", ON if on else OFF)
                self.tree.item(r, tags=() if on else ("off",))
            self.relabel_groups()

    def edit_row(self, event):
        row = self.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.tree.focus()
        if row not in self.moves or (event.type == tk.EventType.ButtonPress and self.tree.identify_column(event.x) == "#1"):
            return
        src, dst = self.moves[row]
        course, category = (tk.StringVar(value=part) for part in dst.relative_to(self.dest_root).parts[:2])
        win = tk.Toplevel(self.root)
        win.title("Change where it goes")
        win.transient(self.root)
        win.resizable(False, False)
        if self.dark:
            dark_title_bar(win)
        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=src.name, font=("Segoe UI Semibold", 11)).grid(row=0, column=0, columnspan=2,
                                                                         sticky="w", pady=(0, 12))
        courses = [c.split("|")[0].strip() for c in organize.load_courses()] + ["Personal", "Unsorted"]
        categories = organize.CATEGORIES + ["Code", "Photos", "Documents"]
        for r, (label, var, values) in enumerate([("Course", course, courses), ("Category", category, categories)], 1):
            ttk.Label(body, text=label).grid(row=r, column=0, sticky="w", padx=(0, 12), pady=4)
            box = ttk.Combobox(body, textvariable=var, values=values, width=44)
            box.grid(row=r, column=1, pady=4)
            if r == 1:
                box.focus_set()  # so Enter saves straight away

        def save():
            taken = {d for other, (_, d) in self.moves.items() if other != row}
            new = organize.unique(self.dest_root / organize.folder_name(course.get())
                                  / organize.folder_name(category.get()) / dst.name, taken)
            self.moves[row] = (src, new)
            self.tree.item(row, values=self.row_values(ON, src, new), tags=())
            self.tree.move(row, self.group(new.relative_to(self.dest_root).parts[0]), "end")
            self.relabel_groups()
            self.tree.see(row)
            win.destroy()

        buttons = ttk.Frame(body)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=save).pack(side="right", padx=8)
        win.bind("<Return>", lambda e: save())
        win.bind("<Escape>", lambda e: win.destroy())
        win.grab_set()

    def show_skipped(self):
        win = tk.Toplevel(self.root)
        win.title(f"Skipped files ({len(self.skipped)})")
        win.geometry("820x420")
        win.transient(self.root)
        if self.dark:
            dark_title_bar(win)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="These stay where they are. Code projects are kept whole so they still run.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 10))
        tree = ttk.Treeview(body, columns=("file", "why"), show="headings")
        tree.heading("file", text="File or folder", anchor="w")
        tree.heading("why", text="Why", anchor="w")
        tree.column("file", width=480)
        tree.column("why", width=280)
        for path, why in self.skipped:
            tree.insert("", "end", values=(str(path.relative_to(self.src_root)) if path != self.src_root else str(path), why))
        tree.pack(fill="both", expand=True)

    def apply(self):
        chosen = [m for row, m in self.moves.items() if self.tree.set(row, "ok") == ON]
        if not chosen or not messagebox.askyesno("Move files", f"Move {len(chosen)} files? You can undo this."):
            return
        try:
            organize.apply(chosen)
        except Exception as e:  # moves done before the error are logged, so undo still works
            messagebox.showerror("Move stopped", f"{e}\n\nFiles already moved can be undone.")
        self.clear()
        self.empty.configure(text=f"Moved {len(chosen)} files.\nChanged your mind? Press Undo last move.")
        self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.status.set(f"Moved {len(chosen)} files into {self.dest_root}.")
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
