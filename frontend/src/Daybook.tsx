import {useEffect, useState} from 'react'
import {ArrowRight, BookOpen, CalendarDays, ChevronLeft, ChevronRight, Clock3, LockKeyhole, Shuffle} from 'lucide-react'
import {Art, Logo} from './ui.tsx'
import {TimeChat,personalModel} from './TimeChat.tsx'
import {fromHash, human, monthGrid, parseQuestion, shiftMonth, validDay, type Answer, type Counts, type Point} from './day.ts'
import './daybook.css'

async function read<T>(request:object, signal:AbortSignal):Promise<T> {
  const response = await fetch('/api/daybook', {
    method:'POST', mode:'same-origin', referrerPolicy:'same-origin', cache:'no-store',
    signal, headers:{'Content-Type':'application/json'}, body:JSON.stringify(request)
  })
  if(!response.ok) throw new Error('读取失败')
  return response.json()
}

type Choose = (day:string,time?:string|null)=>void
const weekdays = '一二三四五六日'.split('')

function Calendar({point,days,choose}:{point:Point,days:Counts,choose:Choose}) {
  const {date,clock} = point
  const [month,setMonth] = useState(date.slice(0,7))
  useEffect(()=>setMonth(date.slice(0,7)),[date])
  const cells = monthGrid(month)
  const active = cells.filter(day=>days[day])
  return <section aria-label="记忆日历" className="db-calendar">
    <div className="row between db-month">
      <button className="icon" aria-label="上个月" disabled={month==='1900-01'} onClick={()=>setMonth(shiftMonth(month,-1))}><ChevronLeft size={18}/></button>
      <button title="显示所选日期" onClick={()=>setMonth(date.slice(0,7))}>{month.slice(0,4)} 年 {Number(month.slice(-2))} 月</button>
      <button className="icon" aria-label="下个月" disabled={month==='9998-12'} onClick={()=>setMonth(shiftMonth(month,1))}><ChevronRight size={18}/></button>
    </div>
    <div className="db-grid">
      {weekdays.map(w=><span key={w}>{w}</span>)}
      {cells.map((d,i)=>d ?
        <button key={d} aria-pressed={d===date} aria-label={human(d)+(days[d]? '，有记录':'，无记录')}
          title={days[d]?'这天有记录':'这天没有记录'} className={days[d]?'has-turn':''}
          onClick={()=>choose(d,clock)}>{Number(d.slice(-2))}</button> : <i key={i}/>)}
    </div>
    <div className="db-legend">本月有 {active.length} 天留下文字记录</div>
    <div className="db-time row between">
      <label className="row"><Clock3 size={15}/>截至
        <input type="time" aria-label="截至几点几分" value={clock??''} onChange={e=>choose(date,e.target.value||null)}/>
      </label>
      <button aria-pressed={!clock} onClick={()=>choose(date)}>全天</button>
    </div>
  </section>
}

function Recent({data}:{data:Answer}) {
  const r = data.recent
  if(!r.n) return null
  const groups = [
    ['聊天话题',r.topics.slice(0,3)],['提问方式',r.thinking],['说话习惯',r.speaking]
  ] as const
  return <details className="db-recent">
    <summary>那时的我 <span>截至所选时间的近 30 天 · {r.days} 天有记录</span></summary>
    <div className="db-stats">
      {groups.map(([label,items])=><section key={label}><h3>{label}</h3>
        {items.map(([name,n])=><div className="row between" key={name}>{name}<span>{n} 条</span></div>)}
        {!items.length && <p>线索不足</p>}
      </section>)}
    </div>
    <p>近 30 个自然日共 {r.n} 条文字，提问方式和说话习惯取自其中 {r.sample} 条筛选后的中文短句。每条可匹配多个特征。到这一刻，累计有 {data.through} 条发言。</p>
  </details>
}

function Reading({point,choose}:{point:Point,choose:Choose}) {
  const [reveal,setReveal] = useState(false)
  const [data,setData] = useState<Answer|null>(null)
  const [error,fail] = useState(false)
  const [retry,again] = useState(0)
  const {date,clock} = point
  useEffect(()=>{
    const controller = new AbortController()
    const {signal} = controller
    fail(false)
    read<Answer>({date,clock,reveal},signal).then(value=>{
      if(!signal.aborted) setData(value)
    }).catch(()=>{if(!signal.aborted) fail(true)})
    return ()=>controller.abort()
  },[date,clock,reveal,retry])
  if(error) return <p role="alert">读取失败，请检查本机服务。<button className="accent" onClick={()=>again(n=>n+1)}>重新读取</button></p>
  if(!data) return <div role="status" className="writing">正在翻看这一天…</div>
  const available = data.events.reduce((sum,event)=>sum+event.available,0)
  return <article className="db-reading">
    <div className="db-caption row between">
      <h2>那天，我在做什么？</h2>
      <span>{data.n} 条发言 · {data.count} 段对话</span>
    </div>
    <p className="db-answer" aria-live="polite">{data.answer}</p>
    {!!personalModel && data.through>0 && <TimeChat point={point} hasToday={available>0}/>}
    {!data.n && clock && <button className="outline" onClick={()=>choose(date)}>改查全天</button>}
    {data.n>0 && <div className="db-trace row between">
      <span>当天记录{clock?' · 截至 '+clock:''}</span>
      {available ? <button className="row accent" aria-expanded={reveal} onClick={()=>setReveal(!reveal)}>
        <BookOpen size={15}/>{reveal?'收起原话':`查看 ${available} 条原话`}
      </button> : <span>没有可显示的原话</span>}
    </div>}
    <ol className="db-timeline">
      {data.events.map((e,i)=><li key={i}>
        <div className="row db-line">
          <time>{e.start}{e.end!==e.start?' – '+e.end:''}</time>
          <span>{e.subjects.join(' · ')||'话题不明'}</span>
          <small>{e.n} 条</small>
        </div>
        {reveal && e.evidence?.map((item,j)=><blockquote key={j}>
          <div>{item.at} · {item.kind}{item.partial?' · 节选':''}</div>
          {item.text}{item.partial?'…':''}
        </blockquote>)}
        {reveal && !!e.available && !e.evidence && <p role="status">正在读取原话…</p>}
      </li>)}
    </ol>
    <p className="db-note">依据当天你发给 ChatGPT 的文字归纳。提到的计划、地点和照片无法证实当天的行程。部分敏感信息和长文已隐藏。</p>
    <Recent data={data}/>
  </article>
}

function Explorer({days}:{days:Counts}) {
  const all = Object.keys(days).sort()
  const latest = all[all.length-1]
  const initial = ()=>fromHash(location.hash)??{date:latest,clock:null}
  const [point,setPoint] = useState<Point>(initial)
  const [question,write] = useState('')
  const [invalid,warn] = useState(Boolean(location.hash && !fromHash(location.hash)))
  const {date,clock} = point
  const prev = all.filter(day=>day<date).at(-1)
  const next = all.find(day=>day>date)
  const weekday = new Date(date+'T00:00:00Z').getUTCDay()
  const season = Math.floor((Number(date.slice(5,7))%12)/3)
  function choose(date:string,clock:string|null=null) {
    if(!validDay(date)) return
    warn(false)
    write('')
    setPoint({date,clock})
    // Only an explicit deep link contains a date. Keep subsequent lookups
    // and all question text out of the browser's history.
    if(location.hash) history.replaceState(null,'',location.pathname)
  }
  useEffect(()=>{
    function change() {
      const selected = fromHash(location.hash)
      if(selected) {setPoint(selected);warn(false);write('')}
      else if(location.hash) warn(true)
    }
    window.addEventListener('hashchange',change)
    return ()=>window.removeEventListener('hashchange',change)
  },[])
  function randomDay(){
    const others = all.filter(day=>day!==date)
    if(others.length) choose(others[Math.floor(Math.random()*others.length)])
  }
  return <>
    <header className="row between">
      <div className="row identity"><Logo/><span className="mode live row"><LockKeyhole size={12}/>{personalModel?'本机检索':'仅本机'}</span></div>
      <button className="row db-shuffle" onClick={randomDay} disabled={all.length===1 && date===latest}><Shuffle size={15}/>随机翻一天</button>
    </header>
    <main className="story">
      <section className="postcard">
        <Art index={[3,0,1,2][season]}/>
        <div className="hero-text">
          <div className="chapter">MEMORY CALENDAR</div>
          <h1>{human(date)}</h1>
          <div className="row cutoff"><CalendarDays size={14}/>星期{'日一二三四五六'[weekday]}　{clock?'截至 '+clock:'全天'} · 北京时间</div>
        </div>
      </section>
      <form className="db-query row" autoComplete="off" onSubmit={event=>{
        event.preventDefault()
        const selection = question.trim() ? parseQuestion(question) : {date,clock:null}
        if(selection) choose(selection.date,selection.clock)
        else warn(true)
      }}>
        <input aria-label="选择日期" type="date" min="1900-01-01" max="9998-12-31" value={date}
          onChange={event=>choose(event.target.value,clock)}/>
        <input type="text" aria-label="按日期提问" placeholder={human(date)+'你在干什么？'} maxLength={120}
          value={question} spellCheck={false} onChange={e=>{write(e.target.value);warn(false)}}/>
        <button className="row" type="submit" aria-label="查询这一天"><ArrowRight size={20}/></button>
      </form>
      {invalid && <p role="alert">请写一个完整、有效的日期，可加具体时分。比如「{human(date)}下午三点你在做什么？」</p>}
      <div className="db-pair">
        <section className="db-page">
          <Reading key={date+(clock??'')} point={point} choose={choose}/>
        </section>
        <div className="db-picker">
          <Calendar {...{point,days,choose}}/>
          <nav className="db-neighbors row between" aria-label="附近有记录的日期">
            <button disabled={!prev} onClick={()=>prev&&choose(prev)}><ChevronLeft size={15}/><span>上个记录日{prev&&<time>{prev}</time>}</span></button>
            <button disabled={!next} onClick={()=>next&&choose(next)}><span>下个记录日{next&&<time>{next}</time>}</span><ChevronRight size={15}/></button>
          </nav>
        </div>
      </div>
      <footer>ChatGPT 导出 · {all[0]} 至 {latest} · 共 {all.length} 天有发言<br/>日历标记覆盖整个导出范围，回顾和画像只读到所选时刻。</footer>
    </main>
  </>
}

export function Daybook() {
  const [days,setDays] = useState<Counts>()
  const [error,fail] = useState(false)
  useEffect(()=>{
    const controller = new AbortController()
    read<{days:Counts}>({view:'calendar'},controller.signal)
      .then(({days})=>setDays(days)).catch(()=>{if(!controller.signal.aborted) fail(true)})
    return ()=>controller.abort()
  },[])
  return <div className="daybook">{days ? <Explorer days={days}/> :
    <p className="writing" role="status">{error?'无法读取记忆日历，请检查本机服务并刷新页面。':'正在翻开记忆日历…'}</p>}</div>
}
