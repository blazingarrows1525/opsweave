"""Unit tests for Nezha (FSE 2023) converter helpers."""

from __future__ import annotations

import pandas as pd

from opsweave.ingestion.nezha.converter import (
    _parse_metric_time,
    pod_to_service,
    unwrap_log_message,
)


def test_pod_to_service_strips_replicaset_suffix() -> None:
    assert pod_to_service("frontend-579b9bff58-t2dbm") == "frontend"
    assert pod_to_service("ts-contacts-service-866bd68c97-xcqfx") == "ts-contacts-service"


def test_parse_metric_time_ignores_monotonic_suffix() -> None:
    s = pd.Series(["2022-08-22 03:51:19.607158889 +0000 UTC m=+0.113112869"])
    assert int(_parse_metric_time(s)[0]) == 1661140279


def test_unwrap_log_message_handles_double_json_and_springboot() -> None:
    ob = '{"log":"{\\"message\\":\\"ok\\",\\"severity\\":\\"error\\"}"}'
    lvl, msg = unwrap_log_message(ob)
    assert lvl == "error"
    assert msg == "error ok"

    tt = '{"log":"16:42:22.382 INFO  t.s.TravelServiceImpl#532 hello"}'
    lvl2, msg2 = unwrap_log_message(tt)
    assert lvl2 == "info"
    assert "TravelServiceImpl" in msg2
