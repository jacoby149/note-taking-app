# Nothing Notes — "git for notes"

<img src="./nothing-notes-logo.png" alt="Nothing Notes logo: two editing paths merge into one note" width="360">

One topic in this folder: **who is this product for, and why will they stay?**
The numbered docs answer *what* we build and *how*; this one answers *why it
wins*. The test: if you can't say "why does this exist" in one sentence a
non-technical person understands, the why is missing or wrong.

## The bet

Small teams want **one shared home for their notes where work can't be lost**
— not to time, not to deletion, and not to two people editing the same note
at the same time. Everything else (fast capture, team sharing, search) is
table stakes. **The log is the product: it's what makes every collision and
every mistake recoverable.**

## The customer, and what hurts

The customer is the 2–10 person team from
[01-requirements](../01-requirements.md). Their notes live in chat threads,
docs, and personal scratchpads. Three pains:

1. **"What did this note say back then?"** — someone changed the launch plan
   and the original is gone, or buried under a version history that has a
   retention ceiling.
2. **Two people, one note.** Whoever saves last wins; the other person's
   words are gone, or buried. Teams end up editing carefully around each
   other — or in separate docs — instead of collaborating.
3. **Deletion is scary.** Deleted usually means gone — so people hoard notes
   instead of organizing them, and the clutter becomes the real loss.
4. **Sharing is ad-hoc.** Who-sees-what ends up as a per-person permission
   mess, and every new tool adds another place notes live.

## Why we win (no tech required)

- **Collisions are recoverable — we don't pick a winner.** When two saves
  race, both become permanent attributed revisions. The team sees what each
  person did (the timeline), compares them (the diffs), merges them
  three-way — base, yours, theirs — and the merge lands as the next
  revision. Work is never silently lost, and the "I just overwrote my
  teammate" moment becomes a 30-second recovery.
- **History is permanent and complete.** Not a capped bonus feature: every
  edit stays, forever, attributed to who made it.
- **Deletion is recoverable.** A note can disappear from the list and still be
  read back in full — and put back. This makes the app the *safe* place:
  people move notes there because nothing is lost, which fixes pain #3 at its
  root (organizing stops being scary).
- **Private by default, one-column sharing.** A note is personal until it is
  shared with a team; there is no permission matrix to learn.
- **Yours to take.** Plain text, no proprietary rich-text lock-in; the
  history itself is queryable data.

**The pitch, in two lines:** *Other note apps sell you the canvas — and pick a
winner when two people edit. We sell you the log: what did this note say when,
who said it, and it's all still there.* The collision version, for the demo
moment: *Other apps pick a winner. We keep both — and let you merge.*

**Why this compounds (the moat):** every day in use adds more history. A team
that has lived in the app for a year carries a year of attributed, recoverable
notes — and that is what a switch would throw away. History is the retention
engine, not just a feature. And the moment a team recovers a collision, the
product has earned its place in a way no feature list can.

## The model that makes it true (short version)

The whole pitch rests on one data-model choice: the database is an
**append-only revision log** (ADR-2 in
[04-decisions](../04-decisions.md)). Every edit is a new row; the current note
is the latest row; the table itself is the full history; a delete is a
tombstone row, so the history of a deleted note survives. Sharing is one
immutable `team_id` on the note (ADR-1).

That is the **"git for notes"** framing, and it is what makes the why
memorable: `git log` → the note's full timeline; `git diff` → any two
revisions, side by side; `git merge` → a three-way resolution (base, yours,
theirs) that lands as a *new* revision; `git restore` → an old revision comes
back; `git blame` → an author on every revision; "dangling objects" → the
history of deleted notes.

Deliberately out of scope: branches, staging, and live collaboration. The
merge is a *human* three-way over plain text — the log shows both sides, the
user resolves, the resolution is a new revision. One line of history per
note; the log is the safety net, not a CRDT. (Honest code notes, for the
plan: `PUT` today 404s on a deleted note, so resurrect/restore needs a small
endpoint; `NoteOut` carries no `revision` yet, which the UI's conflict gate
needs; and revision numbering is `max(revision)+1` — a read-then-write that
two truly simultaneous saves can collide on, worth hardening before the merge
story rides on it.)

## What this means for the product

- **The timeline + merge screens are the product, not utilities.** In the UI
  they are the two star screens: the revision timeline (log + diffs +
  restore) and the conflict screen (base / yours / theirs → save the merge as
  a new revision). Build them last, demo them first.
- **The one-line pitch is the "why" test itself** — it goes to marketing copy
  as-is.
- **Honest scope is part of the pitch.** Saying "no branches, no live
  collaboration, one line of history" up front is what keeps the "git for
  notes" claim credible.
- **Logistics:** the API already ships everything the pitch needs
  ([03-api-spec](../03-api-spec.md)). The TypeScript UI is planned (draft plan
  in the workspace-local `.context/ui-plan.md`, published as a slide deck);
  when the UI comes into scope, the "A frontend" non-goal in
  [01-requirements](../01-requirements.md) gets re-scoped to it.

## The deck

This case is also published as a slide deck — business case first, UI second
(11 slides, arrow keys or dots to navigate, `?slide=N` jumps to a slide):

- [deck/index.html](./deck/index.html) — the raw deck: one self-contained HTML
  file, opens in any browser. `?print=1` shows all slides stacked for printing.
- [deck/ui-plan.pdf](./deck/ui-plan.pdf) — the same deck rendered to PDF, one
  slide per page (16:9).
