"""Batch-convert a folder of .msg files into .eml files and a JSON index."""

import json
import sys
import tempfile
from pathlib import Path

from msg_parser import MsOxMessage

DEFAULT_INPUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "files"


def batch_convert(input_dir: Path, output_dir: Path) -> list[dict[str, object]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, object]] = []

    for msg_path in sorted(input_dir.glob("*.msg")):
        try:
            msg = MsOxMessage(msg_path)
            eml_path = msg.save_email_file(output_dir)
            index.append(
                {
                    "source": msg_path.name,
                    "eml": Path(eml_path).name,
                    "subject": msg.subject,
                    "recipients": len(msg.recipients),
                    "attachments": len(msg.attachments),
                }
            )
        except (OSError, ValueError) as exc:
            print(f"Skipping {msg_path.name}: {exc}", file=sys.stderr)

    (output_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return index


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="msg_batch_") as out_dir:
        results = batch_convert(DEFAULT_INPUT_DIR, Path(out_dir))
        print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
