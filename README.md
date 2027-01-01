# msg_parser

[![PyPI version](https://img.shields.io/pypi/v/msg_parser.svg)](https://pypi.org/project/msg_parser/)
[![Python versions](https://img.shields.io/pypi/pyversions/msg_parser.svg)](https://pypi.org/project/msg_parser/)
[![CI](https://github.com/vikramarsid/msg_parser/actions/workflows/pythonpackage.yml/badge.svg)](https://github.com/vikramarsid/msg_parser/actions/workflows/pythonpackage.yml)
[![Typing: Typed](https://img.shields.io/badge/typing-typed-blue.svg)](https://peps.python.org/pep-0561/)
[![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)](LICENSE)

**Pure-Python library and CLI for reading, parsing, extracting attachments from, and converting Microsoft Outlook `.msg` email files (MS-OXMSG).**

No Windows. No Outlook. No COM automation. Just clean, typed, security-hardened Python with a single lightweight dependency (`olefile`).

---

## Why `msg_parser`?

- **Zero platform lock-in** — runs on Linux, macOS, Windows, containers, and serverless functions.
- **Minimal footprint** — depends only on `olefile>=0.47` (`compressed-rtf` is optional).
- **Complete MS-OXMSG parsing** — decodes `__properties_version1.0` fixed-length properties, respects stream-level type codes (`0x001E` vs. `0x001F`), supports Windows codepages, decodes HTML BOMs/meta charsets, and handles nested `.msg`/`.eml` attachments recursively.
- **Safe by default** — valid UTF-8 JSON (zero `pickle`), path-traversal protection (`CWE-22`) on EML and attachment extraction, CRLF header-injection protection (`CWE-93`), recursion depth caps, and per-stream byte limits.
- **Lossless attachments** — binary attachments (`.pdf`, `.docx`, `.jpg`, `.png`, etc.) are preserved byte-for-byte with inline `Content-ID` support.
- **Developer-friendly** — ships with PEP 561 `py.typed` type annotations, `from_bytes()`, `to_dict()`, `save_attachments()`, `plain_body` / `html_body`, and a modern CLI (`msg_parser` / `python -m msg_parser`).

---

## Installation

### Using `uv` (recommended)

```bash
uv add msg_parser

# With optional compressed RTF body decompression
uv add "msg_parser[rtf]"
```

Or run the CLI ephemerally without installing globally:

```bash
uvx msg_parser -i email.msg --json
```

### Using `pip`

```bash
pip install msg_parser

# With optional compressed RTF body decompression
pip install "msg_parser[rtf]"
```

---

## Quickstart

### Python API

```python
from msg_parser import MsOxMessage

# Open from a file path (str or pathlib.Path) or in-memory bytes
msg = MsOxMessage("email.msg")
# Or: msg = MsOxMessage.from_bytes(raw_bytes)

# Common headers and dates (timezone-aware UTC datetime objects)
print(msg.subject)
print(msg.sender)
print(msg.to, msg.cc, msg.bcc)
print(msg.sent_date)
print(msg.message_id)

# Separate body views (msg.body prefers HTML -> plain text -> RTF)
print(msg.plain_body)
print(msg.html_body)

# Structured recipients & attachments
for recipient in msg.recipients:
    print(f"{recipient.RecipientType}: {recipient.DisplayName} <{recipient.EmailAddress}>")

for attachment in msg.attachments:
    print(f"{attachment.Filename} ({attachment.AttachmentSize}, embedded={attachment.is_embedded_message})")

# Safely extract binary attachments (sanitized filenames, collision-safe)
saved_files = msg.save_attachments("./attachments")

# Export clean, high-level dictionary or valid UTF-8 JSON
summary = msg.to_dict()
json_str = msg.get_message_as_json()  # full MAPI properties as JSON
# Pass include_attachment_data=True for base64 payloads, indent=None for compact JSON

# Convert to RFC 2822 EML and get the exact output path
eml_path = msg.save_email_file("./output")
# Or choose a specific filename / target path
eml_path = msg.save_email_file("./output/message.eml")
# Or get the EML content directly as a string
eml_content = msg.get_email_mime_content()
```

### Command-Line Interface

```bash
# Output parsed message as pretty JSON (default when no output target is given)
msg_parser -i email.msg

# Compact single-line JSON (great for jq pipelines)
msg_parser -i email.msg --json --compact | jq '.Subject'

# Include base64-encoded attachment bytes in JSON
msg_parser -i email.msg --json --include-attachments

# Convert to .eml inside a directory (safe sanitized subject filename)
msg_parser -i email.msg -e ./output/

# Convert to a specific .eml file path
msg_parser -i email.msg -e ./output/converted.eml

# Extract all binary file attachments safely
msg_parser -i email.msg --attachments ./extracted/

# Also runnable via python -m msg_parser
python -m msg_parser --version
```

---

## What's New in 2.0

`msg_parser` 2.0 is a major reliability, security, and modernization release:

- **Modern Python & `uv` packaging**: Requires Python 3.10–3.14 (EOL 2.7 and 3.4–3.9 removed). Migrated to PEP 621/639 `pyproject.toml` with PEP 735 `[dependency-groups]`, `uv.lock`, and GitHub Actions CI.
- **Real, safe JSON output**: `get_message_as_json()` now returns valid UTF-8 JSON (`str`) instead of unsafe `pickle.dumps()` bytes and no longer mutates internal state.
- **Accurate MS-OXMSG decoding**: Parses `__properties_version1.0` for root messages, embedded messages, recipients, and attachments; respects stream-level type codes (`0x001E` vs. `0x001F`); supports Windows codepages and HTML BOMs/meta charsets; fixes nested message stream paths.
- **Lossless attachments & inline images**: Raw binary bytes are never corrupted by null-byte stripping; inline image `Content-ID` and `Content-Disposition: inline` are preserved; `save_attachments()` extracts files safely with collision handling.
- **Security hardening**: Path traversal protection (`CWE-22`) on EML and attachment writes, CRLF header-injection stripping (`CWE-93`), `max_depth` recursion guard, and `max_stream_size` byte cap (default 100 MiB).
- **Better API ergonomics**: Added `MsOxMessage.from_bytes()`, `to_dict()`, `plain_body`, `html_body`, `get_rtf_body()`, `save_attachments()`, `save_email_file()` returning the actual saved path, `py.typed` typing marker, and `python -m msg_parser`.
- **Fixed CLI**: Removed `argparse.FileType()` (eliminating `UnicodeDecodeError` on binary `.msg` files), added `--attachments`, `--compact`, `--include-attachments`, and `--version`.

See [CHANGELOG.md](CHANGELOG.md) for the full release history and upgrade notes.

---

## Upgrading from 1.x

| Area | 1.x | 2.0 |
| :--- | :--- | :--- |
| Python support | 2.7, 3.4–3.7 | **3.10–3.14** |
| `get_message_as_json()` | Returned `pickle.dumps()` `bytes` and mutated state | Returns valid UTF-8 JSON `str` (non-mutating) |
| `save_email_file()` | Returned `True` | Returns saved file path (`str`) |
| `is_valid_msg_file()` | Buggy `and` logic; raised generic `Exception` | Properly rejects non-OLE files; raises `ValueError` |
| CLI binary input | Opened `.msg` as UTF-8 text via `FileType()` | Validates path cleanly and reads as binary |

---

## Examples

Runnable examples using the repository's sample `.msg` fixtures are in [`examples/`](examples/):

- [`examples/01_basic_parsing.py`](examples/01_basic_parsing.py) — Read headers, dates, bodies, recipients, and attachments
- [`examples/02_extract_attachments.py`](examples/02_extract_attachments.py) — Safely extract binary attachments
- [`examples/03_convert_to_eml.py`](examples/03_convert_to_eml.py) — Convert `.msg` to RFC 2822 `.eml`
- [`examples/04_export_json.py`](examples/04_export_json.py) — Export JSON and parse from in-memory bytes
- [`examples/05_nested_messages.py`](examples/05_nested_messages.py) — Recursively inspect embedded `.msg`/`.eml` attachments
- [`examples/06_batch_convert.py`](examples/06_batch_convert.py) — Batch-convert a directory of `.msg` files

```bash
uv run python examples/01_basic_parsing.py
# Or with pip/venv:
python examples/01_basic_parsing.py
```

---

## Development

```bash
git clone https://github.com/vikramarsid/msg_parser.git
cd msg_parser

# Using uv (recommended)
uv sync --group dev
uv run ruff check msg_parser tests examples
uv run ruff format --check msg_parser tests examples
uv run mypy msg_parser
uv run pytest --cov=msg_parser --cov-report=term-missing
uv build

# Or using pip
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest --cov=msg_parser --cov-report=term-missing
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

---

## Security

When parsing untrusted `.msg` files:

- Use `max_depth` (default `10`) and `max_stream_size` (default `100 MiB`) to guard against deeply nested or oversized OLE payloads.
- Always rely on `save_email_file()` and `save_attachments()`, which sanitize filenames and enforce target-directory containment.
- Report security issues via the repository's [issue tracker](https://github.com/vikramarsid/msg_parser/issues) or maintainer contact in [AUTHORS.md](AUTHORS.md).

---

## License

BSD-3-Clause. See [LICENSE](LICENSE) for details.
