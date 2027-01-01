"""Recursively inspect nested embedded .msg / .eml attachments."""

from pathlib import Path
from typing import Any

from msg_parser import MsOxMessage

SAMPLE_MSG = Path(__file__).resolve().parent.parent / "tests" / "files" / "other.msg"


def walk_embedded(message_dict: dict[str, Any], depth: int = 0) -> None:
    indent = "  " * depth
    props = message_dict.get("properties", {})
    subject = props.get("Subject")
    attachments = message_dict.get("attachments", {})
    recipients = message_dict.get("recipients", {})

    print(f"{indent}- Subject: {subject!r} (recipients={len(recipients)}, attachments={len(attachments)})")
    for att in attachments.values():
        embedded = att.get("EmbeddedMessage")
        if embedded:
            walk_embedded(embedded, depth=depth + 1)
        else:
            name = att.get("AttachLongFilename") or att.get("AttachFilename") or att.get("DisplayName")
            print(f"{indent}  * File attachment: {name!r}")


def main() -> None:
    msg = MsOxMessage(SAMPLE_MSG)
    print(f"Top-level Subject: {msg.subject!r}")
    for attachment in msg.attachments:
        if attachment.EmbeddedMessage:
            walk_embedded(attachment.EmbeddedMessage, depth=1)


if __name__ == "__main__":
    main()
