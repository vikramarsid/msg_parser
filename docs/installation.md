# Installation

## Stable release

Using `uv` (recommended):

```bash
uv add msg_parser

# With optional compressed RTF body decompression
uv add "msg_parser[rtf]"
```

Using `pip`:

```bash
pip install msg_parser

# With optional compressed RTF body decompression
pip install "msg_parser[rtf]"
```

## From source

```bash
git clone https://github.com/vikramarsid/msg_parser.git
cd msg_parser

# With uv (recommended)
uv sync --group dev

# Or with pip
pip install -e ".[dev]"
```
