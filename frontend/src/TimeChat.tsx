import {useEffect, useRef, useState} from 'react'
import {ArrowUpRight, Compass, Feather, MessageCircle, RotateCcw, X} from 'lucide-react'
import {human,type Point} from './day.ts'
import {keyFile, keyName, modelLabel, provider, recipient} from './provider.ts'
import {DatedPortrait,ProfileSummary,useDatedPortrait} from './DatedPortrait.tsx'
import {ragLimit, styleLimit, selectedHints, initialSelection, personal, personalError,
  type Hint, type Preview, type Quote, type Letter, type Mode, type Snapshot} from './personal.ts'
import './timechat.css'

export const personalModel = document.querySelector<HTMLMetaElement>('meta[name="pastme-personal"]')?.content
const label = modelLabel(personalModel??'')
const missing = !!document.querySelector('meta[name="pastme-missing-key"]')
type Entry = {question:string,reply:Letter}
const questions = [
  '你当时对哪些科研问题感兴趣？',
  '最近你在学什么、忙什么，还有哪些事没拿定主意？',
  '你当时在学哪些课程？',
  '如果能给十年后的自己寄一张只能录十秒声音的明信片，你会录什么？',
  '朋友第一次做蛋糕，特别难吃。他问你味道怎么样，你会怎么回他？',
  '你想让一家深夜书店多一条什么奇怪的店规？',
  '我试了一下，最简单的方案反而效果最好。你第一反应是什么？只回一句。'
]
const labels = ['那时的科研兴趣','最近的我','当时在学什么','十秒的声音明信片','朋友的蛋糕','深夜书店的店规','意外的实验结果']

function RecordText({record,number}:{record:Quote,number?:number}) {
  return <span className="tc-quote">
    <time>{number && '依据 '+number+'　'}{record.date}　{record.at}{record.partial?' · 节选':''}</time>
    {record.text}{record.partial?'…':''}
  </span>
}

function Citations({reply}:{reply:Letter}) {
  return <details>
    <summary>查看 {reply.sources.length} 条引用原话</summary>
    {reply.statements && <div className="tc-statements">
      {reply.statements.map((s,i)=><p key={i}><span>{s.kind}</span>{s.text}
        {s.refs.length>0 && <small>　依据 {s.refs.map(j=>j+1).join('、')}</small>}</p>)}
    </div>}
    {reply.sources.map((record,j)=><RecordText key={j} record={record} number={reply.statements?j+1:undefined}/>)}
  </details>
}

function RagEvidence({reply}:{reply:Letter & {mode:'voice'}}) {
  const {sources,evidence=[]}=reply
  if(!evidence.length) return null
  const other=evidence.filter(m=>!sources.some(s=>s.text===m.text && s.date===m.date && s.at===m.at))
  return <details>
    <summary>本轮发送 {evidence.length} 条记忆 · 引用 {sources.length} 条</summary>
    {sources.map((m,i)=><RecordText key={i} record={m} number={i+1}/>)}
    {!!other.length && <details>
      <summary>未引用的 {other.length} 条原话</summary>
      {other.map((m,i)=><RecordText key={i} record={m}/>)}
    </details>}
  </details>
}

function StyleExamples({reply}:{reply:Letter & {mode:'voice'}}) {
  if(!reply.scene||!reply.examples?.length) return null
  return <details className="tc-reactions">
    <summary>参考表达 · {reply.scene} · {reply.examples.length} 条</summary>
    <p>本轮发给模型的短句只用于参考语气和反应方式。情境与标签由本机推测。</p>
    {reply.examples.map((m,i)=><div key={i}><strong>{m.purpose}</strong><RecordText record={m}/></div>)}
  </details>
}

function Background({items,preview=false}:{items?:Hint[],preview?:boolean}) {
  if(!items?.length) return null
  return <details className="tc-background">
    <summary>{preview?'将发送的画像摘要':'本轮参考的画像'} · {items.length} 项</summary>
    <p>这些线索帮助理解当时的处境和取舍。日期表示依据或样本的时间，事实请核对引用原话。</p>
    {items.map((n,i)=><div key={i}>
      <small>{n.area} · {n.kind} · {n.date}</small>
      <p><strong>{n.topic}</strong>　{n.detail}</p>
    </div>)}
  </details>
}

function ConversationPreview({log,count}:{log:Entry[],count:number}) {
  if(!count) return null
  return <details className="tc-context">
    <summary>一并发送最近 {count} 轮问答</summary>
    {log.slice(-count).map(({question,reply})=><div key={reply.context}>
      <p>你　{question}</p><p>那时的我　{reply.body}</p>
    </div>)}
    <p>上文可能提及之前的原话。点右上角的「重新聊」可以清空上文。</p>
  </details>
}

function Selection({plan,use,samples,toggle,toggleSample,log,busy}:{
  plan:Preview,use:number[],samples:number[],toggle:(n:number)=>void,toggleSample:(n:number)=>void,
  log:Entry[],busy:boolean
}) {
  const hints = selectedHints(plan.background??[],use,samples)
  const exampleList = <div className="tc-examples">
    {plan.scene && <strong>参考表达 · {plan.scene}</strong>}
    {plan.examples.length ? <>
      <p>已选 {samples.length} / {plan.examples.length} 条。仅发送勾选的真实短句，供模型参考语气和反应方式，不能作为事实引用。</p>
      {plan.examples.map((record,i)=><label key={i}>
        <input type="checkbox" disabled={busy} checked={samples.includes(i)} onChange={()=>toggleSample(i)}/>
        <span><small>{record.purpose}</small><RecordText record={record}/></span>
      </label>)}
    </> : <p>没有找到合适的表达样例。</p>}
  </div>
  return <section aria-label="发送预览" className="tc-selection">
    {plan.mode==='voice' && <>
      <Background items={hints} preview/>
      <p>取消勾选原话也会略去依赖它的画像要点。{!hints.length && '本轮不附画像摘要。'}</p>
    </>}
    {plan.records.length ? <>
      <div className="row between"><strong>{plan.retrieval==='hybrid'?'语义与关键词检索':'关键词与话题检索'}</strong><span>已选 {use.length} / {plan.records.length} 条</span></div>
      {plan.expandedFrom && <p className="tc-subject">继续展开「{plan.expandedFrom}」</p>}
      <p>相近的记忆优先看近期。{plan.mode==='memory' && '下方按时间排列。'}<strong>发送时会附上勾选的原话。</strong></p>
      {plan.records.map((record,i)=><label key={i}>
        <input type="checkbox" disabled={busy} checked={use.includes(i)} onChange={()=>toggle(i)}/>
        <span>{plan.openIndices.includes(i)&&<small>近期疑问</small>}<RecordText record={record}/></span>
      </label>)}
      {!use.length && <p>{plan.required?'回答这个问题需要至少一条记忆。':'这轮不附事实依据。'}</p>}
    </> : <p>这轮不附事实依据，可以直接接话。</p>}
    {plan.mode==='voice' ? exampleList : <details>
      <summary>近 30 天的风格统计 · {plan.style.近30天中文短句} 条中文短句</summary>
      {(['提问方式','表达习惯'] as const).map(k=><p key={k}>{k}　{plan.style[k].map(([name,n])=>name+' '+n+' 条').join('、') || '暂无'}</p>)}
      <p>常用表情　{plan.style.常用表情.join(' ')||'暂无'}</p>
      {!!plan.style.脱敏句式?.length && <p>脱敏句式　{plan.style.脱敏句式.join('　')}</p>}
    </details>}
    <ConversationPreview log={log} count={plan.contextTurns}/>
    <p>确认后，{recipient} 会收到所选时刻、来信{plan.scene?'、情境标签':''}{plan.style?'、风格信息':''}{plan.contextTurns?'、上述问答':''}
      {hints.length?'、'+hints.length+' 项画像摘要':''}{use.length?'、'+use.length+' 条勾选的记忆':''}{samples.length?'、'+samples.length+' 条样例':''}。可能产生费用，请先检查隐私。</p>
  </section>
}

export function TimeChat({point,hasToday}:{point:Point,hasToday:boolean}) {
  const [open,setOpen] = useState(false)
  const [locked,setLocked]=useState(false)
  const state=useDatedPortrait(point,!missing && provider==='openai' && personalModel==='gpt-6-luna')
  const {snapshot,busy,auto,use,run}=state
  const first=auto&&!!snapshot&&!snapshot.generated&&!!snapshot.records.length
  async function enter() {
    if(!first || await run('build')) setOpen(true)
  }
  return <section aria-label="和过去的自己聊天">
    <DatedPortrait state={state} model={label} missing={missing} locked={locked}/>
    {snapshot && <Conversation key={snapshot.id} {...{point,hasToday,snapshot,setOpen,open,enter,setLocked}}
      disabled={!!busy||(first&&!use.length)} prepare={first}/>}
  </section>
}

function Conversation({point,hasToday,snapshot,open,setOpen,enter,disabled,prepare,setLocked}:{
  point:Point,hasToday:boolean,snapshot:Snapshot,open:boolean,setOpen:(value:boolean)=>void,
  enter:()=>void,disabled:boolean,prepare:boolean,setLocked:(busy:boolean)=>void
}) {
  const [mode,setMode] = useState<Mode>('voice')
  const [method,setMethod] = useState<'auto'|'review'>('auto')
  const [logs,setLogs] = useState<Record<Mode,Entry[]>>({voice:[],memory:[]})
  const log = logs[mode]
  const voice = mode==='voice'
  const automatic = voice && method==='auto'
  const memoryStart = hasToday?'今天你在忙什么？':'最近你在琢磨什么？'
  const [draft,write] = useState(questions[0])
  const [plan,setPlan] = useState<Preview|null>(null)
  const [omitted,setOmitted] = useState<Quote[]>([])
  const [samples,setSamples] = useState<number[]>([])
  const use = plan ? initialSelection(plan,omitted) : []
  const [notice,setNotice] = useState('')
  const [pending,setPending] = useState('')
  const [busy,setBusy] = useState(false)
  const [retry,again] = useState(0)
  const dialog = useRef<HTMLDialogElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const sending = useRef<AbortController|null>(null)
  const parent = log.at(-1)?.reply.context
  const {date,clock} = point
  const question = draft.trim()
  const request = {date,clock,question,parent,mode,portraitId:snapshot.id}

  function edit(value:string) {
    setPlan(null)
    setOmitted([])
    setSamples([])
    setNotice('')
    setPending('')
    write(value)
    again(n=>n+1)
  }
  function reset() {
    setLogs(items=>({...items,[mode]:[]}))
    edit('')
    input.current?.focus()
  }
  function changeMode(next:Mode,keepQuestion=false) {
    if(next===mode || busy) return
    setMode(next)
    edit(keepQuestion ? draft : logs[next].length ? '' : next==='voice'?questions[0]:memoryStart)
  }
  function changeMethod(next:typeof method) {
    if(next===method || busy) return
    setMethod(next)
    edit(draft)
  }
  useEffect(()=>{
    if(open) dialog.current?.showModal()
    else dialog.current?.close()
  },[open])
  useEffect(()=>()=>sending.current?.abort(),[])
  useEffect(()=>{
    const container=panel.current
    if(!container) return
    function reveal(event:Event) {
      const detail=event.target
      if(detail instanceof HTMLDetailsElement && detail.open && container &&
          detail.getBoundingClientRect().bottom>container.getBoundingClientRect().bottom)
        detail.scrollIntoView({block:'start'})
    }
    container.addEventListener('toggle',reveal,true)
    return ()=>container.removeEventListener('toggle',reveal,true)
  },[])
  useEffect(()=>{
    if(!open || !question || missing || automatic) return
    const controller = new AbortController()
    const {signal} = controller
    setPlan(null)
    setPending('正在本机查找相关记忆…')
    setNotice('')
    const timer = window.setTimeout(async()=>{
      try {
        const result = await personal(request,signal,voice?{action:'profile_preview'}:undefined)
        if(signal.aborted) return
        if(result.kind==='preview') setPlan(result)
        else setNotice('截至这一刻，没有找到能回答这个问题的可用原话。没有调用模型。')
      } catch(e) {
        if(!signal.aborted) setNotice(personalError(e))
      } finally {
        if(!signal.aborted) setPending('')
      }
    },300)
    return ()=>{controller.abort();clearTimeout(timer)}
  },[open,date,clock,question,parent,retry,mode,voice,automatic,snapshot.id])
  useEffect(()=>{
    if(!open) return
    const container=panel.current
    if(!container) return
    const target = container.querySelector<HTMLElement>('.tc-selection') ??
      container.querySelector<HTMLElement>('.tc-entry:last-of-type')
    if(automatic && busy) container.scrollTop = container.scrollHeight
    else if(!log.length && voice) container.scrollTop = 0
    else if(target) container.scrollTop = target.offsetTop - 10
    else container.scrollTop = 0
  },[open,log,plan,voice,automatic,busy])

  async function send() {
    if((!plan && !automatic) || (plan && plan.mode!==mode) || (plan?.required&&!use.length) || busy || sending.current || !question) return
    const controller = new AbortController()
    sending.current = controller
    setBusy(true)
    setLocked(true)
    setNotice('')
    try {
      const result = await personal(request,controller.signal,voice?
        (plan?{action:'profile',preview:plan.preview,use,useExamples:samples}:{action:'profile'}):
        {preview:plan!.preview,use})
      if(controller.signal.aborted) return
      if(result.kind==='model') {
        const entry = {question,reply:result}
        setLogs(items=>({...items,[mode]:[...items[mode],entry]}))
        edit('')
      } else if(result.kind==='no_match') setNotice('这个时间范围里没有找到可用线索。')
      else setNotice('这几条原话不足以支持回答，试试换个问法。')
    } catch(e) {
      if(!controller.signal.aborted) setNotice(personalError(e))
    } finally {
      sending.current=null
      setLocked(false)
      if(!controller.signal.aborted) setBusy(false)
    }
  }
  const suggestions = voice ? (log.length ? ['能多说一些吗？','还有什么有意思的事情？','你想问未来的我什么？']:
    ['你当时的人生规划是什么？',...questions]) :
    log.length ? ['那你后来想明白了吗？','你想问未来的我什么？'] :
    ['今天你在忙什么？','最近除了科研，你对什么感兴趣？','你想问未来的我什么？']
  return <div className="tc">
    <button className="tc-enter row" disabled={disabled} onClick={()=>void enter()}>
      <MessageCircle size={17}/>{prepare?'生成画像并开始聊天':logs.voice.length||logs.memory.length?'继续和这一天的我聊聊':'和这一天的我聊聊'}<ArrowUpRight size={16}/>
    </button>
    <span>{recipient} · {label} · {missing?'待配置密钥':prepare?'建画像 1 次，此后每轮 1 次':'每轮 1 次调用'}</span>
    <dialog ref={dialog} aria-label="和这一天的我聊聊" className="tc-window" onCancel={event=>{event.preventDefault();setOpen(false)}}>
      <div className="tc-shell">
        <div className="tc-head row between">
          <div>
            <h2>{human(date)}的我</h2>
            <p>记忆截至 {clock || '23:59'} · 北京时间　{recipient} · {label} · Profile + RAG</p>
          </div>
          <div className="row">
            {!!log.length && <button title="重新聊" aria-label="重新聊" className="icon" disabled={busy} onClick={reset}><RotateCcw size={16}/></button>}
            <button className="icon" aria-label="回到日历" onClick={()=>setOpen(false)}><X size={19}/></button>
          </div>
        </div>
        <div className="tc-modes" role="group" aria-label="对话方式">
          <button disabled={busy} aria-pressed={voice} onClick={()=>changeMode('voice')}>问新问题</button>
          <button disabled={busy} aria-pressed={!voice} onClick={()=>changeMode('memory')}>查回忆</button>
        </div>
        <div className="tc-flow" ref={panel}>
          {!!snapshot.notes.length && <div className="tc-dated"><ProfileSummary value={snapshot}/></div>}
          {!log.length && !(voice && plan) && !(automatic && busy) && <div className="tc-start">
            <p>{voice?'从那时的我聊起':'问问那时的自己'}</p>
            <span>{voice?'我会带着当时的画像来读你的问题。你可以问我在忙什么、为什么犹豫，或是给我一个当时没遇过的选择。':
              '先在本机查找原话。只有点发送才会调用模型。'}切换时间会清空对话。</span>
          </div>}
          {log.map(({question:q,reply},i)=><article className="tc-entry" key={reply.context}>
            <p className="tc-question">{q}</p>
            <div className="row tc-byline"><Feather size={15}/>{date} 的我 · {reply.excerptsOnly?'原话摘录':reply.sources.length?'结合记忆':'回应来信'}</div>
            {reply.excerptsOnly ? reply.sources.map((record,j)=><RecordText key={j} record={record}/>) :
              <p className="tc-body">{reply.body}</p>}
            {reply.mode==='voice' ? <>
              <RagEvidence reply={reply}/>
              <Background items={reply.background}/>
              <StyleExamples reply={reply}/>
            </> : !reply.excerptsOnly && <Citations reply={reply}/>}
            {i===log.length-1 && <p className="tc-verify">{reply.excerptsOnly?
              '拟写中的部分细节缺少依据，已改为展示原话。':
              reply.sources.length?'引用由模型选出，具体细节请对照原话。':'这轮没有引用历史原话。'}</p>}
          </article>)}
          {automatic && busy && <article className="tc-entry">
            <p className="tc-question">{question}</p>
            <div className="row tc-byline" role="status"><Feather size={15}/>正在读你的来信…</div>
          </article>}
          {plan && <Selection {...{plan,use,samples,log,busy}} toggle={i=>{
            if(!busy) setOmitted(plan.records.filter((_,n)=>n===i ? use.includes(n) : !use.includes(n)))
          }} toggleSample={i=>{
            if(!busy) setSamples(items=>items.includes(i)?items.filter(n=>n!==i):[...items,i])
          }}/>}
        </div>
        <div className="tc-foot">
          {missing ? <p role="alert">请在本机 <code>{keyFile}</code> 中填写 <code>{keyName}=</code> 并保存，然后
            <button className="accent" onClick={()=>window.location.reload()}>重新检查</button>。</p> : <>
            {voice && <div className="tc-method" role="group" aria-label="记忆检索方式">
              <button type="button" disabled={busy||!!omitted.length} aria-pressed={automatic}
                onClick={()=>changeMethod('auto')}><Compass size={14}/>自动回信</button>
              <button type="button" disabled={busy} aria-pressed={method==='review'}
                onClick={()=>changeMethod('review')}>逐条确认</button>
              <small>每轮 1 次调用</small>
            </div>}
            {(pending||busy)&&!automatic&&<p role="status">{busy?'正在等那时的我回信…':pending}</p>}
            {notice&&<p role="alert">{notice} <button onClick={()=>edit(draft)}>重试</button>{' '}
              <button onClick={()=>changeMode(voice?'memory':'voice',true)}>{voice?'转到查回忆':'转到问新问题'}</button></p>}
            {!busy && <div className="tc-options">
              {suggestions.filter(text=>text!==question).map(text=>
                <button key={text} title={text} type="button" onClick={()=>{edit(text);input.current?.focus()}}>
                  {labels[questions.indexOf(text)]??text}
                </button>)}
            </div>}
            {automatic && question && !busy && <p className="tc-disclosure">
              发送时，{recipient} 会收到时刻、来信、画像摘要{log.length?'、最近 '+Math.min(4,log.length)+' 轮问答':''}，按需附上最多 {ragLimit} 条记忆、情境标签和 {styleLimit} 条真实表达样例。可逐条确认。可能产生费用。
            </p>}
            <form className="row" onSubmit={e=>{e.preventDefault();void send()}}>
              <textarea ref={input} aria-label="给过去的我提问" placeholder={log.length?"接着聊，或者告诉我后来的事…":"写给那时的我…"} maxLength={500}
                autoComplete="off" spellCheck={false} value={automatic&&busy?'':draft} rows={draft.length>29?3:2} disabled={busy}
                onChange={e=>edit(e.target.value)}/>
              <button type="submit" disabled={busy||!question||(!plan&&!automatic)||(plan?.required&&!use.length)} className="tc-send">
                {automatic?(busy?'回信中…':'发送'):'发送并回信'}
                {!automatic && plan && <small>
                  {[use.length?use.length+' 条记忆':'',samples.length?samples.length+' 条样例':'',
                    plan.contextTurns?plan.contextTurns+' 轮上文':''].filter(Boolean).join(' · ')||(plan.required?'请勾选记忆':'不附原话')}
                </small>}
              </button>
            </form>
          </>}
        </div>
      </div>
    </dialog>
  </div>
}
