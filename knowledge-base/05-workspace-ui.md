# The Nothing Notes workspace

An open note leads with its title, original author, and content. **History**
opens the revision list alongside the note on wide screens or underneath it
on narrow screens. Each entry shows who made the revision and, for an edit,
which revision it started from when that information was recorded.

Select an older revision to read it. **Back to latest** returns to the current
version without writing anything. **Edit** and **Edit this revision** turn the
title and body into editable fields in the same document, not a dialog.
In **History → Merge revisions**, select two cards directly in the timeline.
The first is the base. Open **Review merge** to choose which passages to keep,
then finish the draft in the document. Saving
appends a new latest revision and records both sources in History. Deleted
notes are read-only, including in the demo.

In the Library, open **Filter & sort** to narrow the list to one team or change
the order. The active team appears beside **Notes**; dismiss it to show all
teams without clearing the search. **Team (A–Z)** orders matching notes by team
name and puts personal notes last. The default is **Recently updated**; notes
from the same team stay newest-first when sorted by team.

**View team notes** on a team's page opens the Library with that team selected.
The Library lives at `/notes` and stores the current team (`team_id`), search
(`q`), and team sort (`sort=team`) in the URL so the view survives a refresh and
can be shared with another person who already has access.

In **Your notes**, switch between **List** and **Tiles**. Tiles lay out notes
like notebook pages, with a longer preview that preserves line breaks. Both
layouts show the same notes and use the same search and team filter. The browser
remembers the selected layout.

Use **Compare notes** to pick two different notes. Read the draft as formatted
Markdown, with alternatives tucked behind **Review change** controls. Expand a
passage to keep or remove each version independently. The collapsed passage
reflects those choices. **Make draft** opens the result in the document editor.
**Save as new note** creates a personal note; it never updates either source.

The document editor shows formatting as you type, with no preview mode. Use
the toolbar for bold, italic, headings, lists, quotes, and code. The note is
still saved as Markdown. For a new note, **Share with** sits below the body,
beside **Create note**. The reader and editor display tables and links. Paste
a fenced `mermaid` block to edit its source alongside the live diagram. Broken
diagrams still show their source. Standard `![description](https://…)` images
are loaded only when the reader clicks to load them, and no referrer is sent to
the host. Use those Markdown images instead of embedding an image inside a
diagram. Photo uploads and private media storage are not implemented.

On a team's page, owners and admins see the member controls. Only the owner
sees **Make admin**, **Make member**, and **Delete team**. Deleting a team
blocks access to its notes and history without permanently erasing revisions.

| Where | What it owns |
| --- | --- |
| `ui/src/tokens.css` | Dark surfaces, type, spacing, and semantic colors |
| `ui/src/styles.css` | Workspace layout, controls, cards, forms, and timeline |
| `ui/src/icons.ts` | Shared line icons |
| `ui/src/main.ts` | Views and interactions |
| `ui/public/nothing-notes-*.png` | Dark-mode header wordmark and a square favicon padded from the supplied mark |
