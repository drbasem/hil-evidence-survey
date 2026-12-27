"""Run: python -m pytest tests -q   (needs pymupdf and pytest; LaTeX and browser tests skip if absent)"""
import json
import re
import shutil
import sys
from pathlib import Path

import fitz
import pytest

SKILL = Path(__file__).resolve().parent.parent / "skills" / "hil-evidence-survey"
sys.path.insert(0, str(SKILL / "scripts"))
import es  # noqa: E402

P1 = """Guided Walking With Small Drones
We tested the guide with 12 blindfolded participants in an indoor corri-
dor. The mean completion time fell from 41.2 s to 33.5 s. The offset was -3 cm.
In 2021 22 low-
vision volunteers joined."""
P2 = "Limitations\nThe battery lasted 0.5 h and no outdoor test was performed in this work."


def pdf(path, *pages):
    d = fitz.open()
    for t in pages:
        d.new_page().insert_text((50, 60), t, fontsize=9)
    d.save(str(path))
    return path


AGENTS = [dict(id="coord", role="coordinator", level="high", provider="claude"),
          dict(id="w1", role="writer", also=["extractor"], level="medium", provider="claude"),
          dict(id="w2", role="writer", level="medium", provider="claude"),
          dict(id="r1", role="reviewer", also=["checker"], level="high", provider="codex"),
          dict(id="ref", role="referee", level="high", provider="gemini")]


def claim(**k):
    c = dict(id="smith2024-01", source="smith2024", page="1", type="number",
             passage="The mean completion time fell from 41.2 s to 33.5 s",
             wording="The mean time fell from 41.2 s to 33.5 s.", extracted_by="w1", checked_by="r1",
             support_note="Table and text agree; one indoor test.", status="approved", sections=[])
    c.update(k)
    return c


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "p"
    cfg = dict(title="A Survey & Test", topic="t", authors=["A. Author"], storage="local", pdf_storage="local",
               style=dict(kind="plain", detail=""), agents=AGENTS, limits=dict(pages=2, references=1),
               providers_approved={p: dict(text=True) for p in ("claude", "codex", "gemini")},
               sections=[dict(id="guide", title="Guides", file="sections/guide.tex", pages=1, level="medium",
                              mode="sequential", writer="w1", reviewer="r1")])
    cfg["title"] = "A Survey Test"
    (tmp_path / "a.json").write_text(json.dumps(cfg))
    assert es.main(["init", str(root), "--config", str(tmp_path / "a.json")]) == 0
    src = pdf(tmp_path / "s.pdf", P1, P2)
    assert es.main(["--project", str(root), "add-ref", "smith2024", str(src), "--title",
                    "Guided Walking With Small Drones", "--year", "2024", "--read", "full"]) == 0
    (root / "paper/references.bib").write_text("@article{smith2024,\n title={{Guided} Walking With Small Drones},\n author={J. Smith}, journal={J}, year=2024}\n")
    put(root, claim())
    tex(root, "The time fell from 41.2 s to 33.5 s~\\cite{smith2024}\\ev{smith2024-01}.")
    m = root / "paper/main.tex"
    m.write_text(m.read_text().replace("% Sections:", "\\input{sections/guide}\n%").replace("%\\bib", "\\bib"))
    return root


def put(root, *cs):
    (root / "evidence/claims/smith2024.json").write_text(json.dumps(list(cs)))


def tex(root, body):
    (root / "paper/sections/guide.tex").write_text("\\section{Guides}\n" + body + "\n")


def errs(rep):
    return " | ".join(rep.errors)


def test_trace_lists_unused_claims(proj):
    put(proj, claim(), claim(id="smith2024-02", wording="No outdoor test was performed.", conditions="stated as a limit"),
        claim(id="smith2024-03", wording="Rejected wording.", status="rejected"))
    head = "that this file does not use"
    out = es.trace(proj, "sections/guide.tex")
    tail = out.split(head)[1]
    assert "`smith2024-02`" in tail and "No outdoor test" in tail and "stated as a limit" in tail and "cited nowhere" in tail
    assert "smith2024-01" not in tail and "Rejected wording" not in out
    # Used in another file only: still listed, with the place.
    (proj / "paper/sections/other.tex").write_text("It was indoor~\\cite{smith2024}\\ev{smith2024-02}.\n")
    m = proj / "paper/main.tex"
    m.write_text(m.read_text().replace("\\input{sections/guide}", "\\input{sections/guide}\n\\input{sections/other}"))
    assert "(cited in sections/other.tex)" in es.trace(proj, "sections/guide.tex").split(head)[1]
    # Everything used: no list.
    tex(proj, "The time fell~\\cite{smith2024}\\ev{smith2024-01,smith2024-02}.")
    assert head not in es.trace(proj, "sections/guide.tex")


def test_good_project(proj):
    assert not es.check_setup(proj).errors
    assert not es.check_refs(proj).errors
    assert not es.check_claims(proj).errors
    r = es.check_tex(proj)
    assert not r.errors and not r.warnings


@pytest.mark.parametrize("change,message", [
    (dict(passage="The mean completion time fell from 41.2 s to 23.5 s"), "not on PDF page 1"),
    (dict(page="2"), "it is on PDF page 1"),
    (dict(page="9"), "outside the file"),
    (dict(page="abc"), "not a PDF page number"),
    (dict(passage="time"), "too short"),
    (dict(wording="The time fell by 19%."), "19"),
    (dict(checked_by="w1"), "other than the extractor"),
    (dict(support_note=""), "support_note"),
    (dict(wording=""), "wording"),
    (dict(type="equation", description="x"), "needs an image"),
    (dict(id="other-01"), "id must be"),
    (dict(extracted_by="ghost"), "not in project.json"),
    (dict(passage="The offset was 3 cm. In 2021"), "not on PDF page 1"),
])
def test_bad_claims(proj, change, message):
    put(proj, claim(**change))
    assert message in errs(es.check_claims(proj))


@pytest.mark.parametrize("passage,wording", [
    ("12 blindfolded participants in an indoor corridor", "12 blindfolded people took part."),
    ("22 low-vision volunteers joined", "22 people joined."),
    ("We tested the guide ... The offset was \u22123 cm", "The offset was -3 cm."),
    ("tested the guide with 12  BLINDFOLDED participants", "12 people."),
])
def test_layout_is_ignored(proj, passage, wording):
    put(proj, claim(passage=passage, wording=wording))
    assert not es.check_claims(proj).errors


def test_unrelated_derivation_does_not_switch_the_check_off(proj):
    put(proj, claim(wording="The time fell by 19% in 7 tests.", derivation="(41.2-33.5)/41.2 = 18.7%, rounded to 19"))
    assert "number(s) 7 " in errs(es.check_claims(proj))


def test_absence_claim(proj):
    c = dict(type="absence", passage="", wording="The authors report no outdoor test.")
    put(proj, claim(page="1", description="searched for outdoor", **c))
    assert "all 2 pages" in errs(es.check_claims(proj))
    put(proj, claim(page="1-2", description="", **c))
    assert "looked for" in errs(es.check_claims(proj))
    put(proj, claim(page="1-2", description="read in full; searched for outdoor", **c))
    assert not es.check_claims(proj).errors


def test_page_and_mark_read(proj, capsys):
    run = lambda *a: es.main(["--project", str(proj), *a])
    assert run("page", "smith2024") == 0 and "Limitations" in capsys.readouterr().out
    assert run("page", "smith2024", "9") == 2
    assert run("mark-read", "smith2024", "--read", "part") == 0
    assert es.load_index(proj)["smith2024"]["read"] == "part"


def test_derivation_allows_calculated_number(proj):
    put(proj, claim(wording="The time fell by 19%.", derivation="(41.2-33.5)/41.2 = 18.7%, rounded to 19"))
    assert not es.check_claims(proj).errors


def test_passage_order_matters():
    t = es.norm("alpha beta gamma delta")
    assert es.find_passage("alpha beta ... delta", t)[0]
    assert not es.find_passage("delta ... alpha beta", t)[0]


def test_number_edges():
    assert not es.find_passage("12 people walked", es.norm("in all 112 people walked"))[0]
    assert not es.find_passage("5 h of flight", es.norm("only 0.5 h of flight"))[0]
    assert es.find_passage("22 people walked", es.norm("in 2020. 22 people walked"))[0]
    assert not es.find_passage("the gain was 0.5", es.norm("the gain was 0.53"))[0]


def test_number_forms():
    assert es.numbers("an error of .86 and -.5, 1,200 people") == {"0.86", "-0.5", "1200"}
    assert "13" in es.source_numbers("Thirteen people")
    assert "13" not in es.numbers("Thirteen people")


def test_two_same_ids(proj):
    put(proj, claim(), claim())
    with pytest.raises(es.UseError):
        es.check_claims(proj)


@pytest.mark.parametrize("body,message", [
    ("Text \\cite{smith2024}.", "without a claim"),
    ("Text \\cite{ghost}\\ev{smith2024-01}.", "no saved source"),
    ("Text \\cite{smith2024}\\ev{smith2024-77}.", "does not exist"),
    ("Text \\cite{smith2024,ghost}\\ev{smith2024-01}.", "ghost is cited"),
    ("\\nocite{*}", "nocite"),
])
def test_bad_citations(proj, body, message):
    tex(proj, body)
    assert message in errs(es.check_tex(proj))


def test_verdict(proj):
    run = lambda *a: es.main(["--project", str(proj), "verdict", "smith2024-01", *a])
    put(proj, claim(status="draft", checked_by="", support_note="", conditions="indoor only"))
    assert "not yet checked" in errs(es.check_claims(proj, final=True))
    assert run("approve", "--by", "w1", "--note", "page says exactly this result") == 2
    assert run("approve", "--by", "r1", "--note", "ok") == 2
    assert run("approve", "--by", "r1", "--note", "page says exactly this result") == 0
    assert not es.check_claims(proj, final=True).errors
    es.main(["--project", str(proj), "handoff", "w1", "--section", "guide", "--task", "t", "--done-when", "d"])
    for f in ("evidence/claims/smith2024.json", "handoffs/w1.md", "references/index.csv", "project.json"):
        assert b"\r" not in (proj / f).read_bytes()
    assert "indoor only" in (proj / "handoffs/w1.md").read_text(encoding="utf-8")


def test_draft_claim_cannot_be_cited(proj):
    put(proj, claim(status="draft", checked_by=""))
    assert "not approved" in errs(es.check_tex(proj))


def test_wrong_number_in_sentence_warns(proj):
    tex(proj, "The time fell to 30.5 s \\cite{smith2024}\\ev{smith2024-01}.")
    assert "30.5" in es.check_tex(proj).warnings[0]


def test_wrong_number_with_two_citations_warns(proj):
    put(proj, claim(), claim(id="smith2024-02", passage="tested the guide with 12 blindfolded participants", wording="12 people."))
    good = "With 12 people \\cite{smith2024}\\ev{smith2024-02}, it fell to 33.5 s \\cite{smith2024}\\ev{smith2024-01}."
    tex(proj, "\\subsection{Results of 99 tests}\n" + good)
    assert not es.check_tex(proj).warnings
    tex(proj, good.replace("33.5", "35.5"))
    assert "35.5" in es.check_tex(proj).warnings[0]
    assert es.word_count("\\section{Two words}\\label{x} low-vision users \\cite{a}\\ev{a-01} $x=1$.") == 4


def test_section_names(proj, capsys):
    put(proj, claim(conditions="indoor only"))
    for name in ("sections/guide.tex", "paper/sections/guide.tex", "paper\\sections\\guide.tex"):
        assert "indoor only" in es.trace(proj, name)
        assert not es.check_tex(proj, [name]).errors
    assert es.main(["--project", str(proj), "trace", "sections/typo.tex"]) == 2


def test_comment_is_ignored_but_percent_kept(proj):
    tex(proj, "% \\cite{ghost}\nA 5\\% gain.")
    assert not es.check_tex(proj).errors
    assert "5" in es.trace(proj)


def test_changed_source_is_found(proj, tmp_path):
    pdf(proj / "references/files/smith2024.pdf", P1)
    assert "changed after" in errs(es.check_refs(proj))


def test_add_ref_rejects_bad_files(proj, tmp_path):
    run = lambda *a: es.main(["--project", str(proj), "add-ref", *map(str, a)])
    login = tmp_path / "login.pdf"
    login.write_text("<html>Please sign in</html>")
    assert run("x2020", login, "--title", "Some Paper Title") == 2
    other = pdf(tmp_path / "o.pdf", "Quantum Chemistry of Metals\n" + "electron density text " * 12)
    assert run("x2020", other, "--title", "Reinforcement Learning Survey") == 2
    assert run("copy2024", tmp_path / "s.pdf", "--title", "Guided Walking With Small Drones") == 2
    assert run("x2020", other, "--title", "Quantum Chemistry of Metals") == 0


def finding(**k):
    f = dict(id="F1", severity="major", round=1, location="l", problem="p", evidence="e", fix="f",
             answer="accept", reply="done", verdict="resolved")
    f.update(k)
    return f


def review(root, target="guide", who="r1", *fs):
    es.write_json(root / f"reviews/{target}.json", dict(reviewer=who, reviewer_model="m", reviewed="all", findings=list(fs)))


def test_review_flow(proj):
    run = lambda *a: es.main(["--project", str(proj), *a])
    assert "no review yet" in errs(es.check_review(proj, "guide"))
    review(proj, "guide", "w1")
    assert "its own section" in errs(es.check_review(proj, "guide"))
    review(proj, "guide", "r1", finding(verdict="open", round=2))
    assert "bring it to the author" in errs(es.check_review(proj, "guide"))
    assert run("stamp", "guide") == 2
    review(proj, "guide", "r1", finding())
    assert run("stamp", "guide") == 0
    assert not es.check_review(proj, "guide").errors
    tex(proj, "Changed after the review.")
    assert "not the version" in errs(es.check_review(proj, "guide"))
    review(proj, "paper", "w1")
    assert "referee wrote" in errs(es.check_review(proj, "paper"))


def test_handoff_one_editor(proj):
    run = lambda *a: es.main(["--project", str(proj), "handoff", *a, "--task", "t", "--done-when", "d"])
    assert run("w1", "--section", "guide") == 0
    t = (proj / "handoffs/w1.md").read_text(encoding="utf-8")
    assert "smith2024-01" in t and "May edit: paper/sections/guide.tex" in t
    assert run("w1", "--section", "guide") == 2              # unfinished work
    assert run("w2", "--section", "guide") == 2              # not the writer
    assert run("w2", "--may-edit", "paper/sections/*") == 2  # same file
    review(proj, "guide", "r1", finding(verdict="open"))
    (proj / "handoffs/w1.md").unlink()
    assert run("w1", "--section", "guide") == 0
    assert run("r1", "--section", "guide") == 2              # shares the review file while the writer answers
    t = (proj / "handoffs/w1.md").read_text(encoding="utf-8")
    (proj / "handoffs/w1.md").write_text(t.replace("Status: ready", "Status: done"), encoding="utf-8")
    assert run("r1", "--section", "guide") == 0
    assert run("w1", "--role", "extractor") == 0
    assert list((proj / "handoffs/archive").glob("w1-*.md"))


def test_messages(proj, capsys):
    run = lambda *a: es.main(["--project", str(proj), *a])
    say = lambda *a: (run("message", *a), capsys.readouterr().out)[1]
    path = proj / "handoffs/r1.md"

    def state(s):
        path.write_text(es.HEAD.sub(lambda m: f"Status: {s}" if m[1] == "Status" else m[0], path.read_text(encoding="utf-8")), encoding="utf-8")
    give = lambda: run("handoff", "r1", "--section", "guide", "--task", "t", "--done-when", "d")
    assert run("message", "r1") == 2 and run("message", "ghost") == 2
    assert give() == 0
    assert "You are r1" in capsys.readouterr().out                      # handoff prints the start message
    t = path.read_text(encoding="utf-8")
    assert "r1 has finished" in t and "r1 is blocked" in t              # the agent can give it back
    for s, words in (("ready", "do only that task"), ("working", "was interrupted"), ("done", "r1 has finished"),
                     ("blocked: no Python", "r1 is blocked")):
        state(s)
        out = say("r1")
        assert words in out and ("Paste this to r1 (codex)" in out) == (s in ("ready", "working"))
    state("closed")
    assert run("message", "r1") == 2
    assert give() == 0
    assert "There is a new task" in capsys.readouterr().out
    assert "stopped without finishing" in say("r1", "--kind", "stopped")
    assert "continue this project as coordinator" in say("coord")


def test_message_file_matches_tool(proj):
    """MESSAGES.md is what people read; it must say the same as the tool."""
    doc = " ".join((proj / "MESSAGES.md").read_text(encoding="utf-8").replace("`<agent>`", "r1").split())
    for kind, text in es.messages(proj, "r1").items():
        for sentence in re.split(r"(?<=[.:]) ", text)[:2]:
            assert sentence.rstrip(".:") in doc, kind


def test_handoff_sources(proj):
    run = lambda *a: es.main(["--project", str(proj), "handoff", *a, "--task", "t", "--done-when", "d"])
    assert run("w1", "--role", "extractor", "--sources", "ghost") == 2
    assert run("w1", "--role", "extractor", "--sources", "smith2024") == 0
    assert "evidence/crops/smith2024-*" in (proj / "handoffs/w1.md").read_text(encoding="utf-8")
    assert run("r1", "--role", "checker", "--sources", "smith2024") == 2


def test_gate_needs_report_and_words(proj):
    run = lambda *a: es.main(["--project", str(proj), "approve", *a, "--author", "A"])
    assert run("0", "--words", "yes, go on") == 1
    assert run("3", "--words", "yes") == 2
    (proj / "builds/stage-0-report.pdf").write_bytes(b"%PDF")
    assert run("0", "--words", " ") == 2
    assert run("0", "--words", "yes, go on") == 0
    assert es.config(proj)["stage"] == 1
    assert "yes, go on" in (proj / "DECISIONS.md").read_text(encoding="utf-8")


def test_unapproved_provider(proj):
    c = es.config(proj)
    c["providers_approved"].pop("codex")
    es.write_json(proj / "project.json", c)
    assert "codex" in errs(es.check_setup(proj))


def test_data_plot_never_external(proj):
    es.write_json(proj / "figures.json", [dict(id="f", kind="data", made_by="external", file="x.pdf")])
    assert "must come from code" in errs(es.check_figures(proj))


def test_scope_check(proj):
    import subprocess
    g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=proj, check=True, capture_output=True)
    es.main(["--project", str(proj), "handoff", "w1", "--section", "guide", "--task", "t", "--done-when", "d"])
    g("add", "-A"); g("commit", "-qm", "x")
    tex(proj, "New text.")
    assert not es.check_scope(proj, "HEAD").errors
    (proj / "project.json").write_text("{}")
    assert "project.json" in errs(es.check_scope(proj, "HEAD"))
    assert "references/files/smith2024.pdf" not in subprocess.run(["git", "ls-files"], cwd=proj, capture_output=True, text=True).stdout


def test_bib_parser():
    b = es.parse_bib('@article{a, title={A {B} c}, year=2020, note="x, y"}\n@book{b,\n title = "T"\n}\n@comment{z}')
    assert b["a"]["title"] == "A {B} c" and b["a"]["year"] == "2020" and b["a"]["note"] == "x, y" and b["b"]["title"] == "T"


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="no LaTeX")
def test_build_zip_limits(proj):
    import zipfile
    run = lambda *a: es.main(["--project", str(proj), *a])
    assert run("build", "--stage", "6") == 0
    assert "[smith2024-01]" in fitz.open(str(proj / "builds/stage-6-paper-with-claim-tags.pdf"))[0].get_text().replace("\n", "")
    assert "smith2024-01" not in fitz.open(str(proj / "paper/main.pdf"))[0].get_text()
    assert run("zip", "--stage", "6") == 0
    z = zipfile.ZipFile(proj / "builds/stage-6-overleaf.zip")
    assert "main.tex" in z.namelist() and "\\ev" not in z.read("sections/guide.tex").decode()
    assert not [n for n in z.namelist() if "evidence/" in n or n.endswith(".aux") or n == "main.pdf"]
    assert not es.check_limits(proj).errors
    c = es.config(proj); c["limits"]["pages"] = 0.5; es.write_json(proj / "project.json", c)
    assert "over the limit" in errs(es.check_limits(proj))
    tex(proj, "Broken \\cite{nothere}.")
    assert run("build", "--stage", "6") == 1


def test_report_pdf(proj):
    try:
        es.browser()
    except es.UseError:
        pytest.skip("no browser")
    (proj / "reports/stage-4.md").write_text("Text with **bold** and `code`.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- one\n- two\n", encoding="utf-8")
    assert es.main(["--project", str(proj), "report", "4"]) == 0
    t = "".join(p.get_text() for p in fitz.open(str(proj / "builds/stage-4-report.pdf")))
    assert "Proof list" in t and "41.2 s" in t
