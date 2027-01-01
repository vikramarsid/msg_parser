"""Allow running the package via ``python -m msg_parser``."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
