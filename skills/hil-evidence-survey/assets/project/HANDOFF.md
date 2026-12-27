# Handoff: {{TITLE}}

_Kept by the coordinator. Last updated {{DATE}}._

**To continue in a new chat:** open this folder, ask for the `hil-evidence-survey` skill, and say "continue this survey". For one agent's task, use the messages in `MESSAGES.md`.

- **What this is:** a survey paper made with HILEvidenceSurvey. Settings are in `project.json`, approvals in `DECISIONS.md`.
- **Current state:** run `python tools/es.py status`.
- **Last done:** project created.
- **In progress:** setup.
- **Next step:** finish stage 0 and ask the author to approve it.
- **Waiting for the author:** approval of the setup.
- **Known problems:** none yet.

## Where things are

| Folder | Content |
|---|---|
| `references/` | `index.csv`, saved sources in `files/`, papers for the author to get in `to-download.csv` |
| `evidence/` | Claims with exact passages, page images |
| `search/` | Search log and screening decisions |
| `paper/` | LaTeX, bibliography, figures |
| `reviews/` | Findings, answers and verdicts |
| `handoffs/` | One file for each agent; old ones in `archive/` |
| `builds/` | PDFs and Overleaf ZIP of each stage |
| `code/`, `prompts/`, `style/` | Code, figure prompts, writing style |
