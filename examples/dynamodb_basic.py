"""DynamoDB backend.

Create the table first (partition key `pk` (S), sort key `sk` (S)):
    aws dynamodb create-table --table-name agent_logs_demo \\
        --attribute-definitions AttributeName=pk,AttributeType=S AttributeName=sk,AttributeType=S \\
        --key-schema AttributeName=pk,KeyType=HASH AttributeName=sk,KeyType=RANGE \\
        --billing-mode PAY_PER_REQUEST
"""

import nosql_trace as nt


def main() -> None:
    nt.configure(
        backend="dynamodb",
        dynamo_table_name="agent_logs_demo",
        dynamo_region="us-east-1",
    )

    with nt.span("answer_question", question="what's the weather in sf?"):
        nt.log_event(nt.EventKind.LLM_CALL, "openai.chat", input={"prompt": "sf weather"})
        nt.log_event(nt.EventKind.TOOL_CALL, "weather_api", output={"temp_f": 61})

    nt.flush()


if __name__ == "__main__":
    main()
