# 07 — How notes search works

Grace searches for `café planning` in the team library. A note matches if its
**current title and body together** contain both words, in any order and with
any capitalization. An old revision can help ClickHouse find the note, but it
cannot make the note appear in the results.

## From words to current notes

```mermaid
flowchart TD
    Request["GET /api/v1/notes?q=café planning"] --> Scope["Limit search to notes this user can see"]
    Scope --> Candidates["Use the text index to find candidate note IDs"]
    Candidates --> Latest["Pick the newest revision of each candidate"]
    Latest --> Match{"Still live and still matches?"}
    Match -->|No| Hide["Leave it out"]
    Match -->|Yes| Results["Return matches in most-recently-edited order"]
```

1. **Limit who can see what.** Without `team_id`, the search covers the user's
   personal notes and notes from their current, active teams. With `team_id`, it
   covers just that team and checks membership before searching.
2. **Find candidates.** ClickHouse lowercases the title and body and splits them
   into words using Unicode letters, marks, and numbers. It tokenizes the query
   the same way. The `notes_text_idx` inverted index maps words to the rows
   containing them. `hasAllTokens` looks for **all** query words in a revision;
   `plan` does not match `planning`. Unindexed parts can still be scanned.
3. **Load the current version.** ClickHouse orders the candidate notes' revisions
   newest first and uses `LIMIT 1 BY note_id` to keep one row per note. Because
   ClickHouse stores one row per revision, the candidate step may have found a
   match in a historical row. Owner and team stay the same across revisions, so
   the access filter does not need to run again in this query.
4. **Return only live matches.** The outer query excludes deletion rows and
   runs the word check again on the newest revision. For example, if revision 1
   says `Café planning` and revision 2 says `Launch checklist`, the note doesn't
   show up for `café planning`. Filtering before choosing the latest revision
   could show old text or make a deleted note reappear.

Results are sorted by last activity, with note ID breaking ties. There is no
relevance ranking, phrase search, or stemming. Omit `q` (or pass only
whitespace) to use the regular list path without a text filter. An explicit
empty `q=` fails request validation.

## Upgrading and checking the index

The Compose stack uses ClickHouse **26.3 LTS**. Before upgrading an existing
instance, back up the database and follow the
[ClickHouse upgrade guidance](https://clickhouse.com/docs/operations/update).
API startup adds the index if it is missing. Old parts remain searchable but
may scan until they are indexed. To backfill existing parts in local Compose:

```bash
docker compose exec clickhouse clickhouse-client --user notes --password notes \
  --database notes --query 'ALTER TABLE notes MATERIALIZE INDEX notes_text_idx'
```

This runs as a background mutation and can use significant CPU and disk I/O.
It does not change the note history. A regression test checks the actual API
query's `TextIndexUsedEmbeddedPostings` counter in `system.query_log` rather
than inferring index use from correct results alone.

See the [schema](../api/db/schema.sql), the [query](../api/services/notes.py),
and [ClickHouse scalability](./06-clickhouse-scalability.md) for what still
gets more expensive as revision history grows.
