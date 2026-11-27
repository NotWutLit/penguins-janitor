# Clean Folder — local-AI uni file organizer

Reads each file with a local AI model (nothing leaves your computer) and moves it to
`<dest>\<course>\<category>\<clean-name>.<ext>`, e.g. `Lab02.pdf` →
`CSCI 1301 ...\Labs\lab-02-computing-taxes-and-pay.pdf`. Photos and admin files go to `Personal\`.

1. Install [Ollama](https://ollama.com/download), then run `ollama pull gemma3:4b` (use `gemma3:1b` + `--model gemma3:1b` on low-RAM laptops; it can't read screenshots).
2. `pip install -r requirements.txt`
3. Put your courses in `courses.txt`: `<code> <name> | <topics>`, one per line. The topics help the model tell similar courses apart.
4. `python organize.py "C:\Users\you\Downloads" --dest "D:\Uni"`, check the preview, then `a` to apply all or `s` to approve file by file.
5. Changed your mind? `python organize.py --undo` reverses the last run.

Reads PDFs (including scanned ones), images, Word/PowerPoint and code/text files. Code projects
(folders with `.project`, `.git`, `package.json`…) and hidden folders are left untouched.
Expect roughly 1 s per file with a GPU, 5–20 s on CPU only. The model gets roughly 9 in 10 files right,
so always read the preview.
