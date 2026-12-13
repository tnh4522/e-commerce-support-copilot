"""CLI entrypoint to start the Support Copilot local web server."""

from __future__ import annotations

import argparse
import uvicorn

from .app import create_app
from .config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run E-commerce Support Copilot server.")
    parser.add_argument("--host", default=None, help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default 8001)")
    parser.add_argument("--data-dir", default=None, help="SQLite runtime data directory")
    args = parser.parse_args(argv)

    settings = Settings.from_env(data_dir=args.data_dir)
    host = args.host or settings.host
    port = args.port or settings.port

    app = create_app(settings=settings)
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
