"""Comprehensive unit and integration tests for msg_parser."""

from __future__ import annotations

import base64
import email
import io
import json
import os
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import UUID

import pytest

from msg_parser import Attachment, Message, MsOxMessage, Recipient, __version__
from msg_parser.cli import create_parser, main
from msg_parser.data_models import (
    DataModel,
    codepage_to_codec,
    decode_html_bytes,
    decode_string8,
    get_floating_time,
    get_multi_value_offsets,
    get_time,
)
from msg_parser.email_builder import (
    EmailFormatter,
    flatten_list,
    get_header_ci,
    normalize,
    sanitize_filename,
)
from msg_parser.msg_parser import (
    _json_default,
    _read_stream_bounded,
    _unique_output_path,
    format_size,
    parse_email_headers,
)

SCRIPT_PATH = Path(__file__).resolve().parent
TEST_FILES = SCRIPT_PATH / "files"

TEST_NESTED_MSG = TEST_FILES / "outer.msg"
TEST_ATTACHED_EML = TEST_FILES / "other.msg"
TEST_COMPLETE_MSG = TEST_FILES / "complete.msg"


# ---------------------------------------------------------------------------
# Core parsing tests on real MSG fixtures
# ---------------------------------------------------------------------------


class TestMessageParsing:
    def test_complete_msg_properties(self) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        props = msg.get_properties()

        assert props
        assert msg.subject == "Test Multiple attachments complete email!!"
        assert msg.sender == ["Vikram Arsid <admin@fegraph.onmicrosoft.com>"]
        assert msg.message_id is not None
        assert msg.message_id.startswith("<BL0PR1701MB2641")
        assert isinstance(msg.sent_date, datetime)
        assert msg.sent_date.tzinfo == timezone.utc
        assert isinstance(msg.created_date, datetime)
        assert isinstance(msg.received_date, datetime)
        assert msg._message.codepage == 65001
        assert msg.html_body is not None and "<html" in msg.html_body.lower()
        assert msg.plain_body is not None
        assert msg.body == msg.html_body
        assert "MsOxMessage(" in repr(msg)
        assert repr(msg.get_properties_as_dict()).startswith("Message [")

        assert len(msg.recipients) == 4
        assert [r.RecipientType for r in msg.recipients] == ["TO", "TO", "CC", "CC"]
        assert all(isinstance(r, Recipient) for r in msg.recipients)
        assert all(r.EmailAddress for r in msg.recipients)
        assert "qademo@hiddenfire.onmicrosoft.com" in repr(msg.recipients[0])

        assert len(msg.attachments) == 10
        assert all(isinstance(a, Attachment) for a in msg.attachments)

        embedded = [a for a in msg.attachments if a.is_embedded_message]
        files = [a for a in msg.attachments if not a.is_embedded_message]
        assert len(embedded) == 6
        assert len(files) == 4
        assert all(a.AttachMethod == 5 for a in embedded)
        assert all(a.EmbeddedMessage is not None for a in embedded)
        assert all(a.AttachMethod == 1 for a in files)
        assert all(a.data is not None and len(a.data) > 0 for a in files)

        # Verify PDF, JPEG, and DOCX magic headers are uncorrupted (Issue #218).
        by_name = {a.Filename: a for a in files}
        assert by_name["[MS-OXPROPS].pdf"].data.startswith(b"%PDF-")  # type: ignore[union-attr]
        assert by_name["hugues-de-buyer-mimeure-313867-unsplash.jpg"].data.startswith(b"\xff\xd8\xff")  # type: ignore[union-attr]
        assert by_name["[MS-OXPROPS]-181001.docx"].data.startswith(b"PK\x03\x04")  # type: ignore[union-attr]
        assert "319030" in repr(by_name["[MS-OXPROPS]-181001.docx"])

    def test_other_msg_rfc2047_and_nested_attachment(self) -> None:
        msg = MsOxMessage(TEST_ATTACHED_EML)
        assert msg.subject == "投递状态通知 (Failure Notice)"
        assert msg.sender == ["Mail Delivery Subsystem <mailer-daemon@tjdpf.org.cn>"]
        assert msg.cc is None
        assert msg.bcc is None
        assert msg._message.codepage == 936
        assert len(msg.recipients) == 1
        assert msg.recipients[0].EmailAddress == "yosipnps@model.com"
        assert msg.recipients[0].RecipientType == "TO"

        assert len(msg.attachments) == 1
        att = msg.attachments[0]
        assert att.is_embedded_message is True
        assert att.EmbeddedMessage is not None
        assert att.EmbeddedMessage["properties"]["Subject"] == "回复：转发：反馈·北京 2017年12月02-03日 销售"
        assert len(att.EmbeddedMessage["attachments"]) == 1
        assert len(att.EmbeddedMessage["recipients"]) == 1

    def test_outer_msg_nested_message(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        assert msg.subject == "outer subject"
        assert msg.plain_body == "Outer body\r\n"
        assert msg.html_body is None
        assert msg.body == "Outer body\r\n"
        assert msg._message.codepage == 20127
        assert isinstance(msg.sent_date, datetime)
        assert len(msg.recipients) == 1
        assert msg.recipients[0].EmailAddress == "outer@foo.bar"
        assert msg.recipients[0].RecipientType == "TO"

        assert len(msg.attachments) == 1
        embedded = msg.attachments[0]
        assert embedded.is_embedded_message is True
        assert embedded.Filename == "test"
        assert embedded.EmbeddedMessage is not None
        assert embedded.EmbeddedMessage["properties"]["Subject"] == "test"

    def test_from_bytes_and_binary_stream(self) -> None:
        raw_bytes = TEST_NESTED_MSG.read_bytes()
        msg_from_bytes = MsOxMessage.from_bytes(raw_bytes)
        assert msg_from_bytes.subject == "outer subject"

        stream = io.BytesIO(raw_bytes)
        stream.seek(0)
        msg_from_stream = MsOxMessage(stream)
        assert msg_from_stream.subject == "outer subject"

    def test_rejects_text_mode_file_object(self) -> None:
        with TEST_NESTED_MSG.open("r", encoding="latin-1") as fh:
            with pytest.raises(TypeError, match="binary mode"):
                MsOxMessage(fh)  # type: ignore[arg-type]

    def test_rejects_invalid_and_non_ole_files(self, tmp_path: Path) -> None:
        fake_file = tmp_path / "not_an_msg.txt"
        fake_file.write_text("hello world", encoding="utf-8")
        with pytest.raises(ValueError, match="Invalid file"):
            MsOxMessage(fake_file)

        with pytest.raises(ValueError, match="Invalid file"):
            MsOxMessage(tmp_path / "does_not_exist.msg")

        with pytest.raises(ValueError, match="Invalid file"):
            MsOxMessage(tmp_path)

        with pytest.raises(ValueError, match="Invalid file"):
            MsOxMessage(object())  # type: ignore[arg-type]

    def test_max_depth_limits_nested_recursion(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG, max_depth=0)
        assert len(msg.attachments) == 1
        assert msg.attachments[0].is_embedded_message is False

    def test_max_stream_size_enforced(self) -> None:
        with pytest.raises(ValueError, match="exceeds maximum allowed size"):
            MsOxMessage(TEST_COMPLETE_MSG, max_stream_size=1024)

    def test_parser_limits_must_be_valid(self) -> None:
        with pytest.raises(ValueError, match="max_depth"):
            MsOxMessage(TEST_NESTED_MSG, max_depth=-1)
        with pytest.raises(ValueError, match="max_stream_size"):
            MsOxMessage(TEST_NESTED_MSG, max_stream_size=0)

    def test_read_stream_bounded_helper(self) -> None:
        fake_ole = MagicMock()
        fake_stream = MagicMock()
        fake_stream.read.return_value = b"123456"
        fake_ole.openstream.return_value = fake_stream
        assert _read_stream_bounded(fake_ole, ["stream"], 10) == b"123456"
        with pytest.raises(ValueError, match="exceeds maximum allowed size"):
            _read_stream_bounded(fake_ole, ["stream"], 5)

    def test_lazy_rtf_decompression_and_error_handling(self) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        rtf = msg.get_rtf_body()
        assert rtf is None or isinstance(rtf, str)

        msg._message.properties["RtfCompressed"] = b"corrupt"
        assert msg.get_rtf_body() is None

        msg._message.properties.pop("RtfCompressed", None)
        assert msg.get_rtf_body() is None

        # Simulate compressed-rtf not installed.
        msg._message.properties["RtfCompressed"] = b"some_bytes"
        with patch.dict(sys.modules, {"compressed_rtf": None}):
            assert msg.get_rtf_body() is None

    def test_duplicate_recipient_keys_preserved(self) -> None:
        def make_stream(name: str, data: bytes) -> MagicMock:
            ole = MagicMock()
            stream = MagicMock()
            stream.read.return_value = data
            ole.openstream.return_value = stream
            entry = MagicMock()
            entry.name = name
            entry.olefile = ole
            entry.kids = None
            return entry

        r1 = MagicMock()
        r1.name = "__recip_version1.0_#00000000"
        r1.kids = [make_stream("__substg1.0_3003001F", "dup@example.com\x00".encode("utf-16-le"))]
        r1.kids_dict = {}

        r2 = MagicMock()
        r2.name = "__recip_version1.0_#00000001"
        r2.kids = [make_stream("__substg1.0_3003001F", "dup@example.com\x00".encode("utf-16-le"))]
        r2.kids_dict = {}

        msg = Message({r1.name: r1, r2.name: r2})
        assert len(msg.recipients) == 2

    def test_recipient_and_attachment_edge_cases(self) -> None:
        assert Recipient({"RecipientType": 0}).RecipientType == "ORIGINATOR"
        assert Recipient({"RecipientType": 1}).RecipientType == "TO"
        assert Recipient({"RecipientType": 2}).RecipientType == "CC"
        assert Recipient({"RecipientType": 3}).RecipientType == "BCC"
        assert Recipient({"RecipientType": 99}).RecipientType == 99

        att_no_name = Attachment({"AttachMethod": 1})
        assert att_no_name.Filename == "[NoFilename_Method1]"
        assert att_no_name.AttachmentSize == "unknown"
        assert att_no_name.AttachmentHidden is False

        att_short_name = Attachment(
            {"AttachFilename": "short.txt", "AttachDataObject": b"abc", "AttachmentHidden": True}
        )
        assert att_short_name.Filename == "short.txt"
        assert att_short_name.AttachSize == 3
        assert att_short_name.AttachmentHidden is True
        d = att_short_name.to_dict(include_data=True)
        assert base64.b64decode(d["data"]) == b"abc"

    def test_multivalue_substg_streams_collected_in_order(self) -> None:
        def make_entry(name: str, data: bytes) -> MagicMock:
            ole = MagicMock()
            stream = MagicMock()
            stream.read.return_value = data
            ole.openstream.return_value = stream
            e = MagicMock()
            e.name = name
            e.olefile = ole
            e.kids = None
            return e

        e1 = make_entry("__substg1.0_0037101F-00000001", "second\x00".encode("utf-16-le"))
        e0 = make_entry("__substg1.0_0037101F-00000000", "first\x00".encode("utf-16-le"))
        # Index header stream should be ignored without crashing.
        e_hdr = make_entry("__substg1.0_0037101F", b"\x00" * 16)
        # Non-matching stream should be skipped.
        e_skip = make_entry("__nameid_version1.0", b"ignored")

        msg = Message({e1.name: e1, e0.name: e0, e_hdr.name: e_hdr, e_skip.name: e_skip})
        assert msg.properties["Subject"] == ["first", "second"]


# ---------------------------------------------------------------------------
# Attachment extraction & JSON / dict serialization tests
# ---------------------------------------------------------------------------


class TestAttachmentExtractionAndJson:
    def test_save_attachments_extracts_and_deduplicates(self, tmp_path: Path) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        saved = msg.save_attachments(tmp_path / "extracted")
        assert len(saved) == 4
        assert all(Path(p).is_file() for p in saved)
        assert all(Path(p).resolve().parent == (tmp_path / "extracted").resolve() for p in saved)

        # Calling again should deduplicate filenames rather than overwrite.
        saved_again = msg.save_attachments(tmp_path / "extracted")
        assert len(saved_again) == 4
        assert set(saved).isdisjoint(set(saved_again))

    def test_unique_output_path_sanitizes_traversal(self, tmp_path: Path) -> None:
        base = tmp_path.resolve()
        p = _unique_output_path(base, "../../etc/passwd")
        assert p.parent == base
        assert p.name == "passwd"

    def test_to_dict_is_json_serializable(self) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        summary = msg.to_dict()
        dumped = json.dumps(summary, ensure_ascii=False)
        parsed = json.loads(dumped)
        assert parsed["subject"] == msg.subject
        assert len(parsed["recipients"]) == 4
        assert len(parsed["attachments"]) == 10
        assert "html_body" in parsed
        assert "plain_body" in parsed

    def test_json_output_is_valid_json_and_non_mutating(self) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        pdf_before = next(a for a in msg.attachments if a.Filename == "[MS-OXPROPS].pdf")
        original_len = len(pdf_before.data or b"")
        assert original_len > 0

        raw_json = msg.get_message_as_json(include_attachment_data=False)
        assert isinstance(raw_json, str)
        parsed = json.loads(raw_json)
        assert parsed["Subject"] == msg.subject
        for att in parsed["attachments"].values():
            if "AttachDataObject" in att:
                assert att["AttachDataObject"] is None

        for att in msg._message_dict["attachments"].values():
            if att.get("AttachLongFilename") == "[MS-OXPROPS].pdf":
                assert len(att["AttachDataObject"]) == original_len

    def test_json_output_compact_and_include_attachments(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        compact = msg.get_message_as_json(include_attachment_data=True, indent=None)
        assert "\n" not in compact
        assert json.loads(compact)["Subject"] == "outer subject"

    def test_json_default_handles_all_types(self) -> None:
        dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        assert _json_default(dt) == "2026-01-02T03:04:05+00:00"
        assert _json_default(b"\x00\x01") == base64.b64encode(b"\x00\x01").decode("ascii")
        assert _json_default(Recipient({"DisplayName": "A"}))["DisplayName"] == "A"
        assert _json_default(Attachment({"AttachFilename": "a.txt"}))["Filename"] == "a.txt"
        assert isinstance(_json_default(Message({})), dict)
        assert _json_default(object()).startswith("<object")


# ---------------------------------------------------------------------------
# EML export & EmailFormatter tests (#102, #181, #218, #222, #266, #303, #329)
# ---------------------------------------------------------------------------


class TestEmailExport:
    @pytest.mark.parametrize(
        "msg_path",
        [TEST_COMPLETE_MSG, TEST_ATTACHED_EML, TEST_NESTED_MSG],
    )
    def test_save_email_file_returns_path_and_writes_eml(self, msg_path: Path, tmp_path: Path) -> None:
        msg = MsOxMessage(msg_path)
        saved_path = msg.save_email_file(tmp_path)
        assert isinstance(saved_path, str)
        assert Path(saved_path).is_file()
        assert Path(saved_path).stat().st_size > 0
        assert Path(saved_path).resolve().parent == tmp_path.resolve()

    def test_save_email_file_preserves_binary_attachments(self, tmp_path: Path) -> None:
        msg = MsOxMessage(TEST_COMPLETE_MSG)
        saved_path = msg.save_email_file(tmp_path, file_name="complete_export")
        assert saved_path.endswith("complete_export.eml")
        eml_msg = email.message_from_bytes(Path(saved_path).read_bytes())
        found_pdf = False
        for part in eml_msg.walk():
            if part.get_filename() == "[MS-OXPROPS].pdf":
                payload = part.get_payload(decode=True)
                assert payload is not None
                assert payload.startswith(b"%PDF-")
                assert len(payload) == 6934165
                found_pdf = True
        assert found_pdf

    def test_save_email_file_direct_eml_path_and_missing_parent(self, tmp_path: Path) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        target = tmp_path / "custom_name.eml"
        saved_path = msg.save_email_file(target)
        assert Path(saved_path) == target.resolve()
        assert target.is_file()

        with pytest.raises(FileNotFoundError, match="parent directory"):
            msg.save_email_file(tmp_path / "missing_dir" / "out.eml")

    def test_save_email_file_sanitizes_symbols_and_traversal(self, tmp_path: Path) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.subject = 'RE: Project/Budget <Update>: "Q1" | Final? *Yes*\\No'
        saved = Path(msg.save_email_file(tmp_path))
        assert saved.is_file()
        assert saved.resolve().parent == tmp_path.resolve()
        for bad in '<>:"/\\|?*':
            assert bad not in saved.name

        msg.subject = "../../etc/passwd"
        saved2 = Path(msg.save_email_file(tmp_path))
        assert saved2.resolve().parent == tmp_path.resolve()

        saved3 = Path(msg.save_email_file(tmp_path, file_name="../../evil.eml"))
        assert saved3.resolve().parent == tmp_path.resolve()
        assert saved3.name == "evil.eml"

    def test_build_email_sets_threading_headers_case_insensitive(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.message_id = None
        msg.header_dict["Message-Id"] = "<abc@example.com>"
        msg.header_dict["references"] = "<ref1@example.com> <ref2@example.com>"
        msg.header_dict["in-reply-to"] = "<ref2@example.com>"
        parsed = email.message_from_string(msg.get_email_mime_content())
        assert parsed["Message-ID"] == "<abc@example.com>"
        assert parsed["References"] == "<ref1@example.com> <ref2@example.com>"
        assert parsed["In-Reply-To"] == "<ref2@example.com>"

    @pytest.mark.parametrize(
        "html_body",
        [
            "<html><body>Hi</body></html>",
            '<html xmlns:v="urn:schemas-microsoft-com:vml"><head></head><body>Hi</body></html>',
            "<HTML><BODY>Upper</BODY></HTML>",
            "<!DOCTYPE html><html><body>Doc</body></html>",
        ],
    )
    def test_build_email_detects_html_and_xhtml(self, html_body: str) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.body = html_body
        parsed = email.message_from_string(msg.get_email_mime_content())
        assert "text/html" in [part.get_content_type() for part in parsed.walk()]

    def test_build_email_handles_empty_bytes_body_and_none_fields(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.body = None
        msg.subject = None
        msg.sent_date = None
        msg.sender = None
        msg.reply_to = None
        msg.attachments = []
        parsed = email.message_from_string(msg.get_email_mime_content())
        assert parsed["Date"] is None
        assert parsed["Reply-To"] is None

        msg.body = b"bytes body"  # type: ignore[assignment]
        msg.sent_date = "Mon, 01 Jan 2024 00:00:00 +0000"
        msg.reply_to = ["reply@example.com"]
        parsed2 = email.message_from_string(msg.get_email_mime_content())
        assert parsed2["Reply-To"] == "reply@example.com"
        assert parsed2["Date"] == "Mon, 01 Jan 2024 00:00:00 +0000"

    def test_build_email_strips_crlf_header_injection(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.subject = "Hello\r\nBcc: attacker@evil.example"
        msg.message_id = "<id@example.com>\r\nX-Injected: yes"
        parsed = email.message_from_string(msg.get_email_mime_content())
        assert parsed["Bcc"] is None
        assert parsed["X-Injected"] is None

    def test_build_email_attachment_variants_and_idempotency(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.attachments = [
            Attachment(
                {
                    "AttachLongFilename": "logo.png",
                    "AttachMimeTag": "image/png",
                    "AttachContentId": "<logo123@example.com>",
                    "AttachDataObject": b"\x89PNG\r\n\x1a\n\x00\x00",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "sound.wav",
                    "AttachMimeTag": "audio/wav",
                    "AttachDataObject": b"RIFF\x00\x00\x00\x00WAVE",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "utf8.txt",
                    "AttachMimeTag": "text/plain",
                    "AttachDataObject": b"hello utf-8",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "str.txt",
                    "AttachMimeTag": "text/plain",
                    "AttachDataObject": "plain str",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "latin.txt",
                    "AttachMimeTag": "text/plain",
                    "AttachDataObject": b"caf\xe9\x00binary",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "weird.bin",
                    "AttachMimeTag": "invalid_mime_without_slash",
                    "AttachDataObject": b"\x00\x01\x02\x03",
                }
            ),
        ]

        formatter = EmailFormatter(msg)
        first = formatter.build_email()
        second = formatter.build_email()
        first_parts = [p.get_filename() for p in email.message_from_string(first).walk() if p.get_filename()]
        second_parts = [p.get_filename() for p in email.message_from_string(second).walk() if p.get_filename()]
        assert first_parts == second_parts

        parsed = email.message_from_string(first)
        parts = {p.get_filename(): p for p in parsed.walk() if p.get_filename()}
        assert parts["logo.png"]["Content-ID"] == "<logo123@example.com>"
        assert parts["logo.png"].get_content_disposition() == "inline"
        assert parts["sound.wav"].get_payload(decode=True) == b"RIFF\x00\x00\x00\x00WAVE"
        assert parts["utf8.txt"].get_payload(decode=True) == b"hello utf-8"
        assert parts["str.txt"].get_payload(decode=True) == b"plain str"
        assert parts["latin.txt"].get_payload(decode=True) == b"caf\xe9\x00binary"
        assert parts["weird.bin"].get_payload(decode=True) == b"\x00\x01\x02\x03"

    def test_build_email_image_audio_type_error_fallback(self) -> None:
        msg = MsOxMessage(TEST_NESTED_MSG)
        msg.attachments = [
            Attachment(
                {
                    "AttachLongFilename": "pic.unknown",
                    "AttachMimeTag": "image/unknown",
                    "AttachDataObject": b"not_an_image",
                }
            ),
            Attachment(
                {
                    "AttachLongFilename": "clip.unknown",
                    "AttachMimeTag": "audio/unknown",
                    "AttachDataObject": b"not_audio",
                }
            ),
        ]
        with (
            patch("msg_parser.email_builder.MIMEImage", side_effect=TypeError("bad")),
            patch("msg_parser.email_builder.MIMEAudio", side_effect=TypeError("bad")),
        ):
            parsed = email.message_from_string(EmailFormatter(msg).build_email())
        parts = {p.get_filename(): p for p in parsed.walk() if p.get_filename()}
        assert parts["pic.unknown"].get_payload(decode=True) == b"not_an_image"
        assert parts["clip.unknown"].get_payload(decode=True) == b"not_audio"


# ---------------------------------------------------------------------------
# DataModel & property type decoding tests (#98, #126, #465)
# ---------------------------------------------------------------------------


class TestDataModel:
    def test_all_scalar_types_and_short_buffers(self) -> None:
        dm = DataModel()
        guid = UUID("12345678-1234-5678-1234-567812345678")

        assert dm.get_value(b"raw", data_type="0x0000") == b"raw"
        assert dm.get_value(b"ignored", data_type="0x0001") is None
        assert dm.get_value(struct.pack("<h", -123), data_type="0x0002") == -123
        assert dm.get_value(b"\x01", data_type="0x0002") is None
        assert dm.get_value(struct.pack("<i", 65001), data_type="0x0003") == 65001
        assert dm.get_value(b"\x01\x02", data_type="0x0003") is None
        assert dm.get_value(struct.pack("<f", 1.5), data_type="0x0004") == pytest.approx(1.5)
        assert dm.get_value(b"\x01", data_type="0x0004") is None
        assert dm.get_value(struct.pack("<d", 3.14159), data_type="0x0005") == pytest.approx(3.14159)
        assert dm.get_value(b"\x01", data_type="0x0005") is None
        assert dm.get_value(struct.pack("<q", 123456), data_type="0x0006") == pytest.approx(12.3456)
        assert dm.get_value(b"short", data_type="0x0006") == b"short"
        assert isinstance(dm.get_value(struct.pack("<d", 45000.0), data_type="0x0007"), datetime)
        assert dm.get_value(struct.pack("<I", 0x80070005), data_type="0x000A") == 0x80070005
        assert dm.get_value(b"\x01", data_type="0x000A") is None
        assert dm.get_value(b"\x01\x00\x00\x00", data_type="0x000B") is True
        assert dm.get_value(b"\x00\x01", data_type="0x000B") is True
        assert dm.get_value(b"\x00\x00\x00\x00", data_type="0x000B") is False
        assert dm.get_value(b"", data_type="0x000B") is False
        assert dm.get_value(b"\x00x\x00", data_type="0x000D") == b"\x00x\x00"
        assert dm.get_value(struct.pack("<q", 9876543210), data_type="0x0014") == 9876543210
        assert dm.get_value(b"\x01", data_type="0x0014") is None
        assert dm.get_value(b"caf\xe9\x00", data_type="0x001E", codepage=1252) == "café"
        assert dm.get_value("hello\x00".encode("utf-16-le"), data_type="0x001F") == "hello"
        assert dm.get_value(b"", data_type="0x001F") == ""
        assert dm.get_value(guid.bytes_le, data_type="0x0048") == str(guid)
        assert dm.get_value(b"short", data_type="0x0048") == b"short"
        assert dm.get_value(b"srv", data_type="0x00FB") == b"srv"
        assert dm.get_value(b"rst", data_type="0x00FD") == b"rst"
        assert dm.get_value(b"act", data_type="0x00FE") == b"act"
        assert dm.get_value(b"\x00a\x00b\x00", data_type="0x0102") == b"\x00a\x00b\x00"
        assert dm.get_value(None, data_type="0x001F") is None
        assert dm.get_value(b"\x01", data_type="0x000b") is True
        assert dm.get_value(b"x", data_type="0x9999") is None
        assert dm.get_value(b"x", data_type_name="PtypDoesNotExist") is None
        assert dm.lookup_data_type_name("not-hex") is None

        with pytest.raises(ValueError, match="Either data_type_name or data_type"):
            dm.get_value(b"x")

    def test_all_multiple_types(self) -> None:
        dm = DataModel()
        guid1 = UUID("12345678-1234-5678-1234-567812345678")
        guid2 = UUID("87654321-4321-8765-4321-876543218765")

        assert dm.get_value(struct.pack("<hh", 1, -2), data_type="0x1002") == [1, -2]
        assert dm.get_value(struct.pack("<ii", 10, 20), data_type="0x1003") == [10, 20]
        assert dm.get_value(struct.pack("<ff", 1.0, 2.5), data_type="0x1004") == pytest.approx([1.0, 2.5])
        assert dm.get_value(struct.pack("<dd", 1.5, 2.5), data_type="0x1005") == pytest.approx([1.5, 2.5])
        assert dm.get_value(struct.pack("<qq", 10000, 25000), data_type="0x1006") == pytest.approx([1.0, 2.5])
        assert len(dm.get_value(struct.pack("<dd", 45000.0, 45001.0), data_type="0x1007")) == 2
        assert dm.get_value(struct.pack("<qq", 100, 200), data_type="0x1014") == [100, 200]
        # Issue #126: PtypMultipleString must not crash on odd/truncated bytes.
        assert dm.get_value(b"e", data_type="0x101F")
        assert dm.get_value(b"", data_type="0x101F") == []
        assert dm.get_value(["alpha\x00".encode("utf-16-le"), "beta\x00".encode("utf-16-le")], data_type="0x101F") == [
            "alpha",
            "beta",
        ]
        assert dm.get_value([b"one\x00", b"two\x00"], data_type="0x101E", codepage=65001) == ["one", "two"]
        assert dm.get_value(b"one\x00two\x00", data_type="0x101E", codepage=65001) == ["one", "two"]
        assert dm.get_value(b"", data_type="0x101E") == []
        assert dm.get_value(struct.pack("<QQ", 0, 132000000000000000), data_type="0x1040")[0] is None
        assert dm.get_value(guid1.bytes_le + guid2.bytes_le, data_type="0x1048") == [str(guid1), str(guid2)]
        assert dm.get_value([b"\x00\x01", b"\x02\x03"], data_type="0x1102") == [b"\x00\x01", b"\x02\x03"]
        assert dm.get_value(b"\x00\x01", data_type="0x1102") == [b"\x00\x01"]
        assert dm.get_value(b"", data_type="0x1102") == []

    def test_time_helpers_and_offsets(self) -> None:
        assert get_time(b"\x00" * 8) is None
        assert get_time(struct.pack("<Q", 0xFFFFFFFFFFFFFFFF)) is None
        assert get_time(b"\x01\x02") is None
        assert isinstance(get_floating_time(struct.pack("<d", 45000.0)), datetime)
        assert get_floating_time(struct.pack("<d", 1e20)) is None
        assert get_floating_time(b"") is None
        assert get_multi_value_offsets(b"") == (0, [])
        assert get_multi_value_offsets(b"\x01\x00\x00\x00\x00\x00\x00\x00data") == (1, [8, 12])
        multi = struct.pack("<IQQ", 2, 20, 24) + b"abcd" + b"efgh"
        assert get_multi_value_offsets(multi) == (2, [20, 24, 28])

    def test_offset_multi_value_stream_decoding(self) -> None:
        values = ["one".encode("utf-16-le"), "two".encode("utf-16-le")]
        raw = struct.pack("<I", 2)
        raw += struct.pack("<I", 12) + struct.pack("<I", 20)
        raw += values[0] + b"\x00\x00" + values[1] + b"\x00\x00"

        entry = MagicMock()
        entry.name = "__substg1.0_0037101F"
        entry.olefile = MagicMock()
        entry.olefile.openstream.return_value.read.return_value = raw

        msg = Message({entry.name: entry})
        assert msg.properties["Subject"] == ["one", "two"]

    def test_codepage_and_html_bom_decoding(self) -> None:
        assert codepage_to_codec(None) == "cp1252"
        assert codepage_to_codec(65001) == "utf-8"
        assert codepage_to_codec(936) == "gb18030"
        assert codepage_to_codec(999999) == "cp1252"
        assert decode_string8(b"\x00\x00") == ""
        assert decode_string8("中文".encode("gb18030"), codepage=936) == "中文"
        assert decode_string8(b"\xff\xfeinvalid", codepage=999999)
        assert decode_html_bytes(b"") == ""
        assert decode_html_bytes(b"\x00\x00") == ""
        assert decode_html_bytes(b"\xef\xbb\xbf<p>bom</p>") == "<p>bom</p>"
        assert decode_html_bytes(b"\xff\xfe" + "<p>le</p>".encode("utf-16-le")) == "<p>le</p>"
        assert decode_html_bytes(b"\xfe\xff" + "<p>be</p>".encode("utf-16-be")) == "<p>be</p>"
        html_latin = '<meta charset="iso-8859-1"><p>caf\xe9</p>'.encode("iso-8859-1")
        assert "café" in decode_html_bytes(html_latin)

    def test_stream_type_overrides_props_id_map(self) -> None:
        """Issue #98: __substg1.0_1000001E must be decoded as PtypString8, not UTF-16LE."""
        fake_ole = MagicMock()
        fake_stream = MagicMock()
        fake_stream.read.return_value = b"Plain ASCII body\x00"
        fake_ole.openstream.return_value = fake_stream

        entry = MagicMock()
        entry.name = "__substg1.0_1000001E"
        entry.olefile = fake_ole

        msg = Message({entry.name: entry})
        assert msg.properties["Body"] == "Plain ASCII body"


# ---------------------------------------------------------------------------
# Helpers & CLI tests (#188, #304)
# ---------------------------------------------------------------------------


class TestHelpersAndCLI:
    def test_sanitize_filename_and_header_ci(self) -> None:
        assert sanitize_filename(None) == "message"
        assert sanitize_filename("../../etc/passwd") == "passwd"
        assert sanitize_filename("CON") == "_CON"
        assert sanitize_filename("LPT1.txt") == "_LPT1.txt"
        assert sanitize_filename('a<b>c:d"e/f\\g|h?i*j') == "g_h_i_j"
        assert sanitize_filename("   ...  ", default="fallback") == "fallback"
        long_name = sanitize_filename("a" * 300 + ".eml")
        assert long_name.endswith(".eml")
        assert len(long_name) <= 200
        assert get_header_ci({"Message-Id": "1"}, "Message-ID") == "1"
        assert get_header_ci({"A": "1"}, "Missing") is None

    def test_flatten_list_normalize_format_size(self) -> None:
        assert flatten_list(["a@b.com", "c@d.com"]) == "a@b.com, c@d.com"
        assert flatten_list("a@b.com") == "a@b.com"
        assert flatten_list([]) is None
        assert flatten_list(None) is None
        assert flatten_list(123) == "123"
        assert normalize(None) is None
        assert normalize("hello") == "hello"
        assert normalize(["café"]) == ["cafe\u0301"]
        assert normalize(b"bytes") == "bytes"
        assert format_size(None) == "unknown"
        assert format_size(-1) == "unknown"
        assert format_size(2048) == "2.0KiB"
        assert format_size(1024**9).endswith("YiB")

    def test_parse_email_headers(self) -> None:
        assert parse_email_headers(None) is None
        raw = (
            b"From: =?UTF-8?B?VGVzdCBVc2Vy?= <test@example.com>\r\n"
            b"To: one@example.com, Two <two@example.com>\r\n"
            b"Subject: =?UTF-8?Q?Hello_World?=\r\n"
            b"\r\n"
        )
        parsed = parse_email_headers(raw)
        assert parsed["From"] == ["Test User <test@example.com>"]
        assert parsed["To"] == ["one@example.com", "Two <two@example.com>"]
        assert parsed["Subject"] == "Hello World"

    def test_cli_json_eml_attachments_and_version(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        # Issues #304 & #188: CLI must not open binary .msg files in text mode.
        parsed = create_parser(["-i", os.fspath(TEST_COMPLETE_MSG), "--json", "--compact"])
        assert parsed.json_output is True
        assert parsed.compact is True

        rc = main(["-i", os.fspath(TEST_NESTED_MSG), "--compact"])
        assert rc == 0
        out = capsys.readouterr().out.strip()
        assert "\n" not in out
        assert json.loads(out)["Subject"] == "outer subject"

        eml_target = tmp_path / "explicit.eml"
        rc = main(["-i", os.fspath(TEST_NESTED_MSG), "-e", os.fspath(eml_target)])
        assert rc == 0
        assert Path(capsys.readouterr().out.strip()) == eml_target.resolve()

        attach_dir = tmp_path / "atts"
        rc = main(["-i", os.fspath(TEST_COMPLETE_MSG), "--attachments", os.fspath(attach_dir)])
        assert rc == 0
        lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
        assert len(lines) == 4
        assert all(Path(line).is_file() for line in lines)

        # Verify `python -m msg_parser --version`.
        proc = subprocess.run(
            [sys.executable, "-m", "msg_parser", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert __version__ in proc.stdout

    def test_cli_errors_return_nonzero(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        bad = tmp_path / "bad.msg"
        bad.write_bytes(b"not an ole file")
        rc = main(["-i", os.fspath(bad), "--json"])
        assert rc == 1
        assert "Error:" in capsys.readouterr().err

        with pytest.raises(SystemExit):
            create_parser(["-i", os.fspath(tmp_path / "missing.msg")])

        with pytest.raises(SystemExit):
            create_parser(["-i", os.fspath(TEST_NESTED_MSG), "-e", os.fspath(tmp_path / "no_dir" / "out.eml")])
