"""MongoDB backend: local/self-hosted or Atlas.

Run a Mongo container first, e.g.:
    docker run -d -p 27017:27017 mongo:7
"""

import nosql_trace as nt


def main() -> None:
    nt.configure(
        backend="mongodb",
        mongo_uri="mongodb://localhost:27017",
        db_name="agent_logs_demo",
        collection_name="events",
    )

    with nt.span("answer_question", question="what's the weather in sf?"):
        nt.log_event(nt.EventKind.LLM_CALL, "openai.chat", input={"prompt": "sf weather"})
        nt.log_event(nt.EventKind.TOOL_CALL, "weather_api", output={"temp_f": 61})

    nt.flush()


if __name__ == "__main__":
    main()
