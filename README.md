# 🐧 Penguin's Janitor

**Your Downloads folder is full of `Lab02.pdf`, `asdf.pdf`, `Screenshot 2026-10-02.png` and `download (3).pdf`.
Penguin's Janitor reads each file, works out which course it belongs to, gives it a name that says what it
is, and files it away for you.**

```
Downloads\asdf.pdf               →  Uni\CSCI 1301 Intro to Programming\Lectures\arrays-in-java.pdf
Downloads\download (3).pdf       →  Uni\CSCI 1301 Intro to Programming\Labs\lab-05-methods-and-parameters.pdf
Downloads\thing.pdf              →  Uni\CHEM 1211 Freshman Chemistry I\Lectures\chemical-bonding.pdf
Downloads\IMG_2034.jpg           →  Uni\Personal\Photos\city-skyline-at-sunset.jpg
```

![Penguin's Janitor showing the files it would sort, grouped by course](docs/screenshot.png)

- **Private.** The AI runs on your own computer. Your files are never uploaded anywhere.
- **Nothing moves without your OK.** You see the full list first, and **Undo** puts everything back.
- **Gets better as you use it.** It learns from the files you've already sorted.
- **Free**, and works without an internet connection once set up.

---

## Get started (Windows)

### 1. Install Ollama
Penguin's Janitor uses [Ollama](https://ollama.com/download) to run its AI. Download it, install it, and
that's it: you don't need to open it yourself.

### 2. Download Penguin's Janitor
Get **PenguinsJanitor.exe** from the [latest release](../../releases/latest). Put it in its own folder,
for example `Documents\Penguin's Janitor`. It keeps your settings next to itself.

> **Windows may say it "protected your PC"** because the app isn't from a big publisher.
> Click **More info → Run anyway**. You only need to do this once.

### 3. Open it
The first time, it asks to download its AI (about 3.6 GB, one time only). This takes a few minutes.

### 4. Tell it your courses
Click **Edit my courses**. A text file opens: write one course per line and save it.

```
CSCI 1301 Intro to Programming | Java, loops, arrays
CSCI 2610 Discrete Mathematics | logic, proofs, sets
ENGL 1101 English Composition I | essays, rhetoric
```

- The part **before** `|` becomes the folder name.
- The words **after** `|` are the topics of the course. They help the AI tell similar courses apart
  (programming vs. logic, for example). A few words are enough.

---

## Sorting your files

1. **Messy folder:** pick the folder to clean up, like Downloads or Desktop.
2. **Put sorted files in:** pick where your sorted uni folder should live, like `Documents\Uni`.
3. Click **Scan**. It reads each file, which takes about a second per file on most laptops.
4. **Check the list.** Files are grouped by course, with their category and new name.
   - Wrong course? **Double-click** the row and pick the right one.
   - Don't want a file moved? **Click its ☑** to untick it. Click a course's ☑ to untick the whole course.
   - Wondering why a file isn't in the list? Click **Skipped files**.
5. Click **Move ticked files**.

Changed your mind? **Undo last move** puts every file back where it was, with its old name.

### Where files go

```
Uni\
├── CSCI 1301 Intro to Programming\
│   ├── Syllabus\      ├── Lectures\    ├── Labs\
│   ├── Assignments\   ├── Exams\       ├── Readings\
│   ├── Notes\         ├── Code\        └── Other\
├── ENGL 1101 English Composition I\ ...
├── Personal\
│   ├── Photos\        (trips, selfies, drawings)
│   └── Documents\     (resumes, degree audits, plans, registration)
└── Unsorted\          (coursework it couldn't match to a course)
```

---

## It learns from you

Files already in your sorted Uni folder are used as examples. When a new file looks just like files you've
already sorted into one course, it goes there too, even if the AI guessed otherwise. Files in the same scan
also help each other: one odd slide in a set of twelve follows the other eleven.

**So if something ends up in the wrong course, drag it into the right folder.** The next scan learns from it.

In testing on a real student's folder of 89 files, 88 landed in the right course. On made-up test files with
unfamiliar courses it gets about 17 in 20, so always look over the list before moving.

---

## What it reads, and what it leaves alone

| Reads and sorts | Leaves where they are |
|---|---|
| PDFs, including scanned ones | Code projects (folders with `.git`, Eclipse `.project`, `package.json`…), kept whole so they still run |
| Photos and screenshots | Zip files, installers, videos, music |
| Word, PowerPoint and Excel files | Exact duplicates (`Lab05 (1).pdf` when `Lab05.pdf` is there too) |
| Code and text files | Files that look like passwords or keys (`passwords.txt`, `*.pem`, …): never read |
| | Hidden files and folders |

---

## Questions

**Is anything uploaded?** No. The AI runs on your computer through Ollama. Nothing about your files leaves it.

**It's slow.** About 1 second per file with a graphics card, 5–20 seconds without one. Scanning the same
files again is instant: the answers are remembered. On a graphics card it can read 4 files at once: run
`setx OLLAMA_NUM_PARALLEL 4` in a terminal, then quit Ollama from the taskbar tray and open it again.

**It says Ollama is needed, but I installed it.** Restart your computer, or open Ollama from the Start
menu once, then open Penguin's Janitor again.

**My computer has less than 8 GB of memory.** The AI may be very slow or fail to load. Running from source,
you can use the smaller `gemma3:1b` model with `--model gemma3:1b` (see below); it can't read photos or
scanned PDFs.

**Where are my settings?** Next to `PenguinsJanitor.exe`: `courses.txt` (your courses), `moves.jsonl`
(what Undo uses) and `cache.json` (remembered answers; safe to delete).

**Mac or Linux?** There's no app for them yet, but you can run it from source (below).

---

## For developers

```
pip install -r requirements.txt
ollama pull gemma3:4b
ollama pull nomic-embed-text
python app.py                                                  # the window
python organize.py "C:\Users\you\Downloads" --dest "D:\Uni"    # command line, same preview / undo
python organize.py --undo
python -m pytest test_organize.py                              # unit tests, no AI needed
python eval_organize.py                                        # accuracy on 20 made-up files, needs Ollama
```

How it works: `organize.py` reads the text of each file (or an image of it), asks `gemma3:4b` through Ollama
for the course, category and a title in a fixed JSON format, then applies fixed rules (code files → Code,
personal papers → Personal, filename words like "midterm" → Exams). A small embedding model
(`nomic-embed-text`) compares files with already-sorted ones and with each other to correct the course.
`app.py` is the Tk window (Sun Valley theme).

**Making a release:** push a version tag, and GitHub Actions runs the tests, builds `PenguinsJanitor.exe`
and publishes it:
```
git tag v1.0.0 && git push origin v1.0.0
```

### Credits

- [tidybot](https://github.com/mondaychen/tidybot) (Apache-2.0): the password/key filename rules are ported
  from its `src/sensitive.ts`. Also its ideas: duplicates by content, answer cache, Windows hidden files,
  UTF-16/Windows-1252 text, never overwriting on move.
- [Local-File-Organizer](https://github.com/QiuYannnn/Local-File-Organizer) (MIT): spreadsheet support, short names.
- [ai-renamer](https://github.com/ozgrozer/ai-renamer) (GPL-3.0): read for comparison only; no code used.
- [Sun Valley ttk theme](https://github.com/rdbende/Sun-Valley-ttk-theme) (MIT) for the Windows 11 look.

### License

MIT, see [LICENSE](LICENSE). The password/key filename rules ported from tidybot stay under its Apache-2.0 license.
