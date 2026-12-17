"""Spec-compliant Apache Parquet serialization with SHA-256 data version manifests (zero C-ext dependency)."""

from __future__ import annotations

import hashlib
import json
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PARQUET_MAGIC = b"PAR1"

# Parquet Type enum (parquet.thrift)
PT_BOOLEAN = 0
PT_INT64 = 2
PT_DOUBLE = 5
PT_BYTE_ARRAY = 6

# Thrift TCompactProtocol field types
CT_TRUE = 1
CT_FALSE = 2
CT_I32 = 5
CT_I64 = 6
CT_DOUBLE = 4
CT_BINARY = 8
CT_LIST = 9
CT_STRUCT = 12


def _zigzag32(n: int) -> int:
    return ((n << 1) ^ (n >> 31)) & 0xFFFFFFFF


def _zigzag64(n: int) -> int:
    return ((n << 1) ^ (n >> 63)) & 0xFFFFFFFFFFFFFFFF


def _unzigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def _write_varint(buf: bytearray, n: int) -> None:
    while True:
        b = n & 0x7F
        n >>= 7
        if n == 0:
            buf.append(b)
            return
        buf.append(b | 0x80)


def _read_varint(data: memoryview, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


class _CompactWriter:
    def __init__(self) -> None:
        self.buf = bytearray()
        self._last_id: list[int] = [0]

    def field_header(self, field_id: int, ctype: int) -> None:
        delta = field_id - self._last_id[-1]
        if 0 < delta <= 15:
            self.buf.append((delta << 4) | ctype)
        else:
            self.buf.append(ctype)
            _write_varint(self.buf, _zigzag32(field_id))
        self._last_id[-1] = field_id

    def write_i32(self, field_id: int, val: int) -> None:
        self.field_header(field_id, CT_I32)
        _write_varint(self.buf, _zigzag32(val))

    def write_i64(self, field_id: int, val: int) -> None:
        self.field_header(field_id, CT_I64)
        _write_varint(self.buf, _zigzag64(val))

    def write_binary(self, field_id: int, raw: bytes) -> None:
        self.field_header(field_id, CT_BINARY)
        _write_varint(self.buf, len(raw))
        self.buf.extend(raw)

    def write_list_header(self, field_id: int, elem_type: int, size: int) -> None:
        self.field_header(field_id, CT_LIST)
        if size < 15:
            self.buf.append((size << 4) | elem_type)
        else:
            self.buf.append((0x0F << 4) | elem_type)
            _write_varint(self.buf, size)

    def begin_struct(self, field_id: int) -> None:
        self.field_header(field_id, CT_STRUCT)
        self._last_id.append(0)

    def begin_list_struct(self) -> None:
        self._last_id.append(0)

    def end_struct(self) -> None:
        self.buf.append(0)
        self._last_id.pop()

    def finish_root(self) -> bytes:
        self.buf.append(0)
        return bytes(self.buf)


def _serialize_column_payload(series: pd.Series) -> tuple[int, str, bytes]:
    """Encode a pandas column into PLAIN Parquet payload and metadata dtype label."""
    if pd.api.types.is_bool_dtype(series.dtype):
        vals = series.fillna(False).astype(bool).tolist()
        packed = bytearray((len(vals) + 7) // 8)
        for idx, bit in enumerate(vals):
            if bit:
                packed[idx >> 3] |= 1 << (idx & 7)
        return PT_BOOLEAN, "bool", bytes(packed)

    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        dt_utc = pd.to_datetime(series, utc=True)
        # Store as ISO-8601 UTF-8 BYTE_ARRAY for unambiguous timezone fidelity across readers
        strs = [x.isoformat() if pd.notna(x) else "" for x in dt_utc]
        buf = bytearray()
        for s in strs:
            b = s.encode("utf-8")
            buf.extend(struct.pack("<I", len(b)))
            buf.extend(b)
        return PT_BYTE_ARRAY, "datetime64[ns, UTC]", bytes(buf)

    if pd.api.types.is_integer_dtype(series.dtype):
        arr = series.to_numpy(dtype=np.int64)
        return PT_INT64, "int64", arr.astype("<i8", copy=False).tobytes()

    if pd.api.types.is_numeric_dtype(series.dtype):
        arr = series.to_numpy(dtype=np.float64)
        return PT_DOUBLE, "float64", arr.astype("<f8", copy=False).tobytes()

    buf = bytearray()
    for val in series.tolist():
        text = "" if pd.isna(val) else str(val)
        b = text.encode("utf-8")
        buf.extend(struct.pack("<I", len(b)))
        buf.extend(b)
    return PT_BYTE_ARRAY, "string", bytes(buf)


def _write_pure_parquet(df: pd.DataFrame, path: Path) -> list[dict[str, str]]:
    """Write a valid Apache Parquet 1.0 uncompressed PLAIN file cleanly."""
    num_rows = len(df)
    out = bytearray(PARQUET_MAGIC)
    schema_cols: list[tuple[str, int, str]] = []
    chunk_meta: list[tuple[str, int, int, int, int]] = []  # col, ptype, offset, size, nvals

    for col_name in df.columns:
        cname = str(col_name)
        ptype, dtype_label, raw_data = _serialize_column_payload(df[col_name])
        schema_cols.append((cname, ptype, dtype_label))

        ph = _CompactWriter()
        ph.write_i32(1, 0)  # DATA_PAGE
        ph.write_i32(2, len(raw_data))
        ph.write_i32(3, len(raw_data))
        ph.begin_struct(5)  # DataPageHeader
        ph.write_i32(1, num_rows)
        ph.write_i32(2, 0)  # PLAIN
        ph.write_i32(3, 3)  # RLE
        ph.write_i32(4, 3)  # RLE
        ph.end_struct()
        page_hdr_bytes = ph.finish_root()

        data_page_offset = len(out)
        out.extend(page_hdr_bytes)
        out.extend(raw_data)
        total_col_bytes = len(page_hdr_bytes) + len(raw_data)
        chunk_meta.append((cname, ptype, data_page_offset, total_col_bytes, num_rows))

    # Build FileMetaData
    fm = _CompactWriter()
    fm.write_i32(1, 1)  # version=1

    # 2: schema list<SchemaElement> (root + N columns)
    fm.write_list_header(2, CT_STRUCT, 1 + len(schema_cols))
    fm.begin_list_struct()
    fm.write_binary(4, b"schema")
    fm.write_i32(5, len(schema_cols))
    fm.end_struct()
    for cname, ptype, _ in schema_cols:
        fm.begin_list_struct()
        fm.write_i32(1, ptype)
        fm.write_i32(3, 0)  # REQUIRED
        fm.write_binary(4, cname.encode("utf-8"))
        fm.end_struct()

    fm.write_i64(3, num_rows)

    # 4: row_groups
    fm.write_list_header(4, CT_STRUCT, 1)
    fm.begin_list_struct()
    fm.write_list_header(1, CT_STRUCT, len(chunk_meta))
    total_rg_bytes = sum(c[3] for c in chunk_meta)
    for cname, ptype, offset, size, nvals in chunk_meta:
        fm.begin_list_struct()
        fm.write_i64(2, offset)
        fm.begin_struct(3)  # ColumnMetaData
        fm.write_i32(1, ptype)
        fm.write_list_header(2, CT_I32, 1)
        _write_varint(fm.buf, _zigzag32(0))  # PLAIN
        fm.write_list_header(3, CT_BINARY, 1)
        cb = cname.encode("utf-8")
        _write_varint(fm.buf, len(cb))
        fm.buf.extend(cb)
        fm.write_i32(4, 0)  # UNCOMPRESSED
        fm.write_i64(5, nvals)
        fm.write_i64(6, size)
        fm.write_i64(7, size)
        fm.write_i64(9, offset)
        fm.end_struct()
        fm.end_struct()
    fm.write_i64(2, total_rg_bytes)
    fm.write_i64(3, num_rows)
    fm.end_struct()  # end RowGroup

    fm.write_binary(6, b"qwater-ap-parquet-writer 1.0")
    footer_bytes = fm.finish_root()
    out.extend(footer_bytes)
    out.extend(struct.pack("<I", len(footer_bytes)))
    out.extend(PARQUET_MAGIC)
    path.write_bytes(bytes(out))

    return [{"name": name, "dtype": dtype_label} for name, _, dtype_label in schema_cols]


def _skip_compact_value(data: memoryview, pos: int, ctype: int) -> int:
    if ctype in {CT_TRUE, CT_FALSE}:
        return pos
    if ctype == 3:
        return pos + 1
    if ctype in {CT_I32, CT_I64}:
        _, pos = _read_varint(data, pos)
        return pos
    if ctype == CT_DOUBLE:
        return pos + 8
    if ctype == CT_BINARY:
        ln, pos = _read_varint(data, pos)
        return pos + ln
    if ctype == CT_LIST:
        hdr = data[pos]
        pos += 1
        sz = hdr >> 4
        et = hdr & 0x0F
        if sz == 15:
            sz, pos = _read_varint(data, pos)
        for _ in range(sz):
            pos = _skip_compact_value(data, pos, et)
        return pos
    if ctype == CT_STRUCT:
        last_id = 0
        while True:
            hdr = data[pos]
            pos += 1
            if hdr == 0:
                return pos
            delta = hdr >> 4
            ft = hdr & 0x0F
            if delta == 0:
                zz, pos = _read_varint(data, pos)
                last_id = _unzigzag(zz)
            else:
                last_id += delta
            pos = _skip_compact_value(data, pos, ft)
    raise ValueError(f"Unsupported Thrift compact wire type: {ctype}")


def _read_page_header_sizes(data: memoryview, pos: int) -> tuple[int, int]:
    """Read uncompressed_page_size and data payload offset right after PageHeader."""
    last_id = 0
    uncomp_size = 0
    while True:
        hdr = data[pos]
        pos += 1
        if hdr == 0:
            return uncomp_size, pos
        delta = hdr >> 4
        ft = hdr & 0x0F
        if delta == 0:
            zz, pos = _read_varint(data, pos)
            last_id = _unzigzag(zz)
        else:
            last_id += delta
        if last_id == 2 and ft == CT_I32:
            zz, pos = _read_varint(data, pos)
            uncomp_size = _unzigzag(zz)
        else:
            pos = _skip_compact_value(data, pos, ft)


def read_feature_parquet(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Read feature table stored as Apache Parquet + sidecar metadata."""
    meta_path = path.with_suffix(".parquet.meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    try:
        return pd.read_parquet(path), meta
    except ImportError:
        pass

    raw = path.read_bytes()
    if not (raw.startswith(PARQUET_MAGIC) and raw.endswith(PARQUET_MAGIC)):
        raise ValueError(f"Invalid Parquet magic bytes in {path}")
    if not meta:
        raise ValueError(f"Missing Parquet metadata manifest {meta_path}")

    mv = memoryview(raw)
    pos = len(PARQUET_MAGIC)
    n_rows = int(meta["row_count"])
    cols_dict: dict[str, Any] = {}
    for col_info in meta["columns"]:
        name = col_info["name"]
        dtype_label = col_info["dtype"]
        uncomp_size, payload_pos = _read_page_header_sizes(mv, pos)
        payload = mv[payload_pos : payload_pos + uncomp_size]
        pos = payload_pos + uncomp_size

        if dtype_label == "bool":
            arr = [bool((payload[i >> 3] >> (i & 7)) & 1) for i in range(n_rows)]
            cols_dict[name] = pd.Series(arr, dtype=bool)
        elif dtype_label == "int64":
            cols_dict[name] = np.frombuffer(payload, dtype="<i8", count=n_rows).astype(np.int64, copy=True)
        elif dtype_label == "float64":
            cols_dict[name] = np.frombuffer(payload, dtype="<f8", count=n_rows).astype(np.float64, copy=True)
        elif dtype_label == "datetime64[ns, UTC]":
            strs: list[str] = []
            s_pos = 0
            for _ in range(n_rows):
                ln = struct.unpack_from("<I", payload, s_pos)[0]
                s_pos += 4
                strs.append(bytes(payload[s_pos : s_pos + ln]).decode("utf-8"))
                s_pos += ln
            cols_dict[name] = pd.to_datetime(strs, utc=True, errors="coerce")
        else:
            strs = []
            s_pos = 0
            for _ in range(n_rows):
                ln = struct.unpack_from("<I", payload, s_pos)[0]
                s_pos += 4
                strs.append(bytes(payload[s_pos : s_pos + ln]).decode("utf-8"))
                s_pos += ln
            cols_dict[name] = pd.Series(strs, dtype="string")

    return pd.DataFrame(cols_dict), meta


def write_feature_parquet(
    df: pd.DataFrame,
    path: Path,
    *,
    table_name: str,
    input_checksums: dict[str, str],
    cleaning_counters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist DataFrame as Parquet alongside its deterministic data_version_hash manifest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    used_engine = "qwater_pure_parquet"
    try:
        df.to_parquet(path, index=False)
        used_engine = "pandas_native_parquet"
        cols_meta = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
    except ImportError:
        cols_meta = _write_pure_parquet(df, path)

    file_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    version_hasher = hashlib.sha256()
    version_hasher.update(file_sha256.encode("utf-8"))
    for k in sorted(input_checksums):
        version_hasher.update(f"{k}:{input_checksums[k]}".encode("utf-8"))
    data_version_hash = version_hasher.hexdigest()

    manifest: dict[str, Any] = {
        "table_name": table_name,
        "parquet_path": str(path),
        "parquet_sha256": file_sha256,
        "data_version_hash": data_version_hash,
        "parquet_engine": used_engine,
        "row_count": int(len(df)),
        "columns": cols_meta,
        "input_checksums": input_checksums,
        "cleaning_counters": cleaning_counters or {},
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    path.with_suffix(".parquet.meta.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
