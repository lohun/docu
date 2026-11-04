# Backups and restore

**Audience:** operators
**Last verified:** 2026-11-04

The database is the source of truth. Snapshot blobs and git exports are secondary, but a database restore without matching blobs leaves broken snapshot reads.

## 1. What to back up

| Asset | Method | Frequency |
|---|---|---|
| PostgreSQL database | `scripts/backup_db.sh` | Daily |
| Local snapshot directory | Filesystem/volume snapshot or `rsync` | Daily |
| Git exports | Filesystem backup or git remote | Daily |
| `/etc/docversion/.env` | Encrypted secret backup | On change |
| Fernet master key | Encrypted secret backup | On change |
| Nginx and systemd units | Configuration backup | On change |

For Cloudinary storage, snapshot blobs are managed by Cloudinary. Confirm your Cloudinary plan's retention and export options; the repository does not include a blob export script.

## 2. Database backup script

```bash
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/backup_db.sh /var/lib/docversion/backups
```

Behavior:

- Loads the env file into the shell.
- Converts `postgresql+asyncpg://` or `postgresql+psycopg2://` to `postgresql://`.
- Writes `docversion-<UTC timestamp>.sql` using `pg_dump --format=custom`.
- Prunes `docversion-*.sql` older than `BACKUP_RETENTION_DAYS` (default 14).

Despite the `.sql` suffix, the file is a PostgreSQL **custom-format** archive. Do not restore it with `psql`.

### Security warning

The script echoes the full dump URL, including the database password, to stdout/stderr. Protect the backup logs, or run the script with output redirected to a restricted file. Consider patching the script to print only the host and database name.

The script also `source`s the env file as shell code. Values with spaces, shell metacharacters, or command substitutions can break it or execute. Keep the env file trusted, quote values, and restrict write access.

## 3. Schedule backups

Create `/etc/systemd/system/docversion-backup.service`:

```ini
[Unit]
Description=docu database backup
After=network-online.target

[Service]
Type=oneshot
User=docversion
Group=docversion
Environment=DOCVERSION_ENV_FILE=/etc/docversion/.env
ExecStart=/bin/bash /opt/docversion/scripts/backup_db.sh /var/lib/docversion/backups
```

Create `/etc/systemd/system/docversion-backup.timer`:

```ini
[Unit]
Description=Nightly docu database backup

[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now docversion-backup.timer
sudo systemctl list-timers docversion-backup.timer
```

The service account needs:

- Read access to `/etc/docversion/.env`.
- Write access to `/var/lib/docversion/backups`.
- `pg_dump` in `PATH`.
- Network access to the database.

## 4. Verify a backup

```bash
ls -lh /var/lib/docversion/backups
pg_restore --list /var/lib/docversion/backups/docversion-<stamp>.sql | head
```

A valid custom-format archive lists entries. A zero-byte file or an error means the backup failed.

Test a restore monthly into a scratch database. A backup is not proven until it restores.

## 5. Restore the database

### Stop writes

```bash
sudo systemctl stop docversion
```

If other clients write to the database, revoke their access or put the system in maintenance.

### Restore into a fresh database

For local PostgreSQL:

```bash
sudo -u postgres dropdb --if-exists docversion_restore
sudo -u postgres createdb -O docversion docversion_restore
sudo -u postgres pg_restore \
  --dbname=docversion_restore \
  --no-owner --no-privileges \
  /var/lib/docversion/backups/docversion-<stamp>.sql
```

Then point `DOCVERSION_DATABASE_URL` at the restored database, or rename databases, and restart the API.

For Supabase or another managed database, create a new database/project and restore into it. Do not restore over the live database without a verified second backup.

### Restore over an existing database

Only with a verified backup and a maintenance window:

```bash
RESTORE_URL="${DOCVERSION_DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"
RESTORE_URL="${RESTORE_URL/postgresql+psycopg2:\/\//postgresql://}"
pg_restore \
  --dbname="$RESTORE_URL" \
  --clean --if-exists --no-owner --no-privileges \
  /var/lib/docversion/backups/docversion-<stamp>.sql
```

`pg_restore` uses libpq and cannot parse the application's `postgresql+asyncpg://` scheme, so convert it first as above.

`--clean` drops objects in the target. A partial failure can leave a mixed schema. Prefer a fresh database.

### Check the schema revision

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic current'
```

The revision should match the release that produced the backup. If it is behind, run `alembic upgrade head` with the matching code version.

## 6. Restore snapshots

If using local storage:

```bash
sudo systemctl stop docversion
sudo rsync -a --delete /backup/snapshots/ /var/lib/docversion/snapshots/
sudo chown -R docversion:docversion /var/lib/docversion/snapshots
sudo systemctl start docversion
```

Snapshot references in the database are absolute paths. Restore to the same path or update `snapshots.raw_storage_ref` and `screenshots` references.

If the database is restored from an older point than the blobs, extra blobs are harmless orphans. If the database is newer than the blobs, snapshot reads fail. Retention can delete orphaned blobs only if scheduled.

Cloudinary: ensure the restored database's public IDs exist in the Cloudinary account. A restore into a different cloud requires rewriting references.

## 7. Restore git exports

Copy the directory back:

```bash
sudo rsync -a /backup/git-exports/ /var/lib/docversion/git-exports/
sudo chown -R docversion:docversion /var/lib/docversion/git-exports
```

If a git remote is the source of truth, re-clone into the expected path. The database's `git_export_path` and `last_git_export_commit` may not match the restored checkout; verify before enabling export.

## 8. Post-restore verification

1. Start the API.
2. Check the root endpoint and heartbeat.
3. Log in with a known account.
4. List organizations, sources, and documents.
5. Open a document and its history.
6. Trigger a harmless run and check run history.
7. Confirm a snapshot blob is readable, if you have a test source.
8. Confirm a public domain resolves, if configured.
9. Confirm the backup timer is active.

## 9. Retention and offsite copies

- The backup script prunes after 14 days by default.
- Snapshot/diff retention is 90 days in code, but the job is not scheduled.
- Keep at least one encrypted offsite copy.
- Store the Fernet master key separately from the database backup. Losing the key makes encrypted NVIDIA keys unrecoverable, but does not affect document content.
- Test that backups are encrypted at rest and access-controlled.

## 10. Recovery targets

There are no built-in RPO/RTO guarantees. A realistic baseline with nightly backups:

- RPO: up to 24 hours.
- RTO: time to provision a database, restore, restore blobs, and restart, typically 30-120 minutes depending on size.

If you need better, add WAL archiving/PITR at the database layer and more frequent blob snapshots.

## 11. Known gaps

- The backup script does not back up snapshot blobs or git exports.
- The backup script logs the database URL, including the password.
- Snapshot/diff retention is unscheduled.
- Restores over a live database require manual coordination.
- There is no application-level export/import endpoint.
