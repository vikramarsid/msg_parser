"""Basic example: parse headers, dates, bodies, recipients, and attachments."""

from pathlib import Path

from msg_parser import MsOxMessage

SAMPLE_MSG = Path(__file__).resolve().parent.parent / "tests" / "files" / "complete.msg"


def main() -> None:
    msg = MsOxMessage(SAMPLE_MSG)

    print(f"Message:    {msg!r}")
    print(f"Subject:    {msg.subject}")
    print(f"From:       {msg.sender}")
    print(f"To:         {msg.to}")
    print(f"CC:         {msg.cc}")
    print(f"Sent:       {msg.sent_date}")
    print(f"Message-ID: {msg.message_id}")
    print(f"Plain body: {len(msg.plain_body or '')} chars")
    print(f"HTML body:  {len(msg.html_body or '')} chars")

    print("\nRecipients:")
    for recipient in msg.recipients:
        print(f"  - [{recipient.RecipientType}] {recipient.DisplayName} <{recipient.EmailAddress}>")

    print("\nAttachments:")
    for attachment in msg.attachments:
        kind = "embedded MSG" if attachment.is_embedded_message else attachment.AttachMimeTag
        print(f"  - {attachment.Filename} ({attachment.AttachmentSize}, {kind})")


if __name__ == "__main__":
    main()
