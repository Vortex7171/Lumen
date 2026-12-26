from __future__ import annotations

import argparse
import logging
import os

from . import __version__
from .config import HostConfig
from .host import run_host
from .relay import run_relay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lumen",
        description="Local-first cross-platform desktop streaming.",
    )
    parser.add_argument("--version", action="version", version=f"Lumen {__version__}")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    subparsers = parser.add_subparsers(dest="command", required=True)

    host = subparsers.add_parser("host", help="Share this computer's screen")
    host.add_argument("--name", help="Display name shown to clients")
    host.add_argument("--bind", default=None, help="Listen address (default: 0.0.0.0)")
    host.add_argument("--port", type=int, default=None, help="Local web client port (default: 47821)")
    host.add_argument("--relay", help="Rendezvous service URL, e.g. https://relay.example.com")
    host.add_argument("--allow-input", action="store_true", help="Allow remote keyboard/mouse input (view-only by default)")
    host.add_argument("--max-width", type=int, default=None, help="Maximum encoded video width (default: 1920)")

    relay = subparsers.add_parser("relay", help="Run a self-hosted rendezvous signalling service")
    relay.add_argument("--bind", default=os.getenv("RELAY_BIND", "0.0.0.0"))
    relay.add_argument("--port", type=int, default=int(os.getenv("RELAY_PORT", "8787")))
    return parser


def main() -> None:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.command == "host":
        overrides = {
            "name": args.name,
            "bind": args.bind,
            "port": args.port,
            "relay_url": args.relay,
            "allow_input": True if args.allow_input else None,
            "max_width": args.max_width,
        }
        # Preserve env/default values when a CLI option was not supplied.
        config = HostConfig.from_env(**{key: value for key, value in overrides.items() if value is not None})
        run_host(config)
    elif args.command == "relay":
        run_relay(args.bind, args.port)


if __name__ == "__main__":
    main()
