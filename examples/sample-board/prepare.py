"""샘플 상태 파일을 가리키는 Orca 보드 파일을 임시 폴더에 만든다."""

import json
import shutil
import tempfile
from pathlib import Path


def main() -> None:
    sample = Path(__file__).resolve().parent
    folder = Path(tempfile.mkdtemp(prefix="agent-workflow-board-demo-"))
    # state/v1 의 work_dir 은 절대 경로다. 상태와 작업 폴더를 임시 폴더에 복사하고 그 경로를 적는다.
    state = folder / "state"
    work = folder / "work"
    shutil.copytree(sample / "state", state)
    shutil.copytree(sample / "work", work)
    for ledger in sorted(work.glob("*/ledger.md")):
        item = state / "items" / f"{ledger.parent.name}.json"
        data = json.loads(item.read_text(encoding="utf-8"))
        data["work_dir"] = str(ledger.parent)
        data["ledger"] = str(ledger)
        item.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    board = folder / "demo.awboard"
    config = {
        "view": "layers",
        "project": "sample-board",
        "orchestrator": "inline",
        "stateDir": str(state),
        "specsDir": str(sample / "specs"),
        "manual": [
            {"layer": "L1", "title": "반복할 일의 시작일 정하기", "label": "설계 초안", "note": "매주 반복할 때의 시작일을 검토해요."},
            {"layer": "L2", "title": "할 일 검색을 작업 항목으로 나누기", "label": "계획", "note": "제목 검색과 상태 필터를 나눠요."},
        ],
    }
    board.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(board)


if __name__ == "__main__":
    main()
