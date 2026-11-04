# Upgrades and rollback

**Audience:** operators
**Last verified:** 2026-11-04

## 1. Upgrade principles

- The database schema is managed only by Alembic. Never use `create_all()` or hand-edit the schema in production.
- Take a backup before any migration.
- There is no zero-downtime deployment. Stop the service, migrate, restart.
- One worker only. Do not run old and new code against the same database simultaneously.
- Test migrations on a restored copy of production data first.
- Read the migration before running it. Some downgrades are lossy.

## 2. Current migration chain

```text
0001 initial schema
  -> 0002 email verification
  -> 0003 password reset
  -> 0004 invite columns
  -> dda4699585d1 docs/snapshot index and FK changes
  -> 0005 remove sources.doc_target_id
  -> fe69f7664515 no-op
  -> 0006 token_version and refresh families
  -> 0007 snapshot screenshot reference
```

Head: `0007`.

Notable schema outcomes at head:

- `docs.source_id` has no foreign key.
- The `(org_id, updated_at)` index on `docs` is absent.
- `snapshots (source_id, fetched_at)` is ascending.
- `sources.doc_target_id` is gone.
- `users.token_version` and `refresh_tokens.family_id` exist.
- `snapshots.screenshot_storage_ref` exists.

## 3. Pre-upgrade checklist

- [ ] Release commit and migration head recorded.
- [ ] Database backup completed and verified with `pg_restore --list`.
- [ ] Snapshot blob backup or Cloudinary retention confirmed.
- [ ] Migration reviewed for destructive operations.
- [ ] New environment variables documented and present.
- [ ] Python and dependency compatibility checked.
- [ ] Maintenance window communicated.
- [ ] Rollback plan includes the previous commit and backup path.
- [ ] Disk space sufficient for migration and backup.

## 4. Upgrade procedure

### Stop the service

```bash
sudo systemctl stop docversion
```

### Record the current state

```bash
sudo -u docversion git -C /opt/docversion rev-parse HEAD
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic current'
```

### Back up

```bash
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/backup_db.sh /var/lib/docversion/backups
```

Verify the archive:

```bash
pg_restore --list /var/lib/docversion/backups/docversion-<stamp>.sql | head
```

### Update code and dependencies

```bash
sudo -u docversion git -C /opt/docversion fetch --all --prune
sudo -u docversion git -C /opt/docversion checkout <release-tag-or-commit>
sudo -u docversion /opt/docversion/venv/bin/pip install -r /opt/docversion/requirements.txt
```

If Playwright changed versions, reinstall Chromium:

```bash
sudo -u docversion /opt/docversion/venv/bin/python -m playwright install chromium
```

### Migrate

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic upgrade head'
```

If the migration fails:

1. Do not restart the API.
2. Read the Alembic error.
3. Determine whether the transaction rolled back cleanly.
4. Restore the backup if the schema is partially changed.
5. Fix forward on a copy before retrying.

### Start and verify

```bash
sudo systemctl start docversion
sudo systemctl status docversion --no-pager
sudo journalctl -u docversion --since "5 minutes ago" --no-pager
curl -fsS https://api.example.com/openapi.json >/dev/null && echo "api ok"
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/db_heartbeat.sh
```

Then perform an authenticated smoke test: login, list sources, read a document, trigger one run, and inspect run history.

Do not use `/health`; it always returns 503.

## 5. Application rollback without a migration rollback

If the new code fails but the schema change is backward-compatible, check out the previous commit, reinstall dependencies, and restart:

```bash
sudo systemctl stop docversion
sudo -u docversion git -C /opt/docversion checkout <previous-commit>
sudo -u docversion /opt/docversion/venv/bin/pip install -r /opt/docversion/requirements.txt
sudo systemctl start docversion
```

This is safe only when the old code ignores new columns/tables. Review the migration.

If the old code cannot run against the new schema, either fix forward or restore the database backup and check out the matching code.

## 6. Migration rollback

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic downgrade <revision>'
```

Downgrade risks:

| Revision | Downgrade effect | Data loss |
|---|---|---|
| `0007` | Drops `snapshots.screenshot_storage_ref` | Loses screenshot references |
| `0006` | Drops `token_version` and `family_id` | Invalidates refresh family tracking; access-token versioning gone |
| `fe69f7664515` | No-op | None |
| `0005` | Re-adds `sources.doc_target_id` nullable | Original values are gone |
| `dda4699585d1` | Recreates docs FK/index and descending snapshot index | Recreating the FK can fail if orphan `docs.source_id` rows exist |
| `0004` | Drops invite columns | Loses pending invites |
| `0003` | Drops reset columns | Loses pending resets |
| `0002` | Drops verification columns | Loses pending verifications |

Prefer restoring a backup over downgrading for anything beyond a trivial, well-tested revision.

## 7. Post-upgrade checks

- [ ] Service active.
- [ ] Root endpoint returns 200.
- [ ] Heartbeat succeeds.
- [ ] Login and refresh work.
- [ ] Sources and documents list.
- [ ] Document history and diffs load.
- [ ] One source run completes or fails with a readable reason.
- [ ] Public domain resolution still works.
- [ ] Backups still run.
- [ ] No new 500s in logs.
- [ ] Alembic current equals head.

## 8. Dependency and Python upgrades

- Keep Python at 3.13 unless the code and Playwright are tested on another version.
- `requirements.txt` and `pyproject.toml`/`uv.lock` can diverge. Choose one install path and verify the resolved versions.
- Rebuild the virtualenv rather than upgrading in place when crossing major dependency versions.
- Reinstall Playwright Chromium after upgrading Playwright.
- Check SQLAlchemy/Alembic compatibility before running migrations.

## 9. Configuration changes during upgrades

- New required variables cause a startup failure in production. Add them before restarting.
- Removed variables are ignored but should be deleted to avoid confusion.
- Rotating `DOCVERSION_JWT_SECRET_KEY` logs out all access tokens and invalidates CSRF cookies; refresh tokens remain valid until used.
- Rotating `DOCVERSION_FERNET_MASTER_KEY` requires re-encrypting the NVIDIA key first.

## 10. Rollback decision guide

| Situation | Action |
|---|---|
| New code crashes before serving traffic | Revert code, no DB restore if migration not run |
| Migration fails cleanly | Fix forward or restore backup; do not start API |
| Migration succeeds, new code has a bug | Fix forward if possible; else restore backup and old code |
| Data corruption after deploy | Stop writes, restore backup, verify blobs |
| Schema ahead of old code | Do not run old code unless verified; restore or fix forward |

## 11. Known gaps

- No automated deployment or migration runner.
- No zero-downtime release.
- Some migrations have lossy downgrades.
- No schema drift check in CI.
- No migration dry-run against production data is provided.
