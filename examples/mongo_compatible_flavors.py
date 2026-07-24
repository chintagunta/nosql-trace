"""Mongo-API-compatible backends: same backend='mongodb', just swap mongo_uri.

nosql-trace talks to any wire-protocol-compatible store via pymongo,
so DocumentDB, Cosmos DB (Mongo API), and FerretDB all just work.
"""

import nosql_trace as nt

# AWS DocumentDB
DOCUMENTDB_URI = (
    "mongodb://user:pass@my-cluster.cluster-xxxx.us-east-1.docdb.amazonaws.com:27017"
    "/?tls=true&tlsCAFile=global-bundle.pem&replicaSet=rs0&readPreference=secondaryPreferred"
)

# Azure Cosmos DB for MongoDB
COSMOSDB_URI = "mongodb://myaccount:key@myaccount.mongo.cosmos.azure.com:10255/?ssl=true&retrywrites=false"

# FerretDB (open-source Mongo API over Postgres), self-hosted
FERRETDB_URI = "mongodb://user:pass@localhost:27018/"


def main() -> None:
    nt.configure(
        backend="mongodb",
        mongo_uri=FERRETDB_URI,  # swap for DOCUMENTDB_URI / COSMOSDB_URI
        db_name="agent_logs_demo",
    )

    with nt.span("answer_question"):
        nt.log_event(nt.EventKind.AGENT_STEP, "plan")

    nt.flush()


if __name__ == "__main__":
    main()
