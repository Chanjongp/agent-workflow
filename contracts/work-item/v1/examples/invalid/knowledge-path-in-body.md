<!-- reason: 본문에 지식 저장소의 명세 파일 경로와 명세 ID 를 썼다 -->
---
id: W-0012
kind: task
title: 이번 달 주문을 CSV 로 내려받기
status: open
spec_ref: SPEC-0002
step: S1
---

## 문제와 기대 결과

운영자는 주문을 하나씩 옮겨 적는다. 설계는 specs/orders/SPEC-0002-order-export.md 를 본다.

## 예상 해결책

- 새로 만들 것: `src/orders/export.py` 의 CSV 생성 함수.

## 수용 기준

- [ ] AC-01 내보내기 파일의 첫 행은 열 이름이다.

## 검증 방법

- AC-01 → test: tests/test_export.py::test_header_row

## 결정 필요

<!-- aw:begin:decisions -->
없음
<!-- aw:end:decisions -->
