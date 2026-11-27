from pathlib import Path
from unittest.mock import patch
import pytest

import organize


@pytest.fixture(autouse=True)
def no_embedding_model():
    """Tests never call the real Ollama; tests that need sorted examples patch this themselves."""
    with patch.object(organize, "sorted_examples", return_value=None):
        yield


def test_safe_name():
    assert organize.safe_name('Week 3: Linked Lists / "Intro"?') == "week-3-linked-lists-intro"
    assert organize.safe_name("Lab 02 – Taxes, Pay") == "lab-02-taxes-pay"
    assert organize.safe_name("Kể chuyện gia đình") == "kể-chuyện-gia-đình"
    import unicodedata
    assert organize.safe_name(unicodedata.normalize("NFD", "Bà nội kể chuyện")) == "bà-nội-kể-chuyện"
    assert organize.safe_name("...") == "untitled"
    assert len(organize.safe_name("a" * 200)) == 60


def test_filename_category():
    cases = {"Section 1.2 Slides.pdf": "Lectures", "PBIO1210 syllabus DRAFT.pdf": "Syllabus",
             "Lab04Examples.txt": "Labs", "Hw1.pdf": "Assignments", "homework_template.tex": "Assignments",
             "week03_exercises.pdf": "Assignments", "Midterm review.pdf": "Exams",
             "collaboration notes.pdf": None, "asdf.pdf": None}
    assert {n: organize.filename_category(n) for n in cases} == cases


def test_office_text(tmp_path):
    import zipfile
    doc = tmp_path / "a.docx"
    with zipfile.ZipFile(doc, "w") as z:
        z.writestr("word/document.xml", "<w:body><w:p><w:r><w:t>Lab 04</w:t></w:r></w:p><w:p><w:t>Worksheet</w:t></w:p></w:body>")
    assert organize.extract(doc) == ("Lab 04\nWorksheet", None)
    deck = tmp_path / "b.pptx"
    with zipfile.ZipFile(deck, "w") as z:
        z.writestr("ppt/slides/slide10.xml", "<a:p><a:t>ten</a:t></a:p>")
        z.writestr("ppt/slides/slide2.xml", "<a:p><a:t>two</a:t></a:p>")
    assert organize.extract(deck)[0].split() == ["two", "ten"]


def test_unique(tmp_path):
    (tmp_path / "x.pdf").write_text("")
    taken = {tmp_path / "x-2.pdf"}
    assert organize.unique(tmp_path / "x.pdf", taken) == tmp_path / "x-3.pdf"


def test_skips_projects_and_hidden(tmp_path):
    (tmp_path / "Lab2" / "src").mkdir(parents=True)
    (tmp_path / "Lab2" / ".project").write_text("")
    (tmp_path / "Lab2" / "src" / "Main.java").write_text("")
    (tmp_path / ".metadata" / "plugins").mkdir(parents=True)
    (tmp_path / ".metadata" / "plugins" / "log.txt").write_text("")
    (tmp_path / "notes.txt").write_text("")
    skipped = []
    assert organize.find_files(tmp_path, tmp_path / "Uni", skipped) == [tmp_path / "notes.txt"]
    assert skipped == [(tmp_path / "Lab2", "code project, left as-is")]


def test_plan_apply_undo(tmp_path):
    src, dest, log = tmp_path / "src", tmp_path / "Uni", tmp_path / "moves.jsonl"
    src.mkdir()
    (src / "asdf.txt").write_text("linked lists notes")
    (src / "qwer.txt").write_text("more linked lists")
    (src / "junk.zip").write_bytes(b"PK")
    fake = {"course": "COMP1511 Programming Fundamentals", "category": "Notes", "title": "Linked Lists"}
    with patch.object(organize, "classify", return_value=fake):
        moves, skipped = organize.plan(src, dest, ["COMP1511 Programming Fundamentals"], "m", cache=None)
    folder = dest / "COMP1511 Programming Fundamentals" / "Notes"
    assert sorted(d for _, d in moves) == [folder / "linked-lists-2.txt", folder / "linked-lists.txt"]
    assert [p.name for p, _ in skipped] == ["junk.zip"]

    organize.apply(moves, log)
    assert not (src / "asdf.txt").exists() and (folder / "linked-lists.txt").exists()

    organize.undo(log)
    assert (src / "asdf.txt").read_text() == "linked lists notes"
    assert (src / "qwer.txt").exists() and not folder.exists()


def test_duplicates_secrets_and_cache(tmp_path):
    src, cache = tmp_path / "src", tmp_path / "cache.json"
    src.mkdir()
    (src / "Lab05.txt").write_text("lab five")
    (src / "Lab05 (1).txt").write_text("lab five")  # identical copy
    (src / "passwords.txt").write_text("hunter2")
    fake = {"course": "C", "category": "Labs", "title": "Lab 05"}
    with patch.object(organize, "classify", return_value=fake) as ai:
        moves, skipped = organize.plan(src, tmp_path / "Uni", ["C"], "m", lambda *a: None, cache)
        assert ai.call_count == 1
        assert [p.name for p, _ in moves] == ["Lab05 (1).txt"]  # sorted: first copy kept
        assert sorted(why.split(" of")[0] for _, why in skipped) == ["duplicate", "looks like a password or key file, not read"]
        organize.plan(src, tmp_path / "Uni", ["C"], "m", lambda *a: None, cache)
        assert ai.call_count == 1  # second scan answered from the cache
        organize.plan(src, tmp_path / "Uni", ["C", "D"], "m", lambda *a: None, cache)
        assert ai.call_count == 2  # course list changed: ask again


def test_read_text_encodings(tmp_path):
    for enc, data in [("utf-16", "Bài tập 1".encode("utf-16")), ("cp1252", "café résumé".encode("cp1252"))]:
        f = tmp_path / f"{enc}.txt"
        f.write_bytes(data)
        assert organize.read_text(f) == ("Bài tập 1" if enc == "utf-16" else "café résumé")


def test_names_cut_at_word_break_and_secrets():
    assert organize.safe_name("four year plan cs bs ai emphasis math bs general math with honors", 40) == "four-year-plan-cs-bs-ai-emphasis-math-bs"
    assert [n for n in ["passwords.txt", "id_rsa", "server.pem", "2fa backup codes.txt", "Lab05.pdf", "tokens lecture.pdf"]
            if organize.SECRET_NAME.search(n)] == ["passwords.txt", "id_rsa", "server.pem", "2fa backup codes.txt"]


def test_apply_never_overwrites(tmp_path):
    src, dst = tmp_path / "a.txt", tmp_path / "out" / "lab.txt"
    src.write_text("new")
    dst.parent.mkdir()
    dst.write_text("already here")  # appeared after the scan
    organize.apply([(src, dst)], tmp_path / "log.jsonl")
    assert dst.read_text() == "already here" and (tmp_path / "out" / "lab-2.txt").read_text() == "new"
    organize.undo(tmp_path / "log.jsonl")
    assert src.read_text() == "new" and dst.read_text() == "already here"


def test_nearest_course():
    lab, logic = [1.0, 0.0], [0.0, 1.0]
    ex = [(lab, "CSCI 1301", "Labs")] * 3 + [(logic, "CSCI 2610", "Lectures")] * 2
    assert organize.nearest_course([0.95, 0.31], ex) == ("CSCI 1301", "Labs")
    assert organize.nearest_course([0.6, 0.8], ex) is None  # closest 3 disagree
    assert organize.nearest_course([0.5, 0.5], ex[:3]) is None  # all agree but not similar enough (0.5 < 0.7)
    assert organize.nearest_course([1.0, 0.0], ex[:2]) is None  # too few examples


def test_sorted_files_override_ai(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "tweets.txt").write_text("smoke 40.49 -105.01 its raining ash")
    ai = {"is_coursework": False, "course": "Personal", "category": "Documents", "title": "fire report"}
    examples = [([1.0, 0.0], "CSCI 1301", "Labs")] * 3 + [([0.0, 1.0], "Personal", "Documents")]
    with patch.object(organize, "classify", return_value=ai), patch.object(organize, "sorted_examples", return_value=examples), \
            patch.object(organize, "embed", return_value=[1.0, 0.0]):
        moves, _ = organize.plan(src, tmp_path / "Uni", ["CSCI 1301"], "m", lambda *a: None, None)
    assert moves[0][1] == tmp_path / "Uni" / "CSCI 1301" / "Labs" / "fire-report.txt"


def test_personal_papers():
    p = organize.personal_paper
    assert p(Path("cs.pdf"), "UNIVERSITY OF GEORGIA Student Name Doe Student ID 811 Degree BS Audit")
    assert p(Path("Jane Doe - Resume.pdf"), "anything")
    assert p(Path("x.pdf"), "Jane Doe\njane@uga.edu • (706) 555-1234\nEDUCATION")
    assert p(Path("plan.md"), "# 4-year plan: CS BS")
    syllabus = "CSCI 1301 Syllabus Fall 2026\nInstructor: Dr. X\nOffice hours MWF\n" + "x " * 100 + "x@uga.edu (706) 555-1234"
    assert not p(Path("1301-26f.pdf"), syllabus)  # contact details further down: still coursework
    assert not p(Path("Lab02.pdf"), "Lab 02 computing taxes and pay")
    assert organize.folder_name('CSCI 1301: "Intro"?') == "CSCI 1301 Intro" and organize.folder_name(" . ") == "Unsorted"
