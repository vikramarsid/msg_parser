# msg_parser

[![PyPI version](https://img.shields.io/pypi/v/msg_parser)](https://pypi.org/project/msg_parser/)
[![Python versions](https://img.shields.io/pypi/pyversions/msg_parser)](https://pypi.org/project/msg_parser/)
[![CI](https://github.com/vikramarsid/msg_parser/actions/workflows/pythonpackage.yml/badge.svg?branch=main)](https://github.com/vikramarsid/msg_parser/actions/workflows/pythonpackage.yml)
[![Documentation](https://github.com/vikramarsid/msg_parser/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/vikramarsid/msg_parser/actions/workflows/docs.yml)
[![Typing: typed](https://img.shields.io/badge/typing-PEP_561-blue)](https://peps.python.org/pep-0561/)
[![License: BSD-3-Clause](https://img.shields.io/github/license/vikramarsid/msg_parser)](https://github.com/vikramarsid/msg_parser/blob/main/LICENSE)

**Read and convert Microsoft Outlook `.msg` email files with Python.**

`msg_parser` is a cross-platform, pure-Python library and command-line tool for parsing MSG messages, inspecting their contents, extracting attachments, and converting messages to EML. It does not require Windows, Outlook, or COM automation.

## Features

- Parse message headers, dates, recipients, bodies, MAPI properties, and nested messages.
- Read files from disk or memory with `MsOxMessage.from_bytes()`.
- Convert messages to dictionaries, UTF-8 JSON, or RFC 2822 EML.
- Extract attachments with sanitized filenames and path-containment checks.
- Use the typed Python API or the `msg_parser` command-line tool.
- Keep runtime dependencies small: `olefile` is required; RTF decompression is optional.

## Installation

Requires Python 3.10 or later.

```bash
# pip
pip install msg_parser

# uv
uv add msg_parser
```

For compressed RTF body decompression, install the optional extra:

```bash
pip install "msg_parser[rtf]"
# or: uv add "msg_parser[rtf]"
```

Run the CLI without a persistent install using `uvx`:

```bash
uvx msg_parser -i email.msg --json
```

## Quick start

### Python

```python
from msg_parser import MsOxMessage

message = MsOxMessage("email.msg")

print(message.subject)
print(message.sender)
print(message.plain_body)

for attachment in message.attachments:
    print(attachment.Filename, attachment.AttachmentSize)

message.save_attachments("./attachments")
message.save_email_file("./output")
```

Use `MsOxMessage.from_bytes(raw_bytes)` to parse an in-memory message. For structured output, use `message.to_dict()` or `message.get_message_as_json()`.

### Command line

```bash
# Print message data as JSON
msg_parser -i email.msg --json

# Convert to EML or extract attachments
msg_parser -i email.msg -e ./output/
msg_parser -i email.msg --attachments ./attachments/

# Show available options
msg_parser --help
```

## Documentation and examples

- [Full documentation](https://msg-parser.readthedocs.io/)
- [Runnable examples](https://github.com/vikramarsid/msg_parser/tree/main/examples/)
- [Changelog and upgrade notes](https://github.com/vikramarsid/msg_parser/blob/main/CHANGELOG.md)

Version 2.0 requires Python 3.10+ and includes API changes from 1.x. In particular, `get_message_as_json()` returns a JSON `str` instead of pickled `bytes`, and `save_email_file()` returns the saved file path. See the [changelog](https://github.com/vikramarsid/msg_parser/blob/main/CHANGELOG.md) for details.

## Development

The library supports Python 3.10–3.14. The documentation toolchain requires Python 3.13+ because that is the supported Sphinx/MyST combination compatible with `docutils>=0.23.1`.

```bash
git clone https://github.com/vikramarsid/msg_parser.git
cd msg_parser

# Install test and lint dependencies
uv sync --group dev

# Optional: install documentation dependencies (Python 3.13+)
uv sync --group docs

uv run ruff check msg_parser tests examples
uv run ruff format --check msg_parser tests examples
uv run mypy msg_parser
uv run pytest --cov=msg_parser --cov-report=term-missing
uv build
```

See [CONTRIBUTING.md](https://github.com/vikramarsid/msg_parser/blob/main/CONTRIBUTING.md) for contribution guidelines.

## Security

When parsing untrusted MSG files, use the built-in `max_depth` and `max_stream_size` limits. Prefer `save_attachments()` and `save_email_file()` for safe filename handling and output-directory containment. Report security issues through the [issue tracker](https://github.com/vikramarsid/msg_parser/issues) or see [AUTHORS.md](https://github.com/vikramarsid/msg_parser/blob/main/AUTHORS.md) for maintainer contact.

## License

BSD-3-Clause. See [LICENSE](https://github.com/vikramarsid/msg_parser/blob/main/LICENSE).
