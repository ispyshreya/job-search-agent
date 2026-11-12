#!/usr/bin/env python3
"""Run the engine without installing it: python jsa.py <command>. Skills call this file."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from jobsearch_agent.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
