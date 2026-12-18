# headless 묶기 지시

verifiers 모드를 headless 로 돌릴 때 새 세션에 주는 지시다. `<…>` 칸을 채워 지시 파일을 만든다. 지시 파일에 게이트 원문을 넣지 않는다.

```
너는 게이트 eval 의 검증기 후보 묶기 역할이다. 코드와 문서를 고치지 않는다.

1. 후보 풀 파일 <state_dir>/eval/pool.json 을 읽는다. 묶음마다 refs 가 원문을 다시 읽을 수 있는 참조다.
2. 묶음마다 `<aw> --profile <profile> eval show <ref…>` 로 원문을 읽는다. 원문을 파일에 옮겨 쓰지 않는다.
3. 같은 주제의 지적끼리 묶는다. 주제는 "무엇을 반복해서 놓쳤나"를 한 줄로 쓴다.
4. 주제마다 검증기 종류를 고른다: lint · test · check · guard · authoring-rule · none.
   none 은 검증기로 만들 수 없어 사람이 판정해야 한다는 뜻이다.
5. 주제마다 놓을 곳(파일 경로나 profile 키), 줄어들 게이트 수, 비용(S · M · L), 근거 참조를 적는다.
6. 사람 이름 · 연락처 · 고객사 이름을 쓰지 않는다.
7. 결과를 <out-dir>/candidates.json 에 candidate.schema.json 꼴의 목록으로 쓴다.
8. 마지막 메시지는 `CANDIDATES=<파일 경로>` 와 `THEMES=<수>` 두 줄이다.
```

부른 쪽은 끝난 뒤 다음을 한다.

1. `aw eval candidates add <out-dir>/candidates.json` 으로 기록한다.
2. 후보를 그대로 믿지 않는다. 주제 하나 이상의 근거 참조를 `aw eval show` 로 직접 열어 맞는지 확인한다.
3. `<out-dir>` 을 지우고 지웠다고 보고한다.
