import {useEffect,useRef,useState,type ReactNode} from 'react'
import {ArrowUp, Bookmark, Check, Copy, X, Feather} from 'lucide-react'
import {type Memory, dotted, period} from './archive.ts'
import {recipient} from './provider.ts'

export function useSaved<T>(id:string, initial:T) {
  const key='pastme.demo.'+id
  // Keep existing demo sessions and bookmarks readable after the rename.
  const previousKey='dearme.demo.'+id
  const [data,set] = useState<T>(()=>{
    try {return JSON.parse(localStorage.getItem(key)??localStorage.getItem(previousKey)??'null') ?? initial}
    catch {return initial}
  })
  const [failed,fail]=useState(false)
  const previous=useRef(data)
  useEffect(()=>{
    if(previous.current===data) return
    previous.current=data
    try {
      localStorage.setItem(key,JSON.stringify(data))
      localStorage.removeItem(previousKey)
      fail(false)
    }
    catch {fail(true)}
  },[key,previousKey,data])
  return [data,set,failed] as const
}
export function Art({index}:{index:number}) {
  return <span aria-hidden="true" className={'art art-'+index}/>
}

export function Seal({date}:{date:string}) {
  return <svg className="seal" aria-hidden="true" viewBox="0 0 180 112" fill="none" stroke="currentColor" strokeWidth="1.3">
    {[0,8,16,24].map(y=><path key={y} transform={'translate(0 '+y+')'} d="M4 41q13 -9 28 0t28 0t28 0"/>)}
    <circle cx="122" cy="55" r="49"/><circle cx="122" cy="55" r="44"/>
    <path d="M84 41h76M84 68h76M102 33l11-11 8 9 11-15 14 17M117 34l6-7m5-5 4 4 4-4"/>
    <g stroke="none" fill="currentColor" textAnchor="middle" fontFamily="Georgia,serif">
      <text x="122" y="60" fontSize="17" fontWeight="bold">{dotted(date)}</text>
      <text x="122" y="84" fontSize="10.5" letterSpacing="1.6">PAST ME</text>
    </g>
  </svg>
}

export function Modal({title,close,children}:{title:string;close:()=>void;children:ReactNode}){
  const ref=useRef<HTMLDialogElement>(null)
  useEffect(()=>{ const el=ref.current!;el.showModal();return ()=>el.close() },[])
  return <dialog ref={ref} aria-label={title} onCancel={close} onClick={e=>{if(e.target===e.currentTarget)close()}}>
    <div className="dialog-content">
      <div className="row between"><h2>{title}</h2><button className="icon" onClick={close} aria-label="关闭"><X/></button></div>
      {children}
    </div>
  </dialog>
}

export function CopyButton({text}:{text:string}){
  const [status,set]=useState('')
  async function copy(){
    try{await navigator.clipboard.writeText(text);set('已复制')}catch{set('请手动选择文字')}
    setTimeout(()=>set(''),1800)
  }
  return <button className="icon row" onClick={copy} aria-label="复制内容" title="复制内容">
    {status?<><Check size={15}/>{status}</>:<Copy size={16}/>}
  </button>
}

export function MemoryCard({item,bookmarks,toggle}:{item:Memory;bookmarks:string[];toggle:(id:string)=>void}){
  const saved=bookmarks.includes(item.id)
  return <article className="memory">
    <div className="row between">
      <div className="row meta"><time>{dotted(item.id)}</time><h3>{item.title}</h3></div>
      <button className={'icon '+(saved?'saved':'')} onClick={()=>toggle(item.id)}
        aria-pressed={saved} aria-label={saved?'取消收藏 '+item.title:'收藏 '+item.title} title={saved?'取消收藏':'收藏'}>
        <Bookmark fill={saved?'currentColor':'none'} size={17}/>
      </button>
    </div>
    <blockquote>{item.text}</blockquote>
  </article>
}

export const prompts=['你最近在忙什么？','最近在纠结什么？','你想问我什么？']
const modelPrompts=['你最近在好奇什么？','什么让你犹豫了？','你想问我什么？']
export function Composer({date,send,busy,suggest,live}:{date:string;send:(text:string)=>Promise<boolean>;busy:boolean;suggest:boolean;live:boolean}){
  const [q,set]=useState('')
  async function submit(text:string) {
    if(busy || !text.trim()) return
    set('')
    if(!await send(text.trim())) set(text)
  }
  return <div className="compose">
    {suggest&&!q&&<div className="suggestions row">{(live?modelPrompts:prompts).map(p=>
      <button key={p} disabled={busy} onClick={()=>submit(p)}>{p}</button>)}</div>}
    <div className="input-wrap row">
      <Feather size={21} strokeWidth={1.4}/>
      <textarea aria-label="写下问题" value={q} readOnly={busy} rows={1} maxLength={1000}
        placeholder={'写给 '+period(date)+'的自己…'}
        onChange={e=>set(e.target.value)}
        onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing&&!e.shiftKey){e.preventDefault();submit(q)}}}/>
      <button aria-label="发送" title="发送" disabled={!q.trim()||busy} className="send" onClick={()=>submit(q)}><ArrowUp size={22}/></button>
    </div>
    {live && <p className="api-note">提问、相关模拟记忆和上下文会发给 {recipient}，可能产生费用。请使用虚构内容。</p>}
  </div>
}

export function Logo(){
  return <div className="brand"><Feather strokeWidth={1.25} size={34}/><span>Past Me<span className="accent">.</span></span></div>
}
