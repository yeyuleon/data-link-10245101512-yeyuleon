from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import Any

from m2_protocol import (
    DECODED_HEADER,
    FRAME_SIZE,
    _fmt,
    decode_position_message,
    write_csv,
)


def decode_message_stream(data: bytes, frame_size: int = 41) -> list[dict[str, Any]]:
    """按固定帧长批量解码；记录并忽略不完整尾帧。"""
    records: list[dict[str, Any]] = []
    full_frames = len(data) // frame_size
    for index in range(full_frames):
        frame = data[index * frame_size : (index + 1) * frame_size]
        decoded = decode_position_message(frame)
        decoded["record_no"] = index + 1
        records.append(decoded)
    if len(data) % frame_size != 0:
        tail = data[full_frames * frame_size :]
        records.append(
            {
                "record_no": f"tail({len(tail)}B)",
                "target_id": None,
                "callsign": None,
                "timestamp": None,
                "timestamp_source": None,
                "time_source": None,
                "message_seq": None,
                "lat": None,
                "lon": None,
                "altitude": None,
                "alt_type": None,
                "speed": None,
                "heading": None,
                "vertical_rate": None,
                "on_ground": None,
                "status_flags": None,
                "validity_flags": None,
                "latitude_code": None,
                "longitude_code": None,
                "altitude_code": None,
                "speed_code": None,
                "heading_code": None,
                "vertical_rate_code": None,
                "lat_valid": False,
                "lon_valid": False,
                "altitude_valid": False,
                "speed_valid": False,
                "heading_valid": False,
                "vertical_rate_valid": False,
                "callsign_valid": False,
                "checksum": None,
                "expected_checksum": None,
                "message_valid": False,
                "validation_errors": ["LENGTH_ERROR"],
                "source": "TeachingLink",
            }
        )
    return records


def _decoded_to_row(decoded: dict[str, Any]) -> dict[str, str]:
    return {
        "record_no": str(decoded.get("record_no", "")),
        "target_id": decoded.get("target_id") or "",
        "callsign": decoded.get("callsign") or "",
        "timestamp": _fmt(decoded.get("timestamp")),
        "timestamp_source": decoded.get("timestamp_source") or "",
        "time_source": decoded.get("time_source") or "",
        "message_seq": _fmt(decoded.get("message_seq")),
        "lat": _fmt(decoded.get("lat")),
        "lon": _fmt(decoded.get("lon")),
        "altitude": _fmt(decoded.get("altitude")),
        "alt_type": decoded.get("alt_type") or "",
        "speed": _fmt(decoded.get("speed")),
        "heading": _fmt(decoded.get("heading")),
        "vertical_rate": _fmt(decoded.get("vertical_rate")),
        "on_ground": decoded.get("on_ground"),
        "status_flags": _fmt(decoded.get("status_flags")),
        "validity_flags": _fmt(decoded.get("validity_flags")),
        "latitude_code": _fmt(decoded.get("latitude_code")),
        "longitude_code": _fmt(decoded.get("longitude_code")),
        "altitude_code": _fmt(decoded.get("altitude_code")),
        "speed_code": _fmt(decoded.get("speed_code")),
        "heading_code": _fmt(decoded.get("heading_code")),
        "vertical_rate_code": _fmt(decoded.get("vertical_rate_code")),
        "lat_valid": decoded.get("lat_valid", False),
        "lon_valid": decoded.get("lon_valid", False),
        "altitude_valid": decoded.get("altitude_valid", False),
        "speed_valid": decoded.get("speed_valid", False),
        "heading_valid": decoded.get("heading_valid", False),
        "vertical_rate_valid": decoded.get("vertical_rate_valid", False),
        "callsign_valid": decoded.get("callsign_valid", False),
        "checksum": _fmt(decoded.get("checksum")),
        "expected_checksum": _fmt(decoded.get("expected_checksum")),
        "message_valid": decoded.get("message_valid", False),
        "validation_errors": ";".join(decoded.get("validation_errors") or []),
        "source": decoded.get("source", "TeachingLink"),
    }


def _accepted(record: dict[str, Any]) -> bool:
    return bool(record.get("message_valid")) and record.get("target_id") is not None and record.get("timestamp") is not None


def save_records_to_sqlite(records: list[dict[str, Any]], db_path: Path | str) -> int:
    """选做：保存接收记录，None 必须写为 NULL。"""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path))
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS state_record (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_id TEXT,
                callsign TEXT NULL,
                timestamp INTEGER,
                timestamp_source TEXT,
                message_seq INTEGER,
                lat REAL NULL,
                lon REAL NULL,
                altitude REAL NULL,
                alt_type TEXT NULL,
                speed REAL NULL,
                heading REAL NULL,
                vertical_rate REAL NULL,
                on_ground INTEGER,
                status_flags INTEGER,
                validity_flags INTEGER,
                message_valid INTEGER,
                source TEXT
            )
            """
        )
        # 保证可重复运行：先清空旧记录再插入，避免重复累积。
        connection.execute("DELETE FROM state_record")
        inserted = 0
        for record in records:
            if not _accepted(record):
                continue
            connection.execute(
                """
                INSERT INTO state_record (
                    target_id, callsign, timestamp, timestamp_source, message_seq,
                    lat, lon, altitude, alt_type, speed, heading, vertical_rate,
                    on_ground, status_flags, validity_flags, message_valid, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["target_id"],
                    record.get("callsign"),
                    record["timestamp"],
                    record.get("timestamp_source"),
                    record.get("message_seq"),
                    record.get("lat"),
                    record.get("lon"),
                    record.get("altitude"),
                    record.get("alt_type"),
                    record.get("speed"),
                    record.get("heading"),
                    record.get("vertical_rate"),
                    int(bool(record.get("on_ground"))),
                    record.get("status_flags"),
                    record.get("validity_flags"),
                    int(bool(record.get("message_valid"))),
                    record.get("source", "TeachingLink"),
                ),
            )
            inserted += 1
        connection.commit()
        return inserted
    finally:
        connection.close()


def query_sqlite(db_path: Path | str) -> list[tuple[str, int]]:
    """选做：简单查询，按目标统计接收记录数。"""
    connection = sqlite3.connect(str(db_path))
    try:
        rows = connection.execute(
            "SELECT target_id, COUNT(*) AS record_count FROM state_record GROUP BY target_id ORDER BY target_id"
        ).fetchall()
        return rows
    finally:
        connection.close()


def build_tracks(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仅使用可接受记录，按 target_id 分组并按 timestamp 排序。"""
    accepted = [record for record in records if _accepted(record)]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in accepted:
        grouped.setdefault(record["target_id"], []).append(record)
    tracks: list[dict[str, Any]] = []
    for target_id in sorted(grouped):
        ordered = sorted(
            grouped[target_id],
            key=lambda r: (int(r["timestamp"]), int(r.get("message_seq") or 0)),
        )
        for sequence_no, record in enumerate(ordered, start=1):
            tracks.append(
                {
                    "target_id": target_id,
                    "timestamp": record["timestamp"],
                    "message_seq": record.get("message_seq"),
                    "track_sequence_no": sequence_no,
                    "lat": record.get("lat"),
                    "lon": record.get("lon"),
                    "altitude": record.get("altitude"),
                    "speed": record.get("speed"),
                    "heading": record.get("heading"),
                }
            )
    return tracks


def build_current_situation(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """每个目标保留时间最新的可接受记录；可选字段缺失仍可入选。"""
    accepted = [record for record in records if _accepted(record)]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in accepted:
        grouped.setdefault(record["target_id"], []).append(record)
    situation: list[dict[str, Any]] = []
    for target_id in sorted(grouped):
        ordered = sorted(
            grouped[target_id],
            key=lambda r: (int(r["timestamp"]), int(r.get("message_seq") or 0)),
        )
        latest = ordered[-1]
        situation.append(
            {
                "target_id": target_id,
                "callsign": latest.get("callsign"),
                "latest_time": latest["timestamp"],
                "lat": latest.get("lat"),
                "lon": latest.get("lon"),
                "altitude": latest.get("altitude"),
                "speed": latest.get("speed"),
                "heading": latest.get("heading"),
                "vertical_rate": latest.get("vertical_rate"),
                "on_ground": latest.get("on_ground"),
                "track_length": len(ordered),
                "alt_type": latest.get("alt_type"),
                "time_source": latest.get("time_source"),
                "message_valid": latest.get("message_valid"),
            }
        )
    return situation


def draw_track_plot(tracks: list[dict[str, Any]], output_path: Path) -> None:
    """选做：绘制每个目标的经纬度轨迹图。"""
    try:
        import os
        import tempfile

        os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "mplcache_data_link"))
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import font_manager

        for font_file in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"):
            if Path(font_file).exists():
                font_manager.fontManager.addfont(font_file)
        import matplotlib.pyplot as plt

        try:
            plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
            plt.rcParams["axes.unicode_minus"] = False
        except Exception:
            pass

        # 每个目标一个子图：坐标轴自动缩放到该目标自身范围，
        # 避免不同目标的绝对位置差（0~120 度）把同一目标的多个时间点压成一个像素。
        grouped: dict[str, list[dict[str, Any]]] = {}
        for track in tracks:
            grouped.setdefault(track["target_id"], []).append(track)
        target_ids = sorted(grouped)
        fig, axes = plt.subplots(1, len(target_ids), figsize=(4.4 * len(target_ids), 4.4), squeeze=False)
        for ax, target_id in zip(axes[0], target_ids):
            rows = grouped[target_id]
            pts = [
                (row["lon"], row["lat"], row.get("track_sequence_no"))
                for row in rows
                if row.get("lat") is not None and row.get("lon") is not None
            ]
            ax.set_title(target_id)
            if not pts:
                ax.text(0.5, 0.5, "无位置点", ha="center", va="center", transform=ax.transAxes)
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            ax.plot(xs, ys, marker="o", markersize=7, linewidth=1.8, color="#1f77b4")
            for x, y, seq in pts:
                ax.annotate(f"T{seq}", (x, y), textcoords="offset points", xytext=(6, 6), fontsize=9)
            pad_x = max((max(xs) - min(xs)) * 0.3, 0.005)
            pad_y = max((max(ys) - min(ys)) * 0.3, 0.005)
            ax.set_xlim(min(xs) - pad_x, max(xs) + pad_x)
            ax.set_ylim(min(ys) - pad_y, max(ys) + pad_y)
            ax.set_xlabel("经度 (度)")
            ax.set_ylabel("纬度 (度)")
            ax.grid(True, linestyle="--", alpha=0.5)
        fig.suptitle("M3 多时刻航迹图（每目标一个子图，T=track_sequence_no）", fontsize=12)
        fig.tight_layout(rect=[0, 0, 1, 0.94])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)
    except Exception as exc:  # 绘图失败不阻断必做输出
        print(f"[WARN] 轨迹图生成失败（选做）：{exc}")


def run_tracks_pipeline(student_root: Path, output_root: Path) -> dict[str, int]:
    """执行 M3：批量解码、SQLite 选做、航迹与当前态势。"""
    data_path = student_root / "data" / "partner_messages_multitime.bin"
    data = data_path.read_bytes()
    decoded = decode_message_stream(data, FRAME_SIZE)

    decoded_rows = [_decoded_to_row(record) for record in decoded]
    multitime_header = ["record_no"] + DECODED_HEADER
    write_csv(output_root / "decoded_multitime.csv", multitime_header, decoded_rows)

    accepted_count = sum(1 for record in decoded if _accepted(record))
    db_path = output_root / "states.db"
    inserted = save_records_to_sqlite(decoded, db_path)
    query_rows = [{"target_id": row[0], "record_count": row[1]} for row in query_sqlite(db_path)]
    write_csv(
        output_root / "sqlite_query_result.csv",
        ["target_id", "record_count"],
        [{k: v for k, v in row.items()} for row in query_rows],
    )

    tracks = build_tracks(decoded)
    track_rows = [
        {key: _fmt(track[key]) for key in ["target_id", "timestamp", "message_seq", "track_sequence_no", "lat", "lon", "altitude", "speed", "heading"]}
        for track in tracks
    ]
    write_csv(
        output_root / "track_table.csv",
        ["target_id", "timestamp", "message_seq", "track_sequence_no", "lat", "lon", "altitude", "speed", "heading"],
        track_rows,
    )

    situation = build_current_situation(decoded)
    situation_header = [
        "target_id", "callsign", "latest_time", "lat", "lon", "altitude", "speed",
        "heading", "vertical_rate", "on_ground", "track_length", "alt_type",
        "time_source", "message_valid",
    ]
    situation_rows = [
        {
            "target_id": row["target_id"],
            "callsign": row["callsign"] or "",
            "latest_time": row["latest_time"],
            "lat": _fmt(row["lat"]),
            "lon": _fmt(row["lon"]),
            "altitude": _fmt(row["altitude"]),
            "speed": _fmt(row["speed"]),
            "heading": _fmt(row["heading"]),
            "vertical_rate": _fmt(row["vertical_rate"]),
            "on_ground": row["on_ground"],
            "track_length": row["track_length"],
            "alt_type": row["alt_type"] or "",
            "time_source": row["time_source"] or "",
            "message_valid": row["message_valid"],
        }
        for row in situation
    ]
    write_csv(output_root / "current_situation.csv", situation_header, situation_rows)

    draw_track_plot(tracks, output_root / "track_plot.png")

    return {
        "decoded_frames": len(decoded),
        "accepted_records": accepted_count,
        "sqlite_inserted": inserted,
        "targets": len(situation),
    }


def main() -> int:
    student_root = Path(__file__).resolve().parents[1]
    output_root = student_root / "output"
    summary = run_tracks_pipeline(student_root, output_root)
    print(f"M3 完成：{summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
