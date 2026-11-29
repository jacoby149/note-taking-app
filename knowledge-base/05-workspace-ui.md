# The Nothing Notes workspace

An open note leads with its title, original author, and content. **History**
opens the revision list alongside the note on wide screens or underneath it
on narrow screens. Each entry shows who made the revision and, for an edit,
which revision it started from when that information was recorded.

Select an older revision to read it. **Back to latest** returns to the current
version without writing anything. On a live note, **Edit this revision**
starts from the selected snapshot. Saving creates a new latest revision and
keeps all other revisions. Deleted notes are read-only, including in the demo.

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
