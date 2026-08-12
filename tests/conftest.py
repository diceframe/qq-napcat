from __future__ import annotations

import os
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _core_root() -> Path:
    candidates = [
        Path(os.environ["DICEFRAME_CORE_ROOT"]) if os.getenv("DICEFRAME_CORE_ROOT") else None,
        REPO_ROOT.parent / "trpg",
        REPO_ROOT / "diceframe-core",
    ]
    for candidate in candidates:
        if candidate and (candidate / "src" / "bots" / "bridge_core").is_dir():
            return candidate.resolve()
    raise RuntimeError(
        "DiceFrame bridge_core was not found. Set DICEFRAME_CORE_ROOT to a DiceFrame v2.0.0+ checkout."
    )


for path in (_core_root(), REPO_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
