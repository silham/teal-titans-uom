# Running PharmaLens hosted

This covers running the API for real use: several workers, configuration that refuses unsafe defaults, backups and restores, logs and health checks. It does **not** open the real-data gate: see the last section for what is still outside the code.

## Environments

`PHARMALENS_ENV` chooses how strict start-up is.

| Value | For | What it refuses |
|---|---|---|
| `development` (default) | A laptop, the tests | Nothing. Development keys and demo accounts are fine. |
| `demo` | A hosted synthetic demo | The development keys and `COOKIE_SECURE=false`, and demo logins left at their defaults. |
| `production` | Real use | All of the above, plus: console email (it writes codes to the log), `SEED_DEMO=true`, and `ADMIN_MFA=false`. |

Any other value is an error, so a typo cannot start the API unchecked. The container runs `python -m pharmalens.ops check-config` before the server starts: a refused configuration is a failed container, exit status 1, with the list of what to change. The hosted overlay (`docker-compose.prod.yml`) defaults to `production` and `SEED_DEMO=false`; outside a demo no synthetic patients or demo accounts are created, and a demo is never seeded with an empty password.

**An existing hosted demo must change its settings before it is redeployed with this overlay:** set `PHARMALENS_ENV=demo`, `SEED_DEMO=true` and the five `DEMO_*_PASSWORD` values. Otherwise it starts as `production` and is refused.

### First administrator

With no demo accounts there is nobody to sign in as. Make the first administrator from the command line on the server:

```bash
docker compose exec api python -m pharmalens.ops create-admin --email you@example.lk --name "Your Name"
```

The invitation code is printed there and never emailed. They set a password at `/invite` and then sign in with a code sent to their email. Further administrators are added from the admin console.

## Workers

The API can run as any number of workers (`WEB_CONCURRENCY`, default 1 in development, 2 in the hosted overlay). Nothing is kept in a worker's memory that another worker would need:

- **Runs and decisions.** A review is resumed or decided only after a worker takes a Postgres advisory lock on that prescription, then checks the prescription's state again under the lock. Of two clicks that reach two workers, one wins and the other gets a 409. Each worker keeps one connection for these locks, so a run waiting on the prescription reader holds no pooled connection. A lock disappears when its worker dies.
- **Recovery.** A run that was mid-step when a worker stopped is continued by any worker, at start-up and every 30 seconds, but only if no worker holds its lock. A live run is never taken over.
- **Progress.** Events travel over Postgres `LISTEN/NOTIFY`; each worker listens on one connection. A notification carries only the prescription id and a short event; if a listener reconnects, subscribers are told to refresh. The dashboard polls as well.
- **Phone scans** still use polling (the web checks in every 1.5 seconds); only prescription progress uses `LISTEN/NOTIFY`.
- **Sign-in limits.** Failed sign-ins are counted in the database (as keyed hashes; no email or address is stored): 10 per account per 15 minutes, and 60 per caller address once `TRUSTED_PROXY_HOPS` says the real address is known.
- **Misuse checks** run once per `MONITOR_INTERVAL_MINUTES`, whichever worker's turn it is.
- **Start-up.** Migrations, the seed and the checkpointer tables are each applied by one worker at a time.

Set `TRUSTED_PROXY_HOPS=1` behind Caddy (the hosted overlay does). `X-Forwarded-For` is then read as the entry that many places from the right, so anything a client puts in the header is ignored. With 0 the header is never believed.

Pool size is `DB_POOL_MAX` per worker; each worker also holds two connections of its own (locks, listener). Keep `workers × (DB_POOL_MAX + 2)` below Postgres's `max_connections`.

**Uploads** are written to a folder (`/app/uploads`, a volume). Several workers in one container share it. Running the API in several containers needs shared storage or an object store, which is not built.

## Health, metrics and logs

- `/healthz`: the process and the database answer. Published by the proxy.
- `/readyz`: also needs every migration applied and the progress listener connected. Used by the container health check; **not** published by the proxy.
- `/metrics`: Prometheus text, worked out from the database when scraped, because each scrape lands on a different worker: prescriptions by status, runs stuck over 10 minutes, open alerts, paused members, organisations, consents in force, e-prescriptions, audit rows in the last hour, seconds since the misuse checks last ran, pending migrations. Not under `/api`, so the proxy does not publish it. Set `METRICS_TOKEN` to require a bearer token as well.
- **Logs** have a request id (echoed in `X-Request-ID`) and the worker's pid. `LOG_FORMAT=json` writes one JSON object per line. The access log has the method, the route template (`/api/prescriptions/{prescription_id}`), the status and the time. It never has query strings, bodies, NICs, codes or tokens.

## Backups and restores

```bash
scripts/backup.sh            # ./backups/pharmalens-<time>.dump, uploads-<time>.tar.gz and SHA256SUMS
scripts/restore.sh backups/pharmalens-<time>.dump   # into a NEW database, then checks it
```

- On a hosted server run both with the overlay: `COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml" scripts/backup.sh`.
- Backups stay on the machine. Copying them elsewhere, encrypting them, and keeping them for as long as the law requires is up to you.
- **The secret keys are not in the dump.** Back up `NIC_HASH_KEY`, `DATA_ENCRYPTION_KEY`, `ERX_SIGNING_KEY` and `SESSION_SECRET` separately, and not beside the dump. Without the first two, stored NICs cannot be read or found; without the third, unfilled e-prescriptions fail their seal check.
- The uploads archive holds prescription images. Treat it as patient data.
- Restores go into a **fresh** database; restoring over a migrated one fails. The script refuses an existing name.
- `python -m pharmalens.ops verify-restore` (run by the script) checks the restored copy with this environment's keys: migrations are recorded (newer ones apply at start-up), the audit log is still append-only, every stored NIC decrypts and matches its lookup hash, and every e-prescription seal verifies. It fails if the keys differ from the ones the data was written with.
- To go live on a restored copy, point `DATABASE_URL` at it after checking.
- Restore a backup into a scratch database regularly. A backup you have not restored is not yet a backup.

**Recovery targets:** none are promised. A nightly `backup.sh` loses up to a day of data; continuous archiving (WAL) would shorten that and is not set up.

## Key changes

- `SESSION_SECRET`: signs everyone out. Safe to change.
- `ERX_SIGNING_KEY`: every e-prescription not yet filled fails its check. Do not change it while any are open.
- `NIC_HASH_KEY` and `DATA_ENCRYPTION_KEY`: not safe to change without re-keying the stored NICs, which is not built.

## Still not done, and outside the code

The real-data gate in [CONSENT.md](CONSENT.md) is **still closed**. This phase made the service able to run properly; it does not make it ready for real patients. These need people and accounts that only you have:

- **Legal review** of the Personal Data Protection Act and health-sector rules, and the terms, privacy notice and consent wording.
- **A prescription reader under a data processing agreement,** or a self-hosted model.
- **Clinical sign-off** of the rule files, and a Sri Lankan drug database.
- **A penetration test** and a breach procedure.
- **SMS codes:** the sender is a stub. Choosing a vendor and its sender approval comes first; no adapter was written without one.
- **Push notifications:** a Firebase project and an Apple push key, then real app ids.
- **App store submission** of both apps (the app ids are placeholders), and Android builds.
- **Continuous backups, off-site copies, uptime monitoring and alerting** on the figures in `/metrics`.
- **Object storage** for images if the API runs in more than one container.
- **A real HTTPS deployment** with DNS, firewall rules and Postgres access limited to the API.
