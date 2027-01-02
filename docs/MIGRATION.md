# Migrating from 0.1.0

Back up any repository files independently of RepoLens. Original repository files are never modified by the app. A new search schema and privacy policy require rebuilding snapshots created by older versions: v0.1.0 did not inspect content for common secrets or honor repository ignore files.

By default, v0.2 uses a separate database at ~/.repolens-ai/index-v02.sqlite3, leaving the v0.1 index untouched. If you explicitly point REPOLENS_DB at a v0.1 database, v0.2 removes old indexed source rows and retains project names and source locations marked as needing reindex. It attempts local SQLite compaction, but cannot promise physical erasure. Your repositories are unchanged. Before upgrading, consider using a fresh index database if you wish to preserve the old snapshot temporarily. Set the environment variable REPOLENS_DB to a new local file if you want to keep the older index separate. Do not copy an old potentially sensitive database to any other machine or service. Deleting a database file is not guaranteed secure disk erasure (backups, journals, snapshots, and filesystem behavior differ).

On first use, inspect the import preview, then index a repository. If the project contents change between preview and import, inspect the actual imported result. Build an embedding index only if you explicitly want semantic search and have a local embedding server.

## Updating v0.2.0 to v0.2.1

The schema and default database path are unchanged. Existing screened snapshots and compatible cached embeddings remain usable; no forced reindex is needed. The UI now leaves previous-message transmission off until explicitly enabled. Reindex manually after source changes.

## From v0.2.1 to v0.3.0

No database migration is needed. The screened snapshot schema stays at v2 and the same default database remains available. Change Guard reads those snapshots and captures working folders in memory; no new persistent source copy is created by comparisons. The installer adds pinned tree-sitter parser dependencies.

## From v0.3.0 to v0.4.0

Crash Lens uses the existing screened index and does not change the SQLite schema. No forced reindex or new third-party dependencies. Raw traces and prepared comparisons are held in browser memory and bounded server request memory, not persisted in the project database. Reindex or prepare a current working folder when files change.
