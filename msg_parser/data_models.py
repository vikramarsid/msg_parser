"""MS-OXCDATA / MS-OXMSG property value decoders."""

from __future__ import annotations

import codecs
import re
from datetime import datetime, timedelta, timezone
from struct import unpack
from typing import Any
from uuid import UUID

from .properties import DATA_TYPE_MAP

# Common Windows code page identifiers mapped to Python codec names.
_WINDOWS_CODEPAGE_MAP: dict[int, str] = {
    0: "cp1252",
    874: "cp874",
    932: "cp932",
    936: "gb18030",
    949: "cp949",
    950: "big5",
    1200: "utf-16-le",
    1201: "utf-16-be",
    1250: "cp1250",
    1251: "cp1251",
    1252: "cp1252",
    1253: "cp1253",
    1254: "cp1254",
    1255: "cp1255",
    1256: "cp1256",
    1257: "cp1257",
    1258: "cp1258",
    12000: "utf-32-le",
    12001: "utf-32-be",
    20127: "ascii",
    20866: "koi8-r",
    21866: "koi8-u",
    28591: "iso-8859-1",
    28592: "iso-8859-2",
    28593: "iso-8859-3",
    28594: "iso-8859-4",
    28595: "iso-8859-5",
    28596: "iso-8859-6",
    28597: "iso-8859-7",
    28598: "iso-8859-8",
    28599: "iso-8859-9",
    28603: "iso-8859-13",
    28605: "iso-8859-15",
    50220: "iso-2022-jp",
    50225: "iso-2022-kr",
    51932: "euc-jp",
    51936: "gb18030",
    51949: "euc-kr",
    52936: "hz",
    54936: "gb18030",
    65000: "utf-7",
    65001: "utf-8",
}

_META_CHARSET_RE = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?([a-zA-Z0-9._-]+)["']?""",
    re.IGNORECASE,
)

_FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
_OLE_TIME_EPOCH = datetime(1899, 12, 30, tzinfo=timezone.utc)


def codepage_to_codec(codepage: int | None, default: str = "cp1252") -> str:
    """Resolve a Windows code page identifier to a valid Python codec name."""
    if codepage is None:
        return default

    codec = _WINDOWS_CODEPAGE_MAP.get(codepage)
    if codec:
        return codec

    candidate = f"cp{codepage}"
    try:
        codecs.lookup(candidate)
        return candidate
    except LookupError:
        return default


def _normalize_data_type_key(data_type: str) -> str:
    """Normalize a hex property type string to uppercase ``0xXXXX`` format."""
    try:
        return f"0x{int(data_type, 16):04X}"
    except (ValueError, TypeError):
        return data_type


def decode_string8(data_value: bytes, codepage: int | None = None) -> str:
    """Decode an ANSI/MBCS ``PtypString8`` byte buffer to ``str``."""
    cleaned = data_value.rstrip(b"\x00")
    if not cleaned:
        return ""

    if codepage is not None:
        codec = codepage_to_codec(codepage)
        try:
            return cleaned.decode(codec)
        except (UnicodeDecodeError, LookupError):
            pass

    for codec in ("utf-8", "cp1252"):
        try:
            return cleaned.decode(codec)
        except UnicodeDecodeError:
            continue

    return cleaned.decode("utf-8", errors="replace")


def decode_html_bytes(data_value: bytes, codepage: int | None = None) -> str:
    """Decode an HTML property byte buffer using BOM, meta charset, codepage, or UTF-8."""
    if not data_value:
        return ""

    # Respect explicit Unicode BOM markers before consulting heuristics.
    if data_value.startswith(b"\xef\xbb\xbf"):
        return data_value[3:].rstrip(b"\x00").decode("utf-8", errors="replace")
    if data_value.startswith(b"\xff\xfe"):
        return data_value[2:].decode("utf-16-le", errors="replace").replace("\x00", "")
    if data_value.startswith(b"\xfe\xff"):
        return data_value[2:].decode("utf-16-be", errors="replace").replace("\x00", "")

    cleaned = data_value.rstrip(b"\x00")
    if not cleaned:
        return ""

    candidates: list[str] = []
    meta_match = _META_CHARSET_RE.search(cleaned[:4096])
    if meta_match:
        charset = meta_match.group(1).decode("ascii", errors="ignore").strip()
        if charset:
            candidates.append(charset)

    if codepage is not None:
        candidates.append(codepage_to_codec(codepage))

    candidates.extend(["utf-8", "cp1252"])

    seen: set[str] = set()
    for codec in candidates:
        key = codec.lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            codecs.lookup(codec)
            return cleaned.decode(codec)
        except (UnicodeDecodeError, LookupError):
            continue

    return cleaned.decode("utf-8", errors="replace")


class DataModel:
    """Decode raw MAPI / MS-OXMSG property bytes into Python values."""

    def __init__(self, codepage: int | None = None) -> None:
        self.data_type_name: str | None = None
        self.codepage = codepage

    @staticmethod
    def lookup_data_type_name(data_type: str) -> str | None:
        return DATA_TYPE_MAP.get(_normalize_data_type_key(data_type))

    def get_value(
        self,
        data_value: Any,
        data_type_name: str | None = None,
        data_type: str | None = None,
        codepage: int | None = None,
    ) -> Any:
        if data_type_name:
            self.data_type_name = data_type_name
        elif data_type:
            self.data_type_name = self.lookup_data_type_name(data_type)
        else:
            raise ValueError("Either data_type_name or data_type must be provided.")

        if data_value is None or not self.data_type_name:
            return None

        decoder = getattr(self, self.data_type_name, None)
        if decoder is None:
            return None

        effective_codepage = self.codepage if codepage is None else codepage
        if self.data_type_name in ("PtypString8", "PtypMultipleString8"):
            return decoder(data_value, codepage=effective_codepage)

        return decoder(data_value)

    @staticmethod
    def PtypUnspecified(data_value: bytes) -> bytes:
        return data_value

    @staticmethod
    def PtypNull(_: Any) -> None:
        return None

    @staticmethod
    def PtypInteger16(data_value: bytes) -> int | None:
        if len(data_value) < 2:
            return None
        return int(unpack("<h", data_value[:2])[0])

    @staticmethod
    def PtypInteger32(data_value: bytes) -> int | None:
        if len(data_value) < 4:
            return None
        return int(unpack("<i", data_value[:4])[0])

    @staticmethod
    def PtypFloating32(data_value: bytes) -> float | None:
        if len(data_value) < 4:
            return None
        return float(unpack("<f", data_value[:4])[0])

    @staticmethod
    def PtypFloating64(data_value: bytes) -> float | None:
        if len(data_value) < 8:
            return None
        return float(unpack("<d", data_value[:8])[0])

    @staticmethod
    def PtypCurrency(data_value: bytes) -> float | bytes:
        if len(data_value) < 8:
            return data_value
        return float(unpack("<q", data_value[:8])[0]) / 10000.0

    @staticmethod
    def PtypFloatingTime(data_value: bytes) -> datetime | None:
        return get_floating_time(data_value)

    @staticmethod
    def PtypErrorCode(data_value: bytes) -> int | None:
        if len(data_value) < 4:
            return None
        return int(unpack("<I", data_value[:4])[0])

    @staticmethod
    def PtypBoolean(data_value: bytes) -> bool:
        if not data_value:
            return False
        if len(data_value) >= 2:
            return bool(unpack("<H", data_value[:2])[0] != 0)
        return bool(data_value[0] != 0)

    @staticmethod
    def PtypObject(data_value: bytes) -> bytes:
        # Preserve raw bytes verbatim to avoid corrupting binary objects/attachments.
        return data_value

    @staticmethod
    def PtypInteger64(data_value: bytes) -> int | None:
        if len(data_value) < 8:
            return None
        return int(unpack("<q", data_value[:8])[0])

    @staticmethod
    def PtypString8(data_value: bytes, codepage: int | None = None) -> str:
        return decode_string8(data_value, codepage=codepage)

    @staticmethod
    def PtypString(data_value: bytes) -> str:
        if not data_value:
            return ""
        return data_value.decode("utf-16-le", errors="replace").replace("\x00", "")

    @staticmethod
    def PtypTime(data_value: bytes) -> datetime | None:
        return get_time(data_value)

    @staticmethod
    def PtypGuid(data_value: bytes) -> str | bytes:
        if len(data_value) >= 16:
            return str(UUID(bytes_le=data_value[:16]))
        return data_value

    @staticmethod
    def PtypServerId(data_value: bytes) -> bytes:
        return data_value

    @staticmethod
    def PtypRestriction(data_value: bytes) -> bytes:
        return data_value

    @staticmethod
    def PtypRuleAction(data_value: bytes) -> bytes:
        return data_value

    @staticmethod
    def PtypBinary(data_value: bytes) -> bytes:
        # Preserve raw bytes verbatim (do not strip null bytes).
        return data_value

    @staticmethod
    def PtypMultipleInteger16(data_value: bytes) -> list[int]:
        entry_count = len(data_value) // 2
        return [int(unpack("<h", data_value[i * 2 : (i + 1) * 2])[0]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleInteger32(data_value: bytes) -> list[int]:
        entry_count = len(data_value) // 4
        return [int(unpack("<i", data_value[i * 4 : (i + 1) * 4])[0]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleFloating32(data_value: bytes) -> list[float]:
        entry_count = len(data_value) // 4
        return [float(unpack("<f", data_value[i * 4 : (i + 1) * 4])[0]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleFloating64(data_value: bytes) -> list[float]:
        entry_count = len(data_value) // 8
        return [float(unpack("<d", data_value[i * 8 : (i + 1) * 8])[0]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleCurrency(data_value: bytes) -> list[float]:
        entry_count = len(data_value) // 8
        return [unpack("<q", data_value[i * 8 : (i + 1) * 8])[0] / 10000.0 for i in range(entry_count)]

    @staticmethod
    def PtypMultipleFloatingTime(data_value: bytes) -> list[datetime | None]:
        entry_count = len(data_value) // 8
        return [get_floating_time(data_value[i * 8 : (i + 1) * 8]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleInteger64(data_value: bytes) -> list[int]:
        entry_count = len(data_value) // 8
        return [int(unpack("<q", data_value[i * 8 : (i + 1) * 8])[0]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleString(data_value: bytes | list[bytes]) -> list[str]:
        if isinstance(data_value, list):
            return [
                item.decode("utf-16-le", errors="replace").replace("\x00", "")
                for item in data_value
                if item is not None
            ]
        if not data_value:
            return []
        decoded = data_value.decode("utf-16-le", errors="replace")
        return [part for part in decoded.split("\x00") if part]

    @staticmethod
    def PtypMultipleString8(data_value: bytes | list[bytes], codepage: int | None = None) -> list[str]:
        if isinstance(data_value, list):
            return [decode_string8(item, codepage=codepage) for item in data_value if item is not None]
        if not data_value:
            return []
        return [decode_string8(part, codepage=codepage) for part in data_value.split(b"\x00") if part]

    @staticmethod
    def PtypMultipleTime(data_value: bytes) -> list[datetime | None]:
        entry_count = len(data_value) // 8
        return [get_time(data_value[i * 8 : (i + 1) * 8]) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleGuid(data_value: bytes) -> list[str]:
        entry_count = len(data_value) // 16
        return [str(UUID(bytes_le=data_value[i * 16 : (i + 1) * 16])) for i in range(entry_count)]

    @staticmethod
    def PtypMultipleBinary(data_value: bytes | list[bytes]) -> list[bytes]:
        if isinstance(data_value, list):
            return [item for item in data_value if item is not None]
        return [data_value] if data_value else []


def get_floating_time(data_value: bytes) -> datetime | None:
    """Convert an 8-byte OLE Automation floating-point date to UTC datetime."""
    if not data_value or len(data_value) < 8:
        return None
    days = unpack("<d", data_value[:8])[0]
    try:
        return _OLE_TIME_EPOCH + timedelta(days=days)
    except (OverflowError, ValueError):
        return None


def get_time(data_value: bytes) -> datetime | None:
    """Convert an 8-byte Windows FILETIME to timezone-aware UTC datetime."""
    if not data_value or len(data_value) < 8:
        return None
    filetime = unpack("<Q", data_value[:8])[0]
    if filetime == 0:
        return None
    try:
        return _FILETIME_EPOCH + timedelta(microseconds=filetime // 10)
    except (OverflowError, ValueError):
        return None


def get_multi_value_offsets(data_value: bytes) -> tuple[int, list[int]]:
    """Parse MS-OXMSG multi-value property offset metadata."""
    if len(data_value) < 4:
        return 0, []

    ul_count = int(unpack("<I", data_value[:4])[0])
    if ul_count == 0:
        return 0, []
    if ul_count == 1:
        rgul_data_offsets = [8]
    else:
        rgul_data_offsets = []
        for i in range(ul_count):
            offset_pos = 4 + i * 4
            if offset_pos + 4 > len(data_value):
                break
            offset = int(unpack("<I", data_value[offset_pos : offset_pos + 4])[0])
            if offset < 4 or offset > len(data_value):
                break
            rgul_data_offsets.append(offset)

        if len(rgul_data_offsets) != ul_count:
            rgul_data_offsets = []
            for i in range(ul_count):
                offset_pos = 4 + i * 8
                if offset_pos + 8 > len(data_value):
                    break
                offset = int(unpack("<Q", data_value[offset_pos : offset_pos + 8])[0])
                if offset > len(data_value):
                    break
                rgul_data_offsets.append(offset)

    rgul_data_offsets.append(len(data_value))
    return ul_count, rgul_data_offsets
