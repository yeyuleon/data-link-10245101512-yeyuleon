from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import m2_protocol as m2
import m3_tracks as m3


STUDENT_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = STUDENT_PACKAGE_ROOT / "data" / "opensky_real"
OUTPUT_ROOT = STUDENT_PACKAGE_ROOT / "output" / "opensky_experiment"

CSV_COLUMNS = [
    "snapshot_index", "snapshot_time", "vector_index", "icao24", "callsign",
    "origin_country", "time_position", "last_contact", "longitude", "latitude",
    "baro_altitude_m", "on_ground", "velocity_m_s", "true_track_deg",
    "vertical_rate_m_s", "sensors", "geo_altitude_m", "squawk", "spi",
    "position_source", "category",
]


def _convert(value: str) -> Any:
    text = str(value).strip()
    if text == "":
        return None
    if text in ("True", "False"):
        return text == "True"
    try:
        if "." in text or "e" in text.lower():
            return float(text)
        return int(text)
    except ValueError:
        return text


def row_to_vector(row: dict[str, str]) -> list[Any]:
    """把平铺 CSV 行还原为 17 索引的 OpenSky 状态向量。"""
    data = {column: _convert(row.get(column, "")) for column in CSV_COLUMNS}
    return [
        data["icao24"],
        data["callsign"],
        data["origin_country"],
        data["time_position"],
        data["last_contact"],
        data["longitude"],
        data["latitude"],
        data["baro_altitude_m"],
        data["on_ground"],
        data["velocity_m_s"],
        data["true_track_deg"],
        data["vertical_rate_m_s"],
        None,
        data["geo_altitude_m"],
        data["squawk"],
        data["spi"],
        data["position_source"],
    ]


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def run_experiment() -> dict[str, Any]:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    rows = _read_csv_rows(DATA_ROOT / "normalized_state_vectors.csv")
    records = [m2.parse_state_vector(row_to_vector(row)) for row in rows]
    for index, record in enumerate(records, start=1):
        record["record_no"] = index

    validation_rows: list[dict[str, str]] = []
    for record in records:
        for error in record["validation_errors"]:
            problem, _, field = error.partition(":")
            validation_rows.append(
                {
                    "record_no": str(record["record_no"]),
                    "target_id": record["target_id"] or "",
                    "stage": "parse",
                    "field": field or "",
                    "problem_type": problem,
                    "value": "",
                    "description": f"OpenSky状态向量解析失败：{error}",
                }
            )

    parsed_header = [
        "record_no", "target_id", "callsign", "timestamp", "timestamp_source",
        "on_ground", "lat", "lon", "altitude", "alt_type", "speed", "heading",
        "vertical_rate", "validation_errors",
    ]
    parsed_rows = [
        {
            "record_no": record["record_no"],
            "target_id": record["target_id"] or "",
            "callsign": record["callsign"] or "",
            "timestamp": m2._fmt(record["timestamp"]),
            "timestamp_source": record["timestamp_source"] or "",
            "on_ground": record["on_ground"],
            "lat": m2._fmt(record["lat"]),
            "lon": m2._fmt(record["lon"]),
            "altitude": m2._fmt(record["altitude"]),
            "alt_type": record["alt_type"] or "",
            "speed": m2._fmt(record["speed"]),
            "heading": m2._fmt(record["heading"]),
            "vertical_rate": m2._fmt(record["vertical_rate"]),
            "validation_errors": ";".join(record["validation_errors"]),
        }
        for record in records
    ]
    m2.write_csv(OUTPUT_ROOT / "selected_source_states.csv", parsed_header, parsed_rows)

    frames: list[bytes] = []
    frame_meta: list[dict[str, Any]] = []
    for record in records:
        if any(
            error.startswith("REQUIRED_FIELD_MISSING")
            or error.startswith("TYPE_ERROR:on_ground")
            or error.startswith("OUT_OF_RANGE")
            or error.startswith("ENCODING_ERROR")
            for error in record["validation_errors"]
        ):
            continue
        message_seq = len(frames) + 1
        try:
            frame = m2.encode_position_message(record, message_seq)
        except ValueError as exc:
            problem, _, field = str(exc).partition(":")
            validation_rows.append(
                {
                    "record_no": str(record["record_no"]),
                    "target_id": record["target_id"] or "",
                    "stage": "encode",
                    "field": field or "",
                    "problem_type": problem,
                    "value": m2._fmt(record.get(field)),
                    "description": f"发送方封装失败：{exc}",
                }
            )
            continue
        frames.append(frame)
        frame_meta.append({"record_no": record["record_no"], "record": record, "message_seq": message_seq})

    (OUTPUT_ROOT / "transmitted_frames.bin").write_bytes(b"".join(frames))

    decoded = [m2.decode_position_message(frame) for frame in frames]
    for index, item in enumerate(decoded, start=1):
        item["record_no"] = index

    decoded_header = ["record_no"] + m2.DECODED_HEADER
    decoded_rows = [
        {"record_no": item["record_no"], **{key: m2._fmt(item.get(key)) if not isinstance(item.get(key), bool) else item.get(key) for key in m2.DECODED_HEADER}}
        for item in decoded
    ]
    m2.write_csv(OUTPUT_ROOT / "decoded_states.csv", decoded_header, decoded_rows)

    transmission_rows = [
        {
            "frame_no": index,
            "target_id": item["target_id"] or "",
            "message_seq": item["message_seq"],
            "transmitted_length": m2.FRAME_SIZE,
            "received_length": m2.FRAME_SIZE,
            "message_valid": item["message_valid"],
            "validation_errors": ";".join(item["validation_errors"]),
        }
        for index, item in enumerate(decoded, start=1)
    ]
    m2.write_csv(
        OUTPUT_ROOT / "transmission_log.csv",
        ["frame_no", "target_id", "message_seq", "transmitted_length", "received_length", "message_valid", "validation_errors"],
        transmission_rows,
    )

    situation_header = [
        "target_id", "callsign", "latest_time", "lat", "lon", "altitude", "speed",
        "heading", "vertical_rate", "on_ground", "track_length", "alt_type",
        "time_source", "message_valid",
    ]
    m2.write_csv(OUTPUT_ROOT / "receiver_situation_initial.csv", situation_header, [])

    final_situation = m3.build_current_situation(decoded)
    situation_rows = [
        {
            "target_id": row["target_id"],
            "callsign": row["callsign"] or "",
            "latest_time": row["latest_time"],
            "lat": m2._fmt(row["lat"]),
            "lon": m2._fmt(row["lon"]),
            "altitude": m2._fmt(row["altitude"]),
            "speed": m2._fmt(row["speed"]),
            "heading": m2._fmt(row["heading"]),
            "vertical_rate": m2._fmt(row["vertical_rate"]),
            "on_ground": row["on_ground"],
            "track_length": row["track_length"],
            "alt_type": row["alt_type"] or "",
            "time_source": row["time_source"] or "",
            "message_valid": row["message_valid"],
        }
        for row in final_situation
    ]
    m2.write_csv(OUTPUT_ROOT / "receiver_situation_final.csv", situation_header, situation_rows)

    db_path = OUTPUT_ROOT / "received_states.db"
    inserted = m3.save_records_to_sqlite(decoded, db_path)

    roundtrip_rows: list[dict[str, str]] = []
    for meta, item in zip(frame_meta, decoded):
        if item["message_valid"]:
            roundtrip_rows.extend(m2._build_roundtrip_rows(meta["record"], item))
    m2.write_csv(
        OUTPUT_ROOT / "precision_error_report.csv",
        ["field", "source_value", "source_valid", "protocol_code", "flag_bit", "decoded_value", "decoded_valid", "absolute_error/tolerance", "passed"],
        roundtrip_rows,
    )

    m2.write_csv(
        OUTPUT_ROOT / "experiment_validation_log.csv",
        ["record_no", "target_id", "stage", "field", "problem_type", "value", "description"],
        validation_rows,
    )

    summary = {
        "source_records": len(records),
        "parsed_ok": sum(1 for record in records if not record["validation_errors"]),
        "encoded_frames": len(frames),
        "decoded_valid": sum(1 for item in decoded if item["message_valid"]),
        "final_targets": len(final_situation),
        "sqlite_inserted": inserted,
        "precision_rows": len(roundtrip_rows),
        "validation_entries": len(validation_rows),
    }
    (OUTPUT_ROOT / "experiment_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    summary = run_experiment()
    print(f"OpenSky真实数据实验完成：{json.dumps(summary, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
