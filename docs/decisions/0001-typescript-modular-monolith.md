# ADR 0001: TypeScript modular monolith

- **Status:** Accepted.
- **Date:** 2026-09-15.

## Context

The MVP needs a web UI, HTTP API, asynchronous worker, shared contracts, and an
adapter for a provided model API. It does not host or train the model. A Python
ML runtime is therefore not required inside the application.

## Decision

Use a TypeScript pnpm workspace with Next.js for the web application, NestJS for
the API and worker, and shared packages for contracts, Prisma, and configuration.
Deploy the web, API, and worker as separate processes from one modular-monolith
repository.

## Consequences

- The main application uses one language and shares compile-time contracts.
- Process boundaries support independent scaling without service duplication.
- Domain boundaries must remain explicit inside the monolith.
- Python may still be used later for development-side evaluation tools, but it
  is not an application runtime dependency.
- Splitting services requires a new decision justified by measured needs.

