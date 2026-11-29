# Nothing Notes — the business case

<img src="./nothing-notes-logo.png" alt="Nothing Notes logo: two editing paths merge into one note" width="360">

## The problem: small teams lose the context behind decisions

A team of 2–10 might discuss a launch in chat, track the plan in a shared doc,
and keep staging details in someone's personal notes. When the launch date
changes, it's hard to tell which version the team agreed to or who changed it.
A later save can hide a teammate's edits. Deletion feels final, so people keep
clutter just in case. And sharing across tools makes access hard to track.

## The solution: one Library with a history the team can use

Put personal and team notes in one searchable Library. When Ada and Grace
save different launch dates, open History to see who saved each draft and when.
Read either version without changing the current note, then compare the saved
drafts and choose which passages belong in the plan. Saving the result adds a
new revision that records both sources. The team makes the decision; the app
keeps the record.

That record gets more useful with each decision the team can revisit. It gives
people a reason to keep the next decision in the same place instead of making
another copy somewhere else.

## The decisions that make it work

| Decision | Why it matters |
| --- | --- |
| **Keep one append-only revision log.** ClickHouse stores a full snapshot on each save. The latest revision is the current note. The notes table uses plain `MergeTree` so background compaction doesn't drop older versions. | History and the current note come from the same source. There's no separate audit table to keep in sync. |
| **Record deletion instead of erasing history.** A deletion entry hides the note from the Library. | Teams can clean up without losing the record. Authorized readers can still look up its history by ID. |
| **Make merges explicit.** Compare two saved drafts of the same note and save the result as a new revision with both source references. | The app never silently chooses the text to keep in a merge or rewrites the source drafts. |
| **Make sharing a single choice.** A note is personal or belongs to one team. Current membership governs the note and all its revisions, even for the creator. | You know who can read or edit the note without managing per-person permissions. Leaving the team closes access. |
| **Save Markdown and protect attachments separately.** The editor shows formatting as you type. Image references and captions are saved with the revision; the private image is served only after an access check. | Text remains readable outside the editor, and the evidence behind a decision stays with the right version without making the image public. |
| **Search current notes.** The ClickHouse text index finds candidates; the query checks the latest version and filters out inaccessible or deleted notes. | A search doesn't return a launch date that only appeared in an old draft. |
| **Keep the API simple to reason about.** Services centralize business rules, signed tokens avoid a session store, and explicit SQL makes ClickHouse-specific queries visible. | The same rules apply across endpoints, and the data model is visible in the code that reads it. |

The [architecture decisions](../04-decisions.md) cover alternatives and
trade-offs. The [workspace guide](../05-workspace-ui.md) explains the Library,
editor, History, and merge review in more detail.

## What works today and what comes next

**Today:** Create, search, and share notes, read attributed history (including
deleted notes by ID), and merge two saved revisions of a live note.

**Next:** Make simultaneous saves race-safe and let users restore a deleted note
to the Library. As the log grows, [bound browse and history reads](../06-clickhouse-scalability.md)
without removing the saved record. The goal is to recover saved work, not to
offer live co-editing.

## Presentation

- [Open the HTML deck](./deck/index.html) — 11 slides. Use the arrow keys or dots
  to navigate, `?slide=N` to jump to a slide, or `?print=1` for the print view.
- [Download the PDF](./deck/ui-plan.pdf) — one 16:9 slide per page.
