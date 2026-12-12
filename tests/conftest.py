"""Configuration commune des tests : rend le paquet `app` du moteur importable."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
