"""CLI entrypoint for the business controller."""

from .bootstrap import main
from .control.arguments import build_parser

__all__ = ["main", "build_parser"]
