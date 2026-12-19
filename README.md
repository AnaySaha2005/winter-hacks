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

Open [myapp](http://localhost:5173/signup) to create an account. Create a Volunteer account and a Shelter Coordinator account with different emails to exercise the delivery workflow. The coordinator sets the shelter name and address in Profile, creates a supply request, and assigns it using the volunteer's email. The volunteer sees the assigned delivery after signing in.

The app no longer has built-in profiles. This initial version includes password sign-in and role checks. Email verification and password recovery are not implemented yet.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q backend/tests
Set-Location frontend
npm run build
```
