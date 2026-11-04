# docu documentation

**Last verified:** 2026-11-04

This documentation set describes the implemented `docu` backend (`docversion`), not the original design aspiration. Where the implementation is incomplete or defective, the page says so and links to [Known limitations](known-limitations.md).

## Reading paths

**Evaluating the project**
1. [Feature status](reference/feature-status.md)
2. [Architecture](architecture.md)
3. [Known limitations](known-limitations.md)

**Installing and running a server**
1. [Installation](installation.md)
2. [Configuration](configuration.md)
3. [Deployment](deployment.md)
4. [Operations runbook](operations/runbook.md)
5. [Backups and restore](operations/backups-and-restore.md)

**Using the API**
1. [Concepts](user-guide/concepts.md)
2. [Authentication](user-guide/authentication.md)
3. [Organizations and roles](user-guide/organizations-and-roles.md)
4. [Sources](user-guide/sources.md)
5. [Documents and history](user-guide/documents-and-history.md)
6. [Public documents](user-guide/public-docs.md)
7. [API reference](api/README.md)

**Developing the backend**
1. [Local setup](development/setup.md)
2. [Testing](development/testing.md)
3. [Migrations](development/migrations.md)
4. [Extending the system](development/extending.md)

## Document map

| Page | Purpose |
|---|---|
| [Getting started](getting-started.md) | Minimal local walkthrough |
| [Architecture](architecture.md) | Components, data flow, and design rationale |
| [Installation](installation.md) | Bare-metal install from a clean host |
| [Configuration](configuration.md) | Environment variables, secrets, production rules |
| [Deployment](deployment.md) | systemd, Nginx, TLS, Supabase, backups |
| [Known limitations](known-limitations.md) | As-built gaps and workarounds |
| [Feature status](reference/feature-status.md) | Available / partial / unavailable matrix |
| [Environment variables](reference/environment-variables.md) | Full variable table |
| [Data model](reference/data-model.md) | Tables, keys, relationships |
| [API errors](reference/api-errors.md) | Error shape and status codes |
| [Glossary](reference/glossary.md) | Terms used across the docs |
| [Concepts](user-guide/concepts.md) | Domain model for users |
| [Authentication](user-guide/authentication.md) | Registration, verification, login, CSRF |
| [Organizations and roles](user-guide/organizations-and-roles.md) | Tenancy and permission matrix |
| [Sources](user-guide/sources.md) | Source types, validation, and runs |
| [Documents and history](user-guide/documents-and-history.md) | Generated docs, diffs, audit trail |
| [Public documents](user-guide/public-docs.md) | Custom-domain public reads |
| [LLM usage and quotas](user-guide/llm-usage-and-quotas.md) | Metering and quota behavior |
| [API overview](api/README.md) | Conventions and endpoint index |
| [Auth API](api/auth.md) | Auth endpoints |
| [Memberships API](api/memberships.md) | Members and invitations |
| [Sources API](api/sources.md) | Source CRUD and runs |
| [Documents API](api/documents.md) | Documents, history, diffs, public reads |
| [Operations runbook](operations/runbook.md) | Deploy, verify, restart, incidents |
| [Backups and restore](operations/backups-and-restore.md) | Database and blob recovery |
| [Upgrades and rollback](operations/upgrades-and-rollback.md) | Release procedure |
| [Troubleshooting](operations/troubleshooting.md) | Symptom-driven fixes |
| [Security checklist](operations/security-checklist.md) | Production review |
| [Development setup](development/setup.md) | Contributor environment |
| [Testing](development/testing.md) | Test suite and caveats |
| [Migrations](development/migrations.md) | Alembic workflow and history |
| [Extending](development/extending.md) | Adding adapters, engines, storage |

## Conventions

- `Available` means the code path exists and is covered by the API or a documented script.
- `Partial` means a code path exists but a required step is missing or unreliable.
- `Not yet available` means the code does not exist, even if the design document describes it.
- Environment variables are written without the `DOCVERSION_` prefix in prose only when the context is unambiguous; the reference table uses full names.
- Commands assume a POSIX shell and the repository root unless stated otherwise.
- `Last verified` refers to a code inspection or executed command, not merely a document edit.

## Source-of-truth notes

- The code in `app/` and the tests in `tests/` are authoritative.
- [`design_spec.md`](../design_spec.md) is the original design document. It is useful for rationale, but its "design only" status and some details are stale.
- [`AGENTS.md`](../AGENTS.md) contains historical agent guidance. It is not the current status.
- Sprint and migration records under `docs/` are historical implementation notes.

## Documentation maintenance

When changing behavior:

1. Update the relevant page.
2. Update [Feature status](reference/feature-status.md) if availability changed.
3. Update [Known limitations](known-limitations.md) if a gap is added or removed.
4. Update the `Last verified` line on pages you re-checked.
5. Check links and run the examples you changed.
