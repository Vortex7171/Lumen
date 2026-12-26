from __future__ import annotations

import sys

from lumen.cli import main


def build_host_argv(argv: list[str]) -> list[str]:
    """Always launch the host, while accepting an optional explicit 'host' token."""
    arguments = argv[1:]
    if arguments and arguments[0] == "host":
        arguments = arguments[1:]
    return [argv[0], "host", *arguments]


if __name__ == "__main__":
    sys.argv = build_host_argv(sys.argv)
    main()
