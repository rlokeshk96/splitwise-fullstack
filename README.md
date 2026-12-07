# Splitwise Full-Stack Backend (Django + PostgreSQL)

RESTful API backend for multi-user expense tracking, group balance management, double-entry ledger recording, and greedy heap debt simplification.

## Tech Stack
- **Framework:** Django & Django REST Framework (DRF)
- **Database:** PostgreSQL (Neon)
- **Core Engine:** Pure Python Strategy Pattern (`EqualSplit`, `ExactSplit`, `PercentSplit`) & Min/Max Heap Debt Simplifier

## API Endpoints
- `GET, POST /api/users/` — List or create users
- `GET, POST /api/groups/` — List or create expense groups
- `POST /api/groups/<group_id>/members/` — Add a member to a group
- `GET, POST /api/expenses/` — List or create expenses (`equal`, `exact`, `percent`)
- `DELETE /api/expenses/<expense_id>/` — Soft-delete an expense and reverse balances
- `POST /api/settle/` — Record a settlement with overpayment guards
- `GET /api/balances/` — Compute net balances and minimum-transaction simplified debts

## Local Setup (Windows PowerShell)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL="your_postgresql_connection_string"
python manage.py migrate
python manage.py runserver
