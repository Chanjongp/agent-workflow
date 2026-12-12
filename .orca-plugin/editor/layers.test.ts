import { assert, test } from 'orca/testing'
import { stepInfo } from './layers'

test('a layer can have both previous and upcoming steps', () => {
  assert.equal(stepInfo({ s: 'next', label: 'ship · verify', note: 'analyze · implement ✓' }),
    '다음 · ship · verify (analyze · implement ✓)')
  assert.equal(stepInfo({ s: 'now', label: 'checks', note: '진행 중' }), '현재 · checks (진행 중)')
  assert.equal(stepInfo({ s: 'done', label: '✓' }), '지나온 층')
})

test('a held runner and pending decision retain their own status in the expanded row', () => {
  assert.equal(stepInfo({ s: 'done', label: '러너' }), '러너')
  assert.equal(stepInfo({ s: 'done', label: '러너', note: '멈춤', bad: true }), '러너 (멈춤)')
  assert.equal(stepInfo({ s: 'next', label: '게이트 1', note: '판정 대기', bad: true }), '게이트 1 (판정 대기)')
})
