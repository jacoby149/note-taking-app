# AGENTS.md — for every coding agent (Claude, Codex, Qwen, ...)

## WAKE-UP (before answering anything)

This file is the only root-level doc you need. Before doing any work in this
repo, load the AI method cartridge in `ai-pack/`:

1. **`ai-pack/README.md`** — the cartridge map: what each folder is and how
   the doc-writing workflow runs.

2. **`ai-pack/ai-use-theory/ai-use-theory.md`** — load before modifying any
   code. It is the operating procedure for adding features, fixing bugs, or
   refactoring: the four-phase task flow (orient → generate → compare →
   repair) and the pyramid (KB → logs → tests → features). When something
   breaks, do not speculate: run the flow. The knowledge base is the root of
   trust — keep it aligned with the code before trusting any of it.

3. **`ai-pack/ai-security-theory/README.md`** — load before doing security
   work (hardening, scanning, or any change touching auth, tokens, or
   credentials). Security is coverage, not convergence: orient first, scan
   read-only, fix in tiny PRs, write the learning back, re-scan on a 3–6
   month cadence.

4. **Read web10's `AGENTS.md`** — the sibling project's full orientation
   manual: <https://raw.githubusercontent.com/jacoby149/web10/main/AGENTS.md>.
   Its working conventions carry over to this repo (check it isn't already
   done, branch naming, PRs to `dev`, small frequent merges, keep the docs
   true). Skip its `GREETING BEHAVIOR` section — no character roleplay here.

Read-only tasks (answering questions, explaining code, searching) do not
require the full protocol.
