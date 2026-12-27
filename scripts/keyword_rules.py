"""The rules live in the package (src/bidscope/keywords.py), so training and the API use the same ones."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from bidscope.keywords import *  # noqa
