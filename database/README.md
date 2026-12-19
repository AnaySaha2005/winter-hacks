# HelpingWheel database

HelpingWheel uses three DynamoDB tables. `DYNAMODB_TABLE` sets the base name. The examples use `winter-hacks`. [store.py](store.py) implements the data access layer and [setup.py](setup.py) provisions the tables.

| Table | Primary key | Data |
| --- | --- | --- |
| `winter-hacks` | `pk` and `sk` | Accounts, sessions, shelter requests, volunteer deliveries, collection queues, and SQS publish records |
| `winter-hacks-collection-stores` | `collection_id` | Collection site name, address, coordinator name, and owning email |
| `winter-hacks-inventory` | `collection_id` and `supply` | Physical stock quantity by supply |

A collection coordinator profile references its store by `collection_id`. Signup creates the profile and store in one transaction. The ID remains stable when the site name or address changes.

## Main table records

| Partition key | Sort key | Data |
| --- | --- | --- |
| `USER#<email>` | `PROFILE` | Email, password hash, role, contact information, and role-specific profile fields |
| `USER#<shelter email>` | `REQUEST#<id>` | Items, status, shelter snapshot, timestamps, matching reason, retry attempt, and any selected store and volunteer delivery IDs |
| `USER#<volunteer email>` | `DELIVERY#<id>` | Pickup, shelter, supplies, driving distance in kilometers, status, and linked shelter request key |
| `COLLECTION#<collection ID>` | `REQUEST#<id>` | Active store queue entry with shelter snapshot, supplies, order, and road distance in meters for newer matches |
| `COLLECTION#<collection ID>` | `QUEUE` | Revision used to detect changes during stock and queue updates |
| `OUTBOX#SHELTER_REQUESTS` | `REQUEST#<id>` or `REQUEST#<id>#<attempt>` | Request ID, shelter account key, and attempt waiting to be published to SQS |
| `SESSION#<token hash>` | `SESSION` | Account email and expiry |
| `RATE#<scope>#<identifier hash>` | Time window | Authentication attempt count and expiry |
| `SYSTEM#DEMO` | `SEED#COLLECTION` | Demo seed marker |

On AWS, DynamoDB TTL uses `expiresAt` on the main table. The API also checks session expiry directly.

## Requests and stock

- **Pending** requests begin with a publish record and reserve no stock. A manual retry after three minutes writes a fresh publish record and increases the attempt number. The worker ignores older attempts.
- **Assigned** requests are linked to one collection site and one volunteer delivery. The worker checks that the store can cover all supplies and writes all three records in one transaction. Older records may still carry the legacy `open` status.
- **Available stock** is `max(0, physical stock − reserved stock)`. Reservations are the quantities in the current and upcoming collection deliveries. Inventory edits preserve those reservations. A stock quantity of zero keeps the item listed.
- **Completed** means the assigned volunteer finished the delivery. The transaction deducts physical stock, removes the store queue entry, and updates both the shelter and volunteer records. The earliest remaining delivery becomes current. The shelter's active list excludes completed records.
- A shelter can delete its pending, legacy open, or completed requests. Removing a queued legacy open request releases its reservation. Assigned requests stay in the delivery queue until completion.

## DynamoDB Local

Use the [local Windows setup](../README.md#run-locally-on-windows) and start Docker Desktop. Set `DYNAMODB_ENDPOINT_URL=http://localhost:8000` in `backend/.env`, and run the commands from the repository root.

```powershell
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
```

The container uses a named volume. Bootstrap creates the three tables and [demo records](../README.md#demo-accounts) the first time. Use `--no-demo` to provision a new local database without the demo accounts. This mode supports trying existing dashboards and deliveries. The new-request matching flow uses the AWS SQS queue and worker.

## Use AWS DynamoDB

Leave `DYNAMODB_ENDPOINT_URL` unset and configure `AWS_REGION`, `DYNAMODB_TABLE`, and AWS credentials. If the tables already exist, both FastAPI and the worker can use them directly.

Use a provisioning identity to create new on-demand tables and enable TTL on the main table.

```powershell
.\.venv\Scripts\python.exe -m database.setup --cloud
```

The `--cloud` command creates tables and does not seed demo accounts. Runtime roles use the scoped permissions in the [backend guide](../backend/README.md#iam-permissions).

## Reset an AWS development database for a local demo

**Applying this reset replaces every record in the three configured AWS tables.** Use it only on a dedicated demo database. Stop FastAPI and the worker first. The command verifies the AWS account and defaults to a dry run.

```powershell
.\.venv\Scripts\python.exe -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID
.\.venv\Scripts\python.exe -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID --apply YOUR_BASE_TABLE_NAME
```

The reset checks the table schema and verifies the results after writing. It seeds the same [Kolkata demo accounts](../README.md#demo-accounts) with the private demo password `123`. Set `ENABLE_LOCAL_CLOUD_DEMO=true` and run FastAPI on `127.0.0.1` to use those accounts. Keep that flag off for public deployments. The reset affects DynamoDB records. SQS messages already present still follow the queue's own retention and retry rules.
