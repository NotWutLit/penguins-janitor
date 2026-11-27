# Clean Folder — local-AI uni file organizer

1. Install [Ollama](https://ollama.com/download), then run `ollama pull gemma3:4b` (use `gemma3:1b` + `--model gemma3:1b` on low-RAM laptops; it can't read screenshots).
2. `pip install -r requirements.txt`
3. Put your courses in `courses.txt`, one per line.
4. `python organize.py "C:\Users\you\Downloads" --dest "D:\Uni"` — review the preview, then apply.
5. Changed your mind? `python organize.py --undo` reverses the last run.
