"""Project measured recommendation results onto the durable, user-facing status."""
from collections import Counter


def failure_code(raw, *, json_ok=False, schema_ok=False):
    error = (raw or {}).get("error")
    finish = (raw or {}).get("finish")
    if error in {"runtime_unavailable", "context_budget", "timeout"}:
        return error
    if error in {"URLError", "ConnectionRefusedError", "ConnectionResetError", "ConnectionAbortedError", "BrokenPipeError"}:
        return "connection"
    if isinstance(error, str) and error.startswith("HTTP "):
        return "http_error"
    if error:
        return "runtime_error"
    if finish == "length":
        return "truncated"
    if not json_ok:
        return "invalid_json"
    if not schema_ok:
        return "invalid_schema"
    return "incomplete"


def summarize(result):
    retrieval = result.get("retrieval", {})
    query = retrieval.get("query", {})
    validation = result["validation"]
    items = result["items"]
    status = result["status"]
    verified = Counter(i["evidence"]["origin"] for i in items
                       if i.get("evidence") and i.get("evidence_status") == "verified")
    error = None if status in {"ok", "rule_only"} else failure_code(
        result.get("raw"), json_ok=result.get("json_ok", False), schema_ok=result.get("schema_ok", False))
    return dict(status=status, failure=error, elapsed_s=result.get("elapsed_s"),
                query=dict(origin=query.get("origin"), terms=query.get("terms", []) if query.get("origin") == "llm" else [],
                           count=len(query.get("terms", [])), elapsed_s=query.get("elapsed_s")),
                retrieval=dict(status=retrieval.get("status"), count=len(retrieval.get("hits", []))),
                conditions=validation.get("conditions", []),
                exclusions=dict(Counter(entry["status"] for entry in validation.get("exclusions", [])
                                         if isinstance(entry.get("status"), str))),
                gemma_ids=[i["id"] for i in items if i.get("origin") == "llm"],
                basic_count=sum(i.get("origin") == "python_basic" for i in items),
                pending_count=len(result["pending"]),
                unknown_quantity=sum(i.get("quantity") is None for i in items),
                rejected_count=len(validation.get("rejected", [])), evidence=dict(verified))

