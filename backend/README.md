# HelpingWheel backend

FastAPI handles sign-in, profiles, inventory, and deliveries. It saves shelter requests and their SQS publish records together and returns `202 Accepted`. The [worker](worker.py) matches jobs in the background.

Matching checks stock, ranks eligible stores by driving distance and AQI, then chooses the volunteer with the fewest active deliveries. Assignment reserves stock and saves the route. Completion deducts stock and removes the finished delivery from active queues. Shelters can retry unmatched requests after three minutes.

See [local startup](../README.md#run-locally-on-windows) and the [API overview](../frontend/README.md#backend-api).

## AWS queue and credentials

Use AWS DynamoDB, an SQS Standard queue, and a dead-letter queue. In [backend configuration](.env.example), unset `DYNAMODB_ENDPOINT_URL`. Set `AWS_REGION`, `DYNAMODB_TABLE`, and the main `SQS_QUEUE_URL` for both processes. Set `FRONTEND_ORIGINS` to the allowed browser origins.

Run the worker from the repository root.

```powershell
.\.venv\Scripts\python.exe -m backend.worker
```

Set `AIR_MODE=shared_cpcb` on both processes and `OPENAQ_API_KEY` on FastAPI. See the [hourly AQI flow](../route_planner/README.md#live-aqi).

## Deploy on ECS Fargate

Use the root Dockerfile for two services. FastAPI uses port `3001` and `/backend/health`. Override the worker command with `python -m backend.worker`. Route browser traffic to FastAPI through HTTPS and attach separate ECS task roles.

### IAM permissions

Scope permissions to the app’s tables and the main queue. DynamoDB transactions use permissions for the individual operations.

| Resource | FastAPI | Worker |
| --- | --- | --- |
| Main table | `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem`, `Query`, `ConditionCheckItem` | `GetItem`, `PutItem`, `UpdateItem`, `Query`, `Scan`, `ConditionCheckItem` |
| Collection stores | `GetItem`, `PutItem`, `Scan`, `ConditionCheckItem` | `Scan`, `ConditionCheckItem` |
| Inventory | `Query`, `PutItem`, `UpdateItem`, `DeleteItem` | `Query`, `ConditionCheckItem` |
| Deliveries | `GetItem`, `PutItem`, `UpdateItem` | `GetItem`, `PutItem` |
| SQS | `sqs:SendMessage` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility` |

AWS-based routing uses `geo-places:Geocode` and `geo-routes:CalculateRoutes` on the default providers. Legacy deliveries may require `Scan` on the main table until [migration](../database/README.md#migrate-an-existing-database).
