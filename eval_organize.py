"""Accuracy check with a real model: generates fake uni files with known answers, classifies them, scores.

    python eval_organize.py [--model gemma3:4b]

Uses its own course list (not your courses.txt) so results are comparable between machines.
Nothing outside a temp folder is touched.
"""
import argparse
import tempfile
from pathlib import Path

import pymupdf

import organize

COURSES = [
    "CSCI 1301 Intro to Computing and Programming | Java basics, loops, arrays, classes",
    "CSCI 2610 Discrete Mathematics | logic, proofs, sets, functions, counting, graphs",
    "ENGL 1101 English Composition I | essays, rhetoric, argument, citations",
    "PBIO 1210 Plants and the World | plant biology, photosynthesis, crops",
    "HIST 2111 American History to 1865 | colonies, revolution, constitution, civil war",
    "CHEM 1211 Freshman Chemistry I | atoms, stoichiometry, bonding, gas laws",
]
C = {c.split()[0] + c.split()[1]: c.split("|")[0].strip() for c in COURSES}  # "CSCI1301" -> full name

# (relative path, kind, content, expected course, expected category or None to not check)
# kind: pdf = text PDF, scan = image-only PDF, png = screenshot, txt = raw text file
CASES = [
    ("asdf.pdf", "pdf", "CSCI 1301 Lecture 7\nArrays in Java\nDeclaring int[] nums = new int[10];\nfor loops over arrays", C["CSCI1301"], "Lectures"),
    ("download (3).pdf", "pdf", "Lab 05: Methods and Parameters\nIn this lab you will write static methods in Java\nSubmit Lab05.java to eLC", C["CSCI1301"], "Labs"),
    ("Untitled.pdf", "pdf", "Homework 4\nDue Friday\n1. Prove by induction that 1+2+...+n = n(n+1)/2\n2. Show that the set of integers is countable", C["CSCI2610"], "Assignments"),
    ("x.pdf", "pdf", "Midterm Exam 1 - Fall 2026\nName: ____\n1. Construct a truth table for (p -> q) ^ ~q\n2. Negate the statement: for all x, P(x)", C["CSCI2610"], "Exams"),
    ("doc1.pdf", "pdf", "English 1101 Syllabus\nInstructor office hours\nGrading: Essay 1 20%, Essay 2 20%, Portfolio 40%\nAttendance policy", C["ENGL1101"], "Syllabus"),
    ("essay final final v2.txt", "txt", "Rhetorical Analysis Essay\nIn her speech, the author appeals to ethos by establishing credibility... thesis: the argument succeeds because", C["ENGL1101"], None),
    ("notes.txt", "txt", "photosynthesis: light reactions in thylakoid, Calvin cycle in stroma, C4 plants like maize, CAM plants", C["PBIO1210"], "Notes"),
    ("IMG_2034.png", "png", "PBIO 1210 - Lecture 12\nPlant Domestication\nWheat, rice and maize were domesticated ~10,000 years ago", C["PBIO1210"], "Lectures"),
    ("Screenshot 2026-10-02 093011.png", "png", "Stoichiometry Practice\n1. How many grams of H2O form from 4.0 g of H2?\n2. Balance: C3H8 + O2 -> CO2 + H2O", C["CHEM1211"], "Assignments"),
    ("scan0007.pdf", "scan", "CHEM 1211 Quiz 3\nIdeal gas law PV = nRT\nCalculate the volume of 2 mol of gas at STP", C["CHEM1211"], "Assignments"),
    ("reading.pdf", "pdf", "Chapter 5: The Constitutional Convention of 1787\nFederalists and Anti-Federalists debated ratification", C["HIST2111"], "Readings"),
    ("hist paper.txt", "txt", "Causes of the American Revolution: taxation without representation, the Stamp Act 1765, Boston Tea Party", C["HIST2111"], None),
    ("Main.java", "txt", "// Lab 6 - Rock Paper Scissors\nimport java.util.Scanner;\npublic class Main { public static void main(String[] a) {} }", C["CSCI1301"], "Code"),
    ("solve.py", "txt", "# count subsets of a set of size n -> 2**n\nfrom itertools import combinations\nprint(sum(1 for k in range(5) for _ in combinations(range(4), k)))", C["CSCI2610"], "Code"),
    ("CSCI 2610/week5.pdf", "pdf", "Week 5 exercises\nFunctions: injective, surjective, bijective\nDetermine whether f(x)=2x+1 is a bijection", C["CSCI2610"], "Assignments"),
    ("CHEM/thing.pdf", "pdf", "Lecture slides: Chemical Bonding\nIonic vs covalent bonds\nLewis structures and VSEPR", C["CHEM1211"], "Lectures"),
    ("resume 2026.pdf", "pdf", "Jordan Lee\nExperience: Barista, Campus Coffee 2025\nSkills: Java, Python, Excel\nEducation: B.S. Computer Science expected 2030", "Personal", "Documents"),
    ("boarding.png", "png", "BOARDING PASS\nATL -> SGN\nFlight 189  Seat 32A\nGate B12  Boarding 10:40", "Personal", "Photos"),
    ("audit.pdf", "pdf", "Degree Works Audit\nStudent: Jordan Lee\nDegree progress 15%\nStill needed: Core Curriculum Area IV", "Personal", "Documents"),
    ("todo.txt", "txt", "buy groceries, call mom, renew passport, gym at 6", "Personal", "Documents"),
]


def make(root, rel, kind, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "txt":
        path.write_text(content, encoding="utf-8")
        return
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=450) if kind == "png" else doc.new_page()
    page.insert_text((40, 60), content, fontsize=18 if kind == "png" else 12)
    if kind == "pdf":
        doc.save(path)
    elif kind == "png":
        page.get_pixmap(dpi=100).save(path)
    else:  # scan: a PDF holding only a picture of the text, like a phone scan
        img = page.get_pixmap(dpi=100).tobytes("png")
        scan = pymupdf.open()
        scan.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=img)
        scan.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=organize.MODEL)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src, dest = Path(tmp) / "messy", Path(tmp) / "Uni"
        for rel, kind, content, *_ in CASES:
            make(src, rel, kind, content)
        moves, skipped = organize.plan(src, dest, COURSES, a.model, cache=None)
        got = {s.relative_to(src).as_posix(): d.relative_to(dest).parts for s, d in moves}
        course_ok = cat_ok = cat_n = 0
        for rel, _, _, want_course, want_cat in CASES:
            parts = got.get(rel)
            if parts is None:
                print(f"  MISSING  {rel}  (skipped: {[w for p, w in skipped if p.name == Path(rel).name]})")
                continue
            c_ok = parts[0] == want_course
            k_ok = want_cat is None or parts[1] == want_cat
            course_ok += c_ok
            if want_cat:
                cat_n += 1
                cat_ok += k_ok
            if not (c_ok and k_ok):
                print(f"  WRONG    {rel}: got {parts[0]} / {parts[1]}, want {want_course} / {want_cat or 'any'}")
        print(f"\ncourse correct:   {course_ok}/{len(CASES)}")
        print(f"category correct: {cat_ok}/{cat_n}")


if __name__ == "__main__":
    main()
