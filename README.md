# CampusVault — Verified Student Gear Rental & Deposit Escrow Platform

CampusVault is a **Python Full Stack** web application built with **Django 5.2**, **SQLite** (with optional MySQL 8.0 toggle), **Bootstrap 5**, **JavaScript**, **Chart.js**, **pytest**, and **Selenium WebDriver**. It enables verified college students to rent short-term academic and campus gear (scientific calculators, mini drafters, lab coats, DSLR cameras, textbooks, and bicycles) backed by a **double-entry security deposit escrow ledger**.

---

## Key Engineering Features

1. **Double-Entry Deposit Escrow Ledger (`ledger/`)**
   - Every rupee movement records balanced `DEBIT` and `CREDIT` entries (`Wallet`, `LedgerTransaction`, `LedgerEntry`).
   - Enforces non-negative wallet balances (`CHECK` constraint) and deterministic `SELECT ... FOR UPDATE` row locking inside `transaction.atomic()`.
   - Unique `idempotency_key` enforcement prevents duplicate charges or double payouts on retries.
2. **Tamper-Evident SHA-256 Hash Chain & Live Invariant Audit**
   - Each `LedgerTransaction` chains `prev_hash -> tx_hash` using SHA-256.
   - `/ledger/audit/` verifies in real time:
     - `SUM(Debits) == SUM(Credits)`
     - Closed-loop wallet sum equals `₹0.00`
     - `ESCROW_POOL` wallet balance equals active `HELD` + `ACTIVE` + `DISPUTED` bookings
     - Full SHA-256 transaction hash chain integrity
3. **Date-Overlap Locking & OTP Handover Workflow (`rentals/`)**
   - Prevents concurrent overlapping bookings using `transaction.atomic()` and date-range overlap checks.
   - 6-digit **Handover OTP** (`HELD -> ACTIVE`) and **Return OTP** (`ACTIVE -> RETURNED`) ensure verified in-person campus exchanges.
   - Automated overdue late-fee calculation (`1.5x daily_rate` per overdue day, capped at security deposit) plus optional damage deduction and printable settlement receipts.
4. **Dispute Freeze & Arbitrator Split Resolution**
   - Either student can freeze escrow funds (`DISPUTED`), and campus staff/arbitrators can review condition logs and split funds cleanly from `/rentals/disputes/`.

---

## Tech Stack

- **Backend:** Python 3.14, Django 5.2 (ORM, Auth, Sessions, Admin, Management Commands)
- **Database:** SQLite (`db.sqlite3` default, zero config; optional MySQL 8.0 via `DB_ENGINE=mysql`)
- **Frontend:** HTML5, CSS3, Bootstrap 5.3, Vanilla JavaScript (Fetch API live date-conflict & quote preview), Chart.js
- **Testing:** `pytest`, Django `TestCase`, `Selenium WebDriver` (E2E Chrome test)

---

## Quick Start (Zero-Config SQLite)

```powershell
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver
```

Open `http://127.0.0.1:8000` in your browser!

### Demo Accounts (Password: `Demo@1234`)
- **Students:** `arjun`, `priya`, `karthik`
- **Staff Arbitrator:** `arbitrator`

### Useful Commands & Tests
- **Audit overdue active rentals:**
  ```powershell
  python manage.py process_overdue_rentals
  ```
- **Run test suite:**
  ```powershell
  python -m pytest -v
  ```
- **Run Selenium WebDriver E2E test:**
  ```powershell
  $env:RUN_SELENIUM='1'; python -m pytest tests/test_selenium_e2e.py -v
  ```
## Admin Panel

Go to `http://127.0.0.1:8000/admin/` and log in with the superuser account to add quizzes, questions and answer options.
## Author

**Praveen K** – Bangalore
GitHub: [praveennkarthi](https://github.com/praveennkarthi)
  
