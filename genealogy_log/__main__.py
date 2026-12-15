"""Allow running the MCP server with python -m genealogy_log."""

from .server import main

if __name__ == "__main__":
    raise SystemExit(main())
