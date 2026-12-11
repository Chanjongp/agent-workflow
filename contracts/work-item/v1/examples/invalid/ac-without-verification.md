<!-- reason: AC-02 에 이어진 검증 방법(SC-nn · test · review)이 없다 -->
---
id: W-0020
kind: task
title: 지난 마감을 목록에서 보이기
status: open
---

## 문제와 기대 결과

할 일 목록에서 마감이 지난 할 일을 구별할 수 없다. 이 작업이 끝나면 사용자는 지난 마감을 목록에서 바로 본다.

## 예상 해결책

- 고칠 위치: `web/todo/TodoRow.tsx:30` 의 마감일 표시.

## 수용 기준

- [ ] AC-01 마감이 지난 할 일의 마감일은 빨간 글자로 보인다.
- [ ] AC-02 완료한 할 일은 마감이 지나도 빨간 글자로 보이지 않는다.

## 검증 방법

- AC-01 → test: web/todo/TodoRow.test.tsx

## 결정 필요

<!-- aw:begin:decisions -->
없음
<!-- aw:end:decisions -->
