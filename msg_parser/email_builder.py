"""Build and save RFC 2822 / MIME EML files from parsed MsOxMessage objects."""

from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime
from email import encoders
from email.header import Header
from email.mime.audio import MIMEAudio
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import format_datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .msg_parser import Attachment, MsOxMessage

_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_CRLF_RE = re.compile(r"[\r\n]+")
_HTML_TAG_RE = re.compile(r"<\s*(?:!doctype\s+html|html[\s>])", re.IGNORECASE)
_WHITESPACE_COLLAPSE_RE = re.compile(r"\s+")
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def _strip_crlf(value: str) -> str:
    """Remove CR/LF characters to prevent email header injection."""
    return _CRLF_RE.sub(" ", value).strip()


def get_header_ci(header_dict: dict[str, Any], name: str) -> Any:
    """Look up a header value case-insensitively."""
    if name in header_dict:
        return header_dict[name]
    lower = name.lower()
    for key, value in header_dict.items():
        if isinstance(key, str) and key.lower() == lower:
            return value
    return None


def sanitize_filename(name: str | None, default: str = "message", max_length: int = 200) -> str:
    """Sanitize an untrusted string into a safe cross-platform basename."""
    if not name:
        return default

    # Strip directory components using both POSIX and Windows separators.
    normalized = str(name).replace("\\", "/")
    base = normalized.rsplit("/", 1)[-1]

    # Replace prohibited filesystem and control characters.
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("_", base)
    cleaned = _WHITESPACE_COLLAPSE_RE.sub(" ", cleaned).strip(" .")

    if not cleaned or cleaned in {".", ".."}:
        return default

    stem = cleaned.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    if len(cleaned) > max_length:
        root, ext = os.path.splitext(cleaned)
        if len(ext) < max_length // 2:
            cleaned = root[: max_length - len(ext)].rstrip(" .") + ext
        else:
            cleaned = cleaned[:max_length].rstrip(" .")

    return cleaned or default


def _is_html_body(body_content: str) -> bool:
    """Detect whether a decoded body string contains HTML markup."""
    return bool(_HTML_TAG_RE.search(body_content))


def _resolve_mime_type(mime_tag: str | None) -> tuple[str, str]:
    """Safely split a MIME type string into (maintype, subtype)."""
    if not mime_tag or "/" not in mime_tag:
        return "application", "octet-stream"
    maintype, subtype = mime_tag.split("/", 1)
    maintype = maintype.strip().lower() or "application"
    subtype = subtype.split(";", 1)[0].strip().lower() or "octet-stream"
    return maintype, subtype


class EmailFormatter:
    """Convert a parsed :class:`MsOxMessage` into an RFC 2822 EML message."""

    def __init__(self, msg_object: MsOxMessage) -> None:
        self.msg_obj = msg_object
        self.message = MIMEMultipart()

    def build_email(self) -> str:
        """Assemble the MIME message and return it as a serialized string."""
        self.message = MIMEMultipart()
        header_dict = self.msg_obj.header_dict or {}

        message_id = self.msg_obj.message_id or get_header_ci(header_dict, "Message-ID")
        if message_id:
            self.message["Message-ID"] = _strip_crlf(str(message_id))

        references = get_header_ci(header_dict, "References")
        if references:
            self.message["References"] = _strip_crlf(str(references))

        in_reply_to = get_header_ci(header_dict, "In-Reply-To")
        if in_reply_to:
            self.message["In-Reply-To"] = _strip_crlf(str(in_reply_to))

        subject = _strip_crlf(str(self.msg_obj.subject)) if self.msg_obj.subject else ""
        self.message["Subject"] = Header(subject, charset="UTF-8").encode()

        sent_date = self.msg_obj.sent_date
        if isinstance(sent_date, datetime):
            self.message["Date"] = format_datetime(sent_date)
        elif sent_date:
            self.message["Date"] = _strip_crlf(str(sent_date))

        from_address = flatten_list(self.msg_obj.sender)
        if from_address:
            self.message["From"] = _strip_crlf(from_address)

        to_address = flatten_list(get_header_ci(header_dict, "To") or self.msg_obj.to)
        if to_address:
            self.message["To"] = _strip_crlf(to_address)

        cc_address = flatten_list(get_header_ci(header_dict, "CC") or self.msg_obj.cc)
        if cc_address:
            self.message["CC"] = _strip_crlf(cc_address)

        bcc_address = flatten_list(get_header_ci(header_dict, "BCC") or self.msg_obj.bcc)
        if bcc_address:
            self.message["BCC"] = _strip_crlf(bcc_address)

        reply_to = flatten_list(self.msg_obj.reply_to)
        if reply_to:
            self.message["Reply-To"] = _strip_crlf(reply_to)
        elif from_address:
            self.message["Reply-To"] = _strip_crlf(from_address)

        body_content = self.msg_obj.body
        if isinstance(body_content, bytes):
            body_content = body_content.decode("utf-8", errors="replace")

        if body_content:
            body_type = "html" if _is_html_body(body_content) else "plain"
            body_part = MIMEText(_text=body_content, _subtype=body_type, _charset="UTF-8")
        else:
            body_part = MIMEText(_text="", _subtype="plain", _charset="UTF-8")
        self.message.attach(body_part)

        self.message.preamble = "You will not see this in a MIME-aware mail reader.\n"

        attachments = self.msg_obj.attachments or []
        if attachments:
            self._process_attachments(attachments)

        return self.message.as_string()

    def save_file(
        self,
        file_path: str | os.PathLike[str],
        file_name: str | None = None,
    ) -> str:
        """Save the formatted email as an ``.eml`` file and return its path.

        If ``file_path`` points to a directory, the file is created inside it using
        ``file_name`` (when provided) or a sanitized version of the message subject.
        If ``file_path`` does not point to an existing directory and ``file_name`` is
        omitted, it is treated as the destination ``.eml`` file path.
        """
        eml_content = self.build_email()
        target = Path(file_path)

        if file_name is None and not target.is_dir() and target.suffix.lower() == ".eml":
            eml_file_path = target.resolve()
            if not eml_file_path.parent.is_dir():
                raise FileNotFoundError(f"Target parent directory does not exist: {eml_file_path.parent}")
        else:
            base_dir = target.resolve()
            raw_name = file_name if file_name is not None else (self.msg_obj.subject or "message")

            safe_name = sanitize_filename(raw_name, default="message")
            if not safe_name.lower().endswith(".eml"):
                safe_name = f"{safe_name}.eml"

            eml_file_path = (base_dir / safe_name).resolve()
            if base_dir not in eml_file_path.parents:
                raise ValueError(f"Unsafe output filename resolves outside target directory: {raw_name!r}")

        with open(eml_file_path, mode="w", encoding="utf-8", newline="") as eml_file:
            eml_file.write(eml_content)

        return str(eml_file_path)

    def _process_attachments(self, attachments: list[Attachment]) -> None:
        for attachment in attachments:
            data = attachment.data
            if data is None:
                continue

            maintype, subtype = _resolve_mime_type(attachment.AttachMimeTag)
            attach: MIMEBase

            if maintype == "text" and isinstance(data, str):
                attach = MIMEText(data, _subtype=subtype, _charset="utf-8")
            elif maintype == "text" and isinstance(data, (bytes, bytearray)):
                raw_bytes = bytes(data)
                try:
                    decoded_text = raw_bytes.decode("utf-8")
                    attach = MIMEText(decoded_text, _subtype=subtype, _charset="utf-8")
                except UnicodeDecodeError:
                    attach = MIMEBase(maintype, subtype)
                    attach.set_payload(raw_bytes)
                    encoders.encode_base64(attach)
            elif maintype == "image" and isinstance(data, (bytes, bytearray)):
                try:
                    attach = MIMEImage(bytes(data), _subtype=subtype)
                except TypeError:
                    attach = MIMEBase(maintype, subtype)
                    attach.set_payload(bytes(data))
                    encoders.encode_base64(attach)
            elif maintype == "audio" and isinstance(data, (bytes, bytearray)):
                try:
                    attach = MIMEAudio(bytes(data), _subtype=subtype)
                except TypeError:
                    attach = MIMEBase(maintype, subtype)
                    attach.set_payload(bytes(data))
                    encoders.encode_base64(attach)
            else:
                payload = data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8")
                attach = MIMEBase(maintype, subtype)
                attach.set_payload(bytes(payload))
                encoders.encode_base64(attach)

            base_filename = _strip_crlf(sanitize_filename(attachment.Filename, default="attachment"))
            content_id = attachment.AttachContentId
            if content_id:
                cid = _strip_crlf(str(content_id)).strip("<>")
                attach.add_header("Content-ID", f"<{cid}>")
            else:
                attach.add_header("Content-ID", f"<{base_filename}>")

            is_inline = bool(content_id and (maintype == "image" or getattr(attachment, "AttachmentHidden", False)))
            disposition = "inline" if is_inline else "attachment"
            attach.add_header("Content-Disposition", disposition, filename=base_filename)
            self.message.attach(attach)


def flatten_list(value: Any) -> str | None:
    """Flatten a list of header address strings (or a single string) for MIME headers."""
    if not value:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, list):
        items = [str(item).strip() for item in value if item and str(item).strip()]
        return ", ".join(items) if items else None
    return str(value).strip() or None


def normalize(input_str: str | bytes | list[str | bytes] | None) -> str | list[str] | None:
    """Normalize text values to Unicode strings."""
    if not input_str:
        return None

    def _to_str(value: str | bytes) -> str:
        text = value.decode("utf-8", errors="ignore") if isinstance(value, bytes) else str(value)
        try:
            text.encode("ascii")
            return text
        except UnicodeEncodeError:
            normalized = unicodedata.normalize("NFKD", text)
            if not normalized.strip():
                return text.encode("unicode-escape").decode("utf-8")
            return normalized

    if isinstance(input_str, list):
        return [_to_str(item) for item in input_str]
    return _to_str(input_str)
