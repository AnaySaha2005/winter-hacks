# DynamoDB

The app uses a denormalized account and delivery table, `winter-hacks` by default. The primary key is `pk` and the sort key is `sk`. [store.py](store.py) contains the DynamoDB access code and [setup.py](setup.py) provisions the table.

## Items

| Partition key | Sort key | Contents |
| --- | --- | --- |
| `USER#<email>` | `PROFILE` | Email, Argon2id password hash, role, phone number, and role-specific profile fields |
| `USER#<coordinator email>` | `REQUEST#<id>` | Supplies, quantities, creation order, request status, optional sender collection ID, and any assigned volunteer account key and delivery ID |
| `COLLECTION#<collection ID>` | `REQUEST#<id>` | Queued request ID, shelter details, supplies, creation order, and road distance for new matches |
| `OUTBOX#SHELTER_REQUESTS` | `REQUEST#<id>` | Request ID and shelter account key awaiting publication to SQS |
| `COLLECTION#<collection ID>` | `QUEUE` | Revision that protects stock checks and edits against concurrent queue changes |
| `USER#<volunteer email>` | `DELIVERY#<id>` | Pickup, shelter name and address, supply list, order, and linked request keys |
| `SESSION#<token hash>` | `SESSION` | Email and expiration time |
| `RATE#<scope>#<identifier hash>` | Time window | Attempt count and expiration time |

The user record carries either personal volunteer fields or shelter facility fields. A delivery keeps a snapshot of the assigned supplies and destination. The frontend never receives password hashes or session tokens in JSON.

A shelter request starts as `pending` and has no collection queue entry or inventory reservation. Its SQS publish record is written in the same transaction. The worker sets the request to `open` and links its collection store when a match commits. Pending requests can also record that stock or a driving route was unavailable.

Linked requests and queue entries are created together after checking physical stock against all ongoing and upcoming reservations. Canceling removes the reservation. When the assigned volunteer completes the delivery, one transaction deducts physical stock, deletes the queue entry, and marks the saved request completed. The earliest remaining entry becomes current. Reservations are derived from existing queue entries, including requests created before this inventory feature.

## Collection stores and inventory

| Table | Key | Fields |
| --- | --- | --- |
| `winter-hacks-collection-stores` | `collection_id` | Store name, street address, coordinator name, and owning coordinator email |
| `winter-hacks-inventory` | `collection_id` and `supply` | The current quantity of each supply at the collection store |

The account profile references its store with `collection_id`. The ID is generated once during signup or demo seeding. A DynamoDB transaction creates each store and coordinator account together. DynamoDB does not declare relational foreign keys. Inventory writes use a transactional condition check to verify that the referenced store still exists and belongs to the account. Setting a quantity to zero keeps the supply listed as out of stock.
## Local development

From the repository root:

```powershell
Copy-Item backend/.env.example backend/.env
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
```

Setup also seeds the three [demo accounts](../README.md#demo-accounts) on localhost unless you pass `--no-demo`. The default local endpoint is `http://localhost:8000` and the Compose service uses a named volume. Local credentials are placeholders. Expired sessions are rejected by the API even when expired entries remain in the local table.

## Use AWS DynamoDB

Remove `DYNAMODB_ENDPOINT_URL` from `backend/.env` and set `AWS_REGION` and `DYNAMODB_TABLE`. Configure AWS credentials through your deployment role or local AWS credential provider chain. Then run `python -m database.setup --cloud` deliberately to create the on-demand table and enable TTL on `expiresAt`. This can incur AWS charges.

The running API needs data-plane access to these tables for GetItem, PutItem, UpdateItem, DeleteItem, Query, Scan on the collection-store table, and the transactional condition checks and writes. Use separate, appropriately scoped provisioning permissions for table creation and TTL. The frontend's Amazon Location browser key cannot access DynamoDB.

## Reset an AWS development database for a local demo

The reset replaces all records in the three configured project tables in one transaction. It uses the AWS identity from your credentials profile and requires `dynamodb:Scan` in addition to the app's read and write permissions on those tables. Stop application writes before the reset. The command defaults to a dry run.

```powershell
& "D:\Winter-Hacks-Dev\venv\Scripts\python.exe" -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID
& "D:\Winter-Hacks-Dev\venv\Scripts\python.exe" -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID --apply winter-hacks
```

The reset creates one account per role with password `123`. These credentials are for a private localhost demo. After a successful reset, set `ENABLE_LOCAL_CLOUD_DEMO=true` in your local `backend/.env` and run FastAPI on `127.0.0.1`. Leave the setting off in deployments. The local Docker database is unaffected.
