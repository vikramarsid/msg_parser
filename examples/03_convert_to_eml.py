"""Convert an Outlook .msg file into an RFC 2822 .eml file."""

import email
import tempfile
from pathlib import Path

from msg_parser import MsOxMessage

SAMPLE_MSG = Path(__file__).resolve().parent.parent / "tests" / "files" / "other.msg"


def main() -> None:
    msg = MsOxMessage(SAMPLE_MSG)

    with tempfile.TemporaryDirectory(prefix="msg_eml_") as out_dir:
        # Automatically derives a safe, sanitized filename from Subject.
        saved_path = Path(msg.save_email_file(out_dir))
        print(f"Saved EML: {saved_path.name} ({saved_path.stat().st_size:,} bytes)")

        parsed = email.message_from_bytes(saved_path.read_bytes())
        print(f"MIME Message-ID: {parsed['Message-ID']}")
        print(f"MIME Date:       {parsed['Date']}")
        print("MIME Parts:")
        for part in parsed.walk():
            print(f"  - {part.get_content_type()} (filename={part.get_filename()!r})")


if __name__ == "__main__":
    main()
