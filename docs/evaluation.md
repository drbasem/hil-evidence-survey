# Evaluation on a complete survey

_2026-12-27, version 0.1. Evaluated by Claude (Opus 5.6), which also built the tool._

HILEvidenceSurvey took one real survey from setup to a finished paper: a journal survey in wireless communications, 24 pages, 87 references and 13 sections. In a blind check of 48 cited sentences, none was wrong and one was slightly imprecise. This is one survey with no comparison to another way of working, so it shows that the process works, not that it is better.

This page gives counts only. The paper is unpublished, so its text and sources are not here.

## The process

![Nine stages](figures/workflow.svg)

- The author approved all nine stages. No failed check had to be overridden.
- The first and last commits are 42 hours apart, including nights and waiting for the author. Working time was not recorded.
- Claude agents coordinated, extracted and wrote. One Codex agent checked the claims, reviewed the sections and acted as referee. It wrote nothing.
- All checks were run again for this evaluation on a copy of the project: 87 claim checks, 14 reviews, references, citations, figures and limits. There were no errors. The 15 warnings are numbers that need a person to look at them.

## Search and selection

![Records left after each step](figures/selection.svg)

After full reading, some of the 80 papers were removed and a few added, which left 74. Two agents read each of the 74 independently and agreed on the main class for 90.5% (kappa 0.87). On the harder three-level judgment about how well each paper isolates the effect it claims, they agreed for 74.3% (kappa 0.61), and the coordinator settled the differences.

## Did the second check matter?

![Claim checks](figures/claims.svg)

Yes. The extracting agent had already passed the script checks, yet the second provider rejected 44 different claims, two of them twice. A script can prove that a passage is on the page. It cannot see that a qualifier was dropped or that a number belongs to another group of methods. All rejected claims were corrected, and no approved claim was changed later.

The checker was also wrong once: it judged a calculation in a source to be faulty, the coordinator recalculated it, and the checker agreed.

## Did the review matter?

![Review findings](figures/findings.svg)

There were 66 findings: 1 blocking, 34 major and 31 minor. The writers accepted 63 and partly accepted 3. The most common problem was wording that went beyond the evidence, for example a result from simulation stated without saying so.

The referee found 4 major problems in the whole paper after every section had passed its own review. Two of them needed the author's decision about how to count. Section reviews alone would have missed them.

## Blind check of the finished paper

![Blind check](figures/blind-check.svg)

**Method.** 60 sentences were drawn at random from the 238 cited sentences outside tables. In 12 of them one fact was changed on purpose: a number, a condition, a direction or an omission. Four fresh Claude agents then compared all 60 with the source PDFs. They did not see the recorded passages or the checker's notes, and were not told how many errors there were.

| | Sentences | Supported | Minor | Wrong |
|---|---|---|---|---|
| As in the paper | 48 | 47 | 1 | 0 |
| With a planted error | 12 | 0 | 0 | 12 |

- With 0 wrong out of 48, the true rate of wrong sentences could still be as high as 6% (95% confidence).
- The minor case leaves out that a model was also compared with measurements. A second case of the same kind was found in the original part of a changed sentence, so it is not in the table.
- In both cases the fact had been recorded as an approved claim. It was lost between the evidence and the sentence. Both sentences were corrected in the paper after this check.

## Limits

- One survey, one author, one field, and no comparison with a survey written another way.
- The blind check used Claude agents, and Claude also wrote the paper, so they may share blind spots. The planted errors were plain; subtle ones may be harder to catch.
- Table entries, sentences without a citation, and the overall conclusions were not in the blind check.
- Scopus and Web of Science were not searched.
- The same Codex agent reviewed the sections and refereed the paper, in a fresh chat.
- Gemini and the Python code option have not been tried.

## What to improve

1. **Show the reviewer the unused claims of a cited source**, so that a missing exception is visible. **Added on 2026-12-27.** Run on the text as it was before the correction, the new list shows the missing fact for both imprecise sentences. It has not yet been used in a real review.
2. **Extract fewer claims.** Only 342 of the 635 claims (54%) are cited in the paper, but all had to be checked.
3. **Split large sections.** Three sections had 110 to 146 claims each, against the 40 the skill advises.
4. **Use a different agent as referee** when a third one is available.
5. **Log working time and cost** for each stage. Neither can be reported here.

## Reproduce the figures

`python docs/figures.py` draws them from [evaluation-data.json](evaluation-data.json). The counts come from the survey project's own files and git history, which are private.
