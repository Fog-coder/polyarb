# Two-database persistence split (tmpfs hot DB / SD-card cold DB)

Date: 2026-08-27
Branch: `feature/tmpfs-log-separation`
Status: approved (implementation)

## Problem

The bot runs 24/7 on a Raspberry Pi with an SD card. Today a single SQLite
file (`sqlite:///./db/app.db`) holds every table. The scanner runs every
`scan_interval_seconds` (2–5s) and commits several times per cycle (market
upserts, opportunities, a "Scanned N markets" log row). Each commit triggers
fsync on the SD card. Sustained multi-Hz write traffic wears the card out.

Most of that traffic is disposable: `Log`, `Opportunity`, `Market` are
operational noise, regenerated on the next scan. Only `Position`, `Order`,
`Setting` represent durable state that must survive a crash or blackout.

## Goal

Move the noisy tables to a RAM-backed database (tmpfs) and keep only the
critical tables on the SD card, in WAL mode, to cut SD writes by
roughly one to two orders of magnitude.

Non-goals: no change to trading / edge / risk logic, no change to default
risk parameters, no API-contract changes for the dashboard.

## Architecture

Chosen approach: **one shared declarative `Base`, two engines, a single
`sessionmaker` with an explicit per-model bind map (`binds={Model: engine}`)**.

```
                    +-- hot_engine  (tmpfs)  -> Market, Opportunity, Log
SessionLocal(binds) +
                    +-- cold_engine (SD/WAL) -> Position, Order, Setting
```

Why this and not two separate `Base` + two `sessionmaker`s:

- Several code paths write hot and cold models inside **one**
  `db.commit()` (e.g. `backend/api/opportunities.py`,
  `tg_bot/handlers/commands.py` `execute_and_report`, `bot/scheduler.py`,
  `bot/scanner/position_monitor.py`). With a per-model bind map a single
  `Session.commit()` still flushes each model to its own engine and commits
  both engine transactions in sequence. Two separate sessions would split
  those into two independent commits at different points in the code,
  widening the crash window on the capital-critical path — which the
  constraints explicitly forbid.
- Consumers keep using one `db = SessionLocal()` / `Depends(get_db)`. The
  refactor stays confined to `backend/database.py` and `backend/config.py`.

Trade-off accepted: the two engines are not a single transaction. A crash
between the hot commit and the cold commit can leave the hot DB slightly
ahead of the cold DB. Hot data is disposable, so the only real exposure is
"hot says executed, cold has no Order/Position". This window is microseconds
and no worse in practice than any two-file design; true atomicity across two
SQLite files is not achievable regardless of approach.

### Engine configuration

Cold engine (`connect` event):
- `PRAGMA journal_mode=WAL` — batches fsync, big reduction vs rollback journal.
- `PRAGMA synchronous=FULL` — never lose a committed transaction on power loss.
  (`NORMAL` was rejected: it can drop the last commit on power loss.)

Hot engine (`connect` event):
- `PRAGMA journal_mode=MEMORY`
- `PRAGMA synchronous=OFF`
  The file lives in RAM (or is disposable on the dev fallback path), so
  durability pragmas only cost speed.

### URL resolution

New settings (`backend/config.py`):

| Setting | Default | Meaning |
|---|---|---|
| `COLD_DATABASE_URL` | `sqlite:///./db/app.db` | Critical DB on SD. |
| `HOT_DATABASE_URL` | *(empty -> auto)* | Noisy DB on tmpfs. |
| `DATABASE_URL` | `sqlite:///./db/app.db` | **Deprecated.** Fallback for `COLD_DATABASE_URL`. |

Resolution (`backend/database.py`):

- Cold URL = `COLD_DATABASE_URL` or `DATABASE_URL` or `sqlite:///./db/app.db`.
  Existing installs keep their `app.db` untouched. Zero migration.
- Hot URL = `HOT_DATABASE_URL` if set, else
  `sqlite:////dev/shm/arb_bot/hot.db` when `/dev/shm` is a directory
  (Linux / Raspberry Pi), else `sqlite:///./db/hot.db` (macOS / other dev).
- Parent directory of any `sqlite:///` path is created with
  `os.makedirs(..., exist_ok=True)` at import time.

### Schema creation

`init_db()` splits `Base.metadata` by table name:

- hot tables (`markets`, `opportunities`, `logs`) -> `create_all(bind=hot_engine, tables=...)`
- cold tables (`positions`, `orders`, `settings`) -> `create_all(bind=cold_engine, tables=...)`

The `orders.opportunity_id -> opportunities.id` foreign key now points across
databases. SQLite does not enforce foreign keys unless `PRAGMA foreign_keys=ON`
(never set here), and the `orders` table is only ever written by two code
paths, so the declared constraint is left in place as an inert annotation.
Documented, not changed, to keep this task free of model changes.

### Default session bind

`sessionmaker(binds={...}, bind=cold_engine)`. The per-model map handles all
ORM entities; the `bind=cold_engine` fallback covers raw statements with no
mapped entity (e.g. `health.py` does `db.execute(text("SELECT 1"))`).

## Logging noise reduction

`bot/scheduler.py`, end of `scanner_job`:

- Write the `create_log(... "Scanned N markets, found M opportunities")` row
  **only when `M > 0`** (or on the existing error path).
- `logger.info(...)` only when `M > 0`, otherwise `logger.debug(...)`.

The per-cycle market-upsert and opportunity commits already land on the hot
engine after this change, so they no longer touch the SD card.

## Reboot behaviour

`/dev/shm` is cleared on reboot. The hot DB file disappears; `init_db()`
recreates the empty schema on next start; the first scan repopulates it.
This is intended and documented.

## Tooling

`scripts/reset_db.py` updated to clear both databases.

## Tests

New `tests/test_db_separation.py`:

1. `SessionLocal().get_bind(Market)` is the hot engine; `get_bind(Position)`
   is the cold engine.
2. Cold connection reports `PRAGMA journal_mode == "wal"`.
3. Hot connection does not report `wal`.
4. After `init_db`, the hot file contains only hot tables and the cold file
   only cold tables (verified by reflection).
5. Hot URL resolution falls back to `./db/hot.db` when `/dev/shm` is absent.
6. Cold URL resolution honours the deprecated `DATABASE_URL` when
   `COLD_DATABASE_URL` is unset.

To keep tests independent of process-wide settings, `backend/database.py`
exposes small factory helpers (`make_hot_engine`, `make_cold_engine`,
`resolve_hot_url`, `resolve_cold_url`) that the tests call with `tmp_path`
URLs.

Existing tests (`test_edge_calculator`, `test_filter`, `test_risk_manager`,
`test_state_machine`) do not touch the database and are unaffected.

## Files touched

- `backend/config.py` — new settings.
- `backend/database.py` — two engines, bind map, pragmas, split `init_db`, factories.
- `bot/scheduler.py` — logging noise reduction only.
- `scripts/reset_db.py` — reset both DBs.
- `.env.example` — new variables + deprecation note.
- `.gitignore` — ignore `db/hot.db*`.
- `README.md` — link to the new doc.
- `docs/tmpfs-setup.md` — operator guide.
- `tests/test_db_separation.py` — new.
