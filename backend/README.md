# HelpingWheel backend

FastAPI serves `/backend/*` and runs the SQS publisher in its application lifecycle. The matching worker is a separate Python process. See the [API contract](../frontend/README.md#backend-api) for request and response shapes and the [root README](../README.md#run-locally-on-windows) for startup commands.

| Source | Responsibility |
| --- | --- |
| [main.py](main.py) and [auth.py](auth.py) | App startup, HTTP errors, CORS, authentication, and sessions |
| [dashboard.py](dashboard.py) | Shelter requests, profiles, volunteer delivery details, routes, and completion |
| [collection.py](collection.py) | Collection profiles, inventory, and delivery queues |
| [request_queue.py](request_queue.py) | DynamoDB publish records, retry cooldown, and SQS publication |
| [worker.py](worker.py), [matching.py](matching.py), and [assignments.py](assignments.py) | Consume SQS jobs, match eligible stores, and assign volunteers |
| [routing.py](routing.py) and [road_distance.py](road_distance.py) | Ordered route points and driving distance from Amazon Location |

## Authentication and access

All three roles sign in with an email address and password. FastAPI hashes passwords with Argon2id and stores session-token hashes in DynamoDB. The browser gets an HTTP-only session cookie. Sessions expire after eight hours and logout revokes the session.

The backend resolves role and ownership from the verified session for every protected operation. Signup and sign-in are rate limited. Writes require an allowed `Origin`, and HTTPS frontend origins enable Secure cookies. Use the same HTTPS origin for the frontend and `/backend`. Email verification and password recovery are outside the current implementation.

## Delivery lifecycle

1. A shelter coordinator saves the shelter's name and address, then submits positive whole-number quantities. FastAPI returns HTTP 202 after creating a `pending` request and its SQS publish record in one DynamoDB transaction.
2. The publisher sends the request ID, shelter account key, and retry attempt to SQS. It deletes the publish record after SQS accepts the message. A failed publish stays in the database for the next publisher pass.
3. The worker checks each store against the whole request, using physical stock minus existing reservations. In shared CPCB mode, the planner minimizes total driving distance weighted by the estimated CPCB AQI along the route. The worker ranks eligible stores by that same combined route score and chooses the eligible volunteer with the fewest pending deliveries. If two stores have the same score, the shorter route wins. Demo accounts match within the demo cohort. The linked request, store queue entry, volunteer delivery, and inventory reservation commit together. A stock or queue conflict causes a fresh lookup.
4. A request stays pending if stock, a driving route, or an eligible volunteer is unavailable. The worker records the reason and acknowledges the message. The shelter can retry the same request three minutes after submission or its last retry. The API enforces the cooldown and returns HTTP 429 with `Retry-After` when it is too early.
5. The worker ignores stale retry attempts and jobs for already matched or deleted requests. A processing error leaves the SQS message for redelivery and eventual dead-letter handling.
6. Only the assigned volunteer can mark their current delivery completed. One transaction marks both the volunteer delivery and shelter request completed, removes the collection queue entry, and deducts physical stock. The shelter's active list excludes completed requests. The saved request remains visible as completed.

The [route planner](../route_planner/README.md) provides the mapped route and checkpoints. The route-points endpoint returns the pickup, optional waypoints, and shelter in travel order. The waypoint generator in [routing.py](routing.py) currently returns an empty array. Both the worker's distance calculation and the volunteer map can use intermediate points when the generator is implemented.

## Configuration

Use [backend/.env.example](.env.example) as the local template. Restart FastAPI and the worker after changing their configuration.

| Variable | Value |
| --- | --- |
| `AWS_REGION` | AWS region. The project uses `us-east-1`. |
| `DYNAMODB_TABLE` | Base table name. The companion table names derive from it. The default is `winter-hacks`. |
| `DYNAMODB_ENDPOINT_URL` | `http://localhost:8000` for DynamoDB Local. Leave unset for AWS DynamoDB. |
| `FRONTEND_ORIGINS` | Comma-separated allowed origins. For local Vite use `http://localhost:5173`. For deployment use the public HTTPS origin. |
| `SQS_QUEUE_URL` | Full URL of the main Standard queue in `AWS_REGION`. Required to submit or retry requests and to run the worker. |
| `ENABLE_LOCAL_CLOUD_DEMO` | Set to `true` only for a private localhost demo with demo rows in AWS DynamoDB. Keep `false` for deployment. |

### AWS queue and credentials

Use `winter-hacks-shelter-requests` as the main **Standard** queue in `us-east-1` and `winter-hacks-shelter-requests-dlq` as its Standard dead-letter queue. A starting configuration is a 120-second visibility timeout, 20-second long polling, and a redrive policy with five receives on the main queue. The worker polls with those visibility and wait values and extends visibility during processing.

Provide the **main queue URL** as `SQS_QUEUE_URL`. Scope IAM policies to the **main queue ARN**. Locally, use an AWS SDK credential provider or set `AWS_PROFILE` to a configured CLI profile in the terminal running each process. If Python reports a missing dependency for the AWS CLI login provider, install `botocore[crt]` in the project virtual environment. ECS uses task roles for credentials.

## Deploy on ECS Fargate

The [Dockerfile](../Dockerfile) builds one image for both services. Build from the repository root and publish the image to Amazon ECR. The build excludes local environment files.

| Service | Container command | Network |
| --- | --- | --- |
| FastAPI | Default image command | Port `3001`, health check `GET /backend/health` |
| Matching worker | `["python", "-m", "backend.worker"]` | Outbound access to SQS, DynamoDB, and Amazon Location |

Run the services as separate Fargate tasks and set their runtime environment variables. Route browser traffic to FastAPI through a load balancer. Give the worker access to its AWS services. The ECS task execution role handles ECR image pulls and CloudWatch logs. Each task role provides application permissions.

### IAM permissions

Scope actions to the named tables and queue in the deployment account. The listed DynamoDB actions include the individual operations used by transactions.

| Resource | FastAPI task role | Worker task role |
| --- | --- | --- |
| Main DynamoDB table | `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem`, `Query`, `ConditionCheckItem` | `GetItem`, `PutItem`, `UpdateItem`, `Query`, `Scan`, `ConditionCheckItem` |
| Collection stores table | `GetItem`, `PutItem`, `Scan`, `ConditionCheckItem` | `Scan`, `ConditionCheckItem` |
| Inventory table | `Query`, `PutItem`, `UpdateItem`, `DeleteItem` | `Query`, `ConditionCheckItem` |
| Main SQS queue | `sqs:SendMessage` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility` |
| Amazon Location Places | | `geo-places:Geocode` on `arn:aws:geo-places:us-east-1::provider/default` |
| Amazon Location Routes | | `geo-routes:CalculateRoutes` on `arn:aws:geo-routes:us-east-1::provider/default` |

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Add request returns “Delivery matching is unavailable” | Confirm `SQS_QUEUE_URL` is set on the running API process, then restart it. |
| Request stays “Finding a collection store” | Check the API publisher logs, SQS and dead-letter queue, worker logs, and whether both processes target the same database and queue. |
| Request stays “Waiting for stock” or “Waiting for a volunteer” | Check available stock and volunteer accounts. Use Retry once the cooldown ends to run matching again. |

From the repository root, install [development requirements](requirements-dev.txt) and run `python -m pytest -q backend/tests route_planner/tests`. The tests use simulated AWS services.
