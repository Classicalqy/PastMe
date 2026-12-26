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
function clockNumber(value:string) {
  const digit = (s:string) => '零一二三四五六七八九'.indexOf(s.replace('两','二'))
  if(value==='十') return '10'
  if(value.length===1) return String(digit(value))
  const [a,b] = value.split('十')
  return String((a?digit(a):1)*10+(b?digit(b):0))
}
export function parseQuestion(input:string): Point|null {
  const s = input.normalize('NFKC').trim()
  const dates = [...s.matchAll(/(?<!\d)(\d{4})(?:\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})(?!\d)[日号]?|([-./])(\d{1,2})\4(\d{1,2})(?!\d))/g)]
  if(dates.length!==1) return null
  const [matched,y,m,d,,month,day] = dates[0]
  const date = y+'-'+pad(Number(m??month))+'-'+pad(Number(d??day))
  if(!validDay(date)) return null
  const rest = s.replace(matched,'').replace(/\s/g,'')
    .replace(/(?:[一二三四五]?(?:十[一二三四五六七八九]?)|[零一二三四五六七八九两])(?=[点时分])/g,clockNumber)
  const time = /(凌晨|早上|上午|中午|下午|晚上|傍晚|夜里)?(\d{1,2})(?::(\d{1,2})|[点时](?:(半)|(\d{1,2})分?)?)/.exec(rest)
  const extra = time ? rest.replace(time[0],'') : rest
  // Reject ambiguous cutoffs instead of silently showing the rest of the day.
  if(/[\d:秒]|凌晨|早上|上午|中午|下午|晚上|傍晚|夜里|半夜|[一二三四五六七八九十两]点/.test(extra)) return null
  if(!time) return {date,clock:null}
  const [,part,h,mm,half,min] = time
  let hour = Number(h)
  const minute = Number(mm??min??(half?30:0))
  if(hour>23 || minute>59 || (part && hour>12)) return null
  if(part) {
    if(part==='凌晨' && hour===12) hour=0
    else if(/下午|晚上|傍晚|夜里/.test(part)) {
      if(hour===0 || (hour===12 && part!=='下午')) return null
      if(hour<12) hour+=12
    } else if(part==='中午' && hour<11) {
      if(hour!==1 && hour!==2) return null
      hour+=12
    }
  }
  return {date,clock:pad(hour)+':'+pad(minute)}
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
