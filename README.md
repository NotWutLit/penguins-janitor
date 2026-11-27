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

1. Install **Ollama** from https://ollama.com/download. It runs the AI model.
2. Download **CleanFolder.exe** from the [latest release](../../releases/latest) and put it in its own folder.
   Windows may warn that it's from an unknown publisher: click *More info → Run anyway*.
3. Open it. The first time, it offers to download the AI model (about 3.3 GB, once).
4. Click **Edit my courses**, write one course per line, save:
   ```
   CSCI 1301 Intro to Programming | Java, loops, arrays
   ENGL 1101 English Composition I | essays, rhetoric
   ```
   The words after `|` help the AI tell similar courses apart.
5. Pick your messy folder and where sorted files should go, click **Scan**, check the list, click **Move ticked files**.

Your course list and the undo history are saved next to `CleanFolder.exe`.

## What it handles

- PDFs (including scanned ones), screenshots/photos, Word and PowerPoint files, code and text files.
- Code projects (folders with `.project`, `.git`, `package.json`…) and hidden folders are left untouched.
- Other file types (zip, exe, Excel…) are left where they are.
- Speed: about 1 second per file with an NVIDIA/AMD graphics card, 5–20 seconds on a laptop without one.
- Accuracy: around 9 in 10 files land in the right place, so always look over the list before moving.

## Run from source / command line

```
pip install -r requirements.txt
ollama pull gemma3:4b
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
