import logging

import mekuteriya_backend.main  # noqa: F401  (adds the log filter)


def test_request_logs_leave_out_the_position() -> None:
    # The same log line uvicorn writes for every request.
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("203.0.113.5:4000", "GET", "/churches/nearby?lat=9.012&lng=38.765", "1.1", 200),
        None,
    )

    assert logging.getLogger("uvicorn.access").filter(record)

    assert record.getMessage() == '203.0.113.5:4000 - "GET /churches/nearby HTTP/1.1" 200'
