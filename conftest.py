"""Pone la raiz del proyecto en sys.path para que `pytest` pelado encuentre el
paquete en `src/` sin requerir instalacion previa.

`python -m pytest` inserta el cwd automaticamente, pero `pytest` a secas no: sin
este archivo el CI falla con ModuleNotFoundError aunque en local funcione.
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SRC = RAIZ / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
