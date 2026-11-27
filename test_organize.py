from pathlib import Path
from unittest.mock import patch
import organize


def test_safe_name():
    assert organize.safe_name('Week 3: Linked Lists / "Intro"?') == "week-3-linked-lists-intro"
    assert organize.safe_name("...") == "untitled"
    assert len(organize.safe_name("a" * 200)) == 60


def test_unique(tmp_path):
    (tmp_path / "x.pdf").write_text("")
    taken = {tmp_path / "x-2.pdf"}
    assert organize.unique(tmp_path / "x.pdf", taken) == tmp_path / "x-3.pdf"


def test_plan_apply_undo(tmp_path):
    src, dest, log = tmp_path / "src", tmp_path / "Uni", tmp_path / "moves.jsonl"
    src.mkdir()
    (src / "asdf.txt").write_text("linked lists notes")
    (src / "qwer.txt").write_text("more linked lists")
    (src / "junk.zip").write_bytes(b"PK")
    fake = {"course": "COMP1511 Programming Fundamentals", "category": "Notes", "title": "Linked Lists"}
    with patch.object(organize, "classify", return_value=fake):
        moves, skipped = organize.plan(src, dest, ["COMP1511 Programming Fundamentals"], "m")
    folder = dest / "COMP1511 Programming Fundamentals" / "Notes"
    assert sorted(d for _, d in moves) == [folder / "linked-lists-2.txt", folder / "linked-lists.txt"]
    assert [p.name for p, _ in skipped] == ["junk.zip"]

    organize.apply(moves, log)
    assert not (src / "asdf.txt").exists() and (folder / "linked-lists.txt").exists()

    organize.undo(log)
    assert (src / "asdf.txt").read_text() == "linked lists notes"
    assert (src / "qwer.txt").exists() and not folder.exists()
