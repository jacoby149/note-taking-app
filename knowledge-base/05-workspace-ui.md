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

In the Library, use **Filter by team** to see notes from any of the checked
teams. Each selection appears beside **Notes** as a removable chip. Clear the
last team to show all accessible notes, including personal notes, without
clearing the search. In the separate sort dropdown, **Team (A–Z)** orders
matching notes by team name and puts personal notes last. The default is
**Recently updated**; notes from the same team stay newest-first when sorted
by team.

Selecting one available team without a text query fetches that team's notes
from the API. Multi-team views and text search still use the combined Library
list and apply the selected teams in the browser.

**View team notes** on a team's page opens the Library with that team selected.
The Library lives at `/notes` and stores each selected team (one `team_id` per
team), search (`q`), and team sort (`sort=team`) in the URL so the view survives
a refresh and can be shared with another person who already has access.

In **Your notes**, switch between **List** and **Tiles**. Tiles lay out notes
like notebook pages, with a longer preview that preserves line breaks. Both
layouts show the same notes and use the same search and team filter. The browser
remembers the selected layout.

Comparison is available only between revisions of the same note, in its History.

The document editor shows formatting as you type, with no preview mode. Use
the toolbar for bold, italic, headings, lists, quotes, and code. The note is
still saved as Markdown. For a new note, **Share with** sits below the body,
beside **Create note**. The reader and editor display tables and links. Paste
a fenced `mermaid` block to edit its source alongside the live diagram. Broken
diagrams still show their source. Standard `![description](https://…)` images
are loaded only when the reader clicks to load them, and no referrer is sent to
the host. Use those Markdown images instead of embedding an image inside a
diagram. In a saved note's editor, click the picture icon, paste an image with
**⌘V** or **Ctrl+V**, or drop image files onto the note body. Saving records
the private reference in that revision.
Another note cannot reuse that reference.
Type in the caption field below an image while editing. Captions are centered
under their images and saved as Markdown image titles, separately from alt text.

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
