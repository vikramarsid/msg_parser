# Examples

Runnable scripts demonstrating common `msg_parser` workflows using the sample `.msg` fixtures in `tests/files/`.

| Script | Description |
| :--- | :--- |
| `01_basic_parsing.py` | Read headers, timestamps, recipients, attachments, and body views |
| `02_extract_attachments.py` | Safely extract all binary attachments to a temporary directory |
| `03_convert_to_eml.py` | Convert a `.msg` file to RFC 2822 `.eml` and inspect headers/parts |
| `04_export_json.py` | Export summary `to_dict()` / full JSON and parse from in-memory bytes |
| `05_nested_messages.py` | Recursively traverse embedded `.msg` / `.eml` attachments |
| `06_batch_convert.py` | Batch-convert a folder of `.msg` files to `.eml` with a JSON index |

Run any example with `uv` or standard Python:

```bash
uv run python examples/01_basic_parsing.py
# Or:
python examples/01_basic_parsing.py
```
