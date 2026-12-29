import {useEffect, useRef, useState} from 'react'
import {BookOpen, Check, LoaderCircle} from 'lucide-react'
import type {Point} from './day.ts'
import {datedPortrait, personalError, type Snapshot} from './personal.ts'
import {recipient} from './provider.ts'
import './portrait.css'

type Action='build'|'clear'|'load'

export function useDatedPortrait(point:Point,automatic:boolean) {
  const [snapshot,show]=useState<Snapshot|null>(null)
  const [use,choose]=useState<number[]>([])
  const [auto,setAuto]=useState(automatic)
  const [busy,setBusy]=useState<Action|null>('load')
  const [error,fail]=useState('')
  const current=useRef<AbortController|null>(null)
  async function run(action:Action) {
    if(current.current || (action!=='load' && !snapshot) || (action==='build' && !use.length)) return false
    const controller=new AbortController()
    current.current=controller
    setBusy(action)
    fail('')
    try {
      const change=action==='build'?{action:'build_portrait' as const,portraitId:snapshot!.id,use}:
        action==='clear'?{action:'clear_portrait' as const,portraitId:snapshot!.id}:{action:'portrait' as const}
      const result=await datedPortrait(point,change,controller.signal)
      if(controller.signal.aborted) return false
      show(result)
      choose(result.use)
      if(action==='clear') setAuto(false)
      return true
    } catch(e) {
      if(!controller.signal.aborted) {
        fail(action==='build' && e instanceof Error && e.message==='invalid_reply'?
          '模型没有返回可核对的画像，原有内容已保留。可以调整原话后重试。':personalError(e))
        if(action==='build') setAuto(false)
      }
      return false
    } finally {
      if(current.current===controller) {
        current.current=null
        setBusy(null)
      }
    }
  }
  // Reading is keyed by the exact selected date and minute. A calendar lookup
  // only prepares the local snapshot. No effect ever starts a paid request.
  useEffect(()=>{
    void run('load')
    return ()=>{current.current?.abort();current.current=null}
  },[point.date,point.clock])
  return {snapshot,use,choose,auto,setAuto,busy,error,run}
}

function Connections({value}:{value:Snapshot}) {
  const {events=[],choices=[],records} = value
  const quote = (i:number) => <blockquote key={i}>
    <time>{records[i].date}　{records[i].at}</time>{records[i].text}{records[i].partial?'…':''}
  </blockquote>
  return <>
    {!!events.length && <section className="dp-connections">
      <h4>事情是怎么一步步走到这里的</h4>
      <small>按原话时间排列。相关记录可能属于不同的事，疑问也可能已经解决。</small>
      {events.map(({topic,steps,open},i)=><details key={i}>
        <summary><strong>{topic}</strong>　{records[steps[0].ref].date} 至 {records[steps.at(-1)!.ref].date}</summary>
        <ol>{steps.map(({ref,stage})=><li key={ref}>
          <time>{records[ref].date}　{records[ref].at}</time>
          <span>{ref===open?'那时可能还想知道':stage}</span>
          <p>{records[ref].text}{records[ref].partial?'…':''}</p>
        </li>)}</ol>
      </details>)}
    </section>}
    {!!choices.length && <section className="dp-connections">
      <h4>我会怎么选</h4>
      <small>根据多段对话推测，只适用于类似的情境。</small>
      {choices.map((c,i)=><div key={i}>
        <p><strong>{c.dimension}　</strong>{c.when}，{c.criterion}</p>
        <details><summary>{c.refs.length} 条依据{c.counter.length>0?' · '+c.counter.length+' 条不同的选择':''}</summary>
          {c.refs.map(quote)}
          {!!c.counter.length && <><p>也有过不同的考虑</p>{c.counter.map(quote)}</>}
        </details>
      </div>)}
    </section>}
  </>
}

export function ProfileSummary({value}:{value:Snapshot}) {
  return <details className="dp-summary">
    <summary>{value.generated?'查看完整画像':'查看本机整理'} · {value.notes.length} {value.generated?'个要点':'个方面'}
      {!!value.events?.length && ' · '+value.events.length+' 组经历'}
      {!!value.choices?.length && ' · '+value.choices.length+' 项取舍'}</summary>
    <div>{!!value.discarded && <p>有 {value.discarded} 项未通过核对，已略去。</p>}
    <Connections value={value}/>
    {Array.from(new Set(value.notes.map(n=>n.area))).map(area=><section key={area}>
      <h4>{area}</h4>
      {value.notes.filter(n=>n.area===area).map((n,i)=><div key={i}>
        <p>{n.topic!==area && <strong>{n.topic}　</strong>}{n.detail}</p>
        <details>
          <summary>{n.kind} · {n.refs.length} 条原话</summary>
          {n.refs.map(index=>{
            const m=value.records[index]
            return <blockquote key={index}><time>{m.date}　{m.at}</time>{m.text}{m.partial?'…':''}</blockquote>
          })}
        </details>
      </div>)}
    </section>)}</div>
  </details>
}

export function DatedPortrait({state,model,missing,locked}:{
  state:ReturnType<typeof useDatedPortrait>,model:string,missing:boolean,locked:boolean
}) {
  const {snapshot:s,use,choose,busy,auto,setAuto,error,run}=state
  const [edit,setEdit]=useState(false)
  const [area,setArea]=useState('')
  const disabled=!!busy||locked
  const name=area||s?.groups[0]
  const hasRecords=!!s?.records.length
  const groupIndices=s?.groups.flatMap((group,i)=>group===name?[i]:[])??[]
  const checked=groupIndices.filter(i=>use.includes(i)).length
  const allChecked=checked===groupIndices.length
  return <section className="dp" aria-label="时点画像">
    <div className="dp-title row between">
      <h3 className="row"><BookOpen size={16}/>那时的我</h3>
      {s && <span>{s.generated?<><Check size={13}/>已生成 · {model}</>:'本机画像'}</span>}
    </div>
    {!!busy && <p role="status" className="row"><LoaderCircle className="dp-spinner" size={15}/>
      {busy==='build'?'正在从 '+use.length+' 条原话中整理经历、想法和变化…':busy==='clear'?'正在清除画像…':'正在回顾此前的记忆…'}</p>}
    {error && <p role="alert">{error} <button className="accent" disabled={disabled} onClick={()=>void run('load')}>重新载入</button></p>}
    {s && !hasRecords && <p>截至这一刻，还没有可用于画像的原话。</p>}
    {s && hasRecords && <>
      <p>回顾了 {s.days} 天的 {s.total.toLocaleString()} 条可用记忆，{s.generated?
        '用 '+s.use.length+' 条原话生成。此时刻的新问题会沿用这份画像。':
        '按时间和主题选出 '+s.records.length+' 条原话，覆盖 '+new Set(s.records.map(m=>m.date)).size+' 天。'}</p>
      <div className="dp-actions">
        <ProfileSummary key={s.id} value={s}/>
        {!missing && <button disabled={disabled} className="accent" aria-expanded={edit} onClick={()=>setEdit(!edit)}>
          {edit?'收起选择':'挑选原话'}{!s.generated && ' · '+use.length}
        </button>}
      </div>
      {edit && <div className="dp-edit">
        <div className="dp-tools row between">
          <span>已选 {use.length} / {s.records.length} 条</span>
          <button disabled={disabled} onClick={()=>choose(use.length===s.records.length?[]:s.records.map((_,i)=>i))}>
            {use.length===s.records.length?'全部取消':'全选'}
          </button>
        </div>
        <div className="dp-tabs">{Array.from(new Set(s.groups)).map(group=>
          <button key={group} aria-pressed={group===name} onClick={()=>setArea(group)}>{group}</button>)}</div>
        <div className="dp-tools row between">
          <span>{name} · 已选 {checked} / {groupIndices.length} 条</span>
          <button disabled={disabled} onClick={()=>choose(old=>allChecked?
            old.filter(i=>s.groups[i]!==name):[...new Set([...old,...groupIndices])])}>
            {allChecked?'取消本组':'全选本组'}
          </button>
        </div>
        <div className="dp-list" key={name}>{groupIndices.map(i=><label key={i}>
          <input type="checkbox" checked={use.includes(i)} disabled={disabled} onChange={()=>choose(old=>
            old.includes(i)?old.filter(n=>n!==i):[...old,i])}/>
          <span><time>{s.records[i].date}　{s.records[i].at}</time>{s.records[i].text}{s.records[i].partial?'…':''}</span>
        </label>)}</div>
        <p>生成时会将时刻和勾选的原话发给 {recipient}。画像摘要用于后续检索。更换或清除画像会开启新对话。</p>
        <div className="dp-tools row between">
          <button disabled={disabled||!use.length} className="dp-build" onClick={async()=>{
            if(await run('build')) setEdit(false)
          }}>{s.generated?'重新生成':'先生成画像'} · 1 次调用</button>
          {s.generated && <button disabled={disabled} onClick={async()=>{
            if(await run('clear')) setEdit(false)
          }}>清除这份画像</button>}
        </div>
      </div>}
      {!missing && !s.generated && <label className="dp-auto">
        <input type="checkbox" checked={auto} disabled={disabled} onChange={e=>setAuto(e.target.checked)}/>
        <span>开始聊天时自动生成完整画像
          <small>{auto?'将所选 '+use.length+' 条原话和时刻发给 '+recipient+'，调用 '+model+' 1 次。此后的检索会使用画像摘要。':
            '仅使用本机整理的主题和线索，随时可以单独生成。'}</small>
        </span>
      </label>}
    </>}
  </section>
}
