# The Nothing Notes workspace

When you open a shared note, you should be able to read it and check what
changed without leaving the page. The workspace keeps navigation on the left,
the note in the center, and revision history on the right. On narrow screens
the navigation moves above the content and history stacks below the note.

Open a note and select an older revision to read that snapshot. **Back to
latest** returns to the current version without writing anything. The demo
offers both a live note and a deleted note so you can try the same history
view in either state. Viewing a snapshot does not restore it; merging and
restoring are not part of this UI.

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
