# Clean Folder — sort your uni files with a local AI

Point it at a messy folder (Downloads, Desktop…) and it reads each file with an AI model that runs
**on your own computer** (nothing is uploaded), then moves it to
`<your Uni folder>\<course>\<category>\<clean-name>`:

```
Downloads\Lab02.pdf          ->  CSCI 1301 Intro to Programming\Labs\lab-02-computing-taxes-and-pay.pdf
Downloads\asdf.pdf           ->  CSCI 2610 Discrete Mathematics\Lectures\section-1.3-propositional-equivalences.pdf
Downloads\IMG_2034.jpg       ->  Personal\Photos\danang-skyline-at-sunset.jpg
```

You always see the full list first and untick anything wrong. **Undo** puts everything back.

## Install (Windows)

1. Install **Ollama** from https://ollama.com/download. It runs the AI model; Clean Folder starts it when needed.
2. Download **CleanFolder.exe** from the [latest release](../../releases/latest) and put it in its own folder.
   Windows may warn that it's from an unknown publisher: click *More info → Run anyway*.
3. Open it. The first time, it offers to download the AI models (about 3.6 GB, once).
4. Click **Edit my courses**, write one course per line, save:
   ```
   CSCI 1301 Intro to Programming | Java, loops, arrays
   ENGL 1101 English Composition I | essays, rhetoric
   ```
   The words after `|` help the AI tell similar courses apart.
5. Pick your messy folder and where sorted files should go, click **Scan**, check the list, click **Move ticked files**.
   Double-click a row to pick a different course or category; click its tick box to leave that file where it is.

Your course list, the undo history and the cache are saved next to `CleanFolder.exe`.

## It learns from your sorted files

Files already in your Uni folder (`<Uni>\<course>\<category>\`) are used as examples. When a new file
closely matches 3 sorted files from the same course, it goes to that course even if the AI guessed otherwise.
So the more you sort, the better it gets:

- Files in the same scan help each other too: one odd slide in a set of 12 follows the other 11.
- Moved a file to the wrong course? Drag it into the right course folder; next scans learn from that.
- Degree audits, transcripts, plans and resumes are always filed under Personal.
- On a test folder of 89 real uni files, a first scan put 88 in the right course (79 before these checks).
- Photos and scanned PDFs have no text to compare, so for those the AI decides alone.

## What it handles

- PDFs (including scanned ones), screenshots/photos, Word and PowerPoint files, code and text files.
- Code projects (folders with `.project`, `.git`, `package.json`…) and hidden folders are left untouched.
- Excel files are read too. Other file types (zip, exe…) are left where they are.
- Identical copies (`Lab05.pdf` and `Lab05 (1).pdf`) are moved once; the extra copy stays put and is listed as a duplicate.
- Files whose names look like passwords or keys (`passwords.txt`, `*.pem`, `id_rsa`) are never read.
- Speed: about 1 second per file with an NVIDIA/AMD graphics card, 5–20 seconds on a laptop without one.
  Scanning the same files again is instant: answers are remembered in `cache.json`.
- Faster on a graphics card: let Ollama read 4 files at once (about 25% faster in testing).
  Run `setx OLLAMA_NUM_PARALLEL 4` in a terminal, then quit Ollama from the tray and open it again.
- Accuracy: around 9 in 10 files land in the right place, so always look over the list before moving.

## Run from source / command line

```
pip install -r requirements.txt
ollama pull gemma3:4b
ollama pull nomic-embed-text
python app.py                                            # the window
python organize.py "C:\Users\you\Downloads" --dest "D:\Uni"   # command line
python organize.py --undo
python -m pytest test_organize.py                        # tests, no AI needed
python eval_organize.py                                  # accuracy check with the real model
```

On a low-RAM laptop (under 8 GB) use the smaller model: `ollama pull gemma3:1b`, then
`python organize.py ... --model gemma3:1b`. It can't read screenshots or scanned PDFs.

## Making a release

Push a version tag; GitHub builds `CleanFolder.exe` and publishes it:
```
git tag v1.0.0 && git push origin v1.0.0
```

## Related projects

- [tidybot](https://github.com/mondaychen/tidybot) (Apache-2.0): the password/key filename rules are ported
  from its `src/sensitive.ts`. Also its ideas: duplicates by content, answer cache, Windows hidden files,
  UTF-16/Windows-1252 text, never overwriting on move.
- [Local-File-Organizer](https://github.com/QiuYannnn/Local-File-Organizer) (MIT): spreadsheet support, short names.
- [ai-renamer](https://github.com/ozgrozer/ai-renamer) (GPL-3.0): read for comparison only; no code used.
