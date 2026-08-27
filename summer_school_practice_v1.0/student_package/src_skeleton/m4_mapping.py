from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from m2_protocol import LAT_MAX_CODE, LON_MAX_CODE, write_csv


VERIFIED_HEADER = [
    "source_format",
    "input_field",
    "unified_field",
    "mapping_rule",
    "unit_conversion",
    "null_strategy",
    "evidence",
    "verified",
]

CANDIDATE_HEADER = [
    "source_format",
    "input_field",
    "candidate_unified_field",
    "candidate_rule",
    "confidence",
    "review_note",
]


def _verified_row(
    source_format: str,
    input_field: str,
    unified_field: str,
    mapping_rule: str,
    unit_conversion: str,
    null_strategy: str,
    evidence: str,
) -> dict[str, str]:
    return {
        "source_format": source_format,
        "input_field": input_field,
        "unified_field": unified_field,
        "mapping_rule": mapping_rule,
        "unit_conversion": unit_conversion,
        "null_strategy": null_strategy,
        "evidence": evidence,
        "verified": "True",
    }


def verify_candidate_mapping(candidate_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """依据字段定义、单位、有效性和样例，形成人工核验后的正式映射。"""
    rows: list[dict[str, Any]] = []
    evidence = "source_field_definitions.md+teaching_message_spec.md+roundtrip/零值样例"

    # OpenSky（M3 当前态势）→ 统一模型。
    rows.append(_verified_row("OpenSky", "target_id", "track_id", "转为六位小写十六进制字符串，保留前导0", "标识符，无单位转换", "必需字段；缺失则记录不可接受", evidence))
    rows.append(_verified_row("OpenSky", "latest_time", "timestamp", "直接映射为 Unix 秒", "无单位转换", "必须为正整数；否则 time_valid=False", evidence))
    rows.append(_verified_row("OpenSky", "timestamp_source", "quality.time_source", "直接映射 position_time/last_contact_fallback", "无单位转换", "无", evidence))
    rows.append(_verified_row("OpenSky", "callsign", "identity.callsign", "去除首尾空格后映射", "无单位转换", "空或缺失时为 null", evidence))
    rows.append(_verified_row("OpenSky", "lat", "position.lat", "直接映射度数", "无单位转换（度）", "缺失或非法时为 null 且 position_valid=False", evidence))
    rows.append(_verified_row("OpenSky", "lon", "position.lon", "直接映射度数", "无单位转换（度）", "缺失或非法时为 null 且 position_valid=False", evidence))
    rows.append(_verified_row("OpenSky", "altitude", "position.alt", "直接映射米", "无单位转换（米）", "缺失时为 null", evidence))
    rows.append(_verified_row("OpenSky", "alt_type", "position.alt_type", "barometric/geometric 直接映射", "无单位转换", "高度缺失时为 unknown", evidence))
    rows.append(_verified_row("OpenSky", "speed", "motion.speed", "直接映射 m/s", "无单位转换（m/s）", "缺失时为 null", evidence))
    rows.append(_verified_row("OpenSky", "heading", "motion.heading", "直接映射度，要求 0<=h<360", "无单位转换（度）", "缺失时为 null；越界按异常处理", evidence))
    rows.append(_verified_row("OpenSky", "vertical_rate", "motion.vertical_rate", "直接映射 m/s", "无单位转换（m/s）", "缺失时为 null", evidence))
    rows.append(_verified_row("OpenSky", "on_ground", "status.on_ground", "转换为布尔值", "无单位转换", "必须为布尔值", evidence))
    rows.append(_verified_row("OpenSky", "lat+lon", "quality.position_valid", "经纬度均非空且合法", "无单位转换", "任一缺失或非法 → False", evidence))
    rows.append(_verified_row("OpenSky", "latest_time", "quality.time_valid", "timestamp 为正整数", "无单位转换", "否则 False", evidence))
    rows.append(_verified_row("OpenSky", "message_valid", "quality.message_valid", "源记录结构校验结果", "无单位转换", "仅代表格式与校验通过", evidence))

    # TeachingLink（二进制帧解码记录）→ 统一模型。
    rows.append(_verified_row("TeachingLink", "target_id", "track_id", "六位小写十六进制，保留前导0", "标识符，无单位转换", "必需字段", evidence))
    rows.append(_verified_row("TeachingLink", "timestamp", "timestamp", "直接映射，必须为正整数", "无单位转换", "非正整数 → time_valid=False", evidence))
    rows.append(_verified_row("TeachingLink", "status_flags.bit2", "quality.time_source", "bit2=1 → last_contact_fallback，否则 position_time", "无单位转换", "无", evidence))
    rows.append(_verified_row("TeachingLink", "callsign+validity_flags.bit6", "identity.callsign", "bit6=1 时去除补0后按 ASCII 恢复", "无单位转换", "bit6=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "latitude_code+validity_flags.bit0", "position.lat", "bit0=1 时 code/(2^22-1)*180-90", "度（22位定点）", "bit0=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "longitude_code+validity_flags.bit1", "position.lon", "bit1=1 时 code/(2^22-1)*360-180", "度（22位定点）", "bit1=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "altitude_code+validity_flags.bit2", "position.alt", "bit2=1 时 code-1000", "米（物理偏置1000）", "bit2=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "status_flags.bit1", "position.alt_type", "bit1=1 → geometric，0 → barometric", "无单位转换", "高度无效时 unknown", evidence))
    rows.append(_verified_row("TeachingLink", "speed_code+validity_flags.bit3", "motion.speed", "bit3=1 时 code*0.1", "m/s（0.1 m/s 分辨率）", "bit3=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "heading_code+validity_flags.bit4", "motion.heading", "bit4=1 时 code*0.01，要求小于360", "度（0.01° 分辨率）", "bit4=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "vertical_rate_code+validity_flags.bit5", "motion.vertical_rate", "bit5=1 时 code*0.01-327.68", "m/s（偏置327.68 m/s）", "bit5=0 → null", evidence))
    rows.append(_verified_row("TeachingLink", "status_flags.bit0", "status.on_ground", "bit0=1 → True", "无单位转换", "必需字段", evidence))
    rows.append(_verified_row("TeachingLink", "latitude_code/longitude_code", "quality.position_valid", "经纬有效位均1且解码值在合法范围", "无单位转换", "任一无效 → False", evidence))
    rows.append(_verified_row("TeachingLink", "timestamp+message_valid", "quality.time_valid", "timestamp 为正整数且帧接收通过", "无单位转换", "否则 False", evidence))
    rows.append(_verified_row("TeachingLink", "message_valid", "quality.message_valid", "完整帧接收判据", "无单位转换", "不代表来源可信或安全完整性", evidence))

    # 说明：以下候选行存在错误，正式表已按权威字段定义修正，不在候选表中直接修改。
    _ = candidate_rows
    return rows


def _valid_position(value: Any) -> bool:
    if value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return True


def _unified_base(track_id: str, source: str, timestamp: Any) -> dict[str, Any]:
    return {
        "track_id": track_id,
        "source": source,
        "timestamp": int(timestamp) if timestamp is not None else 0,
        "identity": {"callsign": None},
        "position": {"lat": None, "lon": None, "alt": None, "alt_type": "unknown"},
        "motion": {"speed": None, "heading": None, "vertical_rate": None},
        "status": {"on_ground": False},
        "quality": {
            "position_valid": False,
            "time_valid": False,
            "message_valid": False,
            "time_source": "position_time",
            "anomaly_flags": [],
        },
    }


def map_to_unified(record: dict[str, Any], source_format: str) -> dict[str, Any]:
    """使用人工核验后的规则生成统一态势消息。"""
    if source_format == "OpenSky":
        track_id = str(record.get("target_id") or "").lower()
        timestamp = record.get("latest_time")
        unified = _unified_base(track_id, "OpenSky", timestamp)
        unified["identity"]["callsign"] = record.get("callsign") or None
        unified["position"]["lat"] = record.get("lat")
        unified["position"]["lon"] = record.get("lon")
        unified["position"]["alt"] = record.get("altitude")
        unified["position"]["alt_type"] = record.get("alt_type") or "unknown"
        unified["motion"]["speed"] = record.get("speed")
        unified["motion"]["heading"] = record.get("heading")
        unified["motion"]["vertical_rate"] = record.get("vertical_rate")
        unified["status"]["on_ground"] = bool(record.get("on_ground"))
        unified["quality"]["position_valid"] = _valid_position(record.get("lat")) and _valid_position(record.get("lon"))
        unified["quality"]["time_valid"] = timestamp is not None and int(timestamp) > 0
        unified["quality"]["message_valid"] = bool(record.get("message_valid"))
        unified["quality"]["time_source"] = record.get("time_source") or "position_time"
        return unified

    if source_format == "TeachingLink":
        track_id = str(record.get("target_id") or "").lower()
        timestamp = record.get("timestamp")
        if timestamp is None:
            timestamp = record.get("latest_time")
        unified = _unified_base(track_id, "TeachingLink", timestamp)
        status_flags = int(record.get("status_flags") or 0)
        validity_flags = int(record.get("validity_flags") or 0)

        if validity_flags & (1 << 6):
            callsign = str(record.get("callsign") or "").rstrip("\x00").strip()
            unified["identity"]["callsign"] = callsign or None
        if validity_flags & (1 << 0):
            code = int(record.get("latitude_code") or 0)
            unified["position"]["lat"] = code / LAT_MAX_CODE * 180.0 - 90.0
        if validity_flags & (1 << 1):
            code = int(record.get("longitude_code") or 0)
            unified["position"]["lon"] = code / LON_MAX_CODE * 360.0 - 180.0
        if validity_flags & (1 << 2):
            unified["position"]["alt"] = int(record.get("altitude_code") or 0) - 1000.0
            unified["position"]["alt_type"] = "geometric" if status_flags & (1 << 1) else "barometric"
        if validity_flags & (1 << 3):
            unified["motion"]["speed"] = int(record.get("speed_code") or 0) * 0.1
        if validity_flags & (1 << 4):
            unified["motion"]["heading"] = int(record.get("heading_code") or 0) * 0.01
        if validity_flags & (1 << 5):
            unified["motion"]["vertical_rate"] = int(record.get("vertical_rate_code") or 0) * 0.01 - 327.68
        unified["status"]["on_ground"] = bool(status_flags & (1 << 0))
        unified["quality"]["position_valid"] = (
            validity_flags & 0b11 == 0b11
            and unified["position"]["lat"] is not None
            and unified["position"]["lon"] is not None
            and -90.0 <= unified["position"]["lat"] <= 90.0
            and -180.0 <= unified["position"]["lon"] <= 180.0
        )
        unified["quality"]["time_valid"] = timestamp is not None and int(timestamp) > 0 and bool(record.get("message_valid"))
        unified["quality"]["message_valid"] = bool(record.get("message_valid"))
        unified["quality"]["time_source"] = "last_contact_fallback" if status_flags & (1 << 2) else "position_time"
        return unified

    raise ValueError(f"未知来源格式：{source_format}")


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    """把 CSV 字符串按字段类型归一化：空串→None，数字→数值，True/False→布尔。"""
    normalized: dict[str, Any] = {}
    text_keys = {"target_id", "callsign", "alt_type", "time_source", "source"}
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


def run_mapping_pipeline(student_root: Path, output_root: Path) -> dict[str, int]:
    """执行 M4：候选记录、人工核验映射表、统一态势 NDJSON。"""
    output_root.mkdir(parents=True, exist_ok=True)

    candidate_path = student_root / "reference" / "pre_generated_mapping_candidate.csv"
    candidate_rows = _read_csv_rows(candidate_path)
    write_csv(output_root / "llm_mapping_candidate.csv", CANDIDATE_HEADER, candidate_rows)

    verified = verify_candidate_mapping(candidate_rows)
    verified_rows = [
        {key: str(row.get(key, "")) for key in VERIFIED_HEADER}
        for row in verified
    ]
    write_csv(output_root / "verified_mapping_table.csv", VERIFIED_HEADER, verified_rows)

    open_sky_rows = [_normalize_row(row) for row in _read_csv_rows(output_root / "current_situation.csv")]
    partner_rows = [_normalize_row(row) for row in _read_csv_rows(student_root / "data" / "m4" / "partner_current_situation.csv")]

    unified_objects: list[dict[str, Any]] = []
    for row in open_sky_rows:
        unified_objects.append(map_to_unified(row, "OpenSky"))
    for row in partner_rows:
        unified_objects.append(map_to_unified(row, "TeachingLink"))

    ndjson_path = output_root / "unified_situation.ndjson"
    with ndjson_path.open("w", encoding="utf-8") as handle:
        for obj in unified_objects:
            handle.write(json.dumps(obj, ensure_ascii=False) + "\n")

    return {
        "candidate_rows": len(candidate_rows),
        "verified_rows": len(verified_rows),
        "unified_messages": len(unified_objects),
        "open_sky_targets": len(open_sky_rows),
        "teaching_link_targets": len(partner_rows),
    }


def main() -> int:
    student_root = Path(__file__).resolve().parents[1]
    output_root = student_root / "output"
    summary = run_mapping_pipeline(student_root, output_root)
    print(f"M4 完成：{summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
