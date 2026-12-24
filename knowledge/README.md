# knowledge

The retrieval corpus: `runbooks/*.md` and `service-catalog.yaml`.

Mounted into the Firebreak container read-only at `/app/knowledge` and ingested on every start,
which is idempotent -- an unchanged file costs a hash comparison per chunk, not an embedding. After
editing a runbook, `make rag-ingest` (or a restart) picks it up without a rebuild.

**Runbook format.** YAML front matter (`title`, `doc_type`, `service`, `updated`), then markdown.
Chunking splits at headings, so each heading's section should answer one question on its own. Use
`service: general` for documents that are not about a single service.

Written in Session 7. Spec: [PROJECT.md §10](../docs/PROJECT.md).
