# Providers and models

Model names change often. Use the current ones the author has, and record the exact name used.

| Provider | How it works here | Good for | Limits |
|---|---|---|---|
| Claude (this session) | Subagents, started by the coordinator | Any role, parallel work | Shares blind spots with a Claude reviewer |
| Codex | The author opens the project folder in Codex and pastes the message from `es.py message <agent>`. It reads `AGENTS.md` by itself | Independent writer, reviewer or referee; code | The author starts each turn |
| Gemini, app that opens folders | Same as Codex; reads `GEMINI.md` | Independent reviewer, long documents | The author starts each turn |
| Gemini, connector | The coordinator sends text and saves the answer | Second opinion on a claim or section | Sees only what is sent; cannot run checks |
| Any other agent | Same as Codex if it opens folders, else paste | | |

Never put API keys in the project. Before the first use of a provider, ask the author about sending unpublished text and, separately, source PDFs, since publisher terms may forbid the second.

**Independence.** For each section, choose the reviewer from another provider than the writer when possible. If only one provider is available, use a fresh agent with no view of the writer's reasoning, and tell the author that this is weaker.

**Checker and reviewer.** They may be one agent in a small team, but a reviewer who approved the claims tends to trust them. With enough agents, separate the two.

**Quota.** If a provider stops, `handoffs/<agent>.md` shows what is unfinished. Close it, and give the task to another agent.
