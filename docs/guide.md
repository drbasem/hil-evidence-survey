# Step-by-step guide

From an empty folder to a finished survey. To install the skill first, see the [README](../README.md#install).

You talk to Claude in ordinary language, and Claude runs the commands. Your work is to answer questions, read the reports, supply papers that cannot be downloaded, and approve each stage or ask for changes.

## Before you start

Have these ready. Claude recommends an answer for anything you are unsure about.

- The topic, the authors and the target venue.
- Where the project should live: a folder, a private GitHub repo, or both.
- Which AI tools you have: Claude alone, or also Codex or Gemini.
- Whether your unpublished text, and separately the source PDFs, may be sent to each of them.
- Your writing style: a sample paper, written instructions, or plain academic style.

**Try one section first.** A full survey takes many agent turns, and all the evidence has to be checked. Ask for a trial with about ten sources, and look at the result before you commit to a full paper.

## Start

1. Open Claude Code in the folder that will hold your surveys.
2. Say what you want, or type `/hil-evidence-survey`:

   > Start a survey on tethered drones with hil-evidence-survey. I am the author, and I want to approve every stage.

3. Answer the setup questions. Claude then creates the project folder.

## The nine stages

Every stage ends the same way: Claude gives you a report and the decisions it needs, and it waits. Say *"Approved"* to go on, or say what to change. Nothing moves forward without your answer.

| Stage | What the agents do | What you do |
|---|---|---|
| **0 Setup** | Look up the venue's limits and AI policy, propose the team, create the project | Answer the questions, confirm limits and permissions |
| **1 Scope** | Find competing surveys, propose questions, contributions and a title | Decide what is in, what is out, and what is new |
| **2 Search** | Search several databases, log every query, screen every paper with a reason | Agree the inclusion rules before screening, then check the selection for missing work |
| **3 Library** | Download legal full texts, register them, check DOIs and retractions | Download the paywalled papers listed in `references/to-download.csv` into `references/to-download/` |
| **4 Evidence** | One agent records exact passages, another approves or rejects each one | Read a sample of the proof list, and settle disputed claims |
| **5 Outline** | Propose the taxonomy, page budget, and a writer and reviewer for each section | Approve the structure. Changing it later costs much more |
| **6 Writing** | Write each section, review it, answer the findings, verify the changes | Read the sections and settle disagreements. You get a PDF and an Overleaf ZIP |
| **7 Whole-paper review** | A referee who wrote nothing reviews the full paper | Decide on the major points |
| **8 Final** | Check the limits, build clean files, list facts for the AI-use statement | Read the whole paper, write the AI-use statement, submit it yourself |

You can go back. Adding a source or a claim during writing is normal, and it follows the same rules.

## A turn with Codex or another app

A model from another provider makes the best reviewer. You carry a short message between the two apps, and you never have to write it.

1. Claude prepares a task file, `handoffs/<agent>.md`, and gives you a message.
2. Open the **same project folder** in Codex, start a new chat, and paste the message.
3. Codex works only on the files that the task allows. It ends with a return message.
4. Paste that message in Claude's chat. Claude checks the work before using it, and tells you what comes next.

If the other app stops halfway, tell Claude. There is a ready message for each case in the project's `MESSAGES.md`.

## Continue later, or on another computer

Open the project folder in a new Claude chat and say:

> Use the hil-evidence-survey skill and continue this project as coordinator. Read HANDOFF.md and DECISIONS.md, run the status command, and tell me where we are and what you need from me.

If a synced folder such as OneDrive or Dropbox holds the project, let the sync finish before you change computers. With GitHub, push before and pull after.

## What is in a project folder

| Path | Content |
|---|---|
| `HANDOFF.md`, `DECISIONS.md` | The present state, and every decision in your own words |
| `project.json` | Limits, agents, sections and permissions |
| `search/` | Every query, and every screened paper with its reason |
| `references/` | Source files, their register, and the list of papers to download |
| `evidence/claims/` | One proof list for each source |
| `paper/` | The LaTeX files |
| `reviews/` | Numbered findings, answers and verdicts |
| `reports/`, `builds/` | Stage reports, PDFs and Overleaf ZIPs |
| `handoffs/` | The task of each agent |

## Commands you can run yourself

You do not need them, but they let you check the agents. Run them inside the project folder.

| Command | What it does |
|---|---|
| `python tools/es.py status` | Shows where the project stands |
| `python tools/es.py page <key> 5` | Prints page 5 of a source |
| `python tools/es.py trace sections/<file>.tex` | Shows each cited sentence beside its passage |
| `python tools/es.py check stage 6` | Runs every check for that stage |
| `python tools/es.py message <agent>` | Prints the message to paste |
| `python tools/es.py build` | Compiles the paper |

`python tools/es.py -h` lists the rest.

## How to check the agents

- Pick five cited sentences at random, run `trace`, and open the PDF pages yourself.
- Ask what was *not* read in full, not downloaded, or not checked. The reports must say so.
- Read the rejected claims. They show what kind of mistake the agents make on your topic.
- Never accept a failed check without a reason that you would defend to a referee.

## Problems

| Problem | What to do |
|---|---|
| Claude does not know the skill | Check that `~/.claude/skills/hil-evidence-survey/SKILL.md` exists, then type `/reload-skills` or restart Claude Code |
| `No module named fitz` | Run `python -m pip install pymupdf` with the same Python that runs the tool |
| `pdflatex is not installed` | Install TeX Live or MiKTeX, or compile the Overleaf ZIP on Overleaf |
| `Chrome or Edge is needed` | Install either one. It is used for report PDFs and for saving web pages |
| Errors with special characters on Windows | Set `PYTHONUTF8=1` |
| A review check fails after an edit | This is intended. The changed text must be verified again by the reviewer |
