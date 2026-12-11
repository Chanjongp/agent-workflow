<!-- reason: 실행 러너가 역할 보고를 읽은 뒤 쓴 러너 인계 파일(ASCII 절 키 제목) -->
# handoff — runner new-login-button-copy (context 43.5%)

## goal

C-0005 가 verify 를 통과하고 감독에게 DONE 을 보낸다.

## done

- implement → checks → ship 을 마쳤다. 전달물은 C-0005, HEAD 는 4be7d02 다.

## remaining

1. 지금 단계: verify, 회차 run 1. 떠 있는 역할 인스턴스는 없다.
2. verify 를 RUN 1 · EXPECTED_HEAD 4be7d02 로 띄운다.
3. verify done 이면 verified_sha 를 쓰고 ledger 한 줄 뒤 DONE 을 보낸다.

## changed_files

없음

## constraints

- direct 경로다. 승인 게이트가 없다.
- 리뷰 지적 R-2 는 자동 무시로 판정했다(card auto_handled).

## blocked

없음

## first_action

상태 파일에서 change_ref 와 HEAD 가 C-0005 · 4be7d02 인지 확인한다.
