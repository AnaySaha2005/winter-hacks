# HelpingWheel database

`DYNAMODB_TABLE` sets the table prefix. The default is `winter-hacks`.

| Table | Keys | Data |
| --- | --- | --- |
| `winter-hacks` | `pk`, `sk` | Accounts, sessions, shelter requests, delivery references, store queues, SQS publish records, and the latest AQI snapshot |
| `winter-hacks-collection-stores` | `collection_id` | Store name, address, and coordinator |
| `winter-hacks-inventory` | `collection_id`, `supply` | Physical quantity per supply. Active deliveries reserve part of this stock. |
| `winter-hacks-deliveries` | `request_id` | Assigned volunteer, pickup and destination, supplies, status, and saved route |

## DynamoDB Local

Set `DYNAMODB_ENDPOINT_URL=http://localhost:8000` and leave `SQS_QUEUE_URL` empty in `backend/.env`. With Docker running, use these commands from the repository root.

```powershell
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
```

Try `volunteer@example.com`, `shelter@example.com`, or `collection@example.com` with password `WinterHacks-Demo`. Add `--no-demo` to skip local seeding.

## Use AWS DynamoDB

Unset `DYNAMODB_ENDPOINT_URL`. With an authorized AWS identity, provision the tables using `python -m database.setup --cloud`. See [runtime permissions](../backend/README.md#iam-permissions).

## Migrate an existing database

After provisioning the delivery table and updating both services, run `python -m database.migrate_deliveries`. Existing routes move with their deliveries.

## Reset an AWS development database for a local demo

**The apply command replaces every record in the four configured AWS tables.** Stop API and worker writes first.

```powershell
python -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID
python -m database.reset_cloud_demo --account-id YOUR_AWS_ACCOUNT_ID --apply YOUR_BASE_TABLE_NAME
```

The first command is a dry run. Cloud demo accounts use `volunteer1@example.com` through `volunteer3@example.com`, with the same numbering for `shelter` and `collection`. The demo password is `123`. Seeded routes use fresh OpenAQ readings. Set `ENABLE_LOCAL_CLOUD_DEMO=true` only for private localhost sign-in.
