"""Single source of truth per la posizione dei motori HEXAD.

I motori vivono SOLO nelle cartelle root del repository (`<repo>/<Nome>-Engine/`).
Non esiste più alcuna copia interna in `Hexad-Engine/engines/`: ogni import dei motori
passa da qui.
"""

from __future__ import annotations

import os
import sys
from typing import List

HEXAD_ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HEXAD_ENGINE_DIR)

ENGINE_NAMES = (
    "Oculus-Engine",
    "Coris-Engine",
    "Anima-Engine",
    "Mneme-Engine",
    "Demon-Engine",
    "Peira-Engine",
)


def engine_dirs() -> List[str]:
    """Percorsi assoluti delle cartelle canoniche dei motori presenti su disco."""
    return [p for p in (os.path.join(REPO_ROOT, name) for name in ENGINE_NAMES) if os.path.isdir(p)]


def install_engine_paths() -> List[str]:
    """Aggiunge a sys.path (in testa, idempotente) le cartelle canoniche dei motori e Hexad-Engine."""
    dirs = engine_dirs()
    for path in reversed([HEXAD_ENGINE_DIR] + dirs):
        if path not in sys.path:
            sys.path.insert(0, path)
    return dirs
