# AGENTS.md — for every coding agent (Claude, Codex, Qwen, ...)

## WAKE-UP (before doing any work)

Two reads:

1. **`knowledge-base/`** — this repo's brain: what the app is, how it works,
   where it's going. It is the root of trust — keep it aligned with the code
   before trusting any of it.
2. **`ai-pack/ai-use-theory/ai-use-theory.md`** — the method: the four-phase
   task flow (orient → generate → compare → repair) and the pyramid
   (KB → logs → tests → features). Load it before modifying any code; when
   something breaks, run the flow instead of speculating.

Read-only tasks (answering questions, explaining code, searching) don't need
the full protocol.
