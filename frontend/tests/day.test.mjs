import test from 'node:test'
import assert from 'node:assert/strict'
import {fromHash, human, monthGrid, shiftMonth, validDay} from '../src/day.ts'

test('calendar links select a whole day or an exact minute', () => {
  const date='2024-02-29'
  assert.equal(human(date),'2024年2月29日')
  assert.deepEqual(fromHash('#'+date),{date,clock:null})
  for(const clock of ['00:00','15:30','23:59']) {
    assert.deepEqual(fromHash('#'+date+'T'+clock),{date,clock})
  }
  for(const day of ['1900-01-01','9998-12-31']) assert.equal(validDay(day),true)
})

test('out-of-range dates and malformed links do not select a day', () => {
  for(const day of ['1899-12-31','9999-01-01','2023-02-29','2024-02-30','2024-1-1']) {
    assert.equal(validDay(day),false,day)
    assert.equal(fromHash('#'+day),null,day)
  }
  for(const time of ['24:00','08:60','08:00:00','15:30junk','']) {
    assert.equal(fromHash('#2024-01-01T'+time),null,time)
  }
})

test('month navigation respects civil dates with Monday first', () => {
  assert.equal(monthGrid('2024-01')[0],'2024-01-01')
  assert.equal(monthGrid('2024-02')[3],'2024-02-01')
  assert.equal(monthGrid('2024-02').at(-1),'2024-02-29')
  assert.equal(shiftMonth('2024-12',1),'2025-01')
  assert.equal(shiftMonth('2024-01',-1),'2023-12')
})
