# tmpfs setup — hot / cold database split

## Why

The bot runs 24/7 on a Raspberry Pi with an SD card. SD cards wear out after
a finite number of writes, and SQLite issues an `fsync` on every commit. The
scanner runs every few seconds and, before this change, committed several
times per cycle to a single database file on the card: market upserts,
opportunities, and a "Scanned N markets" log row. Sustained multi-Hz write
traffic shortens the life of the card considerably.

Most of that traffic is disposable. `Log`, `Opportunity` and `Market` are
operational noise — useful for the dashboard and debugging, but regenerated
on the very next scan if lost. Only `Position`, `Order` and `Setting` hold
state that must survive a crash or a blackout.

So the schema is split across two SQLite databases:

| Database | Tables | Location | Durability |
|----------|--------|----------|------------|
| **hot**  | `logs`, `opportunities`, `markets` | tmpfs (RAM) | none — wiped on reboot, by design |
| **cold** | `positions`, `orders`, `settings` | SD card | WAL journal, `synchronous=FULL` |

The cold database keeps taking real writes, but only when a position, order
or setting actually changes — which is rare compared to the scan loop. WAL
mode further batches the `fsync` calls. Net effect: SD writes drop by roughly
one to two orders of magnitude.

## Configuration

Two environment variables (see `.env.example`):

```
COLD_DATABASE_URL=sqlite:///./db/app.db
HOT_DATABASE_URL=
```

- `COLD_DATABASE_URL` defaults to the historic path (`./db/app.db`), so an
  existing install keeps its positions, orders and settings with **no
  migration**. The old `DATABASE_URL` variable still works as a fallback if
  `COLD_DATABASE_URL` is not set.
- `HOT_DATABASE_URL` left empty is auto-resolved at startup:
  - `sqlite:////dev/shm/arb_bot/hot.db` when `/dev/shm` exists (Linux, including Raspberry Pi OS);
  - `sqlite:///./db/hot.db` otherwise (macOS and other dev machines that lack that mount point).

  The parent directory is created automatically (`os.makedirs(..., exist_ok=True)`).

## tmpfs mount

On Linux, `/dev/shm` is already a tmpfs mount (usually sized at half of RAM),
so **nothing needs to be done** — the default path works out of the box.

If you want a dedicated, size-capped mount for the hot database (so a runaway
log table can never eat all of `/dev/shm`), add a line like this to
`/etc/fstab` and reboot (or `mount` it manually):

```
tmpfs   /dev/shm/arb_bot   tmpfs   defaults,size=64M,mode=1777   0   0
```

Do this yourself — the application never touches `/etc/fstab` or runs
`mount`. 64 MB is generous for the hot tables at typical scan volumes.

## What happens on reboot

`/dev/shm` (and any tmpfs mount) is cleared when the Pi reboots or loses
power. The hot database file simply disappears. On the next start:

1. `init_db()` recreates the empty `logs`, `opportunities`, `markets` schema
   in the fresh hot database.
2. The first scanner cycle repopulates `markets` and `opportunities`.
3. Historical logs and past opportunities from before the reboot are gone.

This is expected and intentional. Nothing critical lives in the hot
database. Positions, orders and settings are on the SD card and are
untouched by a reboot.

## Resetting

`python scripts/reset_db.py` clears **both** databases (cold first, then
hot).

## Foreign key note

`orders.opportunity_id` references `opportunities.id`, which now lives in a
different database file. SQLite does not enforce foreign keys unless
`PRAGMA foreign_keys=ON` (never set in this project), so the constraint is
an inert annotation. It was left in place to keep the model definitions
unchanged.
