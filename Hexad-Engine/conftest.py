"""Configurazione pytest per Hexad-Engine: i motori si importano solo dalle cartelle root canoniche."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine_paths import install_engine_paths  # noqa: E402

install_engine_paths()
