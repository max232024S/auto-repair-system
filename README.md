# Auto Repair & Vehicle Maintenance Tracker

Flask + MySQL app for an auto repair shop: customers, vehicles, appointments,
mechanics, repair orders, parts inventory, invoicing, and reports. CS 4604 project.

**Live demo:** _add the Railway URL here after deploying_ (staff password shared separately)

## Database

Eight tables in MySQL 8.0.16+ (`sql/schema.sql`):

| Table | Purpose | Key relationships and constraints |
|---|---|---|
| `customer` | Vehicle owners | `email` UNIQUE |
| `vehicle` | Customer vehicles | FK -> `customer`; `vin` UNIQUE; CHECK year 1886-2100, mileage >= 0 |
| `appointment` | Scheduled visits (`Scheduled` / `Canceled` / `Completed`) | FK -> `vehicle` |
| `mechanic` | Shop staff | |
| `repair_order` | Work done on a vehicle (`Pending` / `In Progress` / `Completed`) | FK -> `vehicle`, `mechanic`, `appointment`; `appointment_id` UNIQUE (one repair per appointment); CHECK labor >= 0 |
| `part` | Inventory: current price and stock | CHECK price >= 0, stock >= 0 |
| `repair_part` | Parts used on a repair (many-to-many `repair_order` <-> `part`), at the price charged then | PK (`repair_id`, `part_id`); FKs to both |
| `invoice` | One per repair order (`Unpaid` / `Paid`) | FK -> `repair_order`; `repair_id` UNIQUE |

Relationships: a customer owns many vehicles; a vehicle has many appointments
and repair orders; a mechanic works many repair orders; each repair order
belongs to exactly one appointment, vehicle and mechanic; each repair order
has at most one invoice. Every foreign key is `ON DELETE RESTRICT`, so records
with history can't be deleted out from under other rows.

**Invoice total = `labor_cost` + SUM(`quantity_used` x `unit_price_at_use`).**
The total is calculated by query rather than stored, so it can't drift from
its parts lines. `unit_price_at_use` is copied from `part.unit_price` when a
part is used, so later price changes never alter past repairs or invoices.

**Sample data** (`sql/seed.sql`) is entirely synthetic: invented names,
`example.com` emails, `555-01xx` phone numbers, and made-up VINs. Part prices
are rough retail estimates. No real customer information is used anywhere.

## Local setup (Windows and Linux/macOS)

You need Python 3.10+ and MySQL 8.0.16+ running locally.

**1. Get the code and install dependencies**

Windows (PowerShell):
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Linux / macOS:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Then edit `.env` with your MySQL credentials. Keep `FLASK_DEBUG=1` locally.
`.env` is in `.gitignore` and must never be committed.

**2. Create the database (new, empty database only)**

Either from the MySQL command-line client, in the repository root:

```sql
SOURCE sql/schema.sql;
SOURCE sql/seed.sql;
```

or with the Python helper, which uses the connection settings in `.env`
(create the empty database first: `CREATE DATABASE auto_repair_db;`):

```bash
python scripts/init_db.py           # tables + sample data
python scripts/init_db.py --check   # show which tables exist and their row counts
```

Both refuse to run over existing tables. **Don't run them against a database
you've already populated**; they're for a fresh database. `seed.sql` uses fixed
IDs, so it loads once.

**3. (Recommended) Use a limited MySQL account for the app**

```sql
CREATE USER IF NOT EXISTS 'auto_repair_app'@'localhost' IDENTIFIED BY 'SET_A_STRONG_LOCAL_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON auto_repair_db.* TO 'auto_repair_app'@'localhost';
```

Put that user and password in `.env` (`DB_USER`, `DB_PASSWORD`).

**4. Run it**

```bash
python app.py
```

Open http://localhost:5000. http://localhost:5000/health should return
`"database": "connected"`. With `FLASK_DEBUG=1` and `STAFF_PASSWORD` empty, the
sign-in page is skipped; set `STAFF_PASSWORD` in `.env` to try sign-in locally.

`sql/queries.sql` has example reporting queries and a rolled-back CRUD test
you can run from the MySQL client.

## Running the automated tests

The tests run against a **separate database, `auto_repair_test`**, which they
create, empty and reload from `sql/schema.sql` + `sql/seed.sql` for every test.
They never connect to `DB_NAME`, and refuse to run if the test database name
doesn't contain "test" or matches `DB_NAME`.

The test account needs permission to create that database. Easiest is your
MySQL root login, set in `.env`:

```
TEST_DB_USER=root
TEST_DB_PASSWORD=your-root-password
```

(Or create the database yourself and grant your app user access:
`CREATE DATABASE auto_repair_test; GRANT ALL ON auto_repair_test.* TO 'auto_repair_app'@'localhost';`
and set `TEST_DB_USER` to that user.)

Then, from the repository root with the virtual environment active:

```bash
python -m pytest            # everything (~15 seconds)
python -m pytest -v         # list each test
python -m pytest tests/test_parts_inventory.py   # one file
```

What's covered (111 tests):

| File | Business rules |
|---|---|
| `test_customers_vehicles.py` | create/read, duplicate email and VIN rejected, vehicle needs an existing customer, deletes blocked by related rows, validation |
| `test_appointments_repairs.py` | appointments need a real vehicle and a future time, repair must use an appointment for the same vehicle that isn't canceled or already used, UNIQUE(appointment_id) backstop, status/completion-date rules, appointment marked Completed when a repair opens |
| `test_parts_inventory.py` | stock deducted, insufficient stock refused with nothing changed, full rollback on failure, CHECK blocks negative stock, **8 concurrent requests for 3 units never oversell**, row locking waits for other transactions, historical prices preserved after price changes |
| `test_invoices.py` | only completed repairs, one invoice per repair, total = labor + historical parts, totals match direct SQL, payment updates, invoiced repairs locked, void rules |
| `test_reports.py` | dashboard counts, low stock, revenue, workload, customer spend and top parts all checked against direct SQL |
| `test_security.py` | sign-in required, CSRF on forms and API, API token, login throttling, no open redirects, no leaked errors, secure cookies and headers, production config checks |
| `test_workflow.py` | the full brake-replacement demo through the real web pages, every page renders |

## Security

This is a staff-only tool, so the public deployment is protected with the
smallest thing that works for a class demo (`auth.py`, no new dependencies or
tables):

- **One shared staff password** (`STAFF_PASSWORD`). Every page and API route
  requires sign-in except `/login` and `/health`. Optional
  `PUBLIC_READ_ONLY=1` lets visitors *view* pages without signing in, but
  every change still requires sign-in.
- **CSRF tokens** on every form (`{{ csrf_field() }}`) and required as the
  `X-CSRFToken` header for API writes from a signed-in browser.
- **JSON API from scripts:** set `API_TOKEN` and send
  `Authorization: Bearer <API_TOKEN>`.
- **Sessions:** signed cookie, `HttpOnly`, `SameSite=Lax`, `Secure` in
  production, 8-hour lifetime, new session on sign-in, 5 failed sign-ins per
  IP per 15 minutes.
- **Startup checks:** without `FLASK_DEBUG=1` the app refuses to start unless
  `SECRET_KEY` is a random 32+ character value and `STAFF_PASSWORD` is set.
  Gunicorn never enables Flask's debugger.
- **Errors** show generic pages/JSON; details go only to the server log.
- **SQL** is parameterized throughout (`%s` placeholders); the only
  f-strings in SQL build fixed column names or shared subqueries, never user input.
- **Headers:** CSP, `X-Frame-Options: DENY`, `nosniff`, HSTS in production.
- **Secrets:** `.env` is git-ignored; production secrets live only in Railway variables.

## Deploying to Railway

Detailed, click-by-click steps are in [DEPLOYMENT.md](DEPLOYMENT.md). In short:

1. Railway project with a **MySQL** service and a service from this GitHub repo.
2. On the app service, set variables: `DB_HOST=${{MySQL.MYSQLHOST}}`,
   `DB_PORT=${{MySQL.MYSQLPORT}}`, `DB_USER=${{MySQL.MYSQLUSER}}`,
   `DB_PASSWORD=${{MySQL.MYSQLPASSWORD}}`, `DB_NAME=${{MySQL.MYSQLDATABASE}}`,
   plus `SECRET_KEY` and `STAFF_PASSWORD`. Don't set `FLASK_DEBUG`.
3. Pre-deploy command: `python scripts/init_db.py --if-empty`. This creates
   the tables and sample data in Railway's database (named `railway`, not
   `auto_repair_db`) on the first deploy and does nothing after that.
4. Start command comes from the `Procfile` (Gunicorn). Health check path: `/health`.
5. Generate a public domain, sign in, and run the checklist in [DEMO.md](DEMO.md).

## Features

The app is a staff-facing shop system. The usual flow:

1. **Schedule an appointment** for a customer's vehicle (`/appointments`).
2. When the vehicle arrives, **open a repair order** from the appointment. The
   appointment is marked Completed automatically.
3. **Add parts** on the repair order page. Each part is charged at its current
   price (saved as `unit_price_at_use`) and taken out of stock in the same
   transaction. Asking for more than is in stock is refused. Removing a part
   puts it back in stock.
4. Mark the repair **Completed** and **issue the invoice** (labor + parts).
   Once invoiced, the repair order and its parts are locked. Void an unpaid
   invoice to change them.
5. **Mark the invoice paid** (`/invoices`). Invoices are printable.

Also: parts inventory with low-stock view and restocking (`/parts`), mechanics
(`/mechanics`), reports on revenue, mechanic workload, top parts and billing by
customer (`/reports`), and a dashboard with what needs attention (`/`).

**VIN lookup:** the "Look up VIN" button on the vehicle form fills make, model
and year from NHTSA's free vPIC service. The seeded VINs are made up and don't
match their listed cars (e.g. vehicle 1's VIN decodes as a 2003 Honda Accord),
so demo the lookup with a real VIN.

### Business rules the app enforces

The database's foreign keys, UNIQUE and CHECK constraints are the last line of
defense; these rules need data from more than one row, so the app checks them:

- A repair order's appointment must be for the **same vehicle**, not canceled,
  and not already used by another repair order.
- A `Completed` repair needs a `date_completed` on or after `date_opened`;
  other statuses must leave it blank.
- An appointment that has a repair order can't be canceled or moved to another vehicle.
- New `Scheduled` appointments must be in the future.
- Parts can't go below zero stock. Taking stock uses `SELECT ... FOR UPDATE`
  inside a transaction, so two people can't both use the last unit.
- Only completed repairs can be invoiced, once. Invoiced repairs are locked;
  paid invoices can't be voided.
- Records with history (customers with vehicles, mechanics with repairs, parts
  that have been used) can't be deleted (`ON DELETE RESTRICT`).

## Routes

### Web pages

| Page | URL |
|---|---|
| Dashboard | `/` |
| Appointments: upcoming / all / by status, schedule, edit, cancel | `/appointments/?view=upcoming\|all\|scheduled\|completed\|canceled`, `/appointments/new`, `/appointments/<id>/edit`, `POST /appointments/<id>/cancel` |
| Repair orders: list (filter `?status=`, `?mechanic_id=`), detail with parts, add, edit | `/repairs/`, `/repairs/<id>`, `/repairs/new`, `/repairs/<id>/edit` |
| Repair parts and invoicing | `POST /repairs/<id>/parts`, `POST /repairs/<id>/parts/<part_id>/delete`, `POST /repairs/<id>/invoice` |
| Invoices: list (filter `?status=`), printable detail, mark paid/unpaid, void | `/invoices/`, `/invoices/<id>`, `POST /invoices/<id>/payment`, `POST /invoices/<id>/void` |
| Customers | `/customers/`, `/customers/<id>`, `/customers/new`, `/customers/<id>/edit` |
| Vehicles (with appointments and repair history) | `/vehicles/`, `/vehicles/<id>`, `/vehicles/new`, `/vehicles/<id>/edit` |
| Parts inventory (low stock `?low=1`), restock | `/parts/`, `/parts/new`, `/parts/<id>/edit`, `POST /parts/<id>/restock` |
| Mechanics | `/mechanics/`, `/mechanics/new`, `/mechanics/<id>/edit` |
| Reports | `/reports/` |
| Staff sign-in / sign-out | `/login`, `POST /logout` |
| Health check (public) | `/health` |

### JSON API

Every table has `GET /api/<table>`, `GET /api/<table>/<id>`, `POST`, `PUT` and
`DELETE`, for `customers`, `vehicles`, `appointments`, `repairs`, `mechanics`
and `parts`. Fields are the column names from the schema. Plus:

| Method | Route | Notes |
|---|---|---|
| GET | `/api/vehicles?customer_id=`, `/api/repairs?status=&vehicle_id=`, `/api/appointments?status=&vehicle_id=&upcoming=1`, `/api/parts?low_stock=1` | filters |
| GET | `/api/repairs/<id>` | includes parts used, invoice, and `total_cost` |
| POST | `/api/appointments/<id>/cancel` | |
| POST | `/api/parts/<id>/restock` | `{"quantity": 10}` |
| POST | `/api/repairs/<id>/parts` | `{"part_id": 3, "quantity": 2}`; 409 if not enough stock or invoiced |
| DELETE | `/api/repairs/<id>/parts/<part_id>` | returns the units to stock |
| POST | `/api/repairs/<id>/invoice` | issue the invoice (repair must be Completed) |
| GET | `/api/invoices?payment_status=`, `/api/invoices/<id>` | with totals and parts lines |
| PUT | `/api/invoices/<id>/payment` | `{"payment_status": "Paid"}` |
| DELETE | `/api/invoices/<id>` | void an unpaid invoice |
| GET | `/api/vin/<vin>` | decode via NHTSA vPIC; 400 bad/unknown VIN, 502 service down |

**Authentication:** API requests need either a signed-in browser session (plus
the `X-CSRFToken` header for POST/PUT/DELETE) or `Authorization: Bearer <API_TOKEN>`.
Without either, the API returns `401 {"error": "Sign-in required."}`.

Errors: `400 {"errors": {field: message}}` for invalid input or a referenced
record that doesn't exist, `404 {"error": ...}`, and `409 {"error": ...}` for
duplicates, blocked deletes, and business-rule conflicts. Dates are
`YYYY-MM-DD` (appointment times `YYYY-MM-DDTHH:MM:SS`); money is a string such
as `"45.00"`.

Example:

```bash
curl -X POST http://localhost:5000/api/repairs/7/parts \
  -H "Authorization: Bearer $API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"part_id": 10, "quantity": 2}'
```

## Project layout

```
app.py              Flask app, dashboard, health check, error handlers, template filters
auth.py             Staff sign-in, CSRF, session/cookie settings, security headers
db.py               Connection pool + query/execute/transaction helpers, MySQL error messages
models.py           All SQL: CRUD per table, parts/stock and invoice transactions, reports
validation.py       Input validation for each table (forms and JSON)
vin.py              NHTSA vPIC VIN decoding
routes/             HTML blueprints (appointments, repairs, invoices, customers, vehicles,
                    parts, mechanics, reports), api.py (JSON), helpers.py (error handling)
templates/          Jinja2 templates (base.html is the layout, _macros.html has form helpers)
static/css, js      Styles and scripts
sql/                schema.sql, seed.sql and queries.sql
scripts/init_db.py  Load schema/seed into any database name (local or Railway)
tests/              pytest suite (runs against a separate auto_repair_test database)
Procfile            Gunicorn start command for Railway
DEPLOYMENT.md       Step-by-step Railway deployment
DEMO.md             Final demo script and hosted verification checklist
```

## Design notes

These are implementation decisions worth mentioning in the final report. Compare them with your
original conceptual design and note any that differ:

- Invoice totals and parts charges are computed by query, not stored as columns.
- `repair_part.unit_price_at_use` records the price at the time of use (historical pricing).
- `repair_order.appointment_id` is NOT NULL and UNIQUE: every repair order comes from exactly one appointment.
- Opening a repair order marks its appointment `Completed` in the same transaction.
- Adding the same part twice to one repair increases that line's quantity and keeps the first price
  (the primary key is (`repair_id`, `part_id`)).
- Rules spanning several rows (appointment must match the repair's vehicle, invoiced repairs are
  locked, stock can't go negative under concurrency) are enforced in `models.py` with
  `SELECT ... FOR UPDATE` transactions; the database constraints are the final safety net.

## AI use disclosure

- Original project skeleton (app.py, db.py, templates, config files, README) generated with Claude Code, then reviewed by the team.
- Customer/Vehicle/Repair CRUD routes (routes/), form validation (validation.py), db.describe_error, and their templates generated with Claude Code.
- Sprint 1 example SQL scripts and local-configuration/README edits drafted with ChatGPT; verify against finalized relational schema and review before committing.
- Updating the routes, validation and templates for the eight-table schema, models.py, and the JSON API (routes/api.py) generated with Claude Code, then tested against a fresh database built from the committed SQL scripts.
- Sprint 2 features (appointments, mechanics, parts inventory and repair parts, invoicing, reports, VIN lookup, and their API routes) generated with Claude Code, then tested against a fresh database built from the committed SQL scripts.
- Sprint 3 work (automated test suite in `tests/`, staff sign-in and CSRF protection in `auth.py`,
  production configuration checks, `scripts/init_db.py`, the transactional invoice check in
  `models.update_repair`, print/mobile CSS, and the README/DEPLOYMENT/DEMO documentation) generated
  with Claude, then reviewed by the team. The test suite was run against MySQL 8.0.
