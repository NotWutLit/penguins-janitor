"""Rename and sort uni files into <dest>/<course>/<category>/<title>.<ext> using a local Ollama model."""
import argparse
import json
import os
import re
import shutil
import sys
import time
import unicodedata
from pathlib import Path

# packaged .exe: keep courses.txt and the undo log next to the .exe, not in its temp unpack folder
HERE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
LOG = HERE / "moves.jsonl"
CACHE_FILE = HERE / "cache.json"  # AI answers by file content, so re-scans skip files already read
CACHE_VERSION = "2"  # bump when the prompt or post-processing changes, to throw old answers away
WORKERS = 4  # files sent to Ollama at once; the GPU sits idle between single requests
COURSES_FILE = HERE / "courses.txt"
COURSES_TEMPLATE = """# One course per line: "<code> <name> | <topics>". The part before "|" becomes the folder name.
# Replace these examples with your own courses.
CSCI 1301 Intro to Computing and Programming | Java basics, loops, arrays, classes
ENGL 1101 English Composition I | essays, rhetoric, argument
"""
MODEL = "gemma3:4b"  # use "gemma3:1b" on <8 GB RAM machines (text only, no screenshots)
# small model that turns text into numbers, so a new file can be compared with files already sorted
EMBED_MODEL = "nomic-embed-text"
NEIGHBOURS, MIN_SIMILARITY = 3, 0.7  # trust the closest sorted files only if all 3 agree and look alike
CATEGORIES = ["Syllabus", "Lectures", "Labs", "Assignments", "Exams", "Readings", "Notes", "Other"]
CATEGORY_RULES = [  # first match wins; (?<![a-z]) stops "lab" matching "collaboration"
    ("Syllabus", "syllabus"),
    ("Lectures", "slides?|lecture"),
    ("Exams", "exam(?!ple)|midterm|final"),
    ("Labs", "lab"),
    ("Assignments", "hw|homework|project|quiz|exercise|assignment|worksheet"),
]
# personal admin papers the AI keeps filing under a course: checked on the name and the top of the file
PERSONAL_NAME = re.compile(r"(?i)r[eé]sum[eé]|\bcv\b|transcript|degree.?audit|what.?if|(four|4).?year.?plan|registration")
PERSONAL_HEAD = re.compile(r"(?i)student id|degree ?works|what-if audit|unofficial transcript|(four|4)-year plan")
CONTACT_HEAD = re.compile(r"\S+@\S+\.\w+.{0,60}?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}", re.S)  # resume: email + phone on top
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
CODE_EXT = {".py", ".java", ".c", ".cpp", ".h", ".js", ".ts", ".html", ".css", ".ipynb", ".sql", ".r", ".m"}
TEXT_EXT = CODE_EXT | {".txt", ".md", ".csv", ".json", ".tex"}
MAX_CHARS = 3000
SUPPORTED_EXT = IMAGE_EXT | TEXT_EXT | {".pdf", ".docx", ".pptx", ".xlsx"}
PROJECT_MARKERS = {".git", ".project", "package.json", "pom.xml", "build.gradle", "pyproject.toml", ".sln"}
# never show the AI (or the cache) files that look like keys or passwords. Filename rules ported from
# tidybot's src/sensitive.ts (Apache-2.0, github.com/mondaychen/tidybot)
SECRET_NAME = re.compile(
    r"(?i)\.(pem|key|p12|pfx|kdbx|keystore|jks|ovpn|gpg|asc|ppk|env)$|recovery[-_ ]?(codes?|key)|backup[-_ ]?codes?"
    r"|emergency[-_ ]?kit|secret|password|passwd|credential|private[-_ ]?key|\bid_(rsa|dsa|ecdsa|ed25519)\b"
    r"|(seed|recovery|secret)[-_ ]?phrase|mnemonic|wallet[-_ ]?backup|\b(2fa|mfa|otp|totp)\b|two[-_ ]?factor"
    r"|api[-_ ]?keys?\b|access[-_ ]?keys?\b|(^|[._-])env$|^\.?env([._-]|$)")
OS_JUNK = {"desktop.ini", "thumbs.db"}  # Windows folder metadata: moving it breaks the folder's view


def extract(path):
    """Return (text, image_bytes); both None if the file type is unsupported."""
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "", path.read_bytes()
    if ext in TEXT_EXT:
        return read_text(path)[:MAX_CHARS], None
    if ext == ".pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            text = "".join(page.get_text() for page in doc.pages(0, min(2, doc.page_count)))
            if text.strip():
                return text[:MAX_CHARS], None
            # scanned PDF: let the vision model read page 1
            return "", doc[0].get_pixmap(dpi=100).tobytes("png")
    if ext in (".docx", ".pptx", ".xlsx"):
        return office_text(path)[:MAX_CHARS], None
    return None, None


def read_text(path):
    """UTF-8, or UTF-16 with a byte-order mark (Notepad, Excel exports); else Windows-1252 (idea from tidybot)."""
    data = path.read_bytes()[: MAX_CHARS * 4]
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        if e.start > len(data) - 4:  # only cut mid-character by the size limit
            return data[: e.start].decode("utf-8-sig")
        return data.decode("cp1252", errors="replace")


def office_text(path):
    """Text of a .docx/.pptx/.xlsx: all are zips of XML, so no extra library is needed."""
    import zipfile
    with zipfile.ZipFile(path) as z:
        if path.suffix.lower() == ".docx":
            parts = ["word/document.xml"]
        elif path.suffix.lower() == ".xlsx":
            parts = [n for n in ["xl/sharedStrings.xml"] if n in z.namelist()]  # all cell text lives here
        else:  # slides in order: slide1, slide2, ... slide10
            parts = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                           key=lambda n: int(re.search(r"\d+", n).group()))
        xml = " ".join(z.read(n).decode("utf-8", "replace") for n in parts)
    xml = re.sub(r"</w:p>|</a:p>|</si>", "\n", xml)  # paragraph / cell ends -> newlines
    import html
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", xml))).strip()  # &amp; -> &


def classify(path, text, image, courses, model):
    import ollama
    # courses.txt lines look like "CSCI 2610 Discrete Mathematics | logic, proofs, sets"
    course_enum = [c.split("|")[0].strip() for c in courses] + ["Unsorted"]
    # is_coursework comes first so the model decides it before being pulled toward a course
    schema = {
        "type": "object",
        "properties": {
            "is_coursework": {"type": "boolean"},
            "course": {"type": "string", "enum": course_enum},
            "category": {"type": "string", "enum": CATEGORIES},
            "title": {"type": "string"},
        },
        "required": ["is_coursework", "course", "category", "title"],
    }
    prompt = (
        "You organise a university student's files.\n"
        "First decide is_coursework. It is false for anything that is not class material: photos of "
        "people, places, sports, trips or hobbies, selfies, drawings, resumes, degree audits, "
        "academic plans, registration, personal projects. Textbooks and writing guides are "
        "coursework.\n"
        "Courses (name | topics it covers):\n" + "\n".join(f"- {c}" for c in courses) + "\n"
        "- Unsorted | coursework you cannot match to a course\n"
        "Pick the course by the file's subject matter and its folder path (a folder named after a "
        "course code is a strong hint). Category: Syllabus for a course syllabus; Lectures for "
        "slides (any file with 'slides' in its name); Labs for lab instructions; Assignments for "
        "homework, projects, quizzes and problem sets; Readings for textbooks and guides.\n"
        "Title: a few words saying what this specific file is about, taken from its own content. "
        "If the original filename has a lab, week, project, homework or section number, start the "
        "title with it. Never add numbers that are not in the original filename. No course code, "
        "no extension.\n"
        f"File path: {path}\n"
        + (f"Content:\n{text}" if text else "The file content is the attached image.")
    )
    msg = {"role": "user", "content": prompt}
    if image:
        msg["images"] = [image]
    resp = ollama.chat(model=model, messages=[msg], format=schema, options={"temperature": 0})
    info = json.loads(resp.message.content)
    ext = path.suffix.lower()
    if personal_paper(path, text):
        info["is_coursework"], info["sure"] = False, True  # sure: sorted examples may not override this
    if not info["is_coursework"]:
        info["course"], info["category"] = "Personal", "Photos" if ext in IMAGE_EXT else "Documents"
    elif ext in CODE_EXT:
        info["category"] = "Code"  # decided by file type: the model kept calling lab PDFs "Code"
    else:
        # junk names like "x.pdf" carry no hint, but the model's title often says "midterm" or "quiz"
        info["category"] = filename_category(path.name) or filename_category(info["title"]) or info["category"]
    if info["title"].lower().endswith(ext):
        info["title"] = info["title"][: -len(ext)]  # avoid "converter.java.java"
    return info


def personal_paper(path, text):
    """Degree audits, transcripts, plans, resumes: personal even though they're full of course names."""
    head = (text or "")[:400]
    return bool(PERSONAL_NAME.search(path.name) or PERSONAL_HEAD.search(head) or CONTACT_HEAD.search(head[:200]))


def filename_category(name):
    """Category from obvious words in the filename; the model is unreliable at these."""
    name = name.lower()
    for category, pattern in CATEGORY_RULES:
        if re.search(r"(?<![a-z])(" + pattern + ")", name):
            return category
    return None


def safe_name(s, limit=60):
    # \w keeps letters of any language; everything else (punctuation, Windows-illegal chars) becomes "-"
    # NFC first: the model can return accents as separate combining marks, which \w doesn't match
    s = re.sub(r"[^\w.]+", "-", unicodedata.normalize("NFC", s).lower())
    s = re.sub(r"-*\.-*", ".", s).strip(".-_")
    if len(s) > limit:  # cut at a word break, not mid-word ("...-with-hono")
        s = s[: limit + 1].rsplit("-", 1)[0] if "-" in s[: limit + 1] else s[:limit]
    return s.rstrip(".-_") or "untitled"


def unique(target, taken):
    """Add -2, -3... until the path neither exists nor is already planned this run."""
    candidate, n = target, 2
    while candidate.exists() or candidate in taken:
        candidate = target.with_name(f"{target.stem}-{n}{target.suffix}")
        n += 1
    return candidate


def find_files(source, dest, skipped):
    """Files to organise. Hidden folders are ignored; code projects are left whole, since moving
    single files out of an Eclipse project or git repo breaks it."""
    files = []
    for root, dirs, names in os.walk(source):
        root = Path(root)
        if root != source and PROJECT_MARKERS & set(dirs + names):
            skipped.append((root, "code project, left as-is"))
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if not hidden(root / d) and not (root / d).is_relative_to(dest))
        files += [root / n for n in sorted(names) if not hidden(root / n) and n.lower() not in OS_JUNK]
    return files


def hidden(path):
    """Dot-files, plus what Windows Explorer hides (hidden or system attribute; idea from tidybot)."""
    if path.name.startswith("."):
        return True
    try:
        return bool(os.stat(path, follow_symlinks=False).st_file_attributes & 0x6)  # HIDDEN | SYSTEM
    except (AttributeError, OSError):
        return False  # not Windows, or unreadable


def load_courses():
    if not COURSES_FILE.exists():
        COURSES_FILE.write_text(COURSES_TEMPLATE, encoding="utf-8")
    return [l.strip() for l in COURSES_FILE.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")]


def print_progress(i, n, path):
    print(f"[{i}/{n}] reading {path.name} ...", flush=True)


def ensure_ollama(wait=20):
    """True once Ollama answers. If it's installed but its server isn't running (the tray app can be
    open without it), start the server instead of telling the user to install it again."""
    import ollama
    import subprocess
    try:
        ollama.list()
        return True
    except Exception:
        pass
    exe = shutil.which("ollama") or next((p for p in [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe",
                                                       Path("/Applications/Ollama.app/Contents/Resources/ollama")] if p.is_file()), None)
    if not exe:
        return False
    subprocess.Popen([str(exe), "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(wait * 2):
        time.sleep(0.5)
        try:
            ollama.list()
            return True
        except Exception:
            pass
    return False


def folder_name(s):
    """Course/category text -> safe folder name: Windows-illegal characters removed, case kept."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s).strip(" .") or "Unsorted"


def file_digest(path):
    import hashlib
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def embed(path, text):
    """Unit-length vector for the file's name and text, or None for files without text (photos, scans)."""
    import ollama
    if not text or not text.strip():
        return None
    v = ollama.embed(model=EMBED_MODEL, input=f"classification: {path.name}\n{text[:2000]}").embeddings[0]
    norm = sum(x * x for x in v) ** 0.5
    return [round(x / norm, 5) for x in v]  # rounded: keeps cache.json small


def sorted_examples(dest, answers):
    """(vector, course, category) for files already in <dest>/<course>/<category>/. Files the user sorted,
    or moved to the right folder by hand, teach the program where similar files go. None if the
    embedding model isn't installed."""
    try:
        import ollama
        ollama.show(EMBED_MODEL)
    except Exception:
        return None  # the AI decides alone
    examples = []
    for p in dest.glob("*/*/*") if dest.is_dir() else []:
        if not p.is_file() or p.suffix.lower() not in SUPPORTED_EXT - IMAGE_EXT or p.parent.parent.name == "Unsorted":
            continue  # Unsorted files carry no course to learn from
        try:
            key = f"emb-{EMBED_MODEL}-{file_digest(p)}"
            if key not in answers:
                answers[key] = embed(p, extract(p)[0])
        except Exception:
            continue  # unreadable example: just don't learn from it
        if answers[key]:
            examples.append((answers[key], p.parent.parent.name, p.parent.name))
    return examples


def nearest_course(vec, examples):
    """(course, category) if the closest sorted files all agree and are similar enough, else None."""
    from collections import Counter
    top = sorted(((sum(a * b for a, b in zip(vec, v)), c, cat) for v, c, cat in examples), reverse=True)[:NEIGHBOURS]
    if len(top) < NEIGHBOURS or len({c for _, c, _ in top}) > 1 or top[0][0] < MIN_SIMILARITY:
        return None
    return top[0][1], Counter(cat for *_, cat in top).most_common(1)[0][0]


def read_cache(cache):
    try:
        return json.loads(cache.read_text(encoding="utf-8")) if cache else {}
    except (OSError, ValueError):
        return {}  # missing or corrupt: start fresh


def plan(source, dest, courses, model, progress=print_progress, cache=CACHE_FILE):
    """cache=None reads every file again (tests, accuracy checks)."""
    import hashlib
    from concurrent.futures import ThreadPoolExecutor
    moves, skipped, taken, seen, jobs = [], [], set(), {}, []
    for p in find_files(source, dest, skipped):
        if p.suffix.lower() not in SUPPORTED_EXT:
            skipped.append((p, "unsupported type"))
            continue
        if SECRET_NAME.search(p.name):
            skipped.append((p, "looks like a password or key file, not read"))
            continue
        try:
            digest = file_digest(p)
        except OSError as e:
            skipped.append((p, f"error: {e}"))
            continue
        if digest in seen:  # identical copy, e.g. "Lab05 (1).pdf": leave it for the user to delete
            skipped.append((p, f"duplicate of {seen[digest].name}"))
            continue
        seen[digest] = p
        jobs.append((p, digest))

    answers = read_cache(cache)
    examples = sorted_examples(dest, answers)
    context = hashlib.sha256("\n".join([CACHE_VERSION, model, *courses]).encode()).hexdigest()[:12]
    done = 0

    def work(job):
        nonlocal done
        p, digest = job
        key, ekey = f"{digest}-{context}", f"emb-{EMBED_MODEL}-{digest}"
        try:
            if key not in answers or (examples is not None and ekey not in answers):
                text, image = extract(p)
                if key not in answers:
                    answers[key] = classify(p, text, image, courses, model)
                if examples is not None and ekey not in answers:
                    answers[ekey] = embed(p, text)
            return dict(answers[key])  # copy: the cached AI answer stays as the AI gave it
        except Exception as e:  # one bad file shouldn't kill the batch
            return e
        finally:
            done += 1  # shortcut: unlocked counter, only feeds the progress display
            progress(done, len(jobs), p)

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(work, jobs))  # map keeps file order, so -2/-3 suffixes are stable
    if cache:
        cache.write_text(json.dumps(answers), encoding="utf-8")

    if examples is not None:
        # the other new files count as examples too, labelled with the AI's answers: one odd slide out of a
        # set of 12 follows the other 11. shortcut: pure-Python O(n²), slow past ~1000 files; use numpy then
        vecs = [answers.get(f"emb-{EMBED_MODEL}-{d}") if isinstance(info, dict) else None
                for (_, d), info in zip(jobs, results)]
        peers = [(v, folder_name(info["course"]), info["category"]) if v and info["course"] != "Unsorted" else None
                 for v, info in zip(vecs, results)]
        for i, ((p, _), info) in enumerate(zip(jobs, results)):
            if not vecs[i] or info.get("sure"):
                continue
            pool = examples + [e for j, e in enumerate(peers) if e and j != i]
            if not any(c == folder_name(info["course"]) for _, c, _ in pool):
                continue  # the AI's course has no other files, so the vote could never pick it: trust the AI
            hit = nearest_course(vecs[i], pool)
            if hit and hit[0] != folder_name(info["course"]):
                info["course"] = hit[0]
                info["category"] = "Code" if p.suffix.lower() in CODE_EXT else filename_category(p.name) or hit[1]

    for (p, _), info in zip(jobs, results):
        if isinstance(info, Exception):
            skipped.append((p, f"error: {info}"))
            continue
        target = dest / folder_name(info["course"]) / info["category"] / (safe_name(info["title"]) + p.suffix.lower())
        target = unique(target, taken)
        taken.add(target)
        moves.append((p, target))
    return moves, skipped


def apply(moves, log=LOG):
    run = str(time.time())
    with open(log, "a", encoding="utf-8") as f:
        for src, dst in moves:
            dst.parent.mkdir(parents=True, exist_ok=True)
            # a file may have appeared there since the scan; shutil.move would silently replace it
            dst = unique(dst, set())
            shutil.move(src, dst)
            f.write(json.dumps({"run": run, "src": str(src), "dst": str(dst)}) + "\n")
            f.flush()  # log each move as it happens so a crash mid-run is still undoable


def undo(log=LOG):
    if not log.exists():
        print("Nothing to undo.")
        return 0, 0
    entries = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not entries:
        print("Nothing to undo.")
        return 0, 0
    last = entries[-1]["run"]
    restored = problems = 0
    for e in reversed([e for e in entries if e["run"] == last]):
        src, dst = Path(e["src"]), Path(e["dst"])
        if src.exists():
            print(f"skip (original path occupied): {src}")
            problems += 1
            continue
        if not dst.exists():
            print(f"skip (file no longer at {dst})")
            problems += 1
            continue
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(dst, src)
        restored += 1
        try:
            dst.parent.rmdir()  # tidy empty category folder; fails harmlessly if not empty
            dst.parent.parent.rmdir()
        except OSError:
            pass
    log.write_text("".join(json.dumps(e) + "\n" for e in entries if e["run"] != last), encoding="utf-8")
    print(f"Undone: {restored} files moved back" + (f", {problems} skipped." if problems else "."))
    return restored, problems


def main():
    # non-English filenames (e.g. Vietnamese) crash print() on Windows when output is piped/redirected
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", nargs="?", type=Path, help="folder with messy files")
    ap.add_argument("--dest", type=Path, help="organised root folder, e.g. D:\\Uni")
    ap.add_argument("--undo", action="store_true", help="reverse the last applied run")
    ap.add_argument("--model", default=MODEL)
    a = ap.parse_args()

    if a.undo:
        undo()  # its (restored, problems) return is for the window, not an exit code
        return
    if not a.source or not a.dest:
        ap.error("source and --dest are required (or use --undo)")
    if not a.source.is_dir():
        ap.error(f"not a folder: {a.source}")
    if not ensure_ollama():
        sys.exit("Ollama is not installed or won't start. Get it from https://ollama.com/download")
    courses = load_courses()
    if not courses:
        print(f"Warning: no courses in {COURSES_FILE}; everything will go to Unsorted.")

    moves, skipped = plan(a.source.resolve(), a.dest.resolve(), courses, a.model)
    for p, why in skipped:
        print(f"  SKIP {p}  ({why})")
    if not moves:
        print("Nothing to move.")
        return
    print()
    for src, dst in moves:
        print(f"  {src}\n    -> {dst}")
    choice = input(f"\n{len(moves)} files. [a]pply all / [s]tep through / [q]uit: ").strip().lower()
    if choice == "s":
        moves = [m for m in moves if input(f"{m[0].name} -> {m[1]} ? [y/N] ").strip().lower() == "y"]
    elif choice != "a":
        print("Nothing changed.")
        return
    apply(moves)
    print(f"Moved {len(moves)} files. Run with --undo to reverse.")


if __name__ == "__main__":
    sys.exit(main())
