# Auto Repair & Vehicle Maintenance Tracker

Flask + MySQL app for an auto repair shop: appointments, repair orders, parts inventory, invoicing, and reports.

## Local setup

MySQL 8.0.16+ is recommended. The SQL files implement the full eight-table
schema from the conceptual/logical design:

| Table | Purpose | Key relationships |
|---|---|---|
| `customer` | Vehicle owners | unique `email` |
| `vehicle` | Customer vehicles | -> `customer`; unique `vin` |
| `appointment` | Scheduled visits (`Scheduled` / `Canceled` / `Completed`) | -> `vehicle` |
| `mechanic` | Shop staff | |
| `repair_order` | Work done on a vehicle (`Pending` / `In Progress` / `Completed`) | -> `vehicle`, `mechanic`, `appointment` (unique: one repair per appointment) |
| `part` | Inventory with current price and stock | |
| `repair_part` | Parts used on a repair, at the price charged then | key (`repair_id`, `part_id`) |
| `invoice` | One per repair order (`Paid` / `Unpaid`) | -> `repair_order` (unique) |

Invoice total = `labor_cost` + sum of `quantity_used * unit_price_at_use`.

1. Create a Python virtual environment and install dependencies:

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

On Mac/Linux, use `source venv/bin/activate` and `cp .env.example .env`.

2. Start MySQL and **for a NEW database only**, from the MySQL command-line
client while located in the repository root, run:

```sql
SOURCE sql/schema.sql;
SOURCE sql/seed.sql;
```

`schema.sql` creates `auto_repair_db` if needed, then creates the eight
tables. It is for a **fresh, empty** database: it fails if the tables already
exist and does not migrate them. If you have the old three-table Sprint 1
database (`Customer` / `Vehicle` / `Repair`), back it up and recreate it:

```sql
DROP DATABASE auto_repair_db;   -- after backing up with mysqldump
SOURCE sql/schema.sql;
SOURCE sql/seed.sql;
```

`seed.sql` uses fixed IDs, so run it only once on an empty database.

3. Create the application's MySQL account (as a privileged MySQL user):

```sql
CREATE USER IF NOT EXISTS 'auto_repair_app'@'localhost'
    IDENTIFIED BY 'SET_A_STRONG_LOCAL_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE
    ON auto_repair_db.* TO 'auto_repair_app'@'localhost';
```

Replace the password before running. If this account already exists, use your
existing password rather than assuming the command changed it. Set `.env` with
`DB_NAME=auto_repair_db`, `DB_USER=auto_repair_app`, and that password. `.env`
is ignored by Git and must never be committed.

4. To run read-only reports and rollback-protected CRUD tests, sign in with an
account that has SELECT/INSERT/UPDATE/DELETE privileges and run:

```sql
SOURCE sql/queries.sql;
```

The test transaction rolls back its writes, although MySQL AUTO_INCREMENT
counters may still advance. Do not run these scripts on production data.

5. Launch Flask:

```powershell
python app.py
```

Open http://localhost:5000 and check http://localhost:5000/health. It should
return `"database": "connected"` if your configuration works.

**Important:** `localhost` means the same machine as Flask. Your teammate can
run the schema and seed scripts on their own local MySQL installation; they
do not automatically connect to your local database.

## Deploying to Railway

1. Create a project with a MySQL service and a service from this GitHub repo.
2. On the Flask service, add variables referencing the MySQL service: `DB_HOST=${{MySQL.MYSQLHOST}}`, `DB_PORT=${{MySQL.MYSQLPORT}}`, `DB_USER=${{MySQL.MYSQLUSER}}`, `DB_PASSWORD=${{MySQL.MYSQLPASSWORD}}`, `DB_NAME=${{MySQL.MYSQLDATABASE}}`, plus a real `SECRET_KEY`.
3. Railway picks up the `Procfile` and runs Gunicorn.
4. Load the tables into the Railway MySQL database using its assigned database name. The included schema.sql selects `auto_repair_db`, so adapt the CREATE DATABASE/USE statements for Railway before executing it there. Load seed.sql only if sample data is appropriate and the database is empty.
5. Hit `/health` on the deployed URL to confirm.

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
| Health check | `/health` |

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

Errors: `400 {"errors": {field: message}}` for invalid input or a referenced
record that doesn't exist, `404 {"error": ...}`, and `409 {"error": ...}` for
duplicates, blocked deletes, and business-rule conflicts. Dates are
`YYYY-MM-DD` (appointment times `YYYY-MM-DDTHH:MM:SS`); money is a string such
as `"45.00"`.

Example:

```bash
curl -X POST http://localhost:5000/api/repairs/7/parts \
  -H "Content-Type: application/json" \
  -d '{"part_id": 10, "quantity": 2}'
```

## Project layout

```
app.py              Flask app, dashboard, health check, error handlers, template filters
db.py               Connection pool + query/execute/transaction helpers, MySQL error messages
models.py           All SQL: CRUD per table, parts/stock and invoice transactions, reports
validation.py       Input validation for each table (forms and JSON)
vin.py              NHTSA vPIC VIN decoding
routes/             HTML blueprints (appointments, repairs, invoices, customers, vehicles,
                    parts, mechanics, reports), api.py (JSON), helpers.py (error handling)
templates/          Jinja2 templates (base.html is the layout, _macros.html has form helpers)
static/css, js      Styles and scripts
sql/                schema.sql, seed.sql and queries.sql
Procfile            Gunicorn start command for Railway
```

## AI use disclosure

- Original project skeleton (app.py, db.py, templates, config files, README) generated with Claude Code, then reviewed by the team.
- Customer/Vehicle/Repair CRUD routes (routes/), form validation (validation.py), db.describe_error, and their templates generated with Claude Code.
- Sprint 1 example SQL scripts and local-configuration/README edits drafted with ChatGPT; verify against finalized relational schema and review before committing.
- Updating the routes, validation and templates for the eight-table schema, models.py, and the JSON API (routes/api.py) generated with Claude Code, then tested against a fresh database built from the committed SQL scripts.
- Sprint 2 features (appointments, mechanics, parts inventory and repair parts, invoicing, reports, VIN lookup, and their API routes) generated with Claude Code, then tested against a fresh database built from the committed SQL scripts.
