# The Nothing Notes workspace

An open note leads with its title, original author, and content. **History**
opens the revision list alongside the note on wide screens or underneath it
on narrow screens. Each entry shows who made the revision and, for an edit,
which revision it started from when that information was recorded.

Select an older revision to read it. **Back to latest** returns to the current
version without writing anything. On a live note, **Edit this revision**
starts from the selected snapshot. Saving creates a new latest revision and
keeps all other revisions. Deleted notes are read-only, including in the demo.

In the Library, open **Filter & sort** to narrow the list to one team or change
the order. The active team appears beside **Notes**; dismiss it to show all
teams without clearing the search. **Team (A–Z)** orders matching notes by team
name and puts personal notes last. The default is **Recently updated**; notes
from the same team stay newest-first when sorted by team.

**View team notes** on a team's page opens the Library with that team selected.
The Library lives at `/notes` and stores the current team (`team_id`), search
(`q`), and team sort (`sort=team`) in the URL so the view survives a refresh and
can be shared with another person who already has access.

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
