"""Allow running Codoh with `python -m codoh`."""

import sys

from codoh.cli import main

if __name__ == "__main__":
    sys.exit(main())
