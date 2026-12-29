import {useEffect, useRef, useState} from 'react'
import {ArrowUpRight, Compass, Feather, MessageCircle, RotateCcw, X} from 'lucide-react'
import {human,type Point} from './day.ts'
import {keyFile, keyName, modelLabel, provider, recipient} from './provider.ts'
import {DatedPortrait,ProfileSummary,useDatedPortrait} from './DatedPortrait.tsx'
import {evidenceLimits, initialSelection, personal, personalError, type Preview, type Quote, type Letter, type Mode, type Voice,
  type Example, type Exploration, type Facet, type Snapshot} from './personal.ts'
import './timechat.css'

export const personalModel = document.querySelector<HTMLMetaElement>('meta[name="pastme-personal"]')?.content
const label = modelLabel(personalModel??'')
const missing = !!document.querySelector('meta[name="pastme-missing-key"]')
type Entry = {question:string,reply:Letter,voice?:Voice,examples:Example[]}
const questions = [
  '你当时对哪些科研问题感兴趣？',
  '最近你在学什么、忙什么，还有哪些事没拿定主意？',
  '你当时在学哪些课程？',
  '如果能给十年后的自己寄一张只能录十秒声音的明信片，你会录什么？',
  '朋友第一次做蛋糕，特别难吃。他问你味道怎么样，你会怎么回他？',
  '你想让一家深夜书店多一条什么奇怪的店规？'
]
const labels = ['那时的科研兴趣','最近的我','当时在学什么','十秒的声音明信片','朋友的蛋糕','深夜书店的店规']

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

function SearchSteps({search}:{search:Exploration}) {
  return <details className="tc-search">
    <summary>查看检索范围和 {search.rounds.flat().length} 个搜索词</summary>
    {search.rounds.map((step,i)=><div key={i}>
      <strong>{i?'补查':'首查'} · 模型计划最多{i?'新增':'查找'} {search.limits[i]} 条原话</strong>
      {step.map((s,j)=><p key={j}><span>{s.nearby?'同段对话':s.days?'近 '+s.days+' 天':'全部历史'}</span>{s.query}</p>)}
    </div>)}
    <p>这些是模型提出的搜索词，可能包含猜测。请以原话为准。</p>
  </details>
}

function Portrait({items}:{items:Facet[]}) {
  return <details className="tc-portrait">
    <summary>本轮整理 · {items.length} 条线索</summary>
    <div>
      <p>根据本轮原话整理。点开每一项可以核对依据。</p>
      {[...items].sort((a,b)=>Number(b.relevant)-Number(a.relevant)).map((f,i)=>
        <section key={i}>
          <h3>{f.topic}<span>{f.kind}</span></h3>
          <p>{f.detail}</p>
          <details><summary>{f.relevant?'与这次来信相关':'其他近况'} · {f.sources.length} 条原话</summary>
            {f.sources.map((m,j)=><RecordText key={j} record={m}/>)}
          </details>
        </section>)}
    </div>
  </details>
}

function VoiceCard({style:v}:{style:Voice}) {
  const words = [...v.phrases,...v.emoji]
  const {preferences=[],habits=[],state=[],patterns=[]} = v
  return <div className="tc-voice">
    <div className="row between"><strong>那时的我</strong><span>近 {v.days} 天 · {v.sample} 条短句</span></div>
    {!!preferences.length && <div className="tc-hints">
      {preferences.map((p,i)=><p key={i}>{p.topic} · {p.condition}{p.cue}
        <small>　{p.count} 段对话{p.counter>0 && <>，另 {p.counter} 段有不同取舍</>}</small>
      </p>)}
    </div>}
    {state.map((s,i)=><p key={i} className="tc-state">
      <span>{s.kind}</span>{s.focus||s.topic}<small>　{s.daysAgo===0?'当天':s.daysAgo+' 天前'}</small>
    </p>)}
    <p className="tc-habit">{habits.length?habits.map(h=>h.cue).join(' · '):
      v.thinking.map(t=>t.name).join(' · ')||'暂时看不出重复的提问习惯'}</p>
    <details><summary>查看画像{patterns.length?'与 '+patterns.length+' 条表达样例':''}</summary>
      <h3>取舍与习惯 · 近 {v.decisionDays} 天</h3>
      {preferences.length ? preferences.map((p,i)=><p key={i}>
        {p.condition}{p.cue} · 最近一次在 {p.last}{p.alternative && '，也有过「'+p.alternative+'」的选择'}
      </p>) : <p>未找到和这道题直接相关的明确选择。</p>}
      {habits.map(h=><p key={h.cue}>{h.cue} · {h.count} 段对话</p>)}
      {!!state.length && <><h3>最近在想什么 · 近 {v.stateDays} 天</h3>
        {state.map((s,i)=><p key={i}>{s.kind} · {[s.topic,s.focus].filter(Boolean).join('，')}</p>)}
        <p>只根据当时的表达推测，计划可能有变，疑问也可能已经解决。</p></>}
      {!!patterns.length && <><h3>说话的节奏</h3>
        <p>□ 替换了具体内容，模型只参考语气和停顿。</p>
        {patterns.map(p=><p className="tc-pattern" key={p.pattern}><small>{p.scene}</small>{p.pattern}</p>)}</>}
      <h3>表达统计 · 近 {v.days} 天</h3>
      <p>中位句长 {v.median} 字，{v.followups} 条追问。以「我」开头 {v.firstPerson} 条，文字或数字结尾 {v.bare} 条。</p>
      {!!words.length && <p>{words.map(([word,n])=>word+' × '+n).join('　')}</p>}
      {!!v.associations.length && <p>可联想的题材 · {v.associations.join('、')}</p>}
      {v.thinking.map(t=><p key={t.name}>{t.cue} · {t.count} 条{v.basis}</p>)}
      <p>{v.speaking.join('，')}。</p>
    </details>
  </div>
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

function Selection({plan,use,samples,toggle,toggleSample,log,offer,onOffer,busy}:{
  plan:Preview,use:number[],samples:number[],toggle:(n:number)=>void,toggleSample:(n:number)=>void,
  log:Entry[],offer:boolean,onOffer:()=>void,busy:boolean
}) {
  const search = plan.exploration
  return <section aria-label="发送预览" className="tc-selection">
    {plan.records.length ? <>
      <div className="row between"><strong>{search?(search.added?'又找到 '+search.added+' 条原话':'模型找到的记忆'):
        plan.retrieval==='hybrid'?'语义与关键词检索':'关键词与话题检索'}</strong><span>已选 {use.length} / {plan.records.length} 条</span></div>
      {plan.expandedFrom && <p className="tc-subject">继续展开「{plan.expandedFrom}」</p>}
      {search ? <>
        <p>{search.added?'模型根据上次勾选的内容补查了其他线索。新原话排在前面，还没有发给模型。':
          '模型根据问题决定查什么、查多少条。本机按相关性和时间筛选，只把你勾选的原话发给模型。'}</p>
        <SearchSteps search={search}/>
      </>:<p>相近的记忆优先看近期。{plan.mode==='memory' && '下方按时间排列。'}<strong>发送时会附上勾选的原话。</strong></p>}
      {plan.records.map((record,i)=><label key={i}>
        <input type="checkbox" disabled={busy} checked={use.includes(i)} onChange={()=>toggle(i)}/>
        <span>{search && i<search.added?<small>补查所得</small>:plan.openIndices.includes(i)&&<small>近期疑问</small>}<RecordText record={record}/></span>
      </label>)}
      {!use.length && <p>{plan.required?'回答这个问题需要至少一条记忆。':'已取消全部记忆，按画像拟写。'}</p>}
    </> : <p>没有找到相关记忆，这轮按画像拟写。</p>}
    {plan.mode==='voice' ? plan.style && <>
      <details><summary>查看当时的取舍、近况和表达习惯</summary><VoiceCard style={plan.style}/></details>
      {!search && <button type="button" disabled={busy} className="tc-offer" onClick={onOffer} aria-expanded={offer}>
        {offer?'收起并取消所有样例':'另选语气样例（可选）'}
      </button>}
      {offer && <div className="tc-examples">
        {plan.examples.length ? <>
          <p>已选 {samples.length} / {plan.examples.length} 条。仅供拟写，不能作为事实引用。</p>
          {plan.examples.map((record,i)=><label key={i}>
            <input type="checkbox" disabled={busy} checked={samples.includes(i)} onChange={()=>toggleSample(i)}/>
            <span><small>{record.purpose}</small><RecordText record={record}/></span>
          </label>)}
        </> : <p>没有找到额外的语气样例。</p>}
      </div>}
    </> : <details>
      <summary>近 30 天的风格统计 · {plan.style.近30天中文短句} 条中文短句</summary>
      {(['提问方式','表达习惯'] as const).map(k=><p key={k}>{k}　{plan.style[k].map(([name,n])=>name+' '+n+' 条').join('、') || '暂无'}</p>)}
      <p>常用表情　{plan.style.常用表情.join(' ')||'暂无'}</p>
      {!!plan.style.脱敏句式?.length && <p>脱敏句式　{plan.style.脱敏句式.join('　')}</p>}
    </details>}
    <ConversationPreview log={log} count={plan.contextTurns}/>
    <p>确认后，{recipient} 会收到所选时刻、来信{plan.style?'、风格信息':''}{plan.contextTurns?'、上述问答':''}
      {use.length?'、'+use.length+' 条勾选的记忆':''}{samples.length?'、'+samples.length+' 条样例':''}{search?'和由此整理的画像':''}。可能产生费用，请先检查隐私。</p>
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
  return <>
    <DatedPortrait state={state} model={label} missing={missing} locked={locked}/>
    {snapshot && <Conversation key={snapshot.id} {...{point,hasToday,snapshot,open,setOpen,enter,setLocked}}
      disabled={!!busy||(first&&!use.length)} prepare={first}/>}
  </>
}

function Conversation({point,hasToday,snapshot,open,setOpen,enter,disabled,prepare,setLocked}:{
  point:Point,hasToday:boolean,snapshot:Snapshot,open:boolean,setOpen:(value:boolean)=>void,
  enter:()=>Promise<void>,disabled:boolean,prepare:boolean,setLocked:(busy:boolean)=>void
}) {
  const [mode,setMode] = useState<Mode>('voice')
  const [method,setMethod] = useState<'auto'|'review'|'quick'>('auto')
  const [logs,setLogs] = useState<Record<Mode,Entry[]>>({voice:[],memory:[]})
  const log = logs[mode]
  const voice = mode==='voice'
  const guided = voice && method!=='quick'
  const automatic = voice && method==='auto'
  const memoryStart = hasToday?'今天你在忙什么？':'最近你在琢磨什么？'
  const [draft,write] = useState(questions[0])
  const [plan,setPlan] = useState<Preview|null>(null)
  const [omitted,setOmitted] = useState<Quote[]>([])
  const [samples,setSamples] = useState<number[]>([])
  const use = plan ? initialSelection(plan,omitted) : []
  const [offer,setOffer] = useState(false)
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
  const request = {date,clock,question,parent,mode,portraitId:snapshot.id,...(voice && offer?{offerExamples:true}:{})}

  function edit(value:string) {
    setPlan(null)
    setOffer(false)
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
    if(!open || !question || missing || guided) return
    const controller = new AbortController()
    const {signal} = controller
    setPlan(null)
    setPending('正在本机查找相关记忆…')
    setNotice('')
    const timer = window.setTimeout(async()=>{
      try {
        const result = await personal(request,signal)
        if(signal.aborted) return
        if(result.kind==='preview') {
          setPlan(result)
        } else if(result.kind==='insufficient_style') setNotice('未找到相关记忆，近 90 天可用短句也不足 '+result.minimum+' 条。')
        else setNotice('截至这一刻，没有找到能回答这个问题的可用原话。没有调用模型。')
      } catch(e) {
        if(!signal.aborted) setNotice(personalError(e))
      } finally {
        if(!signal.aborted) setPending('')
      }
    },300)
    return ()=>{controller.abort();clearTimeout(timer)}
  },[open,date,clock,question,parent,retry,mode,voice,offer,guided])
  useEffect(()=>{
    if(!open) return
    const container=panel.current
    if(!container) return
    const samplesButton = plan && offer && container.querySelector<HTMLElement>('.tc-offer')
    const target = container.querySelector<HTMLElement>('.tc-selection') ??
      container.querySelector<HTMLElement>('.tc-entry:last-of-type')
    if(automatic && busy) container.scrollTop = container.scrollHeight
    else if(samplesButton) container.scrollTop = samplesButton.offsetTop - 10
    else if(!log.length && voice) container.scrollTop = 0
    else if(target) container.scrollTop = target.offsetTop - 10
    else container.scrollTop = 0
  },[open,log,plan,voice,offer,automatic,busy])

  async function send() {
    if((!plan && !guided) || (plan && plan.mode!==mode) || (plan?.required&&!use.length) || busy || sending.current || !question) return
    const controller = new AbortController()
    sending.current = controller
    setBusy(true)
    setLocked(true)
    setNotice('')
    try {
      const result = await personal(request,controller.signal,automatic?{action:'answer'}:plan?
        {preview:plan.preview,use,...(guided?{action:'compose' as const}:{}),...(offer?{useExamples:samples}:{})}:
        {action:'explore'})
      if(controller.signal.aborted) return
      if(result.kind==='preview') {
        setPlan(result)
      } else if(result.kind==='model') {
        const entry = {question,reply:result,voice:(plan?.mode==='voice'?plan.style:result.style) ?? undefined,
          examples:plan?.examples.filter((_,i)=>samples.includes(i)) ?? []}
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
    <span>{recipient} · {label} · {missing?'待配置密钥':prepare?'建画像调用 1 次':snapshot.generated?'沿用这份画像':'可让模型探索记忆'}</span>
    <dialog ref={dialog} aria-label="和这一天的我聊聊" className="tc-window" onCancel={event=>{event.preventDefault();setOpen(false)}}>
      <div className="tc-shell">
        <div className="tc-head row between">
          <div>
            <h2>{human(date)}的我</h2>
            <p>记忆截至 {clock || '23:59'} · 北京时间　{recipient} · {label}</p>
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
            <span>{automatic?'问过去的事会根据画像找记忆，回信下方可以查看原话。分享新消息或打个招呼时，会顺着上文聊。':
              guided?'模型会根据画像找记忆。你可以逐条选择发给模型的原话。':
              '先在本机查找原话。只有点发送才会调用模型。'}切换时间会清空对话。</span>
          </div>}
          {log.map(({question:q,reply,voice:style,examples},i)=><article className="tc-entry" key={reply.context}>
            <p className="tc-question">{q}</p>
            <div className="row tc-byline"><Feather size={15}/>{date} 的我 · {reply.dialogueOnly?'回应来信':reply.excerptsOnly?'原话摘录':reply.sources.length?'结合记忆':'情境拟写'}</div>
            {reply.excerptsOnly ? reply.sources.map((record,j)=><RecordText key={j} record={record}/>) :
              <p className="tc-body">{reply.body}</p>}
            {!reply.excerptsOnly && !!reply.sources.length && <Citations reply={reply}/>}
            {reply.profile && <Portrait items={reply.profile}/>}
            {reply.exploration && <SearchSteps search={reply.exploration}/>}
            {reply.evidence && <details>
              <summary>发给模型的 {reply.evidence.length} 条原话{reply.exploration?.added ?
                `（首轮 ${reply.evidence.length-reply.exploration.added}，补查 ${reply.exploration.added}）` : ''}</summary>
              {reply.evidence.map((record,j)=><RecordText key={j} record={record}/>)}
            </details>}
            {style && <details><summary>查看风格依据</summary><VoiceCard style={style}/>
              {!!examples.length && <><p>本轮发送的 {examples.length} 条参考样例</p>
                {examples.map((record,j)=><RecordText key={j} record={record}/>)}</>}
            </details>}
            {i===log.length-1 && <p className="tc-verify">{reply.dialogueOnly?'这轮只回应了你的来信，没有引用历史原话。':
              reply.excerptsOnly?'拟写中的部分细节缺少依据，已改为展示原话。':
              reply.sources.length?'回信由模型拟写，细节请对照原话。':'这轮没有引用记忆，回答只是一种推测。'}</p>}
          </article>)}
          {automatic && busy && <article className="tc-entry">
            <p className="tc-question">{question}</p>
            <div className="row tc-byline" role="status"><Feather size={15}/>正在读你的来信…</div>
          </article>}
          {guided && !automatic && !plan && question && !!log.length && <ConversationPreview log={log} count={Math.min(4,log.length)}/>}
          {plan && <Selection {...{plan,use,samples,log,offer,busy}} onOffer={()=>{
            setPlan(null)
            setSamples([])
            setOffer(on=>!on)
          }} toggle={i=>{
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
              <button type="button" disabled={busy} aria-pressed={method==='quick'}
                onClick={()=>changeMethod('quick')}>本机快查</button>
              <small>{guided?'每轮最多 4 次调用':'每轮 1 次调用'}</small>
            </div>}
            {(pending||busy)&&!automatic&&<p role="status">{busy?(guided?(plan?'正在核对原话、整理画像和回信…':'模型正在选择搜索方向…'):'正在等那时的我回信…'):pending}</p>}
            {notice&&<p role="alert">{notice} <button onClick={()=>edit(draft)}>重试</button>{' '}
              <button onClick={()=>changeMode(voice?'memory':'voice',true)}>{voice?'转到查回忆':'转到问新问题'}</button></p>}
            {!busy && !(guided && plan) && <div className="tc-options">
              {suggestions.filter(text=>text!==question).map(text=>
                <button key={text} title={text} type="button" onClick={()=>{edit(text);input.current?.focus()}}>
                  {labels[questions.indexOf(text)]??text}
                </button>)}
            </div>}
            {guided && question && !busy && <p className="tc-disclosure">{automatic?
              '发送后，'+recipient+' 会收到时刻、来信'+(log.length?'和最近 '+Math.min(4,log.length)+' 轮问答':'')+
                '，按需附上画像摘要和表达习惯。模型按问题决定检索量，每题最多发送 '+
                (evidenceLimits.initial+evidenceLimits.additional)+' 条候选原话（首查 '+evidenceLimits.initial+
                '，补查 '+evidenceLimits.additional+'）。可能产生费用。':plan?
              '确认后将向 '+recipient+' 发送勾选的原话。'+(plan.exploration?.added?'取消勾选仅影响后续发送。':'如需补查，会先让你确认新原话。'):
              '查找时向 '+recipient+' 发送时刻、来信'+(snapshot.notes.length?snapshot.generated?'、画像摘要':'、本机主题标签':'')+
                (log.length?'和最近 '+Math.min(4,log.length)+' 轮问答':'')+'，可能产生费用。'}</p>}
            <form className="row" onSubmit={e=>{e.preventDefault();void send()}}>
              <textarea ref={input} aria-label="给过去的我提问" placeholder={log.length?"接着聊，或者告诉我后来的事…":"写给那时的我…"} maxLength={500}
                autoComplete="off" spellCheck={false} value={automatic&&busy?'':draft} rows={draft.length>29?3:2} disabled={busy}
                onChange={e=>edit(e.target.value)}/>
              <button type="submit" disabled={busy||!question||(!plan&&!guided)||(plan?.required&&!use.length)} className="tc-send">
                {automatic?(busy?'回信中…':'发送'):guided?(plan?'核对并回信':'让模型找记忆'):'发送并回信'}
                {automatic?null:guided?<small>{plan?use.length+' 条 · 最多 2 次调用':'1 次调用 · 不附原话'}</small>:plan && <small>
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
