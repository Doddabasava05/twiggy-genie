from __future__ import annotations

import httpx

from scripts.run_one_live_smoke import sanitized_error_body


def test_smoke_diagnostic_keeps_detail_and_redacts_credentials() -> None:
    response = httpx.Response(
        503,
        json={
            "detail": "Gemini failed; Authorization: Bearer abc.def.ghi; api_key=AIza123456789012345678901234567890",
            "debug_payload": "do not include this field",
        },
    )

    diagnostic = sanitized_error_body(response)

    assert "detail" in diagnostic
    assert "Gemini failed" in diagnostic["detail"]
    assert "abc.def.ghi" not in diagnostic["detail"]
    assert "AIza123456789012345678901234567890" not in diagnostic["detail"]
    assert "debug_payload" not in diagnostic


def test_smoke_diagnostic_bounds_and_redacts_plain_text_body() -> None:
    response = httpx.Response(502, content=b"Bearer abc.def.ghi; password=hunter2")

    diagnostic = sanitized_error_body(response)

    assert "abc.def.ghi" not in diagnostic["body"]
    assert "hunter2" not in diagnostic["body"]
