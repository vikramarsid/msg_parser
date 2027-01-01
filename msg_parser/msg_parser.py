"""Core Microsoft Outlook MSG file parser (MS-OXMSG).

References:
- https://learn.microsoft.com/en-us/openspecs/exchange_server_protocols/ms-oxmsg/
- https://learn.microsoft.com/en-us/openspecs/exchange_server_protocols/ms-oxprops/
"""

from __future__ import annotations

import base64
import email
import email.header
import email.utils
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path
from struct import unpack
from typing import Any

from olefile import OleFileIO, isOleFile

from .data_models import DataModel, decode_html_bytes, get_multi_value_offsets
from .email_builder import EmailFormatter, get_header_ci, sanitize_filename
from .properties.ms_props_id_map import PROPS_ID_MAP

TOP_LEVEL_HEADER_SIZE = 32
EMBEDDED_MSG_HEADER_SIZE = 24
RECIPIENT_HEADER_SIZE = 8
ATTACHMENT_HEADER_SIZE = 8
DEFAULT_MAX_NESTED_DEPTH = 10
DEFAULT_MAX_STREAM_SIZE = 100 * 1024 * 1024  # 100 MiB safety limit per OLE stream.

_SUBSTG_RE = re.compile(r"^__substg1\.0_([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})(?:-([0-9A-Fa-f]{8}))?$")

# Fixed-length MAPI property types stored inline in __properties_version1.0.
_FIXED_PROPERTY_TYPES = frozenset(
    {
        "0x0002",  # PtypInteger16
        "0x0003",  # PtypInteger32
        "0x0004",  # PtypFloating32
        "0x0005",  # PtypFloating64
        "0x0006",  # PtypCurrency
        "0x0007",  # PtypFloatingTime
        "0x000A",  # PtypErrorCode
        "0x000B",  # PtypBoolean
        "0x0014",  # PtypInteger64
        "0x0040",  # PtypTime
    }
)

_RECIPIENT_TYPE_MAP = {
    0: "ORIGINATOR",
    1: "TO",
    2: "CC",
    3: "BCC",
}


def _read_stream_bounded(ole_file: Any, stream_path: list[str], max_stream_size: int) -> bytes:
    """Read an OLE stream while enforcing a maximum byte limit."""
    stream = ole_file.openstream(stream_path)
    data: bytes = stream.read(max_stream_size + 1)
    if len(data) > max_stream_size:
        joined = "/".join(stream_path)
        raise ValueError(f"OLE stream '{joined}' exceeds maximum allowed size of {max_stream_size} bytes.")
    return data


def _unique_output_path(base_dir: Path, filename: str) -> Path:
    """Return a collision-free path strictly inside ``base_dir``."""
    safe_name = sanitize_filename(filename, default="attachment")
    candidate = (base_dir / safe_name).resolve()
    if base_dir not in candidate.parents:
        raise ValueError(f"Unsafe attachment filename resolves outside target directory: {filename!r}")

    if not candidate.exists():
        return candidate

    stem, suffix = os.path.splitext(safe_name)
    counter = 1
    while True:
        numbered = f"{stem}_{counter}{suffix}"
        candidate = (base_dir / numbered).resolve()
        if base_dir not in candidate.parents:
            raise ValueError(f"Unsafe attachment filename resolves outside target directory: {numbered!r}")
        if not candidate.exists():
            return candidate
        counter += 1


class Message:
    """Parsed representation of an MSG message (top-level or embedded)."""

    def __init__(
        self,
        directory_entries: dict[str, Any],
        path_prefix: tuple[str, ...] = (),
        header_size: int = TOP_LEVEL_HEADER_SIZE,
        parent_codepage: int | None = None,
        depth: int = 0,
        max_depth: int = DEFAULT_MAX_NESTED_DEPTH,
        max_stream_size: int = DEFAULT_MAX_STREAM_SIZE,
    ) -> None:
        if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 0:
            raise ValueError("max_depth must be a non-negative integer.")
        if isinstance(max_stream_size, bool) or not isinstance(max_stream_size, int) or max_stream_size <= 0:
            raise ValueError("max_stream_size must be a positive integer.")

        self._path_prefix = path_prefix
        self._header_size = header_size
        self._depth = depth
        self._max_depth = max_depth
        self._max_stream_size = max_stream_size
        self.next_recipient_id: int | None = None
        self.next_attachment_id: int | None = None
        self.recipient_count: int | None = None
        self.attachment_count: int | None = None
        self.property_entries_count: int = 0

        self._streams = self._process_directory_entries(directory_entries)
        self._fixed_properties = self._parse_property_stream(
            self._streams.get("property_stream"),
            header_size=self._header_size,
            path_prefix=self._path_prefix,
            is_message=True,
        )

        codepage = self._fixed_properties.get("InternetCodepage") or self._fixed_properties.get("MessageCodepage")
        self.codepage: int | None = codepage if isinstance(codepage, int) else parent_codepage
        self._data_model = DataModel(codepage=self.codepage)

        self.properties: dict[str, Any] = self._get_properties()
        self.recipients: dict[str, Any] = self._get_recipients()
        self.attachments: dict[str, Any] = self._get_attachments()

    def as_dict(self) -> dict[str, Any]:
        """Return message attributes and properties as a dictionary."""
        message_dict: dict[str, Any] = {
            "attachments": self.attachments,
            "recipients": self.recipients,
        }
        message_dict.update(self.properties)
        return message_dict

    def _parse_property_stream(
        self,
        entry: Any,
        header_size: int,
        path_prefix: tuple[str, ...],
        is_message: bool = False,
    ) -> dict[str, Any]:
        """Parse fixed-length properties from a ``__properties_version1.0`` stream."""
        if entry is None:
            return {}

        stream_path = [*path_prefix, entry.name]
        try:
            version_stream_data = _read_stream_bounded(entry.olefile, stream_path, self._max_stream_size)
        except OSError:
            return {}

        if not version_stream_data or len(version_stream_data) < header_size:
            return {}

        if is_message and header_size >= EMBEDDED_MSG_HEADER_SIZE:
            _, next_r, next_a, cnt_r, cnt_a = unpack("<8sIIII", version_stream_data[:24])
            self.next_recipient_id = next_r
            self.next_attachment_id = next_a
            self.recipient_count = cnt_r
            self.attachment_count = cnt_a

        data_len = len(version_stream_data) - header_size
        entry_count = data_len // 16
        if is_message:
            self.property_entries_count = entry_count

        model = DataModel()
        parsed: dict[str, Any] = {}
        for idx in range(entry_count):
            offset = header_size + idx * 16
            prop_tag, _flags, value_bytes = unpack("<II8s", version_stream_data[offset : offset + 16])
            prop_type_hex = f"0x{prop_tag & 0xFFFF:04X}"
            if prop_type_hex not in _FIXED_PROPERTY_TYPES:
                continue

            prop_id_hex = f"0x{(prop_tag >> 16) & 0xFFFF:04X}"
            prop_details = PROPS_ID_MAP.get(prop_id_hex)
            if not prop_details:
                continue

            prop_name = prop_details["name"]
            decoded = model.get_value(value_bytes, data_type=prop_type_hex)
            if decoded is not None:
                parsed[prop_name] = decoded

        return parsed

    @staticmethod
    def _process_directory_entries(directory_entries: dict[str, Any]) -> dict[str, Any]:
        streams: dict[str, Any] = {
            "properties": {},
            "recipients": {},
            "attachments": {},
            "property_stream": None,
        }
        for name, stream in directory_entries.items():
            if name == "__properties_version1.0":
                streams["property_stream"] = stream
            elif "__substg1.0_" in name:
                streams["properties"][name] = stream
            elif "__attach_" in name:
                streams["attachments"][name] = stream
            elif "__recip_" in name:
                streams["recipients"][name] = stream

        return streams

    def _collect_substg_properties(
        self,
        entries: list[Any],
        base_path: tuple[str, ...],
        codepage: int | None,
    ) -> dict[str, Any]:
        """Extract and decode ``__substg1.0_*`` streams within a storage."""
        props: dict[str, Any] = {}
        multivalue_groups: dict[tuple[str, str], list[tuple[int, bytes]]] = {}

        for entry in entries:
            match = _SUBSTG_RE.match(entry.name)
            if not match:
                continue

            prop_id_hex = f"0x{match.group(1).upper()}"
            # Always prefer the actual type code from the stream name (fixes #98).
            stream_type_hex = f"0x{match.group(2).upper()}"
            mv_index = match.group(3)

            prop_details = PROPS_ID_MAP.get(prop_id_hex)
            if not prop_details:
                continue

            stream_path = [*base_path, entry.name]
            try:
                raw_content = _read_stream_bounded(entry.olefile, stream_path, self._max_stream_size)
            except OSError:
                continue

            if mv_index is not None:
                key = (prop_details["name"], stream_type_hex)
                multivalue_groups.setdefault(key, []).append((int(mv_index, 16), raw_content))
                continue

            prop_name = prop_details["name"]
            if prop_name == "AttachDataObject":
                # Keep raw binary attachment bytes untouched (fixes #218).
                props[prop_name] = raw_content
                continue

            if prop_name == "Html" and stream_type_hex == "0x0102":
                props[prop_name] = decode_html_bytes(raw_content, codepage=codepage)
                continue

            if mv_index is None and stream_type_hex in ("0x101E", "0x101F", "0x1102"):
                ul_count, offsets = get_multi_value_offsets(raw_content)
                if ul_count == 0:
                    props[prop_name] = []
                    continue
                if len(offsets) >= ul_count:
                    values = [
                        raw_content[offsets[i] : offsets[i + 1]]
                        for i in range(ul_count)
                        if offsets[i] <= offsets[i + 1] <= len(raw_content)
                    ]
                    value = self._data_model.get_value(values, data_type=stream_type_hex, codepage=codepage)
                    if value is not None:
                        props[prop_name] = value
                    continue

            # Skip multi-value offset header streams (0x1xxx without -ZZZZZZZZ suffix)
            # when per-element streams are already present.
            if stream_type_hex.startswith("0x1") and prop_name in props:
                continue

            prop_type = stream_type_hex or prop_details.get("data_type")
            if not prop_type:
                continue

            value = self._data_model.get_value(raw_content, data_type=prop_type, codepage=codepage)
            if value is not None:
                props[prop_name] = value

        for (prop_name, stream_type_hex), items in multivalue_groups.items():
            ordered_raw = [raw for _, raw in sorted(items, key=lambda pair: pair[0])]
            value = self._data_model.get_value(ordered_raw, data_type=stream_type_hex, codepage=codepage)
            if value is not None:
                props[prop_name] = value

        return props

    def _get_properties(self) -> dict[str, Any]:
        property_entries = dict(self._fixed_properties)
        raw_entries = list(self._streams.get("properties", {}).values())
        substg_props = self._collect_substg_properties(raw_entries, base_path=self._path_prefix, codepage=self.codepage)
        property_entries.update(substg_props)
        return property_entries

    def _get_recipients(self) -> dict[str, Any]:
        recipient_storages = self._streams.get("recipients", {})
        recipient_entries: dict[str, Any] = {}

        for directory_name, storage in recipient_storages.items():
            if "__recip_version1.0_" not in directory_name:
                continue

            kids = getattr(storage, "kids", None)
            if not kids:
                continue

            recip_path = (*self._path_prefix, directory_name)
            kids_dict = getattr(storage, "kids_dict", {})
            recip_props = self._parse_property_stream(
                kids_dict.get("__properties_version1.0"),
                header_size=RECIPIENT_HEADER_SIZE,
                path_prefix=recip_path,
                is_message=False,
            )
            recip_codepage = recip_props.get("InternetCodepage") or recip_props.get("MessageCodepage")
            effective_cp = recip_codepage if isinstance(recip_codepage, int) else self.codepage
            recip_props.update(self._collect_substg_properties(kids, base_path=recip_path, codepage=effective_cp))

            recipient_key = recip_props.get("EmailAddress") or recip_props.get("SmtpAddress") or directory_name
            # Avoid silently overwriting duplicate recipient keys.
            if recipient_key in recipient_entries:
                recipient_key = directory_name
            recipient_entries[recipient_key] = recip_props

        return recipient_entries

    def _get_attachments(self) -> dict[str, Any]:
        attachment_storages = self._streams.get("attachments", {})
        attachment_entries: dict[str, Any] = {}

        for directory_name, storage in attachment_storages.items():
            if "__attach_version1.0_" not in directory_name:
                continue

            kids = getattr(storage, "kids", None)
            if not kids:
                continue

            attach_path = (*self._path_prefix, directory_name)
            kids_dict = getattr(storage, "kids_dict", {})
            attach_props = self._parse_property_stream(
                kids_dict.get("__properties_version1.0"),
                header_size=ATTACHMENT_HEADER_SIZE,
                path_prefix=attach_path,
                is_message=False,
            )
            attach_codepage = attach_props.get("InternetCodepage") or attach_props.get("MessageCodepage")
            effective_cp = attach_codepage if isinstance(attach_codepage, int) else self.codepage

            stream_entries = []
            for child in kids:
                child_kids = getattr(child, "kids", None)
                if child_kids:
                    if self._depth < self._max_depth:
                        embedded_path = (*attach_path, child.name)
                        embedded_message = Message(
                            child.kids_dict,
                            path_prefix=embedded_path,
                            header_size=EMBEDDED_MSG_HEADER_SIZE,
                            parent_codepage=self.codepage,
                            depth=self._depth + 1,
                            max_depth=self._max_depth,
                            max_stream_size=self._max_stream_size,
                        )
                        attach_props["EmbeddedMessage"] = {
                            "properties": embedded_message.properties,
                            "recipients": embedded_message.recipients,
                            "attachments": embedded_message.attachments,
                        }
                else:
                    stream_entries.append(child)

            attach_props.update(
                self._collect_substg_properties(stream_entries, base_path=attach_path, codepage=effective_cp)
            )
            attachment_entries[directory_name] = attach_props

        return attachment_entries

    def __repr__(self) -> str:
        identifier = self.properties.get("InternetMessageId") or self.properties.get("Subject")
        return f"Message [{identifier}]"


class Recipient:
    """Structured representation of a single MSG recipient."""

    def __init__(self, recipients_properties: dict[str, Any]) -> None:
        self.AddressType: str | None = recipients_properties.get("AddressType")
        self.Account: str | None = recipients_properties.get("Account")
        self.EmailAddress: str | None = recipients_properties.get("SmtpAddress") or recipients_properties.get(
            "EmailAddress"
        )
        self.DisplayName: str | None = recipients_properties.get("DisplayName")
        self.ObjectType: int | None = recipients_properties.get("ObjectType")
        raw_type = recipients_properties.get("RecipientType")
        if isinstance(raw_type, int):
            self.RecipientType: str | int | None = _RECIPIENT_TYPE_MAP.get(raw_type, raw_type)
        else:
            self.RecipientType = raw_type

    def to_dict(self) -> dict[str, Any]:
        """Return recipient metadata as a JSON-serializable dictionary."""
        return {
            "DisplayName": self.DisplayName,
            "EmailAddress": self.EmailAddress,
            "AddressType": self.AddressType,
            "Account": self.Account,
            "ObjectType": self.ObjectType,
            "RecipientType": self.RecipientType,
        }

    def __repr__(self) -> str:
        return f"{self.DisplayName} ({self.EmailAddress})"


class Attachment:
    """Structured representation of a single MSG attachment."""

    def __init__(self, attachment_properties: dict[str, Any]) -> None:
        self.DisplayName: str | None = attachment_properties.get("DisplayName")
        self.AttachEncoding: bytes | None = attachment_properties.get("AttachEncoding")
        self.AttachContentId: str | None = attachment_properties.get("AttachContentId")
        self.AttachMethod: int | None = attachment_properties.get("AttachMethod")
        self.AttachFilename: str | None = attachment_properties.get("AttachFilename")
        self.AttachLongFilename: str | None = attachment_properties.get("AttachLongFilename")
        self.AttachmentHidden: bool = bool(attachment_properties.get("AttachmentHidden", False))
        self.data: bytes | None = attachment_properties.get("AttachDataObject")
        self.EmbeddedMessage: dict[str, Any] | None = attachment_properties.get("EmbeddedMessage")
        self.is_embedded_message: bool = self.EmbeddedMessage is not None

        raw_size = attachment_properties.get("AttachSize")
        if raw_size is None:
            raw_size = attachment_properties.get("AttachmentSize")
        if raw_size is None and isinstance(self.data, (bytes, bytearray)):
            raw_size = len(self.data)
        self.AttachSize: int | None = raw_size if isinstance(raw_size, int) else None
        self.AttachmentSize: str = format_size(self.AttachSize)

        raw_filename = self.AttachLongFilename or self.AttachFilename or self.DisplayName
        if raw_filename:
            self.Filename = sanitize_filename(raw_filename, default=f"[NoFilename_Method{self.AttachMethod}]")
        else:
            self.Filename = f"[NoFilename_Method{self.AttachMethod}]"

        self.AttachMimeTag: str = attachment_properties.get("AttachMimeTag") or "application/octet-stream"
        self.AttachExtension: str | None = attachment_properties.get("AttachExtension")

    def to_dict(self, include_data: bool = False) -> dict[str, Any]:
        """Return attachment metadata as a JSON-serializable dictionary."""
        result: dict[str, Any] = {
            "Filename": self.Filename,
            "DisplayName": self.DisplayName,
            "AttachMimeTag": self.AttachMimeTag,
            "AttachMethod": self.AttachMethod,
            "AttachSize": self.AttachSize,
            "AttachmentSize": self.AttachmentSize,
            "AttachContentId": self.AttachContentId,
            "AttachExtension": self.AttachExtension,
            "AttachmentHidden": self.AttachmentHidden,
            "is_embedded_message": self.is_embedded_message,
        }
        if include_data and self.data is not None:
            result["data"] = base64.b64encode(self.data).decode("ascii")
        return result

    def __repr__(self) -> str:
        data_len = len(self.data) if self.data is not None else 0
        return f"{self.Filename} ({self.AttachmentSize} / {data_len})"


def _json_default(obj: Any) -> Any:
    """JSON serializer helper for datetime, bytes, and model objects."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (bytes, bytearray)):
        return base64.b64encode(bytes(obj)).decode("ascii")
    if isinstance(obj, (Recipient, Attachment)):
        return obj.to_dict()
    if isinstance(obj, Message):
        return obj.as_dict()
    return str(obj)


class MsOxMessage:
    """High-level parser for Microsoft Outlook ``.msg`` files."""

    def __init__(
        self,
        msg_file_path: str | os.PathLike[str] | io.BufferedIOBase | io.RawIOBase,
        max_depth: int = DEFAULT_MAX_NESTED_DEPTH,
        max_stream_size: int = DEFAULT_MAX_STREAM_SIZE,
    ) -> None:
        self.msg_file_path = msg_file_path
        self.include_attachment_data = False
        self.max_depth = max_depth
        self.max_stream_size = max_stream_size

        if not self.is_valid_msg_file():
            raise ValueError("Invalid file provided, please provide a valid Microsoft Outlook MSG file.")

        with OleFileIO(msg_file_path) as ole_file:
            kids_dict = ole_file.root.kids_dict
            self._message = Message(
                kids_dict,
                max_depth=self.max_depth,
                max_stream_size=self.max_stream_size,
            )
            self._message_dict = self._message.as_dict()

            self._set_properties()
            self._set_recipients()
            self._set_attachments()

    @classmethod
    def from_bytes(
        cls,
        data: bytes | bytearray,
        max_depth: int = DEFAULT_MAX_NESTED_DEPTH,
        max_stream_size: int = DEFAULT_MAX_STREAM_SIZE,
    ) -> MsOxMessage:
        """Parse an MSG message directly from in-memory bytes."""
        return cls(io.BytesIO(data), max_depth=max_depth, max_stream_size=max_stream_size)

    def get_properties(self) -> dict[str, Any]:
        """Return parsed message properties with structured recipients and attachments."""
        properties: dict[str, Any] = {}
        for key, value in self._message_dict.items():
            if key == "attachments" and value:
                properties["attachments"] = self.attachments
            elif key == "recipients" and value:
                properties["recipients"] = self.recipients
            else:
                properties[key] = value
        return properties

    def get_properties_as_dict(self) -> Message:
        """Return the underlying :class:`Message` object."""
        return self._message

    def to_dict(self, include_attachment_data: bool = False) -> dict[str, Any]:
        """Return a clean, high-level, JSON-serializable message dictionary."""
        return {
            "subject": self.subject,
            "sender": self.sender,
            "to": self.to,
            "cc": self.cc,
            "bcc": self.bcc,
            "reply_to": self.reply_to,
            "message_id": self.message_id,
            "created_date": self.created_date.isoformat()
            if isinstance(self.created_date, datetime)
            else self.created_date,
            "sent_date": self.sent_date.isoformat() if isinstance(self.sent_date, datetime) else self.sent_date,
            "received_date": self.received_date.isoformat()
            if isinstance(self.received_date, datetime)
            else self.received_date,
            "plain_body": self.plain_body,
            "html_body": self.html_body,
            "body": self.body,
            "recipients": [r.to_dict() for r in self.recipients],
            "attachments": [a.to_dict(include_data=include_attachment_data) for a in self.attachments],
            "headers": self.header_dict,
        }

    def get_rtf_body(self) -> str | None:
        """Lazily decompress and return the RTF body if ``compressed-rtf`` is installed."""
        rtf_compressed = self._message.properties.get("RtfCompressed")
        if not rtf_compressed:
            return None
        try:
            import compressed_rtf
        except ImportError:
            return None
        try:
            decompressed = compressed_rtf.decompress(rtf_compressed)
            return (
                decompressed.decode("utf-8", errors="replace") if isinstance(decompressed, bytes) else str(decompressed)
            )
        except Exception:
            return None

    def get_message_as_json(
        self,
        include_attachment_data: bool | None = None,
        indent: int | None = 2,
    ) -> str:
        """Serialize the parsed message as a valid UTF-8 JSON string.

        Binary values (and attachment payloads when ``include_attachment_data`` is
        ``False``) are handled safely without mutating internal message state.
        """
        include_data = self.include_attachment_data if include_attachment_data is None else include_attachment_data
        payload = self._build_json_payload(self._message_dict, include_attachment_data=include_data)
        return json.dumps(payload, default=_json_default, ensure_ascii=False, indent=indent)

    @classmethod
    def _build_json_payload(cls, node: Any, include_attachment_data: bool) -> Any:
        if isinstance(node, dict):
            return {
                key: (
                    None
                    if key == "AttachDataObject" and not include_attachment_data
                    else cls._build_json_payload(value, include_attachment_data)
                )
                for key, value in node.items()
            }
        if isinstance(node, list):
            return [cls._build_json_payload(item, include_attachment_data) for item in node]
        return node

    def get_email_mime_content(self) -> str:
        """Return the message formatted as an RFC 2822 EML string."""
        return EmailFormatter(self).build_email()

    def save_email_file(
        self,
        file_path: str | os.PathLike[str],
        file_name: str | None = None,
    ) -> str:
        """Save the message as an ``.eml`` file and return the saved path."""
        return EmailFormatter(self).save_file(file_path, file_name)

    def save_attachments(self, output_dir: str | os.PathLike[str]) -> list[str]:
        """Safely extract all binary file attachments into ``output_dir``.

        Filenames are sanitized against path traversal and deduplicated with
        numeric suffixes when collisions occur. Returns the list of saved paths.
        """
        base_dir = Path(output_dir).resolve()
        base_dir.mkdir(parents=True, exist_ok=True)
        saved_paths: list[str] = []

        for attachment in self.attachments:
            if attachment.data is None:
                continue
            target = _unique_output_path(base_dir, attachment.Filename)
            target.write_bytes(attachment.data)
            saved_paths.append(str(target))

        return saved_paths

    def _set_properties(self) -> None:
        property_values = self._message.properties

        self.subject: str | None = property_values.get("Subject")

        raw_header = property_values.get("TransportMessageHeaders")
        self.header = parse_email_headers(raw_header, raw=True)
        self.header_dict: dict[str, Any] = parse_email_headers(raw_header) or {}

        self.created_date = property_values.get("CreationTime")
        self.received_date = property_values.get("ReceiptTime") or property_values.get("MessageDeliveryTime")

        self.sent_date = (
            property_values.get("DeliverTime")
            or property_values.get("ClientSubmitTime")
            or get_header_ci(self.header_dict, "Date")
            or property_values.get("MessageDeliveryTime")
            or self.created_date
        )

        self.sender = (
            get_header_ci(self.header_dict, "From")
            or property_values.get("SenderSmtpAddress")
            or property_values.get("SenderRepresentingSmtpAddress")
            or property_values.get("SenderEmailAddress")
            or property_values.get("SenderName")
            or property_values.get("SentRepresentingName")
            or None
        )

        self.reply_to = (
            get_header_ci(self.header_dict, "Reply-To") or property_values.get("ReplyRecipientNames") or None
        )

        self.message_id = (
            property_values.get("InternetMessageId") or get_header_ci(self.header_dict, "Message-ID") or None
        )

        self.to = (
            get_header_ci(self.header_dict, "To")
            or property_values.get("DisplayTo")
            or property_values.get("ReceivedRepresentingSmtpAddress")
            or None
        )

        self.cc = get_header_ci(self.header_dict, "CC") or property_values.get("DisplayCc") or None

        self.bcc = get_header_ci(self.header_dict, "BCC") or property_values.get("DisplayBcc") or None

        raw_html = property_values.get("Html")
        if isinstance(raw_html, bytes):
            self.html_body: str | None = decode_html_bytes(raw_html, codepage=self._message.codepage)
        else:
            self.html_body = raw_html or None

        raw_plain = property_values.get("Body")
        if isinstance(raw_plain, bytes):
            self.plain_body: str | None = raw_plain.decode("utf-8", errors="replace")
        else:
            self.plain_body = raw_plain or None

        # Prefer HTML over plain text; lazily decompress RTF only if neither is present.
        self.body: str | None = self.html_body or self.plain_body or self.get_rtf_body()

    def _set_recipients(self) -> None:
        recipients = self._message.recipients
        self.recipients: list[Recipient] = []

        to_str = ", ".join(self.to) if isinstance(self.to, list) else (self.to or "")
        cc_str = ", ".join(self.cc) if isinstance(self.cc, list) else (self.cc or "")
        bcc_str = ", ".join(self.bcc) if isinstance(self.bcc, list) else (self.bcc or "")
        reply_to_str = ", ".join(self.reply_to) if isinstance(self.reply_to, list) else (self.reply_to or "")

        for recipient_name, recipient_data in recipients.items():
            recip = dict(recipient_data)
            if recip.get("RecipientType") is None:
                if to_str and recipient_name in to_str:
                    recip["RecipientType"] = "TO"
                elif cc_str and recipient_name in cc_str:
                    recip["RecipientType"] = "CC"
                elif bcc_str and recipient_name in bcc_str:
                    recip["RecipientType"] = "BCC"
                elif reply_to_str and recipient_name in reply_to_str:
                    recip["RecipientType"] = "ReplyTo"
            self.recipients.append(Recipient(recip))

    def _set_attachments(self) -> None:
        attachments = self._message.attachments
        self.attachments: list[Attachment] = [Attachment(attach) for attach in attachments.values()]

    def is_valid_msg_file(self) -> bool:
        """Return ``True`` if ``msg_file_path`` references a valid OLE/MSG file."""
        target = self.msg_file_path

        if isinstance(target, (str, os.PathLike)):
            path = Path(target)
            if not path.is_file():
                return False
            try:
                return bool(isOleFile(str(path)))
            except OSError:
                return False

        # Reject text-mode file handles cleanly instead of triggering UnicodeDecodeError.
        if isinstance(target, io.TextIOBase):
            raise TypeError("Text-mode file objects are not supported; open MSG files in binary mode ('rb').")

        if hasattr(target, "read"):
            pos: int | None = None
            try:
                if hasattr(target, "tell") and hasattr(target, "seek"):
                    pos = target.tell()
                return bool(isOleFile(target))
            except (OSError, TypeError, ValueError, UnicodeDecodeError):
                return False
            finally:
                if pos is not None and hasattr(target, "seek"):
                    target.seek(pos)

        return False

    def __repr__(self) -> str:
        return (
            f"MsOxMessage(subject={self.subject!r}, sender={self.sender!r}, "
            f"recipients={len(self.recipients)}, attachments={len(self.attachments)})"
        )


def format_size(num: int | float | None, suffix: str = "B") -> str:
    """Format a byte count into a human-readable string."""
    if num is None or num < 0:
        return "unknown"
    size = float(num)
    for unit in ["", "Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi"]:
        if abs(size) < 1024.0:
            return f"{size:3.1f}{unit}{suffix}"
        size /= 1024.0
    return f"{size:.1f}Yi{suffix}"


def _decode_mime_header_value(raw_value: str) -> str:
    """Decode RFC 2047 encoded words in an email header string."""
    try:
        return str(email.header.make_header(email.header.decode_header(raw_value)))
    except Exception:
        return raw_value


def parse_email_headers(header: str | bytes | None, raw: bool = False) -> Any:
    """Parse raw RFC 2822 transport message headers into a dictionary or Message."""
    if not header:
        return None

    header_str = header.decode("utf-8", errors="replace") if isinstance(header, bytes) else header
    headers = email.message_from_string(header_str)
    if raw:
        return headers

    parsed_headers: dict[str, Any] = {key: _decode_mime_header_value(value) for key, value in headers.items()}

    email_address_headers: dict[str, list[str]] = {
        "To": [],
        "From": [],
        "CC": [],
        "BCC": [],
        "Reply-To": [],
    }

    for addr_header in email_address_headers:
        raw_values = headers.get_all(addr_header, [])
        if not raw_values:
            continue
        for name, email_address in email.utils.getaddresses(raw_values):
            decoded_name = _decode_mime_header_value(name).strip() if name else ""
            if decoded_name:
                email_address_headers[addr_header].append(f"{decoded_name} <{email_address}>")
            elif email_address:
                email_address_headers[addr_header].append(email_address)

    for addr_header, formatted in email_address_headers.items():
        if formatted:
            parsed_headers[addr_header] = formatted

    return parsed_headers
