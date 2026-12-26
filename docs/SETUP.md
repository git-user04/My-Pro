# Setup guide: create the environment and run TextSwap

You need: **Python 3.11+**, **MySQL 8** (MariaDB 10.5+ also works), and **Git**.

## 1. Get the code

```bash
git clone https://github.com/git-user04/My-Pro.git
cd My-Pro
git checkout phase-4-requests-meetups   # or main, once phases are merged
```

## 2. Install MySQL

| OS | Install |
|---|---|
| Windows | Download "MySQL Installer" from mysql.com, choose *Server only*, set a root password, keep port 3306 |
| macOS | `brew install mysql && brew services start mysql` |
| Ubuntu/Debian | `sudo apt install mysql-server && sudo systemctl start mysql` |

Check it works: `mysql -u root -p` should open a prompt (type `exit` to leave).

## 3. Create the databases and a database user

Open `mysql -u root -p` and paste (change the password if you like, and use the same one in step 5):

```sql
CREATE DATABASE textswap      CHARACTER SET utf8mb4;
CREATE DATABASE textswap_test CHARACTER SET utf8mb4;   -- tests wipe this one, keep it separate
CREATE USER 'textswap'@'localhost' IDENTIFIED BY 'textswap';
GRANT ALL ON textswap.*      TO 'textswap'@'localhost';
GRANT ALL ON textswap_test.* TO 'textswap'@'localhost';
FLUSH PRIVILEGES;
```

## 4. Create the Python virtual environment

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
```

You will see `(.venv)` in your prompt when it is active. Re-activate it in every new terminal.

## 5. Create your `.env` file

```bash
cp .env.example .env              # Windows: copy .env.example .env
```

Edit `.env`:

- `SECRET_KEY`: generate one with `python -c "import secrets; print(secrets.token_hex(32))"` and paste it in.
- `DATABASE_URL`: `mysql+pymysql://textswap:textswap@127.0.0.1:3306/textswap?charset=utf8mb4` (match the user and password from step 3).
- Leave `MAIL_MODE=console` for now: verification and reset emails print in the terminal where the server runs.
- If your password has special characters (`@`, `/`, `#`), URL-encode them (`@` becomes `%40`).

`.env` is git-ignored. Never commit it or paste its contents into chats.

> **Upgrading from an earlier phase with data you want to keep?** Skip `init-db` (it wipes everything) and run
> `mysql -u textswap -p textswap < db/migrations/phase4_requests.sql` once instead.

## 6. Create the tables, an admin and demo data

```bash
flask --app backend/run.py init-db                 # type y. WARNING: drops existing tables
flask --app backend/run.py create-admin --email you@example.com --password 'Str0ngPass1'
flask --app backend/run.py seed-demo               # optional: 3 colleges, 5 courses, a few books
```

Uploaded photos are stored in an `uploads/` folder in the project root (git-ignored). To use another folder, set `UPLOAD_DIR` in `.env`. Back this folder up together with the database.

## 7. Run the app

```bash
flask --app backend/run.py run
```

Open **http://127.0.0.1:5000**. Create an account, then look for the verification link in the terminal output
(`--- EMAIL to ... ---`) and open it. Log in as your admin account to use the admin API.

## Background jobs

The server runs a small scheduler (every 15 minutes) that expires old requests and sends reminders.
To run it by hand: `flask --app backend/run.py run-jobs`. With several workers, set `SCHEDULER_ENABLED=false` in `.env` and call that command from cron.

## Try the full exchange locally

1. Register two accounts in two different browsers (or one normal and one private window) and verify both emails from the terminal output.
2. Account A: Sell a book (needs a photo). Account B: open the listing, send a request.
3. Account A: Requests, open it, Accept. Both sides now see each other's chosen contact detail.
4. Propose and confirm a meetup, then Mark as sold, then rate each other.

## 8. Run the tests

```bash
export TEST_DATABASE_URL='mysql+pymysql://textswap:textswap@127.0.0.1:3306/textswap_test?charset=utf8mb4'
pytest tests -q
```
Windows PowerShell: `$env:TEST_DATABASE_URL='mysql+pymysql://...'` then `pytest tests -q`.

## Try the admin merge tool

After logging in as admin in the browser, open the console (F12) on any TextSwap page and run:

```js
const t = (await (await fetch("/api/auth/csrf")).json()).csrf_token;
await fetch("/api/admin/merge", {method:"POST", headers:{"Content-Type":"application/json","X-CSRF-Token":t},
  body: JSON.stringify({type:"institution", source_id: 2, target_id: 1})}).then(r => r.json());
```
`type` is `institution`, `course` or `book`. An admin screen for this arrives in Phase 5.

## Troubleshooting

| Problem | Fix |
|---|---|
| `DATABASE_URL is not set` | The `.env` file is missing or not in the project root |
| `Access denied for user 'textswap'` | Password in `DATABASE_URL` differs from step 3, or the GRANT was skipped |
| `Can't connect to MySQL server` | MySQL is not running (start the service) or the port is not 3306 |
| `flask: command not found` | The virtual environment is not active (step 4) |
| Login works but pages show "Refresh the page" | Cookies blocked; use `127.0.0.1` consistently, not a mix with `localhost` |
| `ModuleNotFoundError: PIL` | Run `pip install -r requirements.txt` again (Pillow was added in Phase 3) |
| Photo upload says too large | Photos must be JPG or PNG, 2 MB or less each |
| `Unknown column 'buyer_share'` or `accepted_key` | Your database predates Phase 4. Run the migration shown above |
| No verification email | Look in the terminal running the server (`MAIL_MODE=console`) |
