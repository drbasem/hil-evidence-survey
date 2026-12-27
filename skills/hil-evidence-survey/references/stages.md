# Stage details and file formats

Contents: 0 Setup · 1 Scope · 2 Search · 3 Library · 4 Evidence · 5 Outline · 6 Writing · 7 Whole-paper review · 8 Final

All commands are `python tools/es.py ...` inside the project.

## 0 Setup

`project.json` holds the answers. An agent looks like this:

```json
{"id": "writer-1", "role": "writer", "also": ["extractor"], "level": "medium", "provider": "codex", "model": ""}
```

Roles: coordinator, librarian, extractor, checker, writer, reviewer, referee, figures. `also` lets one agent take more roles; the checks still stop it from reviewing itself. Fill in `model` with the exact model once it is known, since the disclosure at the end needs it.

`providers_approved`: `{"claude": {"text": true, "pdfs": true, "date": "2026-01-31"}}`.

**GitHub:** after `init`, and after the author agreed to the name and to a private repo: commit, then `gh repo create <owner>/<name> --private --source . --push`. "Both" means the local folder is the working copy and is pushed after every stage. "GitHub only" still needs a working copy while agents work; it can be deleted once everything is pushed, if the author asks.

## 1 Scope

Find the closest existing surveys first. If one already covers the topic, say so now rather than after the writing. In `reports/stage-1.md` give: research questions, what is in and out, a table of competing surveys (year, scope, what they lack), the proposed contributions, and a working title. Mark every statement about a competing survey as *provisional* until its full text is in the library.

## 2 Search

Record each query in `search/search-log.csv`: date, source, query, filters, number of results, agent. Use several databases, plus backward and forward citations from the closest surveys. Agree the inclusion and exclusion rules with the author *before* screening, then record every screened paper in `search/screening.csv` with decision and reason.

"We found no work that ..." is only allowed when the log shows the search, and the sentence must be limited to that search.

## 3 Library

For each included source:

1. Get the full text from a legal place: the publisher's open version, arXiv, an institutional repository, the author's page, or the author of our paper. Prefer the published edition; if you read another, record it in `--edition` and cite what you read.
2. Paywalled? Add a row to `references/to-download.csv`. The author saves it in `references/to-download/`. Do not use pirate sites or log in for the author.
3. Web page: `snapshot <url> <file.pdf>`, open the result, then register it with `--kind webpage`. Word file: convert to PDF and keep both files.
4. `add-ref <key> <file.pdf> --title "..." --year --doi --url --by <agent>`. It rejects files that are not PDFs and files whose first pages do not show the title.
5. Add the entry to `paper/references.bib` with the same key.

`--read` says how it was read: full, part, abstract, or not read. After extraction, take it from the extractor's Result: `mark-read <key> --read full`.

`check refs --online` compares every DOI with Crossref or DataCite and reports wrong titles and retractions. Entries without a DOI need a check by hand. A clean result does not replace reading the notices.

## 4 Evidence

One file per source, `evidence/claims/<key>.json`, holding a list:

```json
[{
  "id": "smith2024-01",
  "source": "smith2024",
  "page": "5",
  "type": "number",
  "passage": "The mean completion time fell from 41.2 s to 33.5 s (n = 12)",
  "wording": "In a test with 12 participants, the mean completion time fell from 41.2 s to 33.5 s.",
  "conditions": "blindfolded sighted participants, indoor corridor",
  "description": "",
  "crop": "",
  "derivation": "",
  "sections": ["guidance"],
  "extracted_by": "extractor-1",
  "checked_by": "",
  "support_note": "",
  "visual_check": false,
  "status": "draft"
}]
```

- `page` is the page of the PDF file, counted from 1, not the printed page number. A range such as `4-5` is allowed.
- `passage` is copied exactly (use `page <key> 5` or `page <key> 3-6`; without a number it prints the whole source). Skip words with ` ... `. The script ignores only layout: spaces, line-break hyphens, quote styles and capitals.
- `type`: text, number, scope (what the source is about), equation, system_model, figure or table. The last four need `description` and an image: `crop <key> <page> --box left,top,right,bottom` in percent of the page.
- If the text layer is damaged, so that the passage cannot be found, the *checker* may set `visual_check: true` after comparing the crop with the page.
- `type` absence: "this source does not address X". Give the page range of the whole source, and in `description` what was looked for and how. No passage is needed.
- `derivation` shows the calculation of any number that is ours, including that number, for example `(41.2-33.5)/41.2 = 18.7%`.
- `conditions` keeps what is usually lost: participants, setting, simulation or experiment, sample size. The wording must not be stronger than this allows.

The checker opens the page, not only the passage, and asks: does it say this, in general or only here, as a result or as someone else's opinion? It records the answer with `verdict <claim> approve|reject --by <id> --note "<reason>"`, which fills in `status`, `checked_by` and `support_note`. `check claims --final` shows whether anything is still unchecked. A corrected wording by the checker needs a look by a third agent or the coordinator.

A sentence quoted from source A about source B is evidence about A only. Get B.

## 5 Outline

Give the author at least two possible taxonomies with your recommendation. Then fill `sections`:

```json
{"id": "guidance", "title": "Drone-Based Guidance", "file": "sections/guidance.tex",
 "pages": 2.5, "words": 1800, "level": "medium", "mode": "task-oriented", "writer": "writer-1", "reviewer": "reviewer-1"}
```

`words` is optional. The handoffs of the writer and the reviewer both show the limits.

Create the section files with a heading and add `\input` lines to `main.tex`. Fix the shared notation and the acronym list in `paper/notation.md` now; parallel writers otherwise invent different ones. Replace the default class in `main.tex` with the venue's official template, keeping the line `\input{evidence-tags}`.

## 6 Writing

Before the first section, write `style/style.md` and `paper/notation.md` if any agent needs them. Give each claim its section ids at stage 4, because the writer receives all claims of the section; over about 40 is hard to use well.

For each section: handoff to the writer, then `check tex sections/<id>.tex`; handoff to the reviewer; answers; verification; `stamp <id>`; `check review <id>`.

`trace sections/<id>.tex` prints each cited sentence next to its exact passage. It is the reviewer's main tool. It also lists sentences with numbers and no citation, and the approved claims of the cited sources that the section does not use, so that a missing exception is visible.

Review file, `reviews/<id>.json` (`reviews/paper.json` for the whole paper):

```json
{
  "reviewer": "reviewer-1", "reviewer_model": "exact model name",
  "reviewed": "All of guidance.tex against its claims; figure 3 not reviewed",
  "findings": [{
    "id": "F1", "severity": "major", "round": 1,
    "location": "guidance.tex:42", "problem": "...", "evidence": "smith2024 PDF p. 5",
    "fix": "smallest change that solves it",
    "answer": "partly accept", "reply": "...",
    "verdict": "resolved"
  }]
}
```

Severity: blocking, major, minor. Verdict: resolved, partly resolved, open, withdrawn, or settled by author (with `author_words`). No findings is a valid result; say what was examined.

Write the introduction, abstract and conclusion last, after the body is stable.

## 7 Whole-paper review

The referee starts fresh, reads the whole PDF and samples claims against the sources, at least one per section and all in the abstract and conclusion. It looks for what sections cannot show: repetition, contradictions, uneven depth, missing competing work, conclusions stronger than the evidence, unclear novelty. It gives a recommendation (major or minor revision) and findings in the same format. The coordinator sends each finding to the writer of that section. The changed sections need their own stamp again, then the referee stamps `paper`.

## 8 Final

`build --stage 8`, `zip --stage 8`, `report 8`, `check stage 8`. Look at every page of the PDF for clipped tables, bad breaks and unreadable figures. Give the author the facts for the AI-use disclosure: which model did what, from `project.json`, the reviews and the handoff archive. The author writes and signs the statement, and submits.
