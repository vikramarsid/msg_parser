# Changelog

All notable changes to `msg_parser` are documented in this file.

## 2.0.1 (2027-01-01)

- Raised the development and documentation dependency floor to `docutils>=0.23.1` for the security update.
- Updated the documentation toolchain; building docs now requires Python 3.13+ to use the secure Docutils release.
- Fixed the Sphinx configuration so it reads the package version correctly during documentation builds.
- Added Read the Docs configuration and a main-branch documentation build check.
- Restructured the README and refreshed project badges.

## 2.0.0 (2026-12-31)

### Highlights

- **Package management**: Migrated to `uv` + PEP 621/639 `pyproject.toml` with PEP 735 `[dependency-groups]` and `uv.lock` while preserving full `pip` compatibility (`pip install msg_parser`, `pip install "msg_parser[rtf]"`, `pip install -e ".[dev]"`).
- **Documentation**: Converted all `.rst` documentation to modern Markdown (`.md`) with MyST Sphinx support and added runnable examples under `examples/`.
- **Typing & Python support**: Requires Python 3.10–3.14 (dropped EOL 2.7 and 3.4–3.9). Added PEP 561 `py.typed` marker and clean `mypy` typing across the package.

### Features & Ergonomics

- Added `MsOxMessage.from_bytes()` for parsing in-memory payloads (S3, HTTP uploads, pipelines).
- Added `MsOxMessage.to_dict()` for clean, JSON-serializable summary dictionaries.
- Added `MsOxMessage.save_attachments()` with sanitized filenames, path-traversal protection, and collision-free numbering.
- Added `MsOxMessage.plain_body`, `MsOxMessage.html_body`, and lazy `MsOxMessage.get_rtf_body()` (avoids unnecessary RTF decompression on HTML/plain emails).
- Added `Attachment.AttachmentHidden`, `Attachment.to_dict()`, `Recipient.to_dict()`, and `MsOxMessage.__repr__()`.
- Added `python -m msg_parser` entrypoint (`msg_parser/__main__.py`).
- Added CLI flags `--attachments`, `--compact`, `--include-attachments`, and `--version`.

### Fixes & Security

- Fixed `get_message_as_json()` to return valid UTF-8 JSON (`str`) instead of unsafe `pickle.dumps()` bytes, without mutating internal attachment state.
- Fixed `save_email_file()` to return the saved file path (`str`) instead of `True` (#181).
- Fixed CLI `UnicodeDecodeError` on binary `.msg` files by removing `argparse.FileType()` (#188, #304).
- Fixed `Message._collect_substg_properties()` to prefer stream-level property type codes over `PROPS_ID_MAP` (#98).
- Added full `__properties_version1.0` parsing for top-level messages, embedded messages, recipients, and attachments (codepages, timestamps, flags, `RecipientType`, `AttachMethod`, `AttachSize`).
- Fixed nested embedded message stream path resolution and added configurable `max_depth` (default `10`) and `max_stream_size` (default `100 MiB`) guards.
- Prevented silent overwrites when multiple recipients share the same address key.
- Fixed `DataModel` Python 3 decoding bugs across scalar and `PtypMultiple*` types (#126).
- Preserved raw binary bytes in `PtypBinary` and `PtypObject` without stripping null bytes (#218).
- Enhanced `decode_html_bytes()` with UTF-8/UTF-16 BOM, `<meta charset>`, codepage, and UTF-8 fallbacks.
- Fixed `EmailFormatter.build_email()` to set `Message-ID`, `References`, and `In-Reply-To` headers (#266), detect HTML/XHTML case-insensitively (#303), handle empty bodies and `None` fields (#102), emit `Content-Disposition: inline` for inline images with `Content-ID`, and strip CRLF characters to prevent header injection (`CWE-93`).
- Added `sanitize_filename()` and target-directory containment checks (`CWE-22`) in `save_file()` and `save_attachments()` (#222, #329).
- Fixed `MsOxMessage.is_valid_msg_file()` logic bug and added binary file-like object support.
- Upgraded `olefile>=0.47` and modernized dev dependencies (#263, #345); removed deprecated `pytest-runner`, `.travis.yml`, `setup.cfg`, `setup.py`, `requirements*.txt`, and stale `dist/` wheels from version control.

## 1.2.0 (2019-12-12)

- Python 3.x support
- Updates to Makefile
- Formatting and linting

## 1.0.0 (2018-10-29)

- Initial PyPI release
- Added `headers_dict` to message object

## 0.1.0 (2018-10-26)

- Initial commit
