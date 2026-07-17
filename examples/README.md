# Examples

- `mongodb_basic.py` — self-hosted/Atlas MongoDB
- `dynamodb_basic.py` — AWS DynamoDB
- `mongo_compatible_flavors.py` — DocumentDB, Cosmos DB (Mongo API), FerretDB — same `backend="mongodb"`, swap `mongo_uri`

Each script is standalone: point the URI/table at a real (or local) instance and run
`uv run python examples/<name>.py`.
