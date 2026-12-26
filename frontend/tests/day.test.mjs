import test from 'node:test'
import assert from 'node:assert/strict'
import {parseQuestion, fromHash, monthGrid, shiftMonth} from '../src/day.ts'

test('a day, a particular minute and Chinese wording', () => {
  const date='2024-02-29'
  for (const q of ['2024年2月29日你在干什么？','2024 年 2 月 29 号','2024.2.29','2024/2/29','2024-02-29']) {
    assert.deepEqual(parseQuestion(q),{date,clock:null})
  }
  for(const [q,clock] of [
    ['2024-02-29 08:00','08:00'],['2024年2月29日早上8点你在做什么','08:00'],
    ['2024年2月29号下午三点半','15:30'],['2024.02.29下午1点35分','13:35'],
    ['2024/2/29中午十二点','12:00'],['２０２４年２月２９日 ２３：５９','23:59'],
    ['2024年2月29日晚上九点二十分','21:20'],['2024年2月29日凌晨零点','00:00']
  ]) assert.deepEqual(parseQuestion(q),{date,clock})
  assert.deepEqual(fromHash('#2024-02-29T00:00'),{date,clock:'00:00'})
})
test('invalid or ambiguous cutoffs do not become a full-day request', () => {
  for (const q of ['2月29日','2023年2月29日','2024年1月32日','2024-01-01 08:60',
    '2024.1.2下午','2024.1.2 晚上12点','2024/1/1 24:00','2024/1/1 08:00:00',
    '2024-02-29 和 2025-02-28','2024.1.2 早上8点到下午三点']) {
    assert.equal(parseQuestion(q),null,q)
  }
  for (const h of ['#2024-02-30','#2024-01-01T35:00','#2024-01-01junk']) assert.equal(fromHash(h),null)
})
test('month navigation respects civil dates with Monday first', () => {
  assert.equal(monthGrid('2024-01')[0],'2024-01-01')
  assert.equal(monthGrid('2024-02')[3],'2024-02-01')
  assert.equal(monthGrid('2024-02').at(-1),'2024-02-29')
  assert.equal(shiftMonth('2024-12',1),'2025-01')
  assert.equal(shiftMonth('2024-01',-1),'2023-12')
})
