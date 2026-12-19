# Winter Hacks

Winter Hacks connects shelters requesting winter supplies with volunteers who deliver them.

- [React frontend and API contract](frontend/README.md)
- [FastAPI backend](backend/README.md)
- [DynamoDB setup and table layout](database/README.md)

## Run locally on Windows

From the repository root, with Python 3.12, Node.js 22.11+, and Docker Desktop running:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3001
```

In another terminal:

```powershell
Set-Location frontend
npm install
npm start
```

Open [HelpingWheel](http://localhost:5173/signup) to create an account. Create a Volunteer account and a Shelter Coordinator account with different emails to see their dashboards. The coordinator can save the shelter details and create supply requests. Volunteers can view and complete existing deliveries.

## Demo accounts

`database.setup` creates these real local accounts on the first successful run against DynamoDB Local. All three use the password `WinterHacks-Demo`.

| Role | Email |
| --- | --- |
| Volunteer | `volunteer@example.com` |
| Shelter Coordinator | `shelter@example.com` |
| Collection Coordinator | `collection@example.com` |

All three demos share a sample shelter request and delivery. The Collection Coordinator demo also includes a store with stock. Re-running setup keeps changes and does not reset passwords or inventory. Use `python -m database.setup --no-demo` to skip seeding locally. The demo accounts are for localhost only. Email verification and password recovery are not implemented yet.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q backend/tests
Set-Location frontend
npm run build
```
