from __future__ import annotations

import json
from pathlib import Path

import m2_protocol
import m3_tracks
import m4_mapping
import m5_quality


STUDENT_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = STUDENT_PACKAGE_ROOT / "output"

_CACHE: dict[str, object] = {}


def _m2_data() -> tuple[list, list]:
    """读取并解析 raw_states.json；结果在本进程内缓存，保证多次调用幂等。"""
    if "m2_data" not in _CACHE:
        raw = m2_protocol.load_raw_states(STUDENT_PACKAGE_ROOT / "data" / "raw_states.json")
        records = m2_protocol.parse_all_vectors(raw["states"])
        parse_rows: list[dict] = []
        for record in records:
            for error in record["validation_errors"]:
                problem, _, field = error.partition(":")
                parse_rows.append(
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
        _CACHE["m2_data"] = (records, parse_rows)
    return _CACHE["m2_data"]  # type: ignore[return-value]


def _m2_frames() -> tuple[list, list, list]:
    """发送方封装；结果缓存，避免重复写盘。"""
    if "m2_frames" not in _CACHE:
        records, _ = _m2_data()
        frames, frame_meta, encode_rows = m2_protocol.export_encoded_frames(records, OUTPUT_ROOT)
        _CACHE["m2_frames"] = (frames, frame_meta, encode_rows)
    return _CACHE["m2_frames"]  # type: ignore[return-value]


def prepare_output_directory() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)


def parse() -> None:
    records, _ = _m2_data()
    m2_protocol.export_parsed_records(records, OUTPUT_ROOT)


def encode() -> None:
    _m2_frames()


def decode_validate() -> None:
    records, parse_rows = _m2_data()
    frames, frame_meta, encode_rows = _m2_frames()
    validation_rows = list(parse_rows) + list(encode_rows)
    m2_protocol.export_decoded_reports(frames, frame_meta, validation_rows, OUTPUT_ROOT)


def build_tracks() -> None:
    m3_tracks.run_tracks_pipeline(STUDENT_PACKAGE_ROOT, OUTPUT_ROOT)


def map_unified() -> None:
    m4_mapping.run_mapping_pipeline(STUDENT_PACKAGE_ROOT, OUTPUT_ROOT)


def check_quality() -> None:
    m5_quality.run_quality_pipeline(STUDENT_PACKAGE_ROOT, OUTPUT_ROOT)


def export_results() -> None:
    """汇总关键结果并写入 pipeline_summary.json，供 README 与展示引用。"""
    encoded = OUTPUT_ROOT / "encoded_messages.bin"
    decoded_rows = m2_protocol._read_csv_rows_if_exists(OUTPUT_ROOT / "decoded_partner_states.csv")
    track_rows = m2_protocol._read_csv_rows_if_exists(OUTPUT_ROOT / "track_table.csv")
    alert_rows = m2_protocol._read_csv_rows_if_exists(OUTPUT_ROOT / "alert_log.csv")
    ndjson_path = OUTPUT_ROOT / "unified_situation.ndjson"
    unified_lines = (
        ndjson_path.read_text(encoding="utf-8").splitlines() if ndjson_path.is_file() else []
    )
    summary = {
        "source_records": len(m2_protocol._read_csv_rows_if_exists(OUTPUT_ROOT / "parsed_states.csv")),
        "encoded_frames": len(encoded.read_bytes()) // 41 if encoded.exists() else 0,
        "decoded_valid_frames": sum(
            1 for row in decoded_rows if str(row.get("message_valid", "")).lower() == "true"
        ),
        "multitime_targets": len(
            {row.get("target_id") for row in track_rows if row.get("target_id")}
        ),
        "track_records": len(track_rows),
        "unified_messages": sum(1 for line in unified_lines if line.strip()),
        "alerts": len(alert_rows),
        "sqlite_written": (OUTPUT_ROOT / "states.db").exists(),
    }
    (OUTPUT_ROOT / "pipeline_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_pipeline() -> None:
    prepare_output_directory()
    parse()
    encode()
    decode_validate()
    build_tracks()
    map_unified()
    check_quality()
    export_results()


def main() -> int:
    try:
        run_pipeline()
    except Exception as exc:
        print(f"M6 综合演练失败：{exc}")
        return 1
    print("M6 综合演练完成：从空 output 目录可重复运行。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
