"""Extract binary file attachments safely into a target directory."""

import tempfile
from pathlib import Path

from msg_parser import MsOxMessage

SAMPLE_MSG = Path(__file__).resolve().parent.parent / "tests" / "files" / "complete.msg"


def main() -> None:
    msg = MsOxMessage(SAMPLE_MSG)

    with tempfile.TemporaryDirectory(prefix="msg_attachments_") as out_dir:
        saved_paths = msg.save_attachments(out_dir)
        print(f"Extracted {len(saved_paths)} binary attachments:")
        for path_str in saved_paths:
            path = Path(path_str)
            print(f"  - {path.name} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
