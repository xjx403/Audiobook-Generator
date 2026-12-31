"""Backward-compatible entry script for Audiobook-Generator v2.0.

Usage:
    python generator.py                     # Converts data/test.txt -> data/audiobook (default Edge-TTS)
    python generator.py --drama             # Converts data/test.txt in Stage 3 multi-character drama mode
    python generator.py serve               # Launches the Web Studio UI at http://127.0.0.1:8000
    python generator.py providers           # Lists all 10 TTS API engines + open-source models
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly without `pip install -e .`
_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from audiobook_generator.cli import main  # noqa: E402


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or (args[0].startswith("-") and args[0] not in ("-h", "--help", "--version")):
        # Preserve legacy `python generator.py` default behavior on data/test.txt
        args = ["generate", "data/test.txt", "-o", "data/audiobook", *args]
    raise SystemExit(main(args))
