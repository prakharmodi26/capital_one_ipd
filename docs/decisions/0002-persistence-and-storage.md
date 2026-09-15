# ADR 0002: PostgreSQL, Prisma, and object storage

- **Status:** Accepted.
- **Date:** 2026-09-15.

## Context

The product has relational identities, states, reviews, versions, and audit
events plus large image objects and evolving structured model results.

## Decision

Use PostgreSQL as the durable system of record and Prisma as the ORM and
migration tool. Store evolving model payloads in versioned JSONB while keeping
ownership, state, and audit fields relational. Store image bytes and exports in
S3-compatible object storage, with MinIO locally. Use Redis only for transient
queue and coordination data.

## Consequences

- Transactions and constraints protect state transitions.
- Prisma migrations are the only supported schema-change path.
- Advanced PostgreSQL constraints may use reviewed raw SQL migrations.
- Database backups do not carry large image blobs.
- Object deletion must respect logical references and the ten-day lifecycle.
- Redis loss must not destroy product truth.

