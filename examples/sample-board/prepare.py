"""샘플 상태 파일을 가리키는 Orca 보드 파일을 임시 폴더에 만든다."""

import json
import tempfile
from pathlib import Path


def main() -> None:
    sample = Path(__file__).resolve().parent
    folder = Path(tempfile.mkdtemp(prefix="agent-workflow-board-demo-"))
    board = folder / "demo.awboard"
    config = {
        "view": "layers",
        "project": "sample-board",
        "orchestrator": "inline",
        "stateDir": str(sample / "state"),
        "specsDir": str(sample / "specs"),
    }
    board.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(board)


if __name__ == "__main__":
    main()
