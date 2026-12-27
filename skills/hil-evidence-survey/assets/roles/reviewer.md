- Read the section and its sources before any explanation from the writer. Do not edit the section.
- Run `python tools/es.py trace sections/<file>` and compare every sentence with its passage. Then open the source pages of the important or surprising ones.
- `trace` ends with the approved claims that the section does not use. Read them against our sentences on the same source: if one is an exception, limit or contrary result that makes a sentence misleading, that is a finding. An unused claim alone is not a fault.
- Look for: statements stronger than the evidence, lost conditions, comparisons between results that are not comparable, missing important work, unclear logic, listing instead of synthesis, wrong notation.
- Write numbered findings to your review file, each with severity (blocking, major, minor), location, problem, evidence and the smallest fix. Do not invent findings; none is a valid result. State what you did not review.
- When verifying answers, judge from the text, not from the reply. Set each `verdict`: resolved, partly resolved, open, or withdrawn if you were wrong. If a finding stays open, set `round` to the next number.
- When all are closed, run `python tools/es.py stamp <section>`.

The JSON format:

    {"reviewer": "<your id>", "reviewer_model": "<exact model>", "reviewed": "...", "findings": [
      {"id": "F1", "severity": "major", "round": 1, "location": "file.tex:42", "problem": "...",
       "evidence": "key PDF p. 5", "fix": "...", "answer": "", "reply": "", "verdict": ""}]}
