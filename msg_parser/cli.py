"""Console script for msg_parser."""

from __future__ import annotations

import os
import sys
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from collections.abc import Sequence
from pathlib import Path

from msg_parser import MsOxMessage, __version__


def _existing_file(file_path: str) -> str:
    """Validate that the given path exists and is a regular file."""
    expanded = os.path.abspath(os.path.expanduser(file_path))
    if not os.path.isfile(expanded):
        raise ArgumentTypeError(f"{file_path} is not a readable file")
    return expanded


def _eml_output_path(output_path: str) -> str:
    """Validate an output directory or target ``.eml`` file path."""
    expanded = os.path.abspath(os.path.expanduser(output_path))
    path = Path(expanded)
    if path.is_dir():
        return expanded
    if path.suffix.lower() == ".eml" and path.parent.is_dir():
        return expanded
    raise ArgumentTypeError(f"{output_path} must be an existing directory or a .eml file path in an existing directory")


def create_parser(args: Sequence[str] | None = None) -> Namespace:
    """Build the CLI argument parser and parse ``args``."""
    parser = ArgumentParser(
        prog="msg_parser",
        description="Read, parse, and convert Microsoft Outlook MSG email files.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "-i",
        "--input",
        dest="input_file",
        required=True,
        help="path to the .msg file",
        metavar="FILE",
        type=_existing_file,
    )
    parser.add_argument(
        "-j",
        "--json",
        help="output parsed MSG as JSON to stdout",
        dest="json_output",
        action="store_true",
    )
    parser.add_argument(
        "--compact",
        help="emit single-line compact JSON output",
        dest="compact",
        action="store_true",
    )
    parser.add_argument(
        "--include-attachments",
        help="include base64-encoded attachment bytes in JSON output",
        dest="include_attachments",
        action="store_true",
    )
    parser.add_argument(
        "-e",
        "--eml",
        help="output directory or .eml file path to save the converted email",
        dest="eml_file",
        metavar="PATH",
        type=_eml_output_path,
    )
    parser.add_argument(
        "-a",
        "--attachments",
        help="directory to extract binary file attachments into",
        dest="attachments_dir",
        metavar="DIR",
    )
    return parser.parse_args(args)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``msg_parser`` console script."""
    args = create_parser(argv)

    try:
        ms_msg = MsOxMessage(args.input_file)
    except (OSError, ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    did_action = False

    if args.json_output or (not args.eml_file and not args.attachments_dir):
        indent = None if args.compact else 2
        print(
            ms_msg.get_message_as_json(
                include_attachment_data=args.include_attachments,
                indent=indent,
            )
        )
        did_action = True

    if args.eml_file:
        saved_path = ms_msg.save_email_file(args.eml_file)
        print(saved_path)
        did_action = True

    if args.attachments_dir:
        for saved in ms_msg.save_attachments(args.attachments_dir):
            print(saved)
        did_action = True

    return 0 if did_action else 1


if __name__ == "__main__":
    sys.exit(main())
