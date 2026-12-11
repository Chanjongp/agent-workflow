"""테스트가 scripts/awf 를 import 할 수 있게 경로를 잡는다."""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
