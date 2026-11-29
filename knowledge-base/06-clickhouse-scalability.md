# 06 — ClickHouse scalability

A small team should be able to open this morning's notes just as quickly after
a year of editing them. Opening one note and browsing a workspace are different
workloads. **The revision log is organized for point reads; a team-first
projection now gives single-team browsing a second layout.** The log remains
the source of truth for every revision.

## What happens when a team opens its notes

The API loads the signed-in user, checks team membership (or looks up all of
the user's memberships), then runs the requested note query. ClickHouse's
MergeTree primary index is sparse: the sort key lets it skip groups of rows
(granules), not look up individual rows like a unique index.

| Path | What the current layout does | What makes it grow |
| --- | --- | --- |
| Open one note or its history | `notes` is sorted by `(note_id, revision)`. Filtering by note ID prunes unrelated granules. | Full history still returns every revision and body for that note. The UI loads history as soon as it opens a note, so opening a heavily edited note isn't a bounded read end to end. |
| List one team's notes without search | The `team_current_notes` projection groups aggregate snapshots by `(team_id, note_id)`. ClickHouse selects the team's range and merges partial states, then hides tombstones and sorts by activity. | Old parts without the projection still need raw reads. More live notes or parts can mean more work. The response includes full bodies and has no page limit. |
| List “my notes” across scopes | Filters by owner/team on the revision log, chooses the latest revision per note, hides tombstones, then sorts by last activity. | Owner and team are not in the base sort key. Even a small workspace can scan unrelated notes on a shared instance. |
| Search | The ClickHouse text index finds candidate note IDs within the user's scope. The query reads each candidate's latest revision and checks the words again, excluding tombstones and matches that occur only in history. | Selective terms narrow the current-state read. Common terms and matches in old revisions can still produce many candidates; parts without the index fall back to scanning. |
| Membership and sign-in | `(team_id, user_id)` fits a point membership check. `FINAL` resolves the latest event. Listing by `user_id` alone doesn't have the leading team key; login by email doesn't have a matching sort key on `users`. | More memberships and accounts make these alternate lookup paths more expensive. A user-first membership lookup and an email lookup address different access patterns from note indexing. |
| Save or soft-delete | Appends one full snapshot rather than rewriting old rows. | One synchronous insert per action can create many small parts at high write rates; full snapshots grow with edit count and body size. `max(revision) + 1` is a separate read before the insert and does not serialize concurrent edits and deletes. |

Source: [schema](../api/db/schema.sql), [note queries](../api/services/notes.py),
[membership queries](../api/services/teams.py), and
[auth queries](../api/services/auth.py). For tokenization, candidate selection,
and index backfill, see [how notes search works](./07-note-search.md).

## Backfill the team projection on an existing database

Startup adds the projection definition without rewriting existing data. New
parts carry it; older parts stay readable, and the same query can combine raw
rows with projected states. To build it for existing parts on the local stack:

```bash
docker compose exec clickhouse clickhouse-client --user notes --password notes \
  --database notes --query 'ALTER TABLE notes MATERIALIZE PROJECTION team_current_notes'
```

This is a background mutation and uses disk and CPU. For a large database,
schedule it during a quiet period. It doesn't change note history. The
projection stores full snapshot state to keep the existing list response;
measure its storage and write cost on the real workload.

## What ClickHouse actually pruned

On ClickHouse **26.3**, the exact single-team API query returned the same 500
notes with and without `team_current_notes`. The fixture had 50,000 notes with
10 revisions each across 100 teams in one part:

| Query layout | Granules selected | Rows read |
| --- | ---: | ---: |
| Base revision log | 62 / 62 | 500,000 |
| Team-first projection | 1 / 62 | 8,192 |

This is a test of pruning, not production latency or throughput. One granule
is not guaranteed when a team is larger or its data spans more parts.

### Earlier measurements without the projection

Before the text index, on ClickHouse **24.8.14.39**, a synthetic dataset
of **100,000 notes × 10 revisions across 100 teams** landed in one part.
Notes were sorted by note ID with teams spread evenly across IDs. The
`EXPLAIN indexes = 1` results for the note queries were:

| Query | Note granules selected |
| --- | ---: |
| Latest revision for one note ID | 1 / 123 |
| Full history for that note ID | 1 / 123 |
| List one team (1,000 of the 100,000 notes) | 123 / 123 |
| Search that team's current notes | 123 / 123 |

The one-part result shows why merging parts alone won't fix team browsing:
the filter still doesn't line up with the sort key. These are selected
granules, not measurements of bytes read or response time. The corpus used
short synthetic text and no concurrent traffic; it proves the pruning
difference, not production capacity.

## Sort orders to revisit once the screens settle

Design each layout around what the screen filters and orders by. Put fields
the query fixes by equality first, then the date or cursor it ranges over:

- **Open one note or its history:** keep `(note_id, revision)` on the log.
- **Browse one personal or team workspace by recent activity:** a current
  snapshot sorted by `(scope_type, scope_id, updated_at, note_id)` is a candidate.
  Scope first lets ClickHouse skip other workspaces; activity time then lets
  it narrow a date range within that workspace. `note_id` breaks cursor ties.
- **Browse by a different date or combine many workspaces:** first decide what
  that screen means. Creation date, last edit date, and historical revision
  date are different queries. A projection can give a table another sort order
  if a second access pattern earns it; verify the actual query uses it on the
  deployed ClickHouse version. A date-first layout alone doesn't scope access.

The activity sort above is a **read layout**, not a `ReplacingMergeTree`
replacement key: `updated_at` changes on edit. Defer choosing projections
until the product tells us which of these paths are worth their storage and
write cost.

As a check on the idea, the same 100,000 synthetic current rows were loaded
into two plain `MergeTree` tables. For the newest 50 notes in one team, the
note-ID layout selected **12 of 12** granules; the scope-and-activity layout
selected **1 of 12**, and `EXPLAIN PIPELINE` showed an in-order reverse read.
That isolates the sort-order effect; it doesn't test a projection or how we
would keep the snapshot up to date.

## What to improve first

1. **Bound each request.** Give browse and search a cursor and a page cap;
   return summaries instead of full bodies. Load history separately, page it
   by revision, and fetch a snapshot when selected. Authorize before fetching
   full bodies. Use a stable ordering with a tie-breaker, e.g. last activity
   then note ID. Pagination bounds the response, **not** the existing log
   scan; pushing a cursor into the raw revisions before resolving latest state
   could return an older version of a note.
2. **Measure the team projection before generalizing it.** Compare single-team
   reads with and without projected parts, and vary the active parts as well as
   the number of other teams and revisions. The projection does not order by
   activity; very large teams may still need a separate paged current-note
   layout. Combined browsing and search need their own measurements.
3. **Measure before adding more indexes or nodes.** Once reads are bounded,
   measure whether moving the text index to a current-state model helps and whether
   user-first membership or email lookup warrants a second layout. Watch
   active parts and merge backlog before changing the write path; if batching
   is needed, preserve the durability expected of a successful save. Adding API
   replicas can raise request concurrency, but doesn't make a database scan
   cheaper and doesn't resolve revision races.

## What would prove it

- Seed many small teams and one busy team. Hold the queried team's live notes
  constant while increasing other teams' data and the queried team's revisions.
  Compare point reads, first and deep list pages, search, and history. The
  current-state list should not grow with unrelated teams or old revisions.
- Repeat with concurrent reads and saves. Record p95 latency by endpoint,
  ClickHouse rows and bytes read, API response size, errors, active parts, and
  merge backlog. Capture `EXPLAIN indexes = 1` alongside the timings so we
  know which parts and granules each layout can skip.
- Check correctness alongside speed: lists must not return superseded or
  deleted notes; a concurrent save must not undo a successful delete; and
  changing the read model must not widen access.

This is a useful design for note history, with a clear path to efficient
browsing. It isn't yet a measured throughput or latency claim.
