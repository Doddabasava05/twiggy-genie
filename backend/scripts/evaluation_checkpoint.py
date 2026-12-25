"""Atomic, append-only evaluation history and strict replay selection."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

LEGACY_RATE_LIMIT = 'Agent endpoint HTTP 503: {"message": "Genie is busy due to a rate limit. Please try again shortly."}'


def retryable(row):
    return (row["evaluation_status"] == "incomplete"
            and row.get("task_success") is None
            and not row.get("assertion_failures") and not row.get("constraint_violations")
            and (row.get("error_code") == "rate_limit" or
                 ("error_code" not in row and row.get("failure_reason") == LEGACY_RATE_LIMIT)))


def load_history(source, intents, digest, model):
    raw = source.read_bytes()
    report = json.loads(raw)
    if (report["mode"] != "live_gemini" or report["model"] != model
            or report["dataset_sha256"] != digest or report["backend_environment"] != {
                "environment": "evaluation", "database_backend": "sqlite",
                "database_name": "twiggy-evaluation.sqlite3", "isolated": True}):
        raise ValueError("Resume requires matching isolated live dataset and model")
    by_id = {i["id"]: i for i in intents}
    rows = {}
    for row in report["results"]:
        key = row["intent_id"]
        if type(key) is not int or key not in by_id or key in rows:
            raise ValueError("Invalid or duplicate intent ID")
        if row["profile"] != by_id[key]["profile"] or row["source_expect"] != by_id[key]["expect"]:
            raise ValueError("Source profile or assertions changed")
        rows[key] = row
    pending = report.get("pending_ids", [])
    if (len(set(pending)) != len(pending) or not set(pending) <= by_id.keys()
            or rows.keys() | set(pending) != by_id.keys()):
        raise ValueError("Missing or invalid checkpoint IDs")
    # A checkpoint continues the previous pass. A finished report starts a new retry pass.
    remaining = set(pending) if pending else {k for k, row in rows.items() if retryable(row)}
    if any(k in rows and not retryable(rows[k]) for k in remaining):
        raise ValueError("Checkpoint would replay a protected intent")
    return rows, remaining, hashlib.sha256(raw).hexdigest()


def write_checkpoint(path: Path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def attempt_summary(rows):
    previous = [old for row in rows for old in row.get("previous_attempts", [])]
    attempts = previous + rows
    def total(field):
        values = [r[field] for r in attempts if r.get(field) is not None]
        return sum(values) if values else None
    return {
        "original_attempts": sum(r.get("attempted", True) for r in rows),
        "intent_retry_attempts": len(previous),
        "provider_retries": total("retries"),
        "provider_requests": total("requests"),
        "provider_rate_limits": total("rate_limits"),
        "rate_limit_wait_seconds": total("wait_seconds"),
        "provider_metrics_available_attempts": sum(r.get("requests") is not None for r in attempts),
        "cumulative_estimated_cost_usd": total("estimated_cost_usd"),
        "cost_available_attempts": sum(r.get("estimated_cost_usd") is not None for r in attempts),
        "cumulative_tool_calls": total("tool_calls"),
    }
