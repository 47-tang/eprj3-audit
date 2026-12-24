"""Allow `python3 -m eprj3_audit` invocation."""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
