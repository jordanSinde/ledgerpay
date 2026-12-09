# LedgerPay

LedgerPay is a local, French-language wallet simulator in Central African francs (XAF). It lets you deposit, transfer and withdraw fictitious funds, inspect the accounting trail and download a PDF receipt. The administration console exposes the journal, reconciliation reports, audited wallet controls and full reversals.

![LedgerPay landing page](docs/screenshots/landing.jpg)

## Run locally

Install Python 3.12 or 3.13, Node.js 22 LTS (22.12 or later), npm and a running PostgreSQL 16+ instance. Use a local PostgreSQL role that can create databases if you intend to run the tests. On macOS and Linux, run these commands from the repository root. On Windows, activate the virtual environment with `backend\.venv\Scripts\Activate.ps1` in PowerShell and set environment variables with `$env:NAME = "value"`.

```sh
createdb ledgerpay
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Put the generated value in `SECRET_KEY` in `.env`. Adjust `DATABASE_URL` for your local PostgreSQL role and port. To change the display time zone, use the same IANA zone for `TIME_ZONE` in the root `.env` and `VITE_TIME_ZONE` in `frontend/.env`. Set `ENABLE_DEMO_SEED=true` if you want the demonstration accounts.

**Terminal 1**

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python manage.py migrate
python manage.py seed_demo     # optional, requires ENABLE_DEMO_SEED=true
python manage.py runserver --insecure 127.0.0.1:8000
```

The seed prints generated demo credentials when it creates the accounts. You can also set `DEMO_PASSWORD` and `DEMO_PIN` before the first run. Sign in as `demo.alice@example.test` or `demo.bob@example.test` to use the wallet and as `demo.admin@example.test` to open the administration console. Re-running the seed reuses the account and posting records. The `--insecure` runserver flag serves Swagger’s local static files with `DEBUG=false`.

**Terminal 2**

```sh
cd frontend
npm ci
npm run dev
```

Open [LedgerPay](http://127.0.0.1:5173/) or [Swagger](http://127.0.0.1:5173/api/docs/). The SPA and the API share an origin through the Vite proxy. Passwords and PINs use Django’s hashers. Confirmation requires a PIN and a stable idempotency key.

**Optional notification worker**

```sh
cd backend
source .venv/bin/activate
python manage.py process_notifications --watch
```

The console email backend prints notices locally. Events wait in PostgreSQL while the worker is stopped. Check ledger consistency independently with `python manage.py reconcile_ledger`.

## Financial Integrity Lab

```sh
createdb ledgerpay_lab
cd backend
source .venv/bin/activate
DATABASE_URL=postgresql://localhost/ledgerpay_lab python manage.py migrate
```

Match `LAB_DATABASE_URL` in `.env` to this second database. Set `ENABLE_LAB=true`, restart Django and run `python manage.py process_lab --watch` from the activated backend environment. Sign in to a wallet with the `core.use_lab` permission and open [the Lab](http://127.0.0.1:5173/lab). It can run concurrent spending, replay, rollback, reversal and reconciliation scenarios. The worker starts a bounded subprocess that uses the same models and posting service against the sandbox.

Fictitious traces remain in the sandbox between runs for inspection. Stop the worker before resetting the sandbox. To clear only its contents, run `python manage.py reset_lab --confirm` with the main and sandbox URLs configured. The command validates the database names, serializes against the worker, and reinitializes the sandbox simulation account.

## Verification

```sh
cd backend
source .venv/bin/activate
pytest
ruff check .
ruff format --check config core tests
python manage.py makemigrations --check
python manage.py spectacular --validate --fail-on-warn --file /tmp/ledgerpay-openapi.yaml
```

```sh
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

Playwright uses fresh accounts in dedicated databases. From `frontend`, install Chromium with `npx playwright install chromium` or set `E2E_CHROME_BIN` to a local Chrome executable.

```sh
createdb ledgerpay_e2e
createdb ledgerpay_e2e_lab
E2E_DATABASE_URL=postgresql://localhost/ledgerpay_e2e \
E2E_LAB_DATABASE_URL=postgresql://localhost/ledgerpay_e2e_lab npm run e2e
```

See the [test report](docs/TEST_REPORT.md) for measured results and scope, the [architecture notes](docs/ARCHITECTURE.md) for posting and session semantics, the [ERD](docs/ERD.md) for relationships, and the [design notes](docs/DESIGN_NOTES.md) for visual decisions. The original brief is included in [SPEC.md](SPEC.md).

LedgerPay uses fictitious funds and simulated external counterparties. Its localhost settings, email console and test instruments are intended for local development. No license has been selected.
