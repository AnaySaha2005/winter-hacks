# DynamoDB

The app uses a single denormalized table, `winter-hacks` by default. The primary key is `pk` and the sort key is `sk`. [store.py](store.py) contains the DynamoDB access code and [setup.py](setup.py) provisions the table.

## Items

| Partition key | Sort key | Contents |
| --- | --- | --- |
| `USER#<email>` | `PROFILE` | Email, Argon2id password hash, role, phone number, and role-specific profile fields |
| `USER#<coordinator email>` | `REQUEST#<id>` | Supplies, quantities, creation order, request status, and assigned delivery ID |
| `USER#<volunteer email>` | `DELIVERY#<id>` | Pickup, shelter name and address, supply list, order, and linked request keys |
| `SESSION#<token hash>` | `SESSION` | Email and expiration time |
| `RATE#<scope>#<identifier hash>` | Time window | Attempt count and expiration time |

The user record carries either personal volunteer fields or shelter facility fields. A delivery keeps a snapshot of the assigned supplies and destination. The frontend never receives password hashes or session tokens in JSON.

## Local development

From the repository root:

```powershell
Copy-Item backend/.env.example backend/.env
docker compose -f database/compose.yaml up -d
.\.venv\Scripts\python.exe -m database.setup
```

The default local endpoint is `http://localhost:8000` and the Compose service uses a named volume. Local credentials are placeholders. Expired sessions are rejected by the API even when expired entries remain in the local table.

## Use AWS DynamoDB

Remove `DYNAMODB_ENDPOINT_URL` from `backend/.env` and set `AWS_REGION` and `DYNAMODB_TABLE`. Configure AWS credentials through your deployment role or local AWS credential provider chain. Then run `python -m database.setup --cloud` deliberately to create the on-demand table and enable TTL on `expiresAt`. This can incur AWS charges.

The running API needs data-plane access to this table for GetItem, PutItem, UpdateItem, DeleteItem, Query, and the transactional condition checks and writes. Use separate, appropriately scoped provisioning permissions for table creation and TTL. The frontend's Amazon Location browser key cannot access DynamoDB.
