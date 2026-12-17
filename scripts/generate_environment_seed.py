# -*- coding: utf-8 -*-
"""Wrapper de SQL cifrado para ``sss.cli.generate_environment_seed``."""
import os
import sys

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, _SRC)

from sss.cli.generate_environment_seed import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
