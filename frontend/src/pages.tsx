import {useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode} from 'react'
import {BookOpen, CalendarDays, ChevronDown, Columns3} from 'lucide-react'
import {askOthers, dotted, failureText, monthEnd, period, trace, type Archive, type DatedReply, type Reply} from './archive.ts'
import {Art, Composer, CopyButton, MemoryCard, Seal} from './ui.tsx'
import {keyFile, keyName, provider, recipient} from './provider.ts'

export type Thread = {id:string; date:string; turns:{q:string; reply:Reply}[]}
type Context = {
  archive: Archive
  bookmarks: string[]
  toggle: (id:string) => void
}
type ChatProps = Context & {
  thread: Thread
  update: (next: Thread) => void
  change: (key:string) => void
  busy: boolean
  setBusy: (busy:boolean) => void
}

function Postcard({date,index}:{date:string; index:number}) {
  return <section className="postcard">
    <Art index={index}/>
    <div className="hero-text">
      <div className="chapter">CHAPTER {String(index+1).padStart(2,'0')}</div>
      <h1>致 {period(date)}的我</h1>
      <div className="row cutoff"><CalendarDays size={15}/>记忆截至 {dotted(monthEnd(date))}</div>
    </div>
  </section>
}

// Keep the trigger and the beginning of expanded content together, including
// when a group of replies is taller than the visible part of the conversation.
function Reveal({id,children,ready=true}:{id?:string; children:ReactNode; ready?:boolean}) {
  const panel = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const box = panel.current!
    const scroll = box.closest('.conversation')!
    const timeline = scroll.querySelector('.timeline')!
    const viewport = scroll.getBoundingClientRect()
    const rect = box.getBoundingClientRect()
    const available = rect.top - viewport.top - timeline.clientHeight - 52
    const overflow = rect.bottom - viewport.bottom + 14
    if(overflow > 0 && available > 0) scroll.scrollTop += Math.min(available,overflow)
  },[ready])
  return <div className="reveal" id={id} ref={panel}>{children}</div>
}

function Comparison({question,date,...context}:Context & {question:string;date:string}) {
  const {archive} = context
  const [results,setResults] = useState<Record<string,Reply>>({})
  const [failed,setFailed] = useState('')
  const received = useRef<Record<string,Reply>>({})
  const [attempt,retry] = useState(0)
  useEffect(() => {
    let active = true
    setFailed('')
    askOthers(archive,date,question,({date,reply})=>{
      if(active) {
        received.current = {...received.current,[date]:reply}
        setResults(received.current)
      }
    },received.current).catch(error => {if(active) setFailed(failureText(error))})
    return () => {active=false}
  },[archive,date,question,attempt])
  const dates = archive.dates.filter(d=>d!==date)
  const finished = dates.every(d=>results[d])
  return <Reveal ready={finished}>
    <div className="comparison-question truncate" title={question}>“{question}”</div>
    <section aria-label="其他时期的回答" className="comparisons">
      {dates.map(d => results[d] ?
        <Response key={d} {...context} date={d} reply={results[d]} variant="comparison"/> :
        <article key={d} className="message comparison"><div className="paper">
          <div className="mini-art"><Art index={archive.dates.indexOf(d)}/><h3>{dotted(d)}</h3></div>
          <p className="writing">{failed?'尚未收到回信':'正在写回信…'}</p>
        </div></article>
      )}
    </section>
    {failed && <p role="alert">{failed} <button onClick={()=>retry(n=>n+1)}>重试未送达的回信</button></p>}
  </Reveal>
}

type ResponseProps = Context & DatedReply & {variant:'opening'|'answer'|'comparison';question?:string}

function Response({reply,date,variant,question,...context}:ResponseProps) {
  const {archive,bookmarks,toggle} = context
  const [expanded, expand] = useState(false)
  const [comparing, compare] = useState<boolean|null>(null)
  const memoryId = useId(), comparisonId = useId()
  const records = trace(archive,date,reply)
  const other = variant==='comparison'
  const opening = variant==='opening'

  return <article aria-label={period(date)+'的我'} className={'message '+variant}>
    <div className="paper">
      {opening && <Seal date={date}/>}
      {other && <div className="mini-art">
        <Art index={archive.dates.indexOf(date)}/><h3>{dotted(date)}</h3>
      </div>}
      <div className="message-body">
        {opening && <h2>嗨，未来的我：{archive.model && <small className="attribution">预写开场信</small>}</h2>}
        {variant==='answer' && <h3>{period(date)}的我</h3>}
        {reply.body.split('\n\n').map((p,i) => <p key={i}>{p}</p>)}
      </div>
      <div className="row paper-foot">
        {records.length
          ? <button className="row sources" aria-expanded={expanded} aria-controls={memoryId}
              onClick={() => expand(!expanded)}>
              <BookOpen size={16}/>{expanded?'收起记忆':'查看 '+records.length+' 条记忆'}<ChevronDown size={14}/>
            </button>
          : <span className="muted small">{reply.kind==='no_match'?'未找到记忆 · 未调用 AI':archive.model?'未引用记忆':'没有匹配的记忆'}</span>}
        {question && !archive.needsKey && <button className="row compare-trigger" aria-expanded={!!comparing} aria-controls={comparisonId}
            title={archive.model?'向 '+recipient+' 分别询问另外三个时期，可能产生额外费用':undefined}
            onClick={() => compare(!comparing)}>
            <Columns3 size={16}/>{comparing?'收起其他回答':'也问问其他时期的我'}<ChevronDown size={14}/>
          </button>}
        {!other && <CopyButton text={reply.body}/>}
      </div>
      {expanded && <Reveal id={memoryId}>
        <section className="evidence" aria-label={dotted(date)+' 的记忆原文'}>
          <div className="hint">模拟用户原文 · 截至 {dotted(monthEnd(date))}</div>
          {records.map(item => <MemoryCard key={item.id} {...{item,bookmarks,toggle}}/>)}
        </section>
      </Reveal>}
    </div>
    {question && comparing!==null && <div id={comparisonId} hidden={!comparing}>
      <Comparison question={question} date={date} {...context}/>
    </div>}
  </article>
}

export function Chat({thread,update,change,busy,setBusy,...context}:ChatProps) {
  const {archive} = context
  const {date,turns} = thread
  const [failed,setFailed] = useState('')
  const [pending,setPending] = useState('')
  const scroll = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = scroll.current!
    el.scrollTop = turns.length || pending || failed ? el.scrollHeight : 0
  },[turns.length,pending,failed])

  async function ask(q:string) {
    if(/sk-[a-zA-Z0-9_-]{16,}/.test(q)) {
      setFailed('请勿在对话中输入 API Key。')
      return false
    }
    setBusy(true)
    setFailed('')
    setPending(q)
    try {
      const parent = [...turns].reverse().find(t=>t.reply.context)?.reply.context
      const reply = await archive.ask(date,q,parent)
      update({...thread,turns:[...turns,{q,reply}]})
      return true
    } catch (error) {
      setFailed(failureText(error))
      return false
    } finally {
      setPending('')
      setBusy(false)
    }
  }

  return <main>
    <div className="conversation" ref={scroll}>
      <div className="story">
        <Postcard date={date} index={archive.dates.indexOf(date)}/>
        <nav className="timeline" aria-label="选择时间节点">
          {archive.dates.map(key =>
            <button key={key} aria-pressed={date===key} disabled={busy} onClick={() => change(key)}>
              <i/><span>{dotted(key)}</span>
            </button>)}
        </nav>
        <div className="thread" aria-live="polite">
          <Response {...context} date={date} reply={archive.opening(date)} variant="opening"/>
          {turns.map((turn,i) => <div className="exchange" key={i}>
            <div className="user">{turn.q}</div>
            <Response {...context} date={date} reply={turn.reply} variant="answer" question={turn.q}/>
          </div>)}
          {pending && <><div className="user">{pending}</div><p role="status" className="writing">{period(date)}的我正在写回信…</p></>}
          {failed && <p role="alert">{failed}</p>}
        </div>
      </div>
    </div>
    {archive.needsKey ? <section className="compose key-setup" aria-label={'配置 '+recipient}>
      <div>
        <strong>连接 {recipient}</strong>
        <p>将 {provider==='openai'?<a href="https://platform.openai.com/api-keys" target="_blank" rel="noreferrer">API Key</a>:'API Key'} 填入本机 <code>{keyFile}</code> 的 <code>{keyName}=</code> 后并保存。</p>
        <p>检查配置不调用模型。</p>
      </div>
      <button className="outline" onClick={()=>window.location.reload()}>重新检查</button>
    </section> :
      <Composer date={date} send={ask} busy={busy} live={!!archive.model} suggest={!busy && turns.length===0}/>}
  </main>
}
