"""Export parsed messages as JSON and parse directly from raw bytes."""

import json
from pathlib import Path

from msg_parser import MsOxMessage

SAMPLE_MSG = Path(__file__).resolve().parent.parent / "tests" / "files" / "outer.msg"


def main() -> None:
    # Ideal for API uploads, S3 objects, or message queues.
    raw_bytes = SAMPLE_MSG.read_bytes()
    msg = MsOxMessage.from_bytes(raw_bytes)

    # Clean, high-level summary dict.
    summary = msg.to_dict()
    print("High-level summary JSON:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    # Full MAPI property dump as compact valid JSON (without attachment bytes).
    full_json = msg.get_message_as_json(include_attachment_data=False, indent=None)
    print(f"\nFull property JSON length: {len(full_json):,} chars")


if __name__ == "__main__":
    main()
