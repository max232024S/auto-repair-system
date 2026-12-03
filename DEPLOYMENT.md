# Deploying to Railway

Step-by-step for getting the app on a public HTTPS URL with a hosted MySQL
database. Takes about 20 minutes. Railway's dashboard changes from time to
time; if a button has moved, the setting names below are what to look for.

## Before you start

- The code (including `auth.py`, `scripts/init_db.py` and the updated `Procfile`) is pushed to
  GitHub on the branch Railway will deploy (usually `main`).
- Run the tests locally first (`python -m pytest`) so you're deploying known-good code.
- Generate two secrets on your own computer and keep them somewhere safe (not in Git):

  ```bash
  python -c "import secrets; print(secrets.token_hex(32))"   # SECRET_KEY
  python -c "import secrets; print(secrets.token_urlsafe(12))"   # STAFF_PASSWORD (or choose your own, 8+ chars)
  ```

## 1. Create the project and database

1. Sign in at https://railway.com with GitHub.
2. **New Project -> Deploy from GitHub repo** -> pick `max232024S/auto-repair-system`.
   (If the repo isn't listed, use "Configure GitHub App" to give Railway access to it.)
   The first deploy will crash or fail its health check. That's expected; it has no settings yet.
3. In the same project: **Create -> Database -> MySQL**. Wait until it shows as running.
   Note the service name it gets (usually `MySQL`). The variable references below use that name.

## 2. Configure the app service

Click the app service (not MySQL) -> **Variables** -> **Raw Editor**, and paste
(replace the two placeholder values):

```
DB_HOST=${{MySQL.MYSQLHOST}}
DB_PORT=${{MySQL.MYSQLPORT}}
DB_USER=${{MySQL.MYSQLUSER}}
DB_PASSWORD=${{MySQL.MYSQLPASSWORD}}
DB_NAME=${{MySQL.MYSQLDATABASE}}
SECRET_KEY=paste-the-64-character-hex-value-here
STAFF_PASSWORD=paste-your-staff-password-here
```

Optional:
- `API_TOKEN=<another random value>` if you want to call the JSON API with curl.
- `PUBLIC_READ_ONLY=1` if the instructor should be able to browse without signing in
  (changes still require the password).

Do **not** set `FLASK_DEBUG` on Railway. If your MySQL service has a different
name, change `MySQL` in the references to match.

`DB_NAME` comes out as `railway`, not `auto_repair_db`. That's fine: the app and
the init script both use whatever `DB_NAME` says.

## 3. Deploy settings

App service -> **Settings**:

- **Deploy -> Pre-deploy command:** `python scripts/init_db.py --if-empty`
  - First deploy: creates the eight tables and loads the sample data.
  - Every later deploy: sees the tables exist and does nothing. It will never overwrite data.
  - If you want an empty database instead of sample data, use `python scripts/init_db.py --if-empty --no-seed`
    for the first deploy.
- **Deploy -> Start command:** leave empty (Railway uses the `Procfile`), or set it explicitly to
  `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60 --access-logfile -`
- **Deploy -> Healthcheck path:** `/health`
- **Networking -> Public networking -> Generate domain.** You get a URL like
  `https://auto-repair-system-production.up.railway.app`.

Then **Deploy** (or click "Deploy" on the staged changes banner).

## 4. Check it

1. **Deployments -> latest -> logs.** Look for the pre-deploy output:
   `Tables created and sample data loaded:` with row counts (customer 5, vehicle 7, ..., invoice 6),
   then Gunicorn's `Listening at: http://0.0.0.0:...`.
2. Open `https://<your-domain>/health` -> `{"database":"connected","status":"ok"}`.
3. Open `https://<your-domain>/` -> you should land on **Staff sign-in**. Sign in with `STAFF_PASSWORD`.
4. Go through the hosted checklist in [DEMO.md](DEMO.md).
5. Put the URL at the top of `README.md` and commit.

## 5. Set a spending limit

Workspace (top-left) -> **Usage** -> **Set usage limits**. Set a hard limit
(Railway's minimum is $10) and an email alert. If the hard limit is reached,
Railway stops the services until the next billing cycle; the data stays.
Usage limits apply to the whole workspace, not one project.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Logs: `Unsafe production configuration: SECRET_KEY must be set...` | `SECRET_KEY` missing, too short, or a placeholder. Use the 64-character hex value. |
| Logs: `... STAFF_PASSWORD must be set` | Add `STAFF_PASSWORD` (8+ characters). |
| `/health` returns `"database":"unavailable"` | DB variables wrong. Check each `${{MySQL.…}}` reference resolves (Variables tab shows the value when you hover) and that the MySQL service is running. |
| Pre-deploy fails with `Could not connect` | Same as above; or the MySQL service was still starting. Redeploy. |
| Pre-deploy fails with `Refusing to initialize: these tables already exist: …` (only some listed) | A half-created schema. In MySQL service -> Data, drop the listed tables, then redeploy. |
| Sign-in page keeps coming back after a correct password | You're on `http://` instead of `https://` (the cookie is HTTPS-only). Use the `https://` Railway URL. |
| "That form expired" page | The form was open across a sign-out/sign-in or a redeploy with a new `SECRET_KEY`. Reload and resubmit. |
| Upcoming appointments list is empty | The seeded scheduled appointments (Dec 3 and Dec 8, 2026) are in the past. Schedule a new one; that's part of the demo anyway. |

## Changing data on the hosted database later

- The pre-deploy command never resets data. To start over completely, drop the
  eight tables (MySQL service -> Data) and redeploy; the pre-deploy step reloads them.
- To run the init script from your own computer instead, enable public access on
  the MySQL service (Settings -> Networking -> TCP Proxy), copy `MYSQL_PUBLIC_URL`
  from its Variables tab, and run
  `python scripts/init_db.py --if-empty --url "<MYSQL_PUBLIC_URL>"`.
  Turn public access off again afterwards.
- Never commit Railway credentials. If one leaks, regenerate the MySQL password
  (MySQL service -> Data/Connect -> Regenerate) and redeploy the app.
