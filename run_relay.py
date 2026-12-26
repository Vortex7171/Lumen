from __future__ import annotations

import sys

from lumen.cli import main

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "relay", *sys.argv[1:]]
    main()
