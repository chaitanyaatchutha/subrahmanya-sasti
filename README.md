# Sri Valli Devasena Sametha Subrahmanya Shasti – Festival Finance

A Flask + MySQL starter website with a public financial dashboard and private admin area.

## Included
- Public yearly dashboard, donation list, expense list and donor-name search
- Public donor contribution history; donor phone numbers remain private
- Admin login with `superadmin`, `admin` and `viewer` roles
- Add donation and expense records
- Create festival years and carry forward the previous year's closing balance
- Download yearly PDF financial statement
- Basic audit log for created donations, expenses, users and years
- SQLite development fallback; MySQL recommended for deployment

## 1. Requirements
- Python 3.10+
- MySQL 8+ (for production)
- A terminal / command prompt

## 2. Setup (Windows PowerShell)
```powershell
cd subrahmanya_shasti_finance
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```
Edit `.env` and set a strong `SECRET_KEY` and your MySQL connection string.
Create the MySQL database and user first, for example:
```sql
CREATE DATABASE subrahmanya_shasti CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'festival_user'@'localhost' IDENTIFIED BY 'strong_password';
GRANT ALL PRIVILEGES ON subrahmanya_shasti.* TO 'festival_user'@'localhost';
FLUSH PRIVILEGES;
```
Update `DATABASE_URL` in `.env` to match those credentials.

## 3. Initialize and run
```powershell
flask --app app init-db
flask --app app create-admin
flask --app app run
```
Open http://127.0.0.1:5000

For a quick local test without MySQL, leave `DATABASE_URL` unset; the app uses SQLite.

## 4. Roles
- Superadmin: create years, activate years, create accounts, add donations and expenses
- Admin: add donations and expenses
- Viewer: public access only in this starter build

## Important before public launch
This is a working starter, not yet a production-hardened financial system.
1. Use HTTPS and a strong random `SECRET_KEY`; never commit `.env`.
2. Set `FLASK_DEBUG=0` in production and run behind a production WSGI server.
3. Configure database backups and test restores.
4. Add edit/reversal workflows with immutable audit history before allowing corrections. Avoid directly deleting financial entries.
5. Add CSRF protection to every form, login rate limiting, secure cookie settings and security headers.
6. Confirm the committee's privacy policy before publishing donor names. Public donor search currently exposes names and donation history, but never phone numbers.
7. Restrict PDF report access if the committee later decides reports should be private.

## Database model
- `users`: admin accounts and roles
- `festival_years`: one row per annual festival, including opening balance
- `donors`: donor identity and private phone number
- `donations`: donation transactions linked to donor, year and creator
- `expenses`: expense transactions linked to year and creator
- `audit_logs`: record of important create/activate actions

Closing balance = opening balance + donations - expenses.
When a new year is created, the app takes the most recent earlier year's closing balance as its opening balance.
