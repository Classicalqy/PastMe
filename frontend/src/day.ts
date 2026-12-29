export type Point = {date:string,clock:string|null}
export type Counts = Record<string,number>
export type Session = {
  start:string, end:string, period:string, n:number, subjects:string[], available:number, activity:string,
  evidence?: {at:string, kind:string, text:string, partial:boolean}[]
}
type Breakdown = [string,number][]
export type Answer = Point & {
  n:number, count:number, through:number, answer:string, events:Session[],
  recent: {n:number,days:number,sample:number,topics:Breakdown,thinking:Breakdown,speaking:Breakdown}
}
export const pad = (n:number) => String(n).padStart(2,'0')
export const human = (day:string) => {
  const [y,m,d] = day.split('-').map(Number)
  return `${y}年${m}月${d}日`
}
export function validDay(date:string) {
  if(!/^\d{4}-\d\d-\d\d$/.test(date) || date < '1900-01-01' || date > '9998-12-31') return false
  const dt = new Date(date+'T00:00:00Z')
  return !isNaN(dt.getTime()) && dt.toISOString().slice(0,10)===date
}
export function fromHash(hash:string): Point|null {
  const m = /^#(\d{4}-\d\d-\d\d)(?:T((?:[01]\d|2[0-3]):[0-5]\d))?$/.exec(hash)
  return m && validDay(m[1]) ? {date:m[1],clock:m[2]??null} : null
}

export function monthGrid(month:string) {
  const [y,m] = month.split('-').map(Number)
  const before = (new Date(Date.UTC(y,m-1,1)).getUTCDay()+6)%7
  const length = new Date(Date.UTC(y,m,0)).getUTCDate()
  return Array.from({length:before+length},(_,i)=>i<before?'':month+'-'+pad(i+1-before))
}

export function shiftMonth(month:string,by:number) {
  const [y,m] = month.split('-').map(Number)
  return new Date(Date.UTC(y,m-1+by,1)).toISOString().slice(0,7)
}
