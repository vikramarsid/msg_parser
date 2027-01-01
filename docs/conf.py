"""Sphinx documentation configuration for msg_parser."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(".."))

from msg_parser import __version__ as version_mod  # noqa: E402

project = "msg_parser"
copyright = "2018-2026, Vikram Arsid"
author = "Vikram Arsid"

version = version_mod.__version__
release = version_mod.__version__

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]

myst_enable_extensions = ["colon_fence", "deflist"]

templates_path = ["_templates"]
source_suffix = {".md": "markdown"}
master_doc = "index"
language = "en"
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "alabaster"
html_static_path = ["_static"]
htmlhelp_basename = "msg_parserdoc"
