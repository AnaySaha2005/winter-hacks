# HelpingWheel

HelpingWheel connects shelters that need winter supplies with collection sites that have stock and volunteers who deliver it. The app was built in the Winter Hacks repository.

| Component | What it does |
| --- | --- |
| React, TypeScript, and Vite | Mobile-friendly dashboards for shelter coordinators, collection coordinators, and volunteers |
| FastAPI | Sign-in, profiles, inventory, request submission, and delivery updates |
| Amazon SQS and Python worker | Process matching jobs in the background |
| DynamoDB | Store accounts, sessions, requests, delivery queues, and inventory |
| Amazon Location Service | Compare driving distances and display volunteer routes |

See the [frontend and API contract](frontend/README.md), [backend and worker](backend/README.md), or [database schema and provisioning](database/README.md).

## Delivery flow

```mermaid
flowchart LR
    Shelter["Shelter submits a request"] --> API["FastAPI saves it as Pending"]
    API --> SQS["SQS matching job"]
    SQS --> Worker["Worker checks store stock and road distance"]
    Worker -->|Match found| Assigned["Reserve stock and assign a volunteer"]
    Worker -->|No match| Pending["Keep the request Pending"]
    Pending -->|Retry after 3 minutes| API
    Assigned --> Volunteer["Volunteer completes the delivery"]
    Volunteer --> Complete["Update stock, remove the queue entry, and save completion"]
```

The volunteer's completion removes the delivery from the shelter's active list on the next dashboard refresh and keeps it in the shelter's saved history. Dashboards poll every 30 seconds. The shelter can retry the same pending request three minutes after submitting it or after the last retry.

## Run locally on Windows

Use Python 3.12 and Node.js 22.11+. Run the setup commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

### Preview the dashboards with DynamoDB Local

Start Docker Desktop. In `backend/.env`, set `DYNAMODB_ENDPOINT_URL=http://localhost:8000` and leave `SQS_QUEUE_URL` empty. Run these commands to start DynamoDB and seed the sample accounts.

```powershell
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
```

This mode supports account, inventory, and sample delivery workflows. Submitting a new request for automatic matching requires the AWS queue and worker below.

### Run new requests against AWS

Use the [AWS DynamoDB tables](database/README.md#use-aws-dynamodb) and an [SQS Standard queue](backend/README.md#aws-queue-and-credentials) in `us-east-1`. Remove `DYNAMODB_ENDPOINT_URL` from `backend/.env` and set `SQS_QUEUE_URL` to the main queue's URL. Both processes must use the same AWS region, DynamoDB base table, and queue. Use a configured AWS profile or another credential provider with the [required permissions](backend/README.md#iam-permissions).

Start the worker in a separate PowerShell window from the repository root.

```powershell
.\.venv\Scripts\python.exe -m backend.worker
```

### Start FastAPI and the frontend

Start FastAPI from the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3001 --reload
```

Run the frontend in another PowerShell window.

```powershell
Set-Location frontend
npm ci
npm start
```

Open [HelpingWheel](http://localhost:5173). Vite forwards `/backend/*` to FastAPI. [API health](http://127.0.0.1:3001/backend/health) and [OpenAPI docs](http://127.0.0.1:3001/docs) are available locally. For the browser map, follow the [Amazon Location setup](frontend/README.md#enable-the-amazon-location-map).

## Demo accounts

DynamoDB Local seeds the [sample Kolkata locations](route_planner/README.md) and uses the password `WinterHacks-Demo`. The accounts share a sample shelter request and delivery, and the collection site starts with stock.

| Role | Email | Demo location |
| --- | --- | --- |
| Volunteer | volunteer@example.com | Sample delivery from Fairlawn Hotel to Dhakuria Public Library |
| Shelter Coordinator | shelter@example.com | Dhakuria Public Library |
| Shelter Coordinator | shelter2@example.com | Holy child school |
| Shelter Coordinator | shelter3@example.com | Patha Bhavan Higher Secondary School |
| Collection Coordinator | collection@example.com | Fairlawn Hotel |
| Collection Coordinator | collection2@example.com | Ahuja Museum for Arts |

Re-running setup preserves changes. Use `python -m database.setup --no-demo` to skip seeding a new local database. A separate [AWS development demo](database/README.md#reset-an-aws-development-database-for-a-local-demo) is also available. Demo sign-ins are limited to localhost.

## Deploy on AWS

- **Frontend** builds to `frontend/dist`. Serve it from private S3 behind CloudFront and route `/backend/*` to FastAPI through a load balancer under the same HTTPS origin. See [frontend deployment](frontend/README.md#deployment).
- **FastAPI and the worker** can run as separate ECS Fargate services from one Docker image. The worker polls SQS and needs no public URL. See [ECS configuration](backend/README.md#deploy-on-ecs-fargate).
- **DynamoDB and SQS** hold application state and queued jobs. Dashboard data changes show up through the API without rebuilding the frontend.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q backend/tests route_planner/tests
Set-Location frontend
npm run build
```

See the [route planner](route_planner/README.md) for Kolkata routing, sample data, and the standalone map.
