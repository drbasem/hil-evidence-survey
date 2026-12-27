#!/usr/bin/env python3
"""HILEvidenceSurvey project tool. Python 3.9+, needs PyMuPDF (pip install pymupdf).

Every survey project keeps its own copy in tools/es.py, so any agent (Claude, Codex,
Gemini, ...) can run the same checks. Run `python tools/es.py -h` for the commands.
Exit code 0 = passed, 1 = errors found, 2 = wrong use.
"""
import argparse
import csv
import datetime
import fnmatch
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.1"
STAGES = ["Setup", "Scope", "Search", "Library", "Evidence", "Outline",
          "Writing", "Whole-paper review", "Final"]
ROLES = ["coordinator", "librarian", "extractor", "checker", "writer",
         "reviewer", "referee", "figures"]
TEXT_TYPES = ["text", "number", "scope"]
ABSENCE = "absence"  # "this source does not address X"
VISUAL_TYPES = ["equation", "system_model", "figure", "table"]
SEVERITIES = ["blocking", "major", "minor"]
ANSWERS = ["accept", "partly accept", "rebut"]
CLOSED = ["resolved", "withdrawn", "settled by author"]
MAX_ROUNDS = 2
INDEX_FIELDS = ["key", "title", "year", "doi", "url", "file", "sha256", "pages",
                "kind", "edition", "read", "accessed", "added_by"]
HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"


class UseError(Exception):
    pass


def today():
    return datetime.date.today().isoformat()


def read_json(path, default=None):
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise UseError(f"missing file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise UseError(f"{path} is not valid JSON: {e}")


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    save(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def save(path, text):
    """Write UTF-8 with LF on every system, so that git shows only real changes."""
    Path(path).write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def text_sha(path):
    """Hash of a text file that ignores Windows/Unix line endings."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def pdf_open(path):
    try:
        import fitz
    except ImportError:
        raise UseError("PyMuPDF is missing. Install it with: python -m pip install pymupdf")
    return fitz.open(str(path))


class Report:
    def __init__(self, name):
        self.name, self.errors, self.warnings, self.info = name, [], [], []

    def show(self):
        for label, rows in (("ERROR", self.errors), ("WARN ", self.warnings), ("info ", self.info)):
            for r in rows:
                print(f"{label} {r}")
        verdict = "FAILED" if self.errors else "passed"
        print(f"== {self.name}: {verdict} ({len(self.errors)} errors, {len(self.warnings)} warnings)")
        return not self.errors


# ---------------------------------------------------------------- project data

def find_root(start=None):
    p = Path(start or os.getcwd()).resolve()
    for d in [p, *p.parents]:
        if (d / "project.json").exists() and (d / "evidence").is_dir():
            return d
    raise UseError("no HILEvidenceSurvey project here (project.json not found). Use --project <folder>.")


def config(root):
    return read_json(root / "project.json")


def agents_by_id(cfg):
    return {a["id"]: a for a in cfg.get("agents", [])}


def load_index(root):
    path = root / "references" / "index.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}


def save_index(root, index):
    with open(root / "references" / "index.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, INDEX_FIELDS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for k in sorted(index):
            w.writerow(index[k])


def load_claims(root):
    """{claim id: claim}. One file per source, so parallel extractors never share a file."""
    claims = {}
    for path in sorted((root / "evidence" / "claims").glob("*.json")):
        for c in read_json(path):
            c["_file"] = path.name
            cid = c.get("id", "?")
            if cid in claims:
                raise UseError(f"claim id {cid} is used twice ({path.name} and {claims[cid]['_file']})")
            claims[cid] = c
    return claims


def parse_bib(text):
    """Small BibTeX reader: {key: {field: value}} with lower-case field names."""
    out, i = {}, 0
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        if m.start() < i or m.group(1).lower() in ("comment", "string", "preamble"):
            continue
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        body, i, fields, k = text[m.end():j - 1], j, {}, 0
        while True:
            f = re.compile(r"\s*,?\s*([\w-]+)\s*=\s*").match(body, k)
            if not f:
                break
            k = f.end()
            if k < len(body) and body[k] in "{\"":
                close, d, s = ("}" if body[k] == "{" else '"'), 0, k + 1
                k += 1
                while k < len(body) and not (body[k] == close and d == 0):
                    d += {"{": 1, "}": -1}.get(body[k], 0)
                    k += 1
                val, k = body[s:k], k + 1
            else:
                s = k
                while k < len(body) and body[k] != ",":
                    k += 1
                val = body[s:k]
            fields[f.group(1).lower()] = " ".join(val.split())
        if m.group(2) in out:
            fields["_duplicate"] = "1"
        out[m.group(2)] = fields
    return out


# ------------------------------------------------------------------- matching

def norm(s):
    """Normalise text so that only layout differences disappear.

    Signs, digits and decimal points are kept: '0.5' must never match '05', nor '-3' match '3'.
    """
    s = unicodedata.normalize("NFKC", s).replace("\u00ad", "")
    s = re.sub("[\u2010-\u2015\u2212]", "-", s)
    s = re.sub("[\u2018\u2019\u02bc`\u00b4]", "'", s)
    s = re.sub("[\u201c\u201d]", '"', s).lower()
    s = re.sub(r"(?<=[\d.])\s+(?=\d)", "\x01", s)  # keep "3 22" different from "322"
    s = re.sub(r"\s+", "", s)
    return re.sub(r"(?<=[^\W\d_])-+(?=[^\W\d_])", "", s)


def page_list(spec, total):
    pages = []
    for part in str(spec).replace(" ", "").split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise ValueError(f"page '{spec}' is not a PDF page number or range")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a < 1 or b > total or b < a:
            raise ValueError(f"page '{spec}' is outside the file (1-{total})")
        pages += range(a, b + 1)
    return pages


def find_passage(passage, text):
    """All parts between ' ... ' must occur in order. Returns (ok, first missing part)."""
    pos = 0
    for part in re.split(r"\s*(?:\[?\.\.\.\]?|\[?\u2026\]?)\s*", passage):
        p = norm(part)
        if not p:
            continue
        # "12" must not be accepted inside "112", "0.12" or "-12".
        before = r"(?<!\d)(?<!\d[.,])(?<!-)" if p[0].isdigit() else ""
        after = r"(?!\d|[.,]\d)" if p[-1].isdigit() else ""
        m = re.compile(before + re.escape(p) + after).search(text, pos)
        if not m:
            return False, part
        pos = m.end()
    return True, None


NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)")
WORDS = {w: str(n) for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                         "fifteen sixteen seventeen eighteen nineteen twenty".split(), 1)}


def numbers(s):
    s = re.sub("[\u2010-\u2015\u2212]", "-", unicodedata.normalize("NFKC", s))
    s = re.sub(r"(?<=\d)\s*-+\s*(?=\d)", " to ", s)  # a range is two numbers, not a negative one
    return {re.sub(r"^(-?)\.", r"\g<1>0.", m.group().replace(",", "").lstrip("+")) for m in NUM.finditer(s)}


def source_numbers(s):
    """Numbers a source states, also in words: 'Thirteen participants' supports 13."""
    return numbers(s) | {WORDS[w] for w in re.findall(r"[a-z]+", s.lower()) if w in WORDS}


class Pages:
    """Cache of normalised page texts."""
    def __init__(self):
        self.docs = {}

    def get(self, path):
        path = str(path)
        if path not in self.docs:
            with pdf_open(path) as d:
                self.docs[path] = [norm(p.get_text()) for p in d]
        return self.docs[path]


# --------------------------------------------------------------------- checks

def check_setup(root):
    r, c = Report("setup"), config(root)
    for f in ("title", "topic", "storage", "pdf_storage", "style"):
        if not c.get(f):
            r.errors.append(f"project.json: '{f}' is not filled in")
    if not c.get("authors"):
        r.errors.append("project.json: 'authors' is empty")
    if c.get("storage") not in ("local", "github", "both"):
        r.errors.append("project.json: storage must be local, github or both")
    if c.get("pdf_storage") not in ("local", "github", "both"):
        r.errors.append("project.json: pdf_storage must be local, github or both (ask the author every time)")
    ids = [a.get("id") for a in c.get("agents", [])]
    if len(ids) != len(set(ids)):
        r.errors.append("project.json: two agents have the same id")
    if not any(a.get("role") == "coordinator" for a in c.get("agents", [])):
        r.errors.append("project.json: there must be a coordinator")
    if sum(a.get("role") == "coordinator" for a in c.get("agents", [])) > 1:
        r.errors.append("project.json: there must be only one coordinator")
    allowed = c.get("providers_approved", {})
    for a in c.get("agents", []):
        roles = [a.get("role"), *a.get("also", [])]
        for role in roles:
            if role not in ROLES:
                r.errors.append(f"agent {a.get('id')}: unknown role '{role}'")
        if a.get("level") not in ("low", "medium", "high"):
            r.errors.append(f"agent {a.get('id')}: level must be low, medium or high")
        if not allowed.get(a.get("provider"), {}).get("text"):
            r.errors.append(f"agent {a.get('id')}: the author has not approved sending text to "
                            f"provider '{a.get('provider')}' (providers_approved)")
    return r


def check_search(root):
    r = Report("search record")
    for name, need in (("search-log.csv", ["date", "source", "query", "results"]),
                       ("screening.csv", ["title", "decision", "reason"])):
        path = root / "search" / name
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig"))) if path.exists() else []
        if not rows:
            r.errors.append(f"search/{name} has no rows")
        for n, row in enumerate(rows, 2):
            for f in need:
                if not (row.get(f) or "").strip():
                    r.errors.append(f"search/{name} line {n}: '{f}' is empty")
    return r


def title_words(s):
    s = re.sub(r"\\[a-zA-Z]+|[{}$\\]", " ", s)
    return [w for w in re.findall(r"[^\W\d_]{4,}", unicodedata.normalize("NFKC", s).lower())]


def check_refs(root, online=False):
    r, index = Report("reference library"), load_index(root)
    bib_path = root / "paper" / "references.bib"
    bib = parse_bib(bib_path.read_text(encoding="utf-8")) if bib_path.exists() else {}
    for k, f in bib.items():
        if "_duplicate" in f:
            r.errors.append(f"{k}: appears twice in references.bib")
        if k not in index:
            r.errors.append(f"{k}: in references.bib but no saved source in references/index.csv")
    for k, row in index.items():
        if k not in bib:
            r.warnings.append(f"{k}: saved source without an entry in references.bib")
        path = root / "references" / "files" / row["file"]
        if not row["file"] or not path.exists():
            r.errors.append(f"{k}: source file is missing ({row['file'] or 'no file name'})")
            continue
        if sha256(path) != row["sha256"]:
            r.errors.append(f"{k}: the file changed after it was registered (checksum differs)")
        if path.stat().st_size > 100 * 1024 * 1024 and config(root).get("pdf_storage") != "local":
            r.errors.append(f"{k}: file is over GitHub's 100 MB limit")
        if row.get("read") not in ("full", "part", "abstract", "not read"):
            r.errors.append(f"{k}: 'read' must be full, part, abstract or not read")
        if row.get("read") == "abstract":
            r.warnings.append(f"{k}: only the abstract was read; tell the author before relying on it")
    if not index:
        r.errors.append("the library is empty")
    if online:
        for k, f in bib.items():
            if not f.get("doi"):
                r.warnings.append(f"{k}: no DOI, check this entry by hand")
                continue
            check_doi(k, f, r)
    return r


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "HILEvidenceSurvey/" + VERSION, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as f:
        return json.load(f)


def check_doi(key, f, r):
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", f["doi"]).replace("\\_", "_")
    q = urllib.parse.quote(doi, safe="/")
    try:
        try:
            m = get_json("https://api.crossref.org/works/" + q)["message"]
            title, notes = (m.get("title") or [""])[0], m.get("updated-by") or []
            years = {str(d["date-parts"][0][0]) for n in ("issued", "published-print", "published-online", "published")
                     for d in [m.get(n) or {}] if d.get("date-parts") and d["date-parts"][0] and d["date-parts"][0][0]}
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            m = get_json("https://api.datacite.org/dois/" + q)["data"]["attributes"]
            title, notes, years = m["titles"][0]["title"], [], {str(m.get("publicationYear"))}
    except urllib.error.HTTPError as e:
        (r.errors if e.code == 404 else r.warnings).append(
            f"{key}: DOI {doi} " + ("was not found in Crossref or DataCite" if e.code == 404 else f"could not be checked ({e.code})"))
        return
    except Exception as e:
        r.warnings.append(f"{key}: DOI not checked, network problem ({type(e).__name__})")
        return
    a, b = set(title_words(html.unescape(re.sub("<[^>]+>", " ", title)))), set(title_words(f.get("title", "")))
    if a and len(a & b) / max(1, min(len(a), len(b))) < 0.6:
        r.errors.append(f"{key}: DOI belongs to another title: '{title}'")
    if years and f.get("year") and f["year"] not in years:
        r.warnings.append(f"{key}: year {f['year']} differs from the DOI record ({', '.join(sorted(years))})")
    for n in notes:
        kind = str(n.get("type", "")).lower()
        if "retract" in kind or "withdraw" in kind:
            r.errors.append(f"{key}: the DOI record lists a {kind}")
        elif kind:
            r.warnings.append(f"{key}: the DOI record lists a {kind}")


def numbers_in_source(path):
    with pdf_open(path) as d:
        return source_numbers(" ".join(p.get_text() for p in d))


def check_claims(root, only=None, final=False):
    r, index, cfg = Report("evidence"), load_index(root), config(root)
    claims, cache, known = load_claims(root), Pages(), agents_by_id(cfg)
    if not claims:
        r.errors.append("there are no claims in evidence/claims/")
    for cid, c in claims.items():
        if only and c.get("source") not in only:
            continue
        bad = r.errors.append
        src = c.get("source")
        if c["_file"] != f"{src}.json" or not re.fullmatch(re.escape(str(src)) + r"-\d{2,}", cid):
            bad(f"{cid}: id must be <source key>-NN and be stored in evidence/claims/<source key>.json")
        if src not in index:
            bad(f"{cid}: source '{src}' is not in the library")
            continue
        path = root / "references" / "files" / index[src]["file"]
        if not path.is_file():
            bad(f"{cid}: source file is missing")
            continue
        kind = c.get("type")
        if kind not in TEXT_TYPES + VISUAL_TYPES + [ABSENCE]:
            bad(f"{cid}: type must be one of {', '.join(TEXT_TYPES + VISUAL_TYPES + [ABSENCE])}")
        if not c.get("wording"):
            bad(f"{cid}: 'wording' (what we may say) is empty")
        crop = c.get("crop")
        if crop and not (root / "evidence" / "crops" / crop).exists():
            bad(f"{cid}: image {crop} is missing")
            crop = None
        if kind in VISUAL_TYPES and not crop:
            bad(f"{cid}: a {kind} needs an image of the page area (es.py crop)")
        by, chk = c.get("extracted_by"), c.get("checked_by")
        for who in (by, chk):
            if who and who not in known:
                bad(f"{cid}: agent '{who}' is not in project.json")
        if not by:
            bad(f"{cid}: 'extracted_by' is empty")
        status = c.get("status")
        if status not in ("draft", "approved", "rejected"):
            bad(f"{cid}: status must be draft, approved or rejected")
        if status == "draft":
            (r.errors if final else r.warnings).append(f"{cid}: not yet checked by a second agent")
        if status == "approved":
            if not chk or chk == by:
                bad(f"{cid}: must be approved by an agent other than the extractor")
            if not c.get("support_note"):
                bad(f"{cid}: the checker must say why the passage supports the wording (support_note)")
        if status == "rejected":
            continue
        # The passage must really be on the page.
        passage = c.get("passage") or ""
        try:
            pages = cache.get(path)
            wanted = page_list(c.get("page"), len(pages))
        except ValueError as e:
            bad(f"{cid}: {e}")
            continue
        if kind == ABSENCE:
            # Nothing can be quoted, so the whole source must have been searched.
            if len(set(wanted)) < len(pages):
                bad(f"{cid}: an absence claim must cover all {len(pages)} pages (page: 1-{len(pages)})")
            if not c.get("description"):
                bad(f"{cid}: say what was looked for and how (description)")
            continue
        visual_ok = crop and c.get("visual_check") is True and chk and chk != by
        if len(norm(passage)) < 12:
            if not (kind in VISUAL_TYPES and c.get("description")):
                bad(f"{cid}: passage is too short to prove anything")
        else:
            ok, missing = find_passage(passage, "".join(pages[p - 1] for p in wanted))
            if not ok:
                other = [str(n) for n, t in enumerate(pages, 1) if find_passage(passage, t)[0]]
                where = f"; it is on PDF page {', '.join(other)}" if other else ""
                msg = f"{cid}: passage is not on PDF page {c.get('page')} of {src}{where}. Not found: \"{missing[:90]}\""
                if visual_ok and not other:
                    r.warnings.append(msg + " (accepted by visual check)")
                else:
                    bad(msg)
        if kind in VISUAL_TYPES and not c.get("description"):
            bad(f"{cid}: describe what the {kind} shows (description)")
        loose = numbers(c.get("wording") or "") - source_numbers(passage + " " + (c.get("description") or ""))
        loose -= numbers(c.get("derivation") or "")
        if loose:
            bad(f"{cid}: number(s) {', '.join(sorted(loose))} in the wording are not in the passage; "
                "fix them, or show the calculation with these numbers in 'derivation'")
        extra = numbers(c.get("conditions") or "") - numbers_in_source(path)
        if extra:
            r.warnings.append(f"{cid}: number(s) {', '.join(sorted(extra))} in 'conditions' are nowhere in the source")
    return r


# ----------------------------------------------------------------------- LaTeX

CITE = re.compile(r"\\(?:cite[a-zA-Z]*|[a-z]+cite)\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}")
EV = re.compile(r"\s*\\ev\{([^}]*)\}")


def strip_comments(t):
    return re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", t)


def tex_files(paper, name="main.tex", seen=None):
    """main.tex and everything it inputs: [(relative name, text without comments)]."""
    seen = {} if seen is None else seen
    path = paper / name
    if not path.suffix or not path.exists():
        path = paper / (name + ".tex")
    if not path.exists():
        return seen
    rel = path.relative_to(paper).as_posix()
    if rel in seen:
        return seen
    seen[rel] = strip_comments(path.read_text(encoding="utf-8"))
    for m in re.finditer(r"\\(?:input|include|subfile)\{([^}]+)\}", seen[rel]):
        tex_files(paper, m.group(1).strip(), seen)
    return seen


def pick(files, wanted):
    """Choose files by name; 'paper/sections/x.tex' and 'sections/x.tex' are the same."""
    wanted = [re.sub(r"^(\./)?paper/", "", w.replace("\\", "/")) for w in wanted]
    lost = [w for w in wanted if w not in files]
    if lost:
        raise UseError(f"not part of main.tex: {', '.join(lost)}. Parts: {', '.join(files)}")
    return {f: files[f] for f in wanted}


def keys(s):
    return [k.strip() for k in s.split(",") if k.strip()]


def citations(text):
    """[(line, position, cited keys, claim ids)]"""
    out = []
    for m in CITE.finditer(text):
        ev = EV.match(text, m.end())
        out.append((text.count("\n", 0, m.start()) + 1, m.start(), keys(m.group(1)), keys(ev.group(1)) if ev else []))
    return out


def sentence_at(text, pos):
    a = max((m.end() for m in re.finditer(r"\\(?:sub)*section\*?\{[^}]*\}(?:\\label\{[^}]*\})?|(?<=[.!?])\s+(?=[A-Z\\$])|\n\s*\n|\\\\|(?<!\\)&", text[:pos])), default=0)
    m = re.compile(r"[.!?](?=\s|$)|\n\s*\n|\\\\|(?<!\\)&").search(text, pos)
    return " ".join(text[a:m.end() if m else len(text)].split())


def plain_numbers(s):
    s = re.sub(r"\\(?:cite[a-zA-Z]*|ref|eqref|label|ev|includegraphics|input|cref|Cref)\*?(?:\[[^\]]*\])*\{[^}]*\}", " ", s)
    s = s.replace("{,}", ",").replace("\\,", " ").replace("~", " ")
    return numbers(re.sub(r"[_^]\{?[\w-]+\}?", " ", s))


def word_count(text):
    t = re.sub(r"\\begin\{(equation|align|tikzpicture|tabular)\w*\*?\}.*?\\end\{\1\w*\*?\}|\$[^$]*\$", " ", text, flags=re.S)
    t = re.sub(r"\\(?:cite[a-zA-Z]*|ref|eqref|label|ev|includegraphics|input|begin|end)\*?(?:\[[^\]]*\])*\{[^}]*\}", " ", t)
    return len(re.findall(r"[^\W_]+(?:['\u2019-][^\W_]+)*", re.sub(r"\\[a-zA-Z]+", " ", t)))


def check_tex(root, sections=None):
    r, claims, index = Report("citations"), load_claims(root), load_index(root)
    files = tex_files(root / "paper")
    if not files:
        r.errors.append("paper/main.tex is missing")
    for s in config(root).get("sections", []):
        if s["file"] not in files:
            r.errors.append(f"section {s['id']}: paper/{s['file']} is missing or not included in main.tex")
    if sections:
        files = pick(files, sections)
    used = set()
    for name, text in files.items():
        checked = set()
        r.info.append(f"{name}: {word_count(text)} words (headings and captions count; commands, citations and math do not)")
        if "\\nocite" in text:
            r.errors.append(f"{name}: \\nocite adds references that support nothing")
        for line, pos, cited, evs in citations(text):
            at = f"{name}:{line}"
            used.update(cited)
            sources = {claims[e]["source"] for e in evs if e in claims}
            for k in cited:
                if k not in index:
                    r.errors.append(f"{at}: {k} is cited but has no saved source")
                if k not in sources:
                    r.errors.append(f"{at}: {k} is cited without a claim, add \\ev{{{k}-NN}} right after \\cite")
            for e in evs:
                if e not in claims:
                    r.errors.append(f"{at}: claim {e} does not exist")
                elif claims[e].get("status") != "approved":
                    r.errors.append(f"{at}: claim {e} is {claims[e].get('status')}, not approved")
                elif claims[e]["source"] not in cited:
                    r.errors.append(f"{at}: claim {e} belongs to {claims[e]['source']}, which is not cited here")
            sent = sentence_at(text, pos)
            good = [claims[e] for x in EV.findall(sent) for e in keys(x) if e in claims]
            if good and sent not in checked:
                checked.add(sent)
                have = set().union(*(source_numbers(" ".join(str(c.get(f) or "") for f in
                                     ("wording", "passage", "description", "derivation"))) for c in good))
                loose = plain_numbers(sent) - have
                if loose:
                    r.warnings.append(f"{at}: number(s) {', '.join(sorted(loose))} are not in the cited claim(s)")
    if not sections:
        for k in sorted(set(index) - used):
            r.info.append(f"{k}: in the library but not cited")
    return r


def trace(root, section=None):
    """Side-by-side list for reviewers: our sentence | the exact passage."""
    claims, out = load_claims(root), []
    files = tex_files(root / "paper")
    where = {}
    for name, text in files.items():
        for *_, evs in citations(text):
            for e in evs:
                where.setdefault(e, {}).setdefault(name)
    for name, text in (pick(files, [section]) if section else files).items():
        rows, seen = citations(text), set()
        if rows:
            out.append(f"\n## {name}\n")
        for line, pos, cited, evs in rows:
            s = sentence_at(text, pos)
            if s not in seen:
                out.append(f"**Line {line}.** {s}\n")
                seen.add(s)
            for e in evs:
                c = claims.get(e, {})
                out.append(f"- `{e}` PDF p. {c.get('page')} ({c.get('type')}, {c.get('status')}): "
                           f"\"{c.get('passage') or c.get('description')}\""
                           + "".join(f"\n  - {f}: {c[k]}" for f, k in (("conditions", "conditions"), ("checker", "support_note")) if c.get(k)))
            out.append("")
        body = re.sub(r"\\begin\{(equation|align|tikzpicture|tabular)\w*\*?\}.*?\\end\{\1\w*\*?\}", " ", text, flags=re.S)
        lone = [x for x in re.split(r"(?<=[.!?])\s+", " ".join(body.split())) if plain_numbers(x) and not CITE.search(x)]
        if lone:
            out.append("### Sentences with numbers and no citation (own result, or missing source?)\n")
            out += [f"- {x[:300]}" for x in lone]
            out.append("")
        # An exception recorded as a claim but left out of the sentence shows up only here.
        cited_here = {k for _, _, cited, _ in rows for k in cited}
        unused = [c for c in claims.values() if c["source"] in cited_here and c.get("status") == "approved"
                  and name not in where.get(c["id"], {})]
        if unused:
            out.append("### Approved claims of the sources cited here that this file does not use (is an exception or limit missing?)\n")
            for c in sorted(unused, key=lambda c: c["id"]):
                other = ", ".join(where.get(c["id"], {}))
                out.append(f"- `{c['id']}` PDF p. {c.get('page')}: {c.get('wording')}"
                           + (f" [conditions: {c['conditions']}]" if c.get("conditions") else "")
                           + (f" (cited in {other})" if other else " (cited nowhere)"))
    return "\n".join(out)


# --------------------------------------------------------------------- reviews

def check_review(root, target, cfg=None):
    """target = section id, or 'paper' for the whole-paper review."""
    r, cfg = Report(f"review of {target}"), cfg or config(root)
    known = agents_by_id(cfg)
    path = root / "reviews" / f"{target}.json"
    if not path.exists():
        r.errors.append(f"{target}: no review yet (reviews/{target}.json)")
        return r
    v = read_json(path)
    who = v.get("reviewer")
    if who not in known:
        r.errors.append(f"{target}: reviewer '{who}' is not in project.json")
    if target == "paper":
        writers = {s.get("writer") for s in cfg.get("sections", [])}
        files = [s["file"] for s in cfg.get("sections", [])]
        if who in writers:
            r.errors.append("paper: the referee wrote part of the paper")
    else:
        sec = next((s for s in cfg.get("sections", []) if s["id"] == target), None)
        if not sec:
            r.errors.append(f"{target}: no such section in project.json")
            return r
        writers, files = {sec.get("writer")}, [sec["file"]]
        if who in writers:
            r.errors.append(f"{target}: the writer reviewed its own section")
    if not v.get("reviewer_model"):
        r.errors.append(f"{target}: the review must name the model that made it (reviewer_model)")
    if not v.get("reviewed"):
        r.errors.append(f"{target}: say what was reviewed and what was not (reviewed)")
    for f in v.get("findings", []):
        fid = f"{target} {f.get('id', '?')}"
        if f.get("severity") not in SEVERITIES:
            r.errors.append(f"{fid}: severity must be {', '.join(SEVERITIES)}")
        for need in ("location", "problem", "evidence", "fix"):
            if not f.get(need):
                r.errors.append(f"{fid}: '{need}' is empty")
        if f.get("answer") not in ANSWERS or not f.get("reply"):
            r.errors.append(f"{fid}: the writer has not answered (accept, partly accept or rebut, with a reason)")
        elif f.get("verdict") not in CLOSED:
            msg = f"{fid}: {f.get('severity')} finding is still {f.get('verdict') or 'not verified'}"
            if f.get("round", 1) >= MAX_ROUNDS:
                msg += " after two rounds: bring it to the author with both positions"
            r.errors.append(msg)
        if f.get("verdict") == "settled by author" and not f.get("author_words"):
            r.errors.append(f"{fid}: record the author's own words (author_words)")
    open_ones = [f for f in v.get("findings", []) if f.get("verdict") not in CLOSED]
    if open_ones:
        waiting = [f for f in open_ones if f.get("answer") not in ANSWERS or not f.get("reply")]
        r.info.append(f"{target}: not an error of the review itself; now waiting for the "
                      + (f"writer to answer {len(waiting)}" if waiting else f"reviewer to verify {len(open_ones)}") + " finding(s)")
    stamp = v.get("verified_sha", {})
    for f in files:
        p = root / "paper" / f
        if p.exists() and stamp.get(f) != text_sha(p):
            r.errors.append(f"{target}: {f} is not the version the reviewer verified; "
                            f"re-check it, then run es.py stamp {target}")
    return r


def check_outline(root):
    r, cfg = Report("outline"), config(root)
    known = agents_by_id(cfg)
    if not cfg.get("sections"):
        r.errors.append("project.json has no sections")
    total = 0
    for s in cfg.get("sections", []):
        for f in ("id", "title", "file", "writer", "reviewer", "level", "mode"):
            if not s.get(f):
                r.errors.append(f"section {s.get('id', '?')}: '{f}' is empty")
        if s.get("writer") == s.get("reviewer"):
            r.errors.append(f"section {s.get('id')}: writer and reviewer are the same agent")
        for f in ("writer", "reviewer"):
            if s.get(f) and s[f] not in known:
                r.errors.append(f"section {s.get('id')}: {f} '{s[f]}' is not in project.json")
        w, v = known.get(s.get("writer"), {}), known.get(s.get("reviewer"), {})
        if w and v and w.get("provider") == v.get("provider"):
            r.warnings.append(f"section {s.get('id')}: writer and reviewer are both {w.get('provider')}; "
                              "a second provider would be more independent")
        total += float(s.get("pages") or 0)
    limit = (cfg.get("limits") or {}).get("pages")
    if limit and total > limit:
        r.errors.append(f"the page budget is {total:g}, over the limit of {limit}")
    return r


def check_figures(root):
    r = Report("figures")
    for f in read_json(root / "figures.json", []):
        fid = f.get("id", "?")
        if f.get("kind") not in ("data", "diagram"):
            r.errors.append(f"figure {fid}: kind must be data or diagram")
        if f.get("made_by") not in ("agent", "external"):
            r.errors.append(f"figure {fid}: ask the author: agent's figure or prompt for an external model (made_by)")
        if f.get("kind") == "data":
            if f.get("made_by") == "external":
                r.errors.append(f"figure {fid}: a data plot must come from code, never from an image model")
            if not f.get("script") or not (root / f["script"]).exists():
                r.errors.append(f"figure {fid}: the script that makes it is missing")
        if f.get("made_by") == "external" and not (f.get("prompt") and (root / f["prompt"]).exists()):
            r.errors.append(f"figure {fid}: the prompt file is missing")
        if not f.get("file") or not (root / "paper" / f["file"]).exists():
            r.errors.append(f"figure {fid}: paper/{f.get('file')} is missing")
        if not f.get("author_approved"):
            r.warnings.append(f"figure {fid}: not yet approved by the author")
    return r


def check_limits(root):
    r, limits = Report("venue limits"), config(root).get("limits") or {}
    paper, have = root / "paper", {}
    if (paper / "main.pdf").exists():
        with pdf_open(paper / "main.pdf") as d:
            have["pages"] = len(d)
    bbl = paper / "main.bbl"
    if bbl.exists():
        have["references"] = len(re.findall(r"\\bibitem", bbl.read_text(encoding="utf-8", errors="replace")))
    aux = "".join(p.read_text(encoding="utf-8", errors="replace") for p in paper.rglob("*.aux") if "tags" not in p.name)
    have["figures"] = len(re.findall(r"\\@writefile\{lof\}\{\\contentsline ?\{figure\}", aux))
    have["tables"] = len(re.findall(r"\\@writefile\{lot\}\{\\contentsline ?\{table\}", aux))
    for k in ("pages", "references", "figures", "tables"):
        if k not in have:
            r.errors.append(f"{k}: unknown, build the paper first")
        elif limits.get(k) and have[k] > limits[k]:
            r.errors.append(f"{k}: {have[k]}, over the limit of {limits[k]}")
        else:
            r.info.append(f"{k}: {have[k]}" + (f" of {limits[k]}" if limits.get(k) else " (no limit)"))
    return r


def stage_checks(root, n):
    cfg, out = config(root), [check_setup(root)]
    if n >= 2:
        out.append(check_search(root))
    if n >= 3:
        out.append(check_refs(root))
    if n >= 4:
        out.append(check_claims(root, final=True))
    if n >= 5:
        out.append(check_outline(root))
    if n >= 6:
        out += [check_tex(root), check_figures(root)]
        out += [check_review(root, s["id"], cfg) for s in cfg.get("sections", [])]
    if n >= 7:
        out.append(check_review(root, "paper", cfg))
    if n >= 8:
        out.append(check_limits(root))
    pdf = Report("stage PDF")
    if not (root / "builds" / f"stage-{n}-report.pdf").exists():
        pdf.errors.append(f"builds/stage-{n}-report.pdf is missing (es.py report {n})")
    if n >= 6 and not list((root / "builds").glob(f"stage-{n}-paper.pdf")):
        pdf.errors.append(f"builds/stage-{n}-paper.pdf is missing (es.py build --stage {n})")
    if n >= 6 and not list((root / "builds").glob(f"stage-{n}-overleaf.zip")):
        pdf.errors.append(f"builds/stage-{n}-overleaf.zip is missing (es.py zip --stage {n})")
    return out + [pdf]


# ------------------------------------------------------------- build and output

def run_tex(cwd, job="main", tags=False):
    """pdfLaTeX, BibTeX, then pdfLaTeX until references settle. No Perl or latexmk needed."""
    if not shutil.which("pdflatex"):
        raise UseError("pdflatex is not installed; use the Overleaf ZIP instead")
    src = r"\def\ESshowtags{1}\input{main.tex}" if tags else "main.tex"
    cmd = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", f"-jobname={job}", src]

    def once(c):
        return subprocess.run(c, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = Path(cwd) / f"{job}.log"
    p = once(cmd)
    aux = Path(cwd) / f"{job}.aux"
    if p.returncode == 0 and aux.exists() and "\\bibdata" in aux.read_text(encoding="utf-8", errors="replace"):
        b = once(["bibtex", job])
        if b.returncode > 1:
            return False, "BibTeX failed:\n" + b.stdout[-1500:]
    for _ in range(4):
        if p.returncode:
            break
        p = once(cmd)
        t = log.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"Rerun to get|Label\(s\) may have changed", t):
            break
    t = log.read_text(encoding="utf-8", errors="replace") if log.exists() else p.stdout
    if p.returncode:
        m = re.search(r"^! .*(?:\n.*){0,6}", t, re.M)
        return False, m.group() if m else p.stdout[-1500:]
    flat = t.replace("\n", "")
    bad = sorted(set(re.findall(r"(?:Citation|Reference) [`'][^']+' (?:on page \d+ )?undefined", flat)))
    wide = [float(x) for x in re.findall(r"Overfull \\hbox \(([\d.]+)pt", t)]
    note = f"{len([w for w in wide if w > 5])} lines run more than 5 pt into the margin" if any(w > 5 for w in wide) else ""
    return (False, "\n".join(bad)) if bad else (True, note)


def build(root, stage=None, tags=True):
    paper = root / "paper"
    ok, note = run_tex(paper)
    print(("built paper/main.pdf" if ok else "BUILD FAILED") + (f"\n{note}" if note else ""))
    if not ok:
        return False
    stage = config(root)["stage"] if stage is None else stage
    (root / "builds").mkdir(exist_ok=True)
    shutil.copy2(paper / "main.pdf", root / "builds" / f"stage-{stage}-paper.pdf")
    if tags:
        ok, note = run_tex(paper, "main-tags", True)
        if ok:
            shutil.copy2(paper / "main-tags.pdf", root / "builds" / f"stage-{stage}-paper-with-claim-tags.pdf")
        else:
            print("the copy with claim tags failed:\n" + note)
    for f in paper.glob("main-tags.*"):
        f.unlink()
    print(f"copied to builds/ as stage-{stage}")
    return ok


SKIP = {".aux", ".log", ".blg", ".out", ".toc", ".lof", ".lot", ".gz", ".fls", ".fdb_latexmk", ".synctex"}


def overleaf(root, stage=None):
    stage = config(root)["stage"] if stage is None else stage
    paper, target = root / "paper", root / "builds" / f"stage-{stage}-overleaf.zip"
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for p in sorted(paper.rglob("*")):
            if not p.is_file() or p.suffix in SKIP or p.name in ("main.pdf", "main.bbl"):
                continue
            q = tmp / p.relative_to(paper)
            q.parent.mkdir(parents=True, exist_ok=True)
            if p.suffix == ".tex":
                # Claim tags and private comments stay in the project.
                t = re.sub(r"[ \t]*\\ev\{[^}]*\}", "", p.read_text(encoding="utf-8")) \
                    if p.name != "evidence-tags.tex" else p.read_text(encoding="utf-8")
                save(q, re.sub(r"(?m)^[ \t]*%%ES.*\n", "", t))
            else:
                shutil.copy2(p, q)
        files = [p for p in sorted(tmp.rglob("*")) if p.is_file()]
        ok, note = run_tex(tmp) if shutil.which("pdflatex") else (True, "not compiled here: no pdflatex")
        if not ok:
            print("The Overleaf copy does not compile:\n" + note)
            return False
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, p.relative_to(tmp).as_posix())
    print(f"wrote {target.relative_to(root)} ({len(files)} files, compiled from a clean copy)" + (f"\n{note}" if note else ""))
    return True


def browser():
    for name in ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        for tail in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            if base and (Path(base) / tail).exists():
                return str(Path(base) / tail)
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if Path(mac).exists():
        return mac
    raise UseError("Chrome or Edge is needed to make this PDF")


class BrowserProfile:
    """Temporary browser profile; the browser may hold a file for a moment after it ends."""
    def __enter__(self):
        self.d = tempfile.mkdtemp()
        return self.d

    def __exit__(self, *_):
        shutil.rmtree(self.d, ignore_errors=True)


def print_pdf(url, target):
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    with BrowserProfile() as prof:
        subprocess.run([browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                        "--no-pdf-header-footer", "--virtual-time-budget=15000", f"--print-to-pdf={target}", url],
                       capture_output=True, timeout=120)
    if not target.exists():
        raise UseError(f"the browser did not make a PDF of {url}")


def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)


def md_html(md):
    """Headings, paragraphs, lists, tables and bold: enough for stage reports."""
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        s = lines[i].rstrip()
        m = re.match(r"(#{1,4}) (.*)", s)
        if m:
            out.append(f"<h{len(m.group(1))}>{inline(m.group(2))}</h{len(m.group(1))}>")
        elif s.startswith("|") and i + 1 < len(lines) and re.match(r"\|[\s:|-]+\|?\s*$", lines[i + 1]):
            def row(x, tag):
                cells = re.split(r"(?<!\\)\|", x.strip().strip("|"))
                return "<tr>" + "".join(f"<{tag}>{inline(c.strip().replace(chr(92) + '|', '|'))}</{tag}>" for c in cells) + "</tr>"
            out.append("<table>" + row(s, "th"))
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                out.append(row(lines[i], "td"))
                i += 1
            out.append("</table>")
            continue
        elif re.match(r"\s*([-*]|\d+\.) ", s):
            tag = "ol" if re.match(r"\s*\d", s) else "ul"
            out.append(f"<{tag}>")
            while i < len(lines) and re.match(r"\s*([-*]|\d+\.) ", lines[i]):
                out.append("<li>" + inline(re.sub(r"^\s*([-*]|\d+\.) ", "", lines[i])) + "</li>")
                i += 1
            out.append(f"</{tag}>")
            continue
        elif s:
            para = [s]
            while i + 1 < len(lines) and lines[i + 1].strip() and not re.match(r"[#|]|\s*([-*]|\d+\.) ", lines[i + 1]):
                i += 1
                para.append(lines[i].strip())
            out.append(f"<p>{inline(' '.join(para))}</p>")
        i += 1
    return "\n".join(out)


CSS = """@page{size:A4;margin:18mm}body{font:10.5pt/1.45 Georgia,serif;color:#1b1f24}h1{font-size:19pt;margin:0 0 4pt}
h2{font-size:14pt;margin:16pt 0 4pt;border-bottom:1px solid #b9c2cb}h3{font-size:11.5pt}table{border-collapse:collapse;width:100%;
font-size:8.8pt;margin:8pt 0}th,td{border:1px solid #c9d0d7;padding:3pt 5pt;text-align:left;vertical-align:top;overflow-wrap:break-word}
th{background:#eef2f5}tr{break-inside:avoid}h1,h2,h3{break-after:avoid}code{font:9pt Consolas,monospace}
ul,ol{margin:4pt 0 4pt 16pt;padding:0}"""


def cell(x):
    return " ".join(str(x or "").split()).replace("|", "\\|")


def stage_report(root, n):
    """reports/stage-N.md (written by the coordinator) + facts read from the project files."""
    cfg, src = config(root), root / "reports" / f"stage-{n}.md"
    if not src.exists():
        raise UseError(f"write reports/stage-{n}.md first (what was done, what is uncertain, what you ask the author)")
    index, claims = load_index(root), load_claims(root)
    md = [f"# Stage {n}: {STAGES[n]}", f"{cfg.get('title')}. {today()}.", "", src.read_text(encoding="utf-8"), "",
          "## Facts from the project files", "",
          f"- Saved sources: {len(index)}",
          f"- Claims: {sum(c.get('status') == 'approved' for c in claims.values())} approved, "
          f"{sum(c.get('status') == 'draft' for c in claims.values())} waiting, "
          f"{sum(c.get('status') == 'rejected' for c in claims.values())} rejected"]
    for rep in stage_checks(root, n)[:-1]:
        md.append(f"- Check, {rep.name}: {'FAILED, ' + str(len(rep.errors)) + ' errors' if rep.errors else 'passed'}"
                  f"{', ' + str(len(rep.warnings)) + ' warnings' if rep.warnings else ''}")
    if n in (3, 8) and index:
        md += ["", "## Saved sources", "", "| Key | Title | Year | Pages | Read |", "|---|---|---|---|---|"]
        md += [f"| {k} | {cell(v['title'])} | {v['year']} | {v['pages']} | {v['read']} |" for k, v in sorted(index.items())]
    if n in (4, 8) and claims:
        md += ["", "## Proof list", "", "| Claim | PDF page | What we may say | Exact passage | Status |", "|---|---|---|---|---|"]
        md += [f"| {k} | {c.get('page')} | {cell(c.get('wording'))} | {cell(c.get('passage') or c.get('description'))} | {c.get('status')} |"
               for k, c in claims.items()]
    if n in (6, 7):
        for p in sorted((root / "reviews").glob("*.json")):
            v = read_json(p)
            md += ["", f"## Review: {p.stem}", "", f"Reviewer: {v.get('reviewer')} ({v.get('reviewer_model')}). {v.get('reviewed', '')}", ""]
            if v.get("findings"):
                md += ["| Finding | Severity | Problem | Writer's answer | Verdict |", "|---|---|---|---|---|"]
                md += [f"| {f.get('id')} | {f.get('severity')} | {cell(f.get('problem'))} | {cell(f.get('answer'))}: {cell(f.get('reply'))} | {f.get('verdict')} |"
                       for f in v["findings"]]
    out = root / "builds" / f"stage-{n}-report.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "report.html"
        save(page, f"<!doctype html><meta charset=utf-8><style>{CSS}</style><body>{md_html(chr(10).join(md))}")
        print_pdf(page.as_uri(), out)
    print(f"wrote {out.relative_to(root)}")
    return True


# --------------------------------------------------------------------- actions

def init(args):
    root = Path(args.folder).resolve()
    if root.exists() and any(root.iterdir()):
        raise UseError(f"{root} is not empty")
    if not ASSETS.exists():
        raise UseError("init must be run from the skill folder, not from a project copy")
    cfg = read_json(ASSETS / "project.json")
    if args.config:
        given = read_json(args.config)
        unknown = set(given) - set(cfg)
        if unknown:
            raise UseError(f"unknown settings: {', '.join(sorted(unknown))}")
        cfg.update(given)
    cfg.update(tool_version=VERSION, created=today(), stage=0, approvals=[])
    for d in ("references/files", "references/to-download", "evidence/claims", "evidence/crops", "search", "reports", "reviews",
              "handoffs/archive", "builds", "code", "prompts", "paper/sections", "paper/figures", "style", "tools"):
        (root / d).mkdir(parents=True, exist_ok=True)
        if d != "tools":
            (root / d / ".gitkeep").touch()
    write_json(root / "project.json", cfg)
    write_json(root / "figures.json", [])
    shutil.copy2(__file__, root / "tools" / "es.py")
    shutil.copytree(ASSETS / "roles", root / "tools" / "roles")
    shutil.copytree(ASSETS / "paper", root / "paper", dirs_exist_ok=True)
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "HANDOFF.md", "DECISIONS.md", "MESSAGES.md"):
        t = (ASSETS / "project" / name).read_text(encoding="utf-8")
        save(root / name, t.replace("{{TITLE}}", cfg.get("title") or "Untitled survey").replace("{{DATE}}", today()))
    main = root / "paper" / "main.tex"
    save(main, main.read_text(encoding="utf-8").replace("{{TITLE}}", cfg.get("title") or "Untitled survey")
                    .replace("{{AUTHORS}}", ", ".join(cfg.get("authors", []))))
    save_index(root, {})
    save(root / "search" / "search-log.csv", "date,source,query,filters,results,agent\n")
    save(root / "search" / "screening.csv", "key,title,year,doi,decision,reason,agent\n")
    save(root / "references" / "to-download.csv", "key,title,doi,url,why_needed,status\n")
    ignore = "*.aux\n*.log\n*.blg\n*.out\n*.synctex.gz\n__pycache__/\n.env\n*.key\n"
    if cfg.get("pdf_storage") == "local":
        ignore += "# The author chose to keep the source files local. index.csv holds their checksums.\nreferences/files/*\n!references/files/.gitkeep\nreferences/to-download/*\n!references/to-download/.gitkeep\n"
        ignore += "# Page images come from the same sources.\nevidence/crops/*\n!evidence/crops/.gitkeep\n"
    save(root / ".gitignore", ignore)
    save(root / ".gitattributes", "* text=auto eol=lf\n*.pdf binary\n*.png binary\n*.zip binary\n")
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root)
    print(f"created {root}")
    return True


def add_ref(root, a):
    src = Path(a.file)
    if not src.is_file():
        raise UseError(f"no such file: {src}")
    if not re.fullmatch(r"[A-Za-z][\w:]*", a.key):
        raise UseError("key: letters, digits, _ and : only, starting with a letter")
    index = load_index(root)
    if a.key in index and not a.replace:
        raise UseError(f"{a.key} is already registered (use --replace to change it)")
    if src.read_bytes()[:1024].find(b"%PDF") < 0:
        raise UseError("this is not a PDF (often a login page saved under a .pdf name). Convert Word files and web pages to PDF first")
    with pdf_open(src) as d:
        pages, words = len(d), " ".join(p.get_text() for p in list(d)[:3])
    tw = set(title_words(a.title))
    seen = norm(words)
    share = sum(w in seen for w in tw) / max(1, len(tw))
    if len(seen) < 60:
        print("WARN  the first pages have no text (a scan?). Run OCR, or prove its claims with page images")
    elif share < 0.7:
        if not a.force:
            raise UseError(f"only {share:.0%} of the title's words are on the first 3 pages: wrong file? (--force if you looked and it is right)")
    dup = [k for k, v in index.items() if v["sha256"] == sha256(src) and k != a.key]
    if dup:
        raise UseError(f"the same file is already registered as {dup[0]}")
    name = a.key.replace(":", "_") + ".pdf"
    dest = root / "references" / "files" / name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    index[a.key] = dict(key=a.key, title=a.title, year=a.year, doi=a.doi, url=a.url, file=name, sha256=sha256(dest), pages=pages,
                        kind=a.kind, edition=a.edition, read=a.read, accessed=today(), added_by=a.by)
    save_index(root, index)
    print(f"registered {a.key}: {pages} pages")
    return True


def verdict(root, a):
    """The checker records one judgment, on one claim, with a reason."""
    c = load_claims(root).get(a.claim)
    if not c:
        raise UseError(f"no claim {a.claim}")
    ag = agents_by_id(config(root)).get(a.by)
    if not ag or not {"checker", "coordinator"} & {ag["role"], *ag.get("also", [])}:
        raise UseError(f"{a.by} is not a checker in project.json")
    if a.by == c.get("extracted_by"):
        raise UseError("you extracted this claim, so another agent must check it")
    if len(a.note.split()) < 4:
        raise UseError("--note must give a specific reason")
    path = root / "evidence" / "claims" / c["_file"]
    rows = read_json(path)
    for x in rows:
        if x["id"] == a.claim:
            x.update(status={"approve": "approved", "reject": "rejected"}[a.decision], checked_by=a.by, support_note=a.note)
            if a.image_compared:
                x["visual_check"] = True
    write_json(path, rows)
    print(f"{a.claim}: {a.decision}")
    return True


def crop(root, a):
    index = load_index(root)
    if a.key not in index:
        raise UseError(f"{a.key} is not in the library")
    import fitz
    with pdf_open(root / "references" / "files" / index[a.key]["file"]) as d:
        if not 1 <= a.page <= len(d):
            raise UseError(f"page must be 1-{len(d)}")
        p = d[a.page - 1]
        w, h = p.rect.width, p.rect.height
        try:
            box = [float(x) for x in a.box.split(",")]
            assert len(box) == 4 and 0 <= box[0] < box[2] <= 100 and 0 <= box[1] < box[3] <= 100
        except (ValueError, AssertionError):
            raise UseError("--box is left,top,right,bottom in percent of the page, e.g. 5,40,50,60")
        rect = fitz.Rect(p.rect.x0 + w * box[0] / 100, p.rect.y0 + h * box[1] / 100, p.rect.x0 + w * box[2] / 100, p.rect.y0 + h * box[3] / 100)
        name = f"{a.key.replace(':', '_')}-{a.name or 'p' + str(a.page)}.png"
        p.get_pixmap(clip=rect, dpi=180).save(str(root / "evidence" / "crops" / name))
    print(f"wrote evidence/crops/{name}. Look at it before you use it")
    return True


def stamp(root, target):
    cfg = config(root)
    files = [s["file"] for s in cfg["sections"] if target == "paper" or s["id"] == target]
    if not files:
        raise UseError(f"no section '{target}'")
    path = root / "reviews" / f"{target}.json"
    v = read_json(path)
    open_ones = [f.get("id") for f in v.get("findings", []) if f.get("verdict") not in CLOSED]
    if open_ones:
        raise UseError(f"findings still open: {', '.join(map(str, open_ones))}")
    v["verified_sha"] = {f: text_sha(root / "paper" / f) for f in files}
    v["verified_on"] = today()
    write_json(path, v)
    print(f"{target}: this exact text is recorded as verified")
    return True


def approve(root, a):
    cfg = config(root)
    if a.stage != cfg["stage"]:
        raise UseError(f"the current stage is {cfg['stage']} ({STAGES[cfg['stage']]})")
    if len(a.words.strip()) < 2:
        raise UseError("--words must quote what the author really said")
    failed = [rep.name for rep in stage_checks(root, a.stage) if not rep.show()]
    if failed and not a.override:
        print(f"\nNOT approved. Failing: {', '.join(failed)}. Fix them, or let the author accept them and pass --override with the reason")
        return False
    if a.stage < len(STAGES) - 1:
        cfg["stage"] = a.stage + 1
    cfg["approvals"].append(dict(stage=a.stage, date=today(), author=a.author, words=a.words, override=a.override or "", failing=failed))
    write_json(root / "project.json", cfg)
    with open(root / "DECISIONS.md", "a", encoding="utf-8", newline="\n") as f:
        f.write(f"\n## {today()}: stage {a.stage} ({STAGES[a.stage]}) approved by {a.author}\n\nAuthor's words: \"{a.words}\"\n"
                + (f"\nAccepted although failing: {', '.join(failed)}. Reason: {a.override}\n" if failed else ""))
    print(f"\nStage {a.stage} approved. Now at stage {cfg['stage']}: {STAGES[cfg['stage']]}")
    return True


COORDINATE = "Use the hil-evidence-survey skill as coordinator of this project. "


def messages(root, agent):
    """The seven messages of MESSAGES.md with the names filled in."""
    h, end = f"handoffs/{agent}.md", "end with the return message from the handoff so that I can paste it to the coordinator."
    return {
        "start": f"You are {agent} in this HILEvidenceSurvey project. Read AGENTS.md, then {h}, and do only that task. Edit only the files "
                 "it allows. Do not commit, push or approve anything. When you finish or get stuck, fill in the Result, set the Status, and " + end,
        "again": f"There is a new task for you. Read {h} again from the start, since it has changed, and do only that task. "
                 "Judge from the files, not from your memory of the last round. When you finish, " + end,
        "resume": f"You are {agent}. Your task in {h} was interrupted. Read AGENTS.md and that handoff, look at what is already in the files "
                  "you may edit, and finish the rest. Do not start again from zero. When you finish, " + end,
        "done": COORDINATE + f"{agent} has finished. Read its Result in {h} and check its work before relying on it: the matching checks, that "
                "only allowed files changed, and the work itself. Then tell me the outcome, the decisions you need from me, and the next message to paste.",
        "blocked": COORDINATE + f"{agent} is blocked. Read the reason in {h}, and tell me the options and your recommendation. "
                   "Do not do the blocked step in another way without asking me.",
        "stopped": COORDINATE + f"{agent} stopped without finishing. Look at {h} and at the files it may edit, tell me what is done and what is "
                   "missing, and recommend whether the same agent or another should finish it.",
        "continue": "Use the hil-evidence-survey skill and continue this project as coordinator. Read HANDOFF.md and DECISIONS.md, run the status "
                    "command, and tell me where we are and what you need from me. Do not repeat settled decisions.",
    }


def message(root, agent, kind=None):
    ag = agents_by_id(config(root)).get(agent)
    if not ag:
        raise UseError(f"no agent '{agent}' in project.json")
    path = root / "handoffs" / f"{agent}.md"
    if ag["role"] == "coordinator":
        kind = "continue"
    elif not path.exists():
        raise UseError(f"{agent} has no handoff yet")
    if not kind:
        state = (dict(HEAD.findall(path.read_text(encoding="utf-8"))).get("Status") or "").split(" ")[0].strip(".:,").lower()
        if state == "closed":
            raise UseError(f"{agent} has no open task; give it one with es.py handoff")
        before = list((root / "handoffs" / "archive").glob(f"{agent}-2*.md"))
        kind = {"ready": "again" if before else "start", "working": "resume", "done": "done", "blocked": "blocked"}.get(state)
        if not kind:
            raise UseError(f"handoffs/{agent}.md has an unknown status '{state}'; choose the message with --kind")
    text = messages(root, agent)[kind]
    to_agent = kind in ("start", "again", "resume")
    print(f"--- Paste this to {agent + ' (' + ag['provider'] + ')' if to_agent else 'Claude, the coordinator'} "
          f"with this folder open: {root}\n\n{text}\n")
    if kind == "again":
        print("--- In a new chat, use --kind start instead\n")
    if kind == "resume":
        print("--- If the agent will not continue, tell Claude: --kind stopped\n")
    return True


HEAD = re.compile(r"^(Status|May edit):[ \t]*(.*)$", re.M)


def handoff(root, a):
    cfg = config(root)
    ag = agents_by_id(cfg).get(a.agent)
    if not ag:
        raise UseError(f"no agent '{a.agent}' in project.json")
    role = a.role or ag["role"]
    if role not in [ag["role"], *ag.get("also", [])]:
        raise UseError(f"{a.agent} does not have the role {role}")
    sec = next((s for s in cfg.get("sections", []) if s["id"] == a.section), None)
    if a.section and a.section != "paper" and not sec:
        raise UseError(f"no section '{a.section}'")
    if sec and role in ("writer", "reviewer") and sec.get(role) != a.agent:
        raise UseError(f"the {role} of {a.section} is {sec.get(role)}, not {a.agent}")
    if sec and role == "writer":
        edit = [f"paper/{sec['file']}"]
        if (root / "reviews" / f"{sec['id']}.json").exists():
            edit.append(f"reviews/{sec['id']}.json")
    elif role in ("reviewer", "referee"):
        edit = [f"reviews/{a.section or 'paper'}.json"]
    else:
        edit = {"librarian": ["references/*", "search/*", "paper/references.bib"], "extractor": ["evidence/claims/*", "evidence/crops/*"],
                "checker": ["evidence/claims/*"], "figures": ["paper/figures/*", "figures.json", "code/*", "prompts/*"],
                "coordinator": ["*"]}.get(role, [])
    if a.sources:
        missing = [k for k in a.sources if k not in load_index(root)]
        if missing or role not in ("extractor", "checker"):
            raise UseError(f"not in the library: {', '.join(missing)}" if missing else "--sources is for extractors and checkers")
        edit = [x for k in a.sources for x in (f"evidence/claims/{k}.json", f"evidence/crops/{k.replace(':', '_')}-*")]
    edit = a.may_edit or edit
    path = root / "handoffs" / f"{a.agent}.md"
    for other in sorted((root / "handoffs").glob("*.md")):
        h = dict(HEAD.findall(other.read_text(encoding="utf-8")))
        if h.get("Status") not in ("ready", "working"):
            continue
        if other == path:
            raise UseError(f"{a.agent} has unfinished work; settle it before giving a new task")
        clash = [x for x in keys(h.get("May edit", "")) if x != "*" for y in edit
                 if y != "*" and (fnmatch.fnmatch(x, y) or fnmatch.fnmatch(y, x))]
        if clash:
            raise UseError(f"{other.stem} is already working on {clash[0]}: one editor per file. Narrow it with --may-edit")
    if path.exists():
        stampname = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.move(str(path), str(root / "handoffs" / "archive" / f"{a.agent}-{stampname}.md"))
    roles = root / "tools" / "roles"
    style = cfg.get("style") or {}
    o = [f"# Handoff: {a.agent}", "", "Status: ready", f"May edit: {', '.join(edit)}", f"Given on: {today()}", "",
         f"Project: {cfg['title']}  ", f"Role: {role}, level {ag['level']}, provider {ag['provider']} ({ag.get('model') or 'model not fixed'})", "",
         "Read `AGENTS.md` first. It has the rules that every agent follows. Then set `Status: working` above.", "",
         "## Your task", "", a.task, *(["", "Sources: " + ", ".join(a.sources)] if a.sources else []), "", "## Finished means", "", a.done_when, "", "## How to do this role", "",
         (roles / f"{role}.md").read_text(encoding="utf-8").strip(), ""]
    if sec:
        o += [f"Limit of this section: {sec.get('pages') or '?'} page(s)" + (f", {sec['words']} words" if sec.get("words") else ""), ""]
    if role == "writer":
        o += ["## Style and limits", "", f"Style: {style.get('kind', 'plain')}. {style.get('detail', '')}",
              ""]
        mine = [(k, c) for k, c in load_claims(root).items() if c.get("status") == "approved"
                and (not sec or not c.get("sections") or sec["id"] in c["sections"])]
        o += ["## Approved claims you may use", ""]
        o += [f"- `{k}` ({c['type']}, PDF p. {c['page']}): {c['wording']}"
              + (f" **Conditions:** {c['conditions']}" if c.get("conditions") else "")
              + (f" **Checker:** {c['support_note']}" if c.get("support_note") else "") for k, c in mine] or ["None yet. Do not write cited text. Set the status to blocked."]
        o.append("")
    rv = root / "reviews" / f"{a.section}.json" if a.section else None
    if role == "writer" and rv and rv.exists():
        todo = [f for f in read_json(rv).get("findings", []) if f.get("verdict") not in CLOSED]
        if todo:
            o += [f"## Open review comments to answer in reviews/{a.section}.json", ""]
            o += [f"- **{f['id']}** ({f['severity']}) {f['location']}: {f['problem']} Suggested: {f['fix']}" for f in todo]
            o.append("")
    o += ["## Result (fill this in at the end)", "", "- Model and version used:", "- Done:", "- Checks run, with result:",
          "- Not checked or uncertain:", "- Questions for the author:", "",
          "## Return message", "", "End your last reply with one of these, so that the author can paste it to the coordinator.", "",
          "If the task is done:", "", "> " + messages(root, a.agent)["done"], "",
          "If you are blocked:", "", "> " + messages(root, a.agent)["blocked"], ""]
    save(path, "\n".join(o))
    print(f"wrote handoffs/{a.agent}.md")
    message(root, a.agent)
    return True


def check_scope(root, since):
    """Files changed since a commit must belong to an agent that was given them."""
    r = Report("edited files")

    def git(*x):
        p = subprocess.run(["git", "-c", "core.quotepath=off", *x], cwd=root, capture_output=True, text=True, encoding="utf-8")
        if p.returncode:
            raise UseError(p.stderr.strip())
        return p.stdout.splitlines()
    top = Path(git("rev-parse", "--show-toplevel")[0]).resolve()
    if top != root.resolve():
        raise UseError("the project is not its own git repository")
    allowed = ["handoffs/*"]
    for p in (root / "handoffs").glob("*.md"):
        h = dict(HEAD.findall(p.read_text(encoding="utf-8")))
        allowed += [x for x in keys(h.get("May edit", "")) if x != "*"]
    for f in sorted(set(git("diff", "--name-only", since) + git("ls-files", "--others", "--exclude-standard"))):
        if not any(fnmatch.fnmatch(f, x) for x in allowed):
            r.errors.append(f"{f} was changed, but no agent was given this file")
    return r


def status(root):
    cfg = config(root)
    print(f"{cfg['title']}\nStage {cfg['stage']}: {STAGES[cfg['stage']]}")
    if cfg["stage"]:
        a = cfg["approvals"][-1]
        print(f"Last approval: stage {a['stage']} on {a['date']}: \"{a['words']}\"")
    for p in sorted((root / "handoffs").glob("*.md")):
        h = dict(HEAD.findall(p.read_text(encoding="utf-8")))
        print(f"  {p.stem}: {h.get('Status', '?')}")
    for s in cfg.get("sections", []):
        rev = check_review(root, s["id"], cfg)
        print(f"  section {s['id']}: writer {s['writer']}, reviewer {s['reviewer']}, "
              + ("review closed" if not rev.errors else rev.errors[0]))
    todo = root / "references" / "to-download.csv"
    if todo.exists():
        n = sum((r.get("status") or "").strip() != "done" for r in csv.DictReader(open(todo, encoding="utf-8-sig")))
        if n:
            print(f"  {n} papers wait for the author to download (references/to-download.csv)")
    return True


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="HILEvidenceSurvey project tool " + VERSION)
    ap.add_argument("--project", help="project folder (default: found from the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, text):
        return sub.add_parser(name, help=text, description=text)
    p = cmd("init", "create a new survey project (run from the skill folder)")
    p.add_argument("folder"); p.add_argument("--config", help="JSON file with the author's answers")
    cmd("status", "where the project stands")
    p = cmd("add-ref", "register a downloaded PDF in the library")
    p.add_argument("key"); p.add_argument("file"); p.add_argument("--title", required=True)
    for x in ("year", "doi", "url", "edition", "by"):
        p.add_argument("--" + x, default="")
    p.add_argument("--kind", default="paper", choices=["paper", "webpage", "word", "standard", "book", "thesis", "other"])
    p.add_argument("--read", default="not read", choices=["full", "part", "abstract", "not read"])
    p.add_argument("--replace", action="store_true"); p.add_argument("--force", action="store_true")
    p = cmd("snapshot", "save a web page as PDF (then add-ref --kind webpage)")
    p.add_argument("url"); p.add_argument("out")
    p = cmd("page", "print the text of PDF pages, to read and to copy exact passages")
    p.add_argument("key"); p.add_argument("page", nargs="?", help="5, 3-6 or 1,4-7; leave out for the whole source")
    p = cmd("mark-read", "coordinator: record how a source was read")
    p.add_argument("key", nargs="+"); p.add_argument("--read", required=True, choices=["full", "part", "abstract", "not read"])
    p = cmd("verdict", "checker: approve or reject one claim")
    p.add_argument("claim"); p.add_argument("decision", choices=["approve", "reject"]); p.add_argument("--by", required=True)
    p.add_argument("--note", required=True, help="why the page does or does not support the wording")
    p.add_argument("--image-compared", action="store_true", help="you compared the crop with the page and the description")
    p = cmd("crop", "save an image of a page area as proof")
    p.add_argument("key"); p.add_argument("page", type=int); p.add_argument("--box", default="0,0,100,100", help="left,top,right,bottom in percent of the page"); p.add_argument("--name", help="short name; the file becomes <key>-<name>.png")
    p = cmd("check", "run checks")
    p.add_argument("what", choices=["setup", "search", "refs", "claims", "outline", "tex", "figures", "review", "limits", "scope", "stage"])
    p.add_argument("target", nargs="*", help="claims: source keys; tex: section files; review: section id or paper; scope: commit; stage: number")
    p.add_argument("--final", action="store_true", help="claims: an unchecked claim is an error")
    p.add_argument("--online", action="store_true", help="refs: compare DOIs with Crossref and DataCite")
    p = cmd("trace", "our sentences next to the exact passages, for reviewers")
    p.add_argument("section", nargs="?")
    p = cmd("handoff", "give a task to an agent")
    p.add_argument("agent"); p.add_argument("--task", required=True); p.add_argument("--done-when", required=True)
    p.add_argument("--section"); p.add_argument("--role"); p.add_argument("--may-edit", nargs="+")
    p.add_argument("--sources", nargs="+", help="extractor or checker: only these source keys, so that several can work at once")
    p = cmd("message", "print the message the author pastes to an external agent, or back to Claude")
    p.add_argument("agent"); p.add_argument("--kind", choices=["start", "again", "resume", "done", "blocked", "stopped", "continue"],
                                            help="default: chosen from the Status in the agent's handoff")
    p = cmd("stamp", "reviewer: record that the present text is the verified one")
    p.add_argument("target")
    p = cmd("build", "compile the paper")
    p.add_argument("--stage", type=int); p.add_argument("--no-tags", action="store_true")
    p = cmd("zip", "make the Overleaf ZIP from a clean copy")
    p.add_argument("--stage", type=int)
    p = cmd("report", "make the stage report PDF from reports/stage-N.md")
    p.add_argument("stage", type=int, choices=range(len(STAGES)))
    p = cmd("approve", "record the author's approval of the current stage")
    p.add_argument("stage", type=int, choices=range(len(STAGES))); p.add_argument("--author", required=True)
    p.add_argument("--words", required=True, help="the author's own words in the chat"); p.add_argument("--override", help="the author's reason to accept failing checks")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "init":
            return 0 if init(a) else 1
        if a.cmd == "snapshot":
            if not re.match(r"https?://", a.url):
                raise UseError("give a full http(s) address")
            print_pdf(a.url, a.out)
            print(f"wrote {a.out}. Open it: a consent page or login wall is not a source")
            return 0
        root = find_root(a.project)
        t = getattr(a, "target", None)
        if a.cmd == "check":
            if a.what in ("review", "scope", "stage") and len(t) != 1:
                raise UseError(f"check {a.what} needs one target")
            reps = {"setup": lambda: [check_setup(root)], "search": lambda: [check_search(root)],
                    "refs": lambda: [check_refs(root, a.online)], "claims": lambda: [check_claims(root, t, a.final)],
                    "outline": lambda: [check_outline(root)], "tex": lambda: [check_tex(root, t)],
                    "figures": lambda: [check_figures(root)], "review": lambda: [check_review(root, t[0])],
                    "limits": lambda: [check_limits(root)], "scope": lambda: [check_scope(root, t[0])],
                    "stage": lambda: stage_checks(root, int(t[0]))}[a.what]()
            ok = all([rep.show() for rep in reps])
        elif a.cmd == "page":
            row = load_index(root).get(a.key)
            if not row:
                raise UseError(f"{a.key} is not in the library")
            with pdf_open(root / "references" / "files" / row["file"]) as d:
                try:
                    wanted = page_list(a.page or f"1-{len(d)}", len(d))
                except ValueError as e:
                    raise UseError(str(e))
                for n in wanted:
                    print(f"===== {a.key}, PDF page {n} of {len(d)} =====\n{d[n - 1].get_text()}")
            ok = True
        elif a.cmd == "mark-read":
            index = load_index(root)
            for k in a.key:
                if k not in index:
                    raise UseError(f"{k} is not in the library")
                index[k]["read"] = a.read
            save_index(root, index)
            print(f"{', '.join(a.key)}: {a.read}")
            ok = True
        elif a.cmd == "trace":
            print(trace(root, a.section)); ok = True
        else:
            ok = {"status": lambda: status(root), "add-ref": lambda: add_ref(root, a), "crop": lambda: crop(root, a), "verdict": lambda: verdict(root, a),
                  "handoff": lambda: handoff(root, a), "stamp": lambda: stamp(root, a.target), "message": lambda: message(root, a.agent, a.kind),
                  "build": lambda: build(root, a.stage, not a.no_tags), "zip": lambda: overleaf(root, a.stage),
                  "report": lambda: stage_report(root, a.stage), "approve": lambda: approve(root, a)}[a.cmd]()
        return 0 if ok else 1
    except UseError as e:
        print(f"STOP  {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
