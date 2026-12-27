# Messages to paste

You carry the turn from one app to the other with a short message. The files hold everything else, so do not copy long text between apps.

**The easy way:** `python tools/es.py message <agent>` prints the right message for the agent's present state, with the names filled in. The coordinator gives it to you each time. Below are the patterns, if you want to write one yourself. Replace the parts in `< >`.

## Claude to an external agent (Codex, Gemini or another)

First open this project folder in that app and start a **new** chat.

### 1. Start a task

> You are `<agent>` in this HILEvidenceSurvey project. Read AGENTS.md, then handoffs/`<agent>`.md, and do only that task. Edit only the files it allows. Do not commit, push or approve anything. When you finish or get stuck, fill in the Result, set the Status, and end with the return message from the handoff so that I can paste it to the coordinator.

### 2. Next round for the same agent, for example verifying answers

Use the same chat if it is still open. A reviewer must not use a chat that wrote the text.

> There is a new task for you. Read handoffs/`<agent>`.md again from the start, since it has changed, and do only that task. Judge from the files, not from your memory of the last round. End with the return message.

### 3. Continue after a stop (quota, crash, closed app)

> You are `<agent>`. Your task in handoffs/`<agent>`.md was interrupted. Read AGENTS.md and that handoff, look at what is already in the files you may edit, and finish the rest. Do not start again from zero. End with the return message.

## External agent back to Claude

Use the coordinator's chat, or a new Claude chat with this project folder open.

### 4. The agent finished

> Use the hil-evidence-survey skill as coordinator of this project. `<agent>` has finished. Read its Result in handoffs/`<agent>`.md and check its work before relying on it: the matching checks, that only allowed files changed, and the work itself. Then tell me the outcome, the decisions you need from me, and the next message to paste.

### 5. The agent is blocked

> Use the hil-evidence-survey skill as coordinator of this project. `<agent>` is blocked. Read the reason in handoffs/`<agent>`.md, and tell me the options and your recommendation. Do not do the blocked step in another way without asking me.

### 6. The agent stopped without a report

> Use the hil-evidence-survey skill as coordinator of this project. `<agent>` stopped without finishing. Look at handoffs/`<agent>`.md and at the files it may edit, tell me what is done and what is missing, and recommend whether the same agent or another should finish it.

## Coordinator in a new Claude chat, or on another computer

### 7. Continue the project

> Use the hil-evidence-survey skill and continue this project as coordinator. Read HANDOFF.md and DECISIONS.md, run the status command, and tell me where we are and what you need from me. Do not repeat settled decisions.

## While an external agent works

- Do not let Claude edit the files that the agent was given. The coordinator may work on other files.
- Two agents may work at the same time only if each has its own handoff and different files.
- If the other app works on another computer or a cloud copy, push before and pull after, and tell the coordinator the branch and commit.
