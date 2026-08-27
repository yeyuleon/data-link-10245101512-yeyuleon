from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from m2_protocol import write_csv


BATCH_TIME = 1710000120
ALERT_HEADER = ["alert_time", "target_id", "alert_type", "severity", "field", "description"]
QUALITY_HEADER = [
    "target_id",
    "timestamp",
    "position_valid",
    "delayed",
    "duplicate_detected",
    "heading_valid",
    "message_valid",
    "anomaly_level",
    "display_status",
]


def _record_time(record: dict[str, Any]) -> Any:
    value = record.get("timestamp")
    if value is None:
        value = record.get("latest_time")
    return value


def _make_alert(record: dict[str, Any], alert_type: str, severity: str, field: str, description: str) -> dict[str, Any]:
    return {
        "alert_time": BATCH_TIME,
        "target_id": record.get("target_id"),
        "alert_type": alert_type,
        "severity": severity,
        "field": field,
        "description": description,
        "_record_key": (record.get("target_id"), _record_time(record)),
    }



def check_record(record: dict[str, Any], batch_time: int = BATCH_TIME) -> list[dict[str, Any]]:
    """检查位置缺失、时间延迟和航向越界。"""
    alerts: list[dict[str, Any]] = []
    lat = record.get("lat")
    lon = record.get("lon")
    if lat is None or lon is None:
        missing = "lat" if lat is None else "lon"
        alerts.append(
            _make_alert(
                record,
                "POSITION_MISSING",
                "HIGH",
                missing,
                f"位置字段缺失：{missing} 为空（缺失不以0代替）",
            )
        )

    record_time = _record_time(record)
    if record_time is not None:
        try:
            delay = int(batch_time) - int(record_time)
            if delay > 60:
                alerts.append(
                    _make_alert(
                        record,
                        "DATA_DELAYED",
                        "MEDIUM",
                        "timestamp",
                        f"数据延迟 {delay} 秒，超过 60 秒阈值（batch_time={batch_time}）",
                    )
                )
        except (TypeError, ValueError):
            alerts.append(
                _make_alert(
                    record,
                    "DATA_DELAYED",
                    "MEDIUM",
                    "timestamp",
                    "时间戳无法解析，无法计算延迟",
                )
            )

    heading = record.get("heading")
    if heading is not None:
        try:
            heading_value = float(heading)
            if heading_value < 0.0 or heading_value >= 360.0:
                alerts.append(
                    _make_alert(
                        record,
                        "HEADING_OUT_OF_RANGE",
                        "MEDIUM",
                        "heading",
                        f"航向越界：heading={heading_value}，要求 0<=heading<360",
                    )
                )
        except (TypeError, ValueError):
            alerts.append(
                _make_alert(
                    record,
                    "HEADING_OUT_OF_RANGE",
                    "MEDIUM",
                    "heading",
                    f"航向无法解析：{heading}",
                )
            )

    if record.get("message_valid") is False:
        alerts.append(
            _make_alert(
                record,
                "FRAME_VALIDATION_ERROR",
                "MEDIUM",
                "message_valid",
                "帧未通过接收校验（选做规则，不替代四类必做规则）",
            )
        )
    return alerts


def check_duplicates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """使用target_id+timestamp联合键检查重复。"""
    alerts: list[dict[str, Any]] = []
    keys: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for record in records:
        key = (record.get("target_id"), _record_time(record))
        keys.setdefault(key, []).append(record)
    for key, group in keys.items():
        if len(group) > 1:
            for record in group:
                alerts.append(
                    _make_alert(
                        record,
                        "DUPLICATE_RECORD",
                        "MEDIUM",
                        "target_id+timestamp",
                        f"联合键 {key[0]}/{key[1]} 出现 {len(group)} 条重复记录",
                    )
                )
    return alerts


def build_quality_situation(records: list[dict[str, Any]], alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按HIGH > MEDIUM > NONE合成质量态势。"""
    rows: list[dict[str, Any]] = []
    for record in records:
        key = (record.get("target_id"), _record_time(record))
        record_alerts = [alert for alert in alerts if alert.get("_record_key") == key]
        lat = record.get("lat")
        lon = record.get("lon")
        position_valid = lat is not None and lon is not None
        delayed = any(alert["alert_type"] == "DATA_DELAYED" for alert in record_alerts)
        duplicate = any(alert["alert_type"] == "DUPLICATE_RECORD" for alert in record_alerts)
        heading = record.get("heading")
        try:
            heading_valid = heading is None or (0.0 <= float(heading) < 360.0)
        except (TypeError, ValueError):
            heading_valid = False
        has_high = any(alert["severity"] == "HIGH" for alert in record_alerts)
        has_medium = any(alert["severity"] == "MEDIUM" for alert in record_alerts)
        anomaly_level = "HIGH" if has_high else "MEDIUM" if has_medium else "NONE"
        display_status = "ERROR" if has_high else "WARNING" if has_medium else "NORMAL"
        rows.append(
            {
                "target_id": record.get("target_id"),
                "timestamp": _record_time(record),
                "position_valid": position_valid,
                "delayed": delayed,
                "duplicate_detected": duplicate,
                "heading_valid": heading_valid,
                "message_valid": record.get("message_valid"),
                "anomaly_level": anomaly_level,
                "display_status": display_status,
            }
        )
    return rows


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _normalize_record(row: dict[str, str]) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    text_keys = {"target_id"}
    for key, value in row.items():
        if value is None:
            normalized[key] = None
            continue
        text = str(value).strip()
        if text == "":
            normalized[key] = None
        elif text in ("True", "False"):
            normalized[key] = text == "True"
        elif key in text_keys:
            normalized[key] = text
        else:
            try:
                if "." in text or "e" in text.lower():
                    normalized[key] = float(text)
                else:
                    normalized[key] = int(text)
            except ValueError:
                normalized[key] = text
    return normalized


def run_quality_pipeline(student_root: Path, output_root: Path) -> dict[str, int]:
    """执行 M5：读取混合数据与固定规则，输出告警日志和质量态势。"""
    output_root.mkdir(parents=True, exist_ok=True)
    rules = _read_csv_rows(student_root / "data" / "m5" / "anomaly_rules.csv")
    raw_rows = _read_csv_rows(student_root / "data" / "m5" / "anomaly_cases.csv")
    records = [_normalize_record(row) for row in raw_rows]

    alerts: list[dict[str, Any]] = []
    for record in records:
        alerts.extend(check_record(record))
    alerts.extend(check_duplicates(records))

    alert_rows = [
        {key: str(alert[key]) for key in ALERT_HEADER}
        for alert in alerts
    ]
    write_csv(output_root / "alert_log.csv", ALERT_HEADER, alert_rows)

    situation = build_quality_situation(records, alerts)
    situation_rows = [
        {key: str(row[key]) for key in QUALITY_HEADER}
        for row in situation
    ]
    write_csv(output_root / "quality_situation.csv", QUALITY_HEADER, situation_rows)

    counts: dict[str, int] = {}
    for alert in alerts:
        counts[alert["alert_type"]] = counts.get(alert["alert_type"], 0) + 1
    return {
        "rules_loaded": len(rules),
        "records_checked": len(records),
        "alerts_total": len(alerts),
        "high": sum(1 for alert in alerts if alert["severity"] == "HIGH"),
        "medium": sum(1 for alert in alerts if alert["severity"] == "MEDIUM"),
        "by_type": counts,
    }


def main() -> int:
    student_root = Path(__file__).resolve().parents[1]
    output_root = student_root / "output"
    summary = run_quality_pipeline(student_root, output_root)
    print(f"M5 完成：{summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
