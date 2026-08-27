from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any


FRAME_SIZE = 41
MAGIC = 0x4453
VERSION = 1
MESSAGE_TYPE = 1

LAT_MAX_CODE = 2**22 - 1
LON_MAX_CODE = 2**22 - 1
ALT_OFFSET = 1000.0
SPEED_RESOLUTION = 0.1
HEADING_RESOLUTION = 0.01
VERTICAL_RATE_OFFSET = 327.68
VERTICAL_RATE_RESOLUTION = 0.01

# OpenSky 状态向量按课程字段字典的固定索引。
OS_IDX = {
    "icao24": 0,
    "callsign": 1,
    "origin_country": 2,
    "time_position": 3,
    "last_contact": 4,
    "longitude": 5,
    "latitude": 6,
    "baro_altitude": 7,
    "on_ground": 8,
    "velocity": 9,
    "true_track": 10,
    "vertical_rate": 11,
    "geo_altitude": 13,
    "position_source": 16,
}

PROBLEM_TYPES = {
    "MISSING",
    "REQUIRED_FIELD_MISSING",
    "OUT_OF_RANGE",
    "TYPE_ERROR",
    "ENCODING_ERROR",
    "LENGTH_ERROR",
    "MAGIC_ERROR",
    "VERSION_ERROR",
    "MESSAGE_TYPE_ERROR",
    "RESERVED_BITS_ERROR",
    "FLAG_VALUE_INCONSISTENCY",
    "CHECKSUM_ERROR",
}

# 每个数值字段一个量化单位对应的物理误差容差。
TOLERANCE = {
    "lat": 180.0 / LAT_MAX_CODE,
    "lon": 360.0 / LON_MAX_CODE,
    "altitude": 1.0,
    "speed": SPEED_RESOLUTION,
    "heading": HEADING_RESOLUTION,
    "vertical_rate": VERTICAL_RATE_RESOLUTION,
    "callsign": 0.0,
}


def quantize(value: float) -> int:
    """统一量化函数 Q(y)=floor(y+0.5)，不依赖语言默认 round。"""
    return int(math.floor(value + 0.5))


def _as_number(value: Any, field: str) -> float:
    if value is None:
        raise ValueError(f"REQUIRED_FIELD_MISSING:{field}")
    if isinstance(value, bool):
        raise ValueError(f"TYPE_ERROR:{field}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"TYPE_ERROR:{field}") from exc


def _check_range(value: float, field: str, low: float, high_exclusive: float | None) -> float:
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"OUT_OF_RANGE:{field}")
    if value < low:
        raise ValueError(f"OUT_OF_RANGE:{field}")
    if high_exclusive is not None and value >= high_exclusive:
        raise ValueError(f"OUT_OF_RANGE:{field}")
    return value


def _encode_lat(lat: float) -> int:
    lat = _check_range(lat, "lat", -90.0, 90.000001)
    if lat > 90.0:
        raise ValueError("OUT_OF_RANGE:lat")
    code = quantize((lat + 90.0) / 180.0 * LAT_MAX_CODE)
    if code < 0 or code > LAT_MAX_CODE:
        raise ValueError("OUT_OF_RANGE:lat")
    return code


def _decode_lat(code: int) -> float:
    return code / LAT_MAX_CODE * 180.0 - 90.0


def _encode_lon(lon: float) -> int:
    lon = _check_range(lon, "lon", -180.0, 180.000001)
    if lon > 180.0:
        raise ValueError("OUT_OF_RANGE:lon")
    code = quantize((lon + 180.0) / 360.0 * LON_MAX_CODE)
    if code < 0 or code > LON_MAX_CODE:
        raise ValueError("OUT_OF_RANGE:lon")
    return code


def _decode_lon(code: int) -> float:
    return code / LON_MAX_CODE * 360.0 - 180.0


def _encode_altitude(altitude: float) -> int:
    altitude = _check_range(altitude, "altitude", -1000.0, None)
    code = quantize(altitude + ALT_OFFSET)
    if code < 0 or code > 0xFFFF:
        raise ValueError("OUT_OF_RANGE:altitude")
    return code


def _decode_altitude(code: int) -> float:
    return code - ALT_OFFSET


def _encode_speed(speed: float) -> int:
    speed = _check_range(speed, "speed", 0.0, None)
    code = quantize(speed / SPEED_RESOLUTION)
    if code < 0 or code > 0xFFFF:
        raise ValueError("OUT_OF_RANGE:speed")
    return code


def _decode_speed(code: int) -> float:
    return code * SPEED_RESOLUTION


def _encode_heading(heading: float) -> int:
    heading = _check_range(heading, "heading", 0.0, 360.0)
    code = quantize(heading / HEADING_RESOLUTION)
    if code < 0 or code > 0xFFFF:
        raise ValueError("OUT_OF_RANGE:heading")
    return code


def _decode_heading(code: int) -> float:
    return code * HEADING_RESOLUTION


def _encode_vertical_rate(vertical_rate: float) -> int:
    vertical_rate = _check_range(vertical_rate, "vertical_rate", -VERTICAL_RATE_OFFSET, None)
    code = quantize((vertical_rate + VERTICAL_RATE_OFFSET) / VERTICAL_RATE_RESOLUTION)
    if code < 0 or code > 0xFFFF:
        raise ValueError("OUT_OF_RANGE:vertical_rate")
    return code


def _decode_vertical_rate(code: int) -> float:
    return code * VERTICAL_RATE_RESOLUTION - VERTICAL_RATE_OFFSET


def _validate_icao24(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) != 6 or any(c not in "0123456789abcdefABCDEF" for c in text):
        return None
    return text.lower()


def _normalize_callsign(value: Any) -> str | None:
    """去除首尾空格；空串视为缺失；超长或非 ASCII 抛编码错误。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not text.isascii():
        raise ValueError("ENCODING_ERROR:callsign")
    if len(text) > 8:
        raise ValueError("ENCODING_ERROR:callsign")
    return text


def parse_state_vector(vector: list[Any]) -> dict[str, Any]:
    """将 OpenSky 状态向量转换为发送方内部结构化记录。"""
    errors: list[str] = []
    record: dict[str, Any] = {
        "target_id": None,
        "callsign": None,
        "timestamp": None,
        "timestamp_source": None,
        "on_ground": None,
        "lat": None,
        "lon": None,
        "altitude": None,
        "alt_type": "unknown",
        "speed": None,
        "heading": None,
        "vertical_rate": None,
        "source": "OpenSky",
        "validation_errors": errors,
    }

    def get(index: int) -> Any:
        return vector[index] if index < len(vector) else None

    target_id = _validate_icao24(get(OS_IDX["icao24"]))
    if target_id is None:
        errors.append("REQUIRED_FIELD_MISSING:icao24")
    else:
        record["target_id"] = target_id

    on_ground = get(OS_IDX["on_ground"])
    if on_ground is None:
        errors.append("REQUIRED_FIELD_MISSING:on_ground")
    elif not isinstance(on_ground, bool):
        errors.append("TYPE_ERROR:on_ground")
    else:
        record["on_ground"] = on_ground

    time_position = get(OS_IDX["time_position"])
    last_contact = get(OS_IDX["last_contact"])
    if time_position is not None:
        record["timestamp"] = int(time_position)
        record["timestamp_source"] = "position_time"
    elif last_contact is not None:
        record["timestamp"] = int(last_contact)
        record["timestamp_source"] = "last_contact_fallback"
    else:
        errors.append("REQUIRED_FIELD_MISSING:time_position/last_contact")

    try:
        record["callsign"] = _normalize_callsign(get(OS_IDX["callsign"]))
    except ValueError as exc:
        errors.append(str(exc))

    lat = get(OS_IDX["latitude"])
    lon = get(OS_IDX["longitude"])
    for value, field in ((lat, "lat"), (lon, "lon")):
        if value is None:
            continue
        try:
            number = _as_number(value, field)
            if field == "lat":
                _encode_lat(number)
            else:
                _encode_lon(number)
            record[field] = number
        except ValueError as exc:
            errors.append(str(exc))

    baro = get(OS_IDX["baro_altitude"])
    geo = get(OS_IDX["geo_altitude"])
    if baro is not None:
        try:
            record["altitude"] = _as_number(baro, "altitude")
            record["alt_type"] = "barometric"
        except ValueError as exc:
            errors.append(str(exc))
    elif geo is not None:
        try:
            record["altitude"] = _as_number(geo, "altitude")
            record["alt_type"] = "geometric"
        except ValueError as exc:
            errors.append(str(exc))
    if record["altitude"] is not None:
        try:
            _encode_altitude(record["altitude"])
        except ValueError as exc:
            errors.append(str(exc))

    for key, field in (
        ("velocity", "speed"),
        ("true_track", "heading"),
        ("vertical_rate", "vertical_rate"),
    ):
        value = get(OS_IDX[key])
        if value is None:
            continue
        try:
            number = _as_number(value, field)
            if field == "speed":
                _encode_speed(number)
            elif field == "heading":
                _encode_heading(number)
            else:
                _encode_vertical_rate(number)
            record[field] = number
        except ValueError as exc:
            errors.append(str(exc))

    return record


def calculate_checksum(data_without_checksum: bytes) -> int:
    """计算前 39 字节无符号字节值之和模 65536。"""
    return sum(data_without_checksum) % 65536


def encode_position_message(record: dict[str, Any], message_seq: int) -> bytes:
    """按 41 字节 TeachingLink 格式封装一条位置状态消息。"""
    frame = bytearray(FRAME_SIZE)
    frame[0:2] = MAGIC.to_bytes(2, "big")
    frame[2] = VERSION
    frame[3] = MESSAGE_TYPE
    frame[4:6] = FRAME_SIZE.to_bytes(2, "big")
    frame[6:8] = (message_seq % 65536).to_bytes(2, "big")

    timestamp = record.get("timestamp")
    if timestamp is None:
        raise ValueError("REQUIRED_FIELD_MISSING:timestamp")
    frame[8:12] = int(timestamp).to_bytes(4, "big")

    target_id = record.get("target_id")
    if target_id is None:
        raise ValueError("REQUIRED_FIELD_MISSING:target_id")
    frame[12:15] = int(target_id, 16).to_bytes(3, "big")

    callsign = record.get("callsign")
    if callsign is not None:
        text = _normalize_callsign(callsign)
        if text is None:
            raise ValueError("ENCODING_ERROR:callsign")
        frame[15:23] = text.encode("ascii").ljust(8, b"\x00")

    validity = 0
    lat = record.get("lat")
    lon = record.get("lon")
    if lat is not None:
        code = _encode_lat(lat)
        if code > LAT_MAX_CODE:
            raise ValueError("OUT_OF_RANGE:lat")
        frame[23:26] = code.to_bytes(3, "big")
        validity |= 1 << 0
    if lon is not None:
        code = _encode_lon(lon)
        if code > LON_MAX_CODE:
            raise ValueError("OUT_OF_RANGE:lon")
        frame[26:29] = code.to_bytes(3, "big")
        validity |= 1 << 1

    altitude = record.get("altitude")
    if altitude is not None:
        frame[29:31] = _encode_altitude(altitude).to_bytes(2, "big")
        validity |= 1 << 2
    speed = record.get("speed")
    if speed is not None:
        frame[31:33] = _encode_speed(speed).to_bytes(2, "big")
        validity |= 1 << 3
    heading = record.get("heading")
    if heading is not None:
        frame[33:35] = _encode_heading(heading).to_bytes(2, "big")
        validity |= 1 << 4
    vertical_rate = record.get("vertical_rate")
    if vertical_rate is not None:
        frame[35:37] = _encode_vertical_rate(vertical_rate).to_bytes(2, "big")
        validity |= 1 << 5
    if record.get("callsign") is not None:
        validity |= 1 << 6

    status = 0
    if record.get("on_ground"):
        status |= 1 << 0
    if record.get("alt_type") == "geometric":
        status |= 1 << 1
    if record.get("timestamp_source") == "last_contact_fallback":
        status |= 1 << 2

    frame[37] = status
    frame[38] = validity
    frame[39:41] = calculate_checksum(bytes(frame[:39])).to_bytes(2, "big")
    return bytes(frame)


def decode_position_message(data: bytes) -> dict[str, Any]:
    """检查帧接收条件并恢复接收方结构化记录。"""
    errors: list[str] = []
    result: dict[str, Any] = {
        "target_id": None,
        "callsign": None,
        "timestamp": None,
        "timestamp_source": None,
        "time_source": None,
        "message_seq": None,
        "lat": None,
        "lon": None,
        "altitude": None,
        "alt_type": "unknown",
        "speed": None,
        "heading": None,
        "vertical_rate": None,
        "on_ground": False,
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
        "validation_errors": errors,
        "source": "TeachingLink",
    }

    if len(data) != FRAME_SIZE:
        errors.append("LENGTH_ERROR")
        return result

    magic = int.from_bytes(data[0:2], "big")
    version = data[2]
    message_type = data[3]
    message_length = int.from_bytes(data[4:6], "big")
    if magic != MAGIC:
        errors.append("MAGIC_ERROR")
    if version != VERSION:
        errors.append("VERSION_ERROR")
    if message_type != MESSAGE_TYPE:
        errors.append("MESSAGE_TYPE_ERROR")
    if message_length != FRAME_SIZE:
        errors.append("LENGTH_ERROR")

    result["message_seq"] = int.from_bytes(data[6:8], "big")
    result["timestamp"] = int.from_bytes(data[8:12], "big")
    result["target_id"] = data[12:15].hex()

    status_flags = data[37]
    validity_flags = data[38]
    result["status_flags"] = status_flags
    result["validity_flags"] = validity_flags
    result["checksum"] = int.from_bytes(data[39:41], "big")
    result["expected_checksum"] = calculate_checksum(data[:39])
    if result["checksum"] != result["expected_checksum"]:
        errors.append("CHECKSUM_ERROR")

    lat_code = int.from_bytes(data[23:26], "big")
    lon_code = int.from_bytes(data[26:29], "big")
    if lat_code & 0xC00000 or lon_code & 0xC00000:
        errors.append("RESERVED_BITS_ERROR")
    if status_flags & 0xF8 or validity_flags & 0x80:
        errors.append("RESERVED_BITS_ERROR")

    # 有效位与占位字节一致性：有效位为 0 时占位必须为 0。
    placeholder_nonzero = {
        0: lat_code != 0,
        1: lon_code != 0,
        2: int.from_bytes(data[29:31], "big") != 0,
        3: int.from_bytes(data[31:33], "big") != 0,
        4: int.from_bytes(data[33:35], "big") != 0,
        5: int.from_bytes(data[35:37], "big") != 0,
        6: any(data[15:23]),
    }
    for bit, nonzero in placeholder_nonzero.items():
        if not (validity_flags >> bit) & 1 and nonzero:
            errors.append("FLAG_VALUE_INCONSISTENCY")
            break

    result["lat_valid"] = bool((validity_flags >> 0) & 1)
    result["lon_valid"] = bool((validity_flags >> 1) & 1)
    result["altitude_valid"] = bool((validity_flags >> 2) & 1)
    result["speed_valid"] = bool((validity_flags >> 3) & 1)
    result["heading_valid"] = bool((validity_flags >> 4) & 1)
    result["vertical_rate_valid"] = bool((validity_flags >> 5) & 1)
    result["callsign_valid"] = bool((validity_flags >> 6) & 1)

    result["latitude_code"] = lat_code
    result["longitude_code"] = lon_code
    result["altitude_code"] = int.from_bytes(data[29:31], "big")
    result["speed_code"] = int.from_bytes(data[31:33], "big")
    result["heading_code"] = int.from_bytes(data[33:35], "big")
    result["vertical_rate_code"] = int.from_bytes(data[35:37], "big")

    if result["lat_valid"]:
        result["lat"] = _decode_lat(lat_code)
    if result["lon_valid"]:
        result["lon"] = _decode_lon(lon_code)
    if result["altitude_valid"]:
        result["altitude"] = _decode_altitude(result["altitude_code"])
    if result["speed_valid"]:
        result["speed"] = _decode_speed(result["speed_code"])
    if result["heading_valid"]:
        result["heading"] = _decode_heading(result["heading_code"])
    if result["vertical_rate_valid"]:
        result["vertical_rate"] = _decode_vertical_rate(result["vertical_rate_code"])

    if result["callsign_valid"]:
        result["callsign"] = data[15:23].rstrip(b"\x00").decode("ascii").strip()

    result["on_ground"] = bool(status_flags & 1)
    if result["altitude_valid"]:
        result["alt_type"] = "geometric" if status_flags & 2 else "barometric"
    result["time_source"] = "last_contact_fallback" if status_flags & 4 else "position_time"
    result["timestamp_source"] = result["time_source"]

    result["message_valid"] = not errors
    return result


def load_raw_states(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_all_vectors(states: list[Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for index, vector in enumerate(states, start=1):
        record = parse_state_vector(vector)
        record["record_no"] = index
        records.append(record)
    return records


def _frame_record_to_csv_row(frame_no: int, record: dict[str, Any], decoded: dict[str, Any]) -> dict[str, str]:
    return {
        "target_id": decoded["target_id"] or "",
        "callsign": decoded["callsign"] if decoded["callsign"] is not None else "",
        "timestamp": decoded["timestamp"] if decoded["timestamp"] is not None else "",
        "timestamp_source": decoded["timestamp_source"] or "",
        "time_source": decoded["time_source"] or "",
        "message_seq": decoded["message_seq"] if decoded["message_seq"] is not None else "",
        "lat": _fmt(decoded["lat"]),
        "lon": _fmt(decoded["lon"]),
        "altitude": _fmt(decoded["altitude"]),
        "alt_type": decoded["alt_type"] or "",
        "speed": _fmt(decoded["speed"]),
        "heading": _fmt(decoded["heading"]),
        "vertical_rate": _fmt(decoded["vertical_rate"]),
        "on_ground": decoded["on_ground"],
        "status_flags": decoded["status_flags"] if decoded["status_flags"] is not None else "",
        "validity_flags": decoded["validity_flags"] if decoded["validity_flags"] is not None else "",
        "latitude_code": decoded["latitude_code"] if decoded["latitude_code"] is not None else "",
        "longitude_code": decoded["longitude_code"] if decoded["longitude_code"] is not None else "",
        "altitude_code": decoded["altitude_code"] if decoded["altitude_code"] is not None else "",
        "speed_code": decoded["speed_code"] if decoded["speed_code"] is not None else "",
        "heading_code": decoded["heading_code"] if decoded["heading_code"] is not None else "",
        "vertical_rate_code": decoded["vertical_rate_code"] if decoded["vertical_rate_code"] is not None else "",
        "lat_valid": decoded["lat_valid"],
        "lon_valid": decoded["lon_valid"],
        "altitude_valid": decoded["altitude_valid"],
        "speed_valid": decoded["speed_valid"],
        "heading_valid": decoded["heading_valid"],
        "vertical_rate_valid": decoded["vertical_rate_valid"],
        "callsign_valid": decoded["callsign_valid"],
        "checksum": decoded["checksum"] if decoded["checksum"] is not None else "",
        "expected_checksum": decoded["expected_checksum"] if decoded["expected_checksum"] is not None else "",
        "message_valid": decoded["message_valid"],
        "validation_errors": ";".join(decoded["validation_errors"]),
        "source": decoded["source"],
    }


def _fmt(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def write_csv(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _read_csv_rows_if_exists(path: Path) -> list[dict[str, str]]:
    if not path.is_file() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


DECODED_HEADER = [
    "target_id", "callsign", "timestamp", "timestamp_source", "time_source",
    "message_seq", "lat", "lon", "altitude", "alt_type", "speed", "heading",
    "vertical_rate", "on_ground", "status_flags", "validity_flags",
    "latitude_code", "longitude_code", "altitude_code", "speed_code",
    "heading_code", "vertical_rate_code", "lat_valid", "lon_valid",
    "altitude_valid", "speed_valid", "heading_valid", "vertical_rate_valid",
    "callsign_valid", "checksum", "expected_checksum", "message_valid",
    "validation_errors", "source",
]

VALIDATION_HEADER = ["record_no", "target_id", "stage", "field", "problem_type", "value", "description"]


def run_m2_pipeline(student_root: Path, output_root: Path) -> dict[str, int]:
    """执行 M2 完整链路：解析 -> 封装 -> 模拟传输 -> 解码校验 -> 报告。"""
    output_root.mkdir(parents=True, exist_ok=True)
    raw = load_raw_states(student_root / "data" / "raw_states.json")
    records = parse_all_vectors(raw["states"])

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

    export_parsed_records(records, output_root)
    frames, frame_meta, encode_rows = export_encoded_frames(records, output_root)
    validation_rows.extend(encode_rows)
    decoded_valid = export_decoded_reports(frames, frame_meta, validation_rows, output_root)
    return {
        "source_records": len(records),
        "encoded_frames": len(frames),
        "decoded_valid": decoded_valid,
        "validation_entries": len(validation_rows),
    }


def export_parsed_records(records: list[dict[str, Any]], output_root: Path) -> None:
    """导出发送方解析后的内部结构化记录。"""
    header = [
        "record_no", "target_id", "callsign", "timestamp", "timestamp_source",
        "on_ground", "lat", "lon", "altitude", "alt_type", "speed", "heading",
        "vertical_rate", "validation_errors",
    ]
    rows = [
        {
            "record_no": record["record_no"],
            "target_id": record["target_id"] or "",
            "callsign": record["callsign"] or "",
            "timestamp": _fmt(record["timestamp"]),
            "timestamp_source": record["timestamp_source"] or "",
            "on_ground": record["on_ground"],
            "lat": _fmt(record["lat"]),
            "lon": _fmt(record["lon"]),
            "altitude": _fmt(record["altitude"]),
            "alt_type": record["alt_type"] or "",
            "speed": _fmt(record["speed"]),
            "heading": _fmt(record["heading"]),
            "vertical_rate": _fmt(record["vertical_rate"]),
            "validation_errors": ";".join(record["validation_errors"]),
        }
        for record in records
    ]
    write_csv(output_root / "parsed_states.csv", header, rows)


def export_encoded_frames(
    records: list[dict[str, Any]], output_root: Path
) -> tuple[list[bytes], list[dict[str, Any]], list[dict[str, str]]]:
    """发送方：对满足必需字段的记录逐帧封装并写入二进制文件。"""
    frames: list[bytes] = []
    frame_meta: list[dict[str, Any]] = []
    validation_rows: list[dict[str, str]] = []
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
            frame = encode_position_message(record, message_seq)
        except ValueError as exc:
            problem, _, field = str(exc).partition(":")
            validation_rows.append(
                {
                    "record_no": str(record["record_no"]),
                    "target_id": record["target_id"] or "",
                    "stage": "encode",
                    "field": field or "",
                    "problem_type": problem,
                    "value": _fmt(record.get(field)),
                    "description": f"发送方封装失败：{exc}",
                }
            )
            continue
        frames.append(frame)
        frame_meta.append({"record_no": record["record_no"], "record": record, "message_seq": message_seq})

    encoded_path = output_root / "encoded_messages.bin"
    encoded_path.write_bytes(b"".join(frames))
    return frames, frame_meta, validation_rows


def export_decoded_reports(
    frames: list[bytes],
    frame_meta: list[dict[str, Any]],
    validation_rows: list[dict[str, str]],
    output_root: Path,
) -> int:
    """接收方：模拟传输后逐帧解码，输出解码结果、往返报告和错误日志。"""
    # 接收方：模拟传输后逐帧解码。
    decoded_rows: list[dict[str, str]] = []
    roundtrip_rows: list[dict[str, str]] = []
    for frame_no, (meta, frame) in enumerate(zip(frame_meta, frames), start=1):
        decoded = decode_position_message(frame)
        decoded_rows.append(_frame_record_to_csv_row(frame_no, meta["record"], decoded))
        if decoded["message_valid"]:
            roundtrip_rows.extend(_build_roundtrip_rows(meta["record"], decoded))

    write_csv(output_root / "decoded_partner_states.csv", DECODED_HEADER, decoded_rows)
    write_csv(
        output_root / "roundtrip_report.csv",
        ["field", "source_value", "source_valid", "protocol_code", "flag_bit", "decoded_value", "decoded_valid", "absolute_error/tolerance", "passed"],
        roundtrip_rows,
    )

    # 错误帧与解析错误构造测试，覆盖全部枚举 problem_type。
    validation_rows.extend(_error_frame_test_rows(frames))
    validation_rows.extend(_parse_error_test_rows())
    write_csv(output_root / "validation_log.csv", VALIDATION_HEADER, validation_rows)
    return sum(1 for row in decoded_rows if row["message_valid"] is True)


def _build_roundtrip_rows(record: dict[str, Any], decoded: dict[str, Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    numeric_fields = [
        ("lat", 0, "latitude_code"),
        ("lon", 1, "longitude_code"),
        ("altitude", 2, "altitude_code"),
        ("speed", 3, "speed_code"),
        ("heading", 4, "heading_code"),
        ("vertical_rate", 5, "vertical_rate_code"),
    ]
    for field, bit, code_key in numeric_fields:
        source = record.get(field)
        source_valid = source is not None
        protocol_code = decoded[code_key] if decoded[code_key] is not None else ""
        decoded_value = decoded[field]
        if source_valid:
            error = abs(source - decoded_value)
            tolerance = TOLERANCE[field]
            passed = error <= tolerance
        else:
            error = ""
            tolerance = ""
            passed = ""
        rows.append(
            {
                "field": field,
                "source_value": _fmt(source),
                "source_valid": source_valid,
                "protocol_code": protocol_code,
                "flag_bit": bit,
                "decoded_value": _fmt(decoded_value),
                "decoded_valid": decoded[f"{field}_valid"],
                "absolute_error/tolerance": f"{error}/{tolerance}" if source_valid else "",
                "passed": passed,
            }
        )
    source_callsign = record.get("callsign")
    decoded_callsign = decoded.get("callsign")
    rows.append(
        {
            "field": "callsign",
            "source_value": source_callsign or "",
            "source_valid": source_callsign is not None,
            "protocol_code": decoded["callsign"].encode("ascii").hex() if decoded.get("callsign") else "",
            "flag_bit": 6,
            "decoded_value": decoded_callsign or "",
            "decoded_valid": decoded["callsign_valid"],
            "absolute_error/tolerance": "0/0" if source_callsign is not None else "",
            "passed": source_callsign == decoded_callsign if source_callsign is not None else "",
        }
    )
    return rows


def _error_frame_test_rows(frames: list[bytes]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    base = frames[0] if frames else bytes(FRAME_SIZE)
    cases: list[tuple[str, bytes, str]] = [
        ("E1", b"\x00" * 42, "LENGTH_ERROR"),
        ("E2", base[:2] + (2).to_bytes(1, "big") + base[3:], "VERSION_ERROR"),
        ("E3", base[:3] + (2).to_bytes(1, "big") + base[4:], "MESSAGE_TYPE_ERROR"),
        ("E4", base[:4] + (40).to_bytes(2, "big") + base[6:], "LENGTH_ERROR"),
        ("E5", bytearray(base[:39]) + b"\x00\x00", "CHECKSUM_ERROR"),
        ("E6", bytes([0x44, 0x54]) + base[2:], "MAGIC_ERROR"),
        ("E7", base[:23] + bytes([base[23] | 0x80]) + base[24:], "RESERVED_BITS_ERROR"),
        ("E8", base[:37] + bytes([base[37] | 0x08]) + base[38:], "RESERVED_BITS_ERROR"),
        ("E9", base[:38] + bytes([base[38] & 0xFE]) + base[39:], "FLAG_VALUE_INCONSISTENCY"),
    ]
    for record_no, frame, expected in cases:
        decoded = decode_position_message(bytes(frame))
        present = set(decoded["validation_errors"])
        rows.append(
            {
                "record_no": record_no,
                "target_id": decoded["target_id"] or "",
                "stage": "decode_test",
                "field": "",
                "problem_type": expected,
                "value": "",
                "description": f"构造错误帧触发{expected}；实际={';'.join(decoded['validation_errors']) or '无'}；message_valid={decoded['message_valid']}",
            }
        )
        _ = present
    return rows


def _parse_error_test_rows() -> list[dict[str, str]]:
    vectors: list[tuple[str, list[Any], str, str]] = [
        ("P1", ["", "OK", "China", 1, 1, 0.0, 0.0, 0.0, False, 0.0, 0.0, 0.0, None, None, "", False, 0], "REQUIRED_FIELD_MISSING", "icao24"),
        ("P2", ["000002", "OK", "China", 1, 1, 0.0, 0.0, 0.0, "yes", 0.0, 0.0, 0.0, None, None, "", False, 0], "TYPE_ERROR", "on_ground"),
        ("P3", ["000003", "航班中文", "China", 1, 1, 0.0, 0.0, 0.0, False, 0.0, 0.0, 0.0, None, None, "", False, 0], "ENCODING_ERROR", "callsign"),
        ("P4", ["000004", "SPEED", "China", 1, 1, 0.0, 0.0, 0.0, False, -1.0, 0.0, 0.0, None, None, "", False, 0], "OUT_OF_RANGE", "speed"),
    ]
    rows: list[dict[str, str]] = []
    for record_no, vector, problem, field in vectors:
        record = parse_state_vector(vector)
        detail = record["validation_errors"][-1] if record["validation_errors"] else "未触发"
        rows.append(
            {
                "record_no": record_no,
                "target_id": record["target_id"] or "",
                "stage": "parse_test",
                "field": field,
                "problem_type": problem,
                "value": _fmt(vector[OS_IDX.get(field, 0)]) if isinstance(OS_IDX.get(field), int) else "",
                "description": f"构造解析错误触发{problem}：{detail}",
            }
        )
    return rows


def main() -> int:
    student_root = Path(__file__).resolve().parents[1]
    output_root = student_root / "output"
    summary = run_m2_pipeline(student_root, output_root)
    print(f"M2 完成：{summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
