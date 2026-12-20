# HelpingWheel

HelpingWheel connects shelters that need winter supplies with collection stores that have stock and volunteers who can deliver it.

FastAPI accepts shelter requests. An SQS worker checks stock, compares routes using driving distance and AQI, and assigns the least-loaded eligible volunteer. All three dashboards share the saved route.

- [Frontend and API calls](frontend/README.md)
- [FastAPI, SQS worker, and ECS](backend/README.md)
- [DynamoDB tables and demo setup](database/README.md)
- [Kolkata route planner and hourly AQI](route_planner/README.md)

## Run locally on Windows

Use Python 3.12 and Node.js 22.11+. Run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Choose [DynamoDB Local](database/README.md#dynamodb-local) for a dashboard preview or [AWS DynamoDB and SQS](backend/README.md#aws-queue-and-credentials) for request matching.

Start FastAPI from the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3001 --reload
```

In a separate terminal, run the frontend.

```powershell
cd frontend
npm ci
npm start
```

Open [HelpingWheel](http://localhost:5173) or the [interactive API docs](http://127.0.0.1:3001/docs).

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q backend/tests route_planner/tests
npm --prefix frontend run build
```
