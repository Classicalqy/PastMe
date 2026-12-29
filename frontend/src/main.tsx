import {useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {History, SquarePen, Trash2} from 'lucide-react'
import {demoArchive, dotted, openAIArchive} from './archive.ts'
import fixture from './showcase.json'
import {Chat, type Thread} from './pages.tsx'
import {Logo, Modal, useSaved} from './ui.tsx'
import './style.css'
import {Daybook} from './Daybook.tsx'
import {modelLabel, provider, recipient} from './provider.ts'

const calendar = !!document.querySelector('meta[name="pastme-calendar"]')
const model = document.querySelector<HTMLMetaElement>('meta[name="pastme-model"]')?.content
const modelName = model && modelLabel(model)
const needsKey = !!document.querySelector('meta[name="pastme-missing-key"]')
const demo = demoArchive(fixture)
const archive = model ? {...openAIArchive(demo,model), needsKey} : demo
const newThread = (date:string):Thread => ({id:crypto.randomUUID(), date, turns:[]})
const samples = model || calendar ? [] : await Promise.all([
  ['2024-12','你为什么喜欢物理？'],
  ['2025-12','做选择时你在犹豫什么？'],
  ['2026-06','还记得那卷底片吗？']
].map(async ([date,q],i) => ({
  date, id:'demo-'+i, turns:[{q,reply:await archive.ask(date,q)}]
})))

function App() {
  const historyKey = model ? (provider==='custom'?'custom-'+recipient:provider)+'-'+model : 'threads'
  const [history, setHistory, historyFail] = useSaved<Thread[]>(historyKey, samples)
  const [bookmarks, saveBookmarks, bookmarkFail] = useSaved<string[]>('bookmarks', [])
  const [active, setActive] = useState(() => newThread(archive.dates[0]))
  const sessions = useRef(new Map<string,Thread>())
  const [panel, setPanel] = useState<'history'|'about'|null>(null)
  const [deleting, setDeleting] = useState<string|null>(null)
  const [busy, setBusy] = useState(false)
  const date = active.date

  function closePanel() {
    setPanel(null)
    setDeleting(null)
  }
  function select(next: Thread) {
    sessions.current.set(next.date, next)
    setActive(next)
    closePanel()
  }
  function change(key:string) {
    if(date !== key) select(sessions.current.get(key) ?? newThread(key))
  }
  function update(next:Thread) {
    select(next)
    setHistory(items => [next,...items.filter(t => t.id !== next.id)])
  }
  function remove(thread:Thread) {
    setHistory(items => items.filter(t => t.id !== thread.id))
    if(sessions.current.get(thread.date)?.id === thread.id) sessions.current.delete(thread.date)
    if(active.id === thread.id) setActive(newThread(thread.date))
    setDeleting(null)
  }
  function toggle(id:string) {
    saveBookmarks(ids => ids.includes(id) ? ids.filter(k => k !== id) : [...ids,id])
  }
  function start() {
    select(newThread(date))
    requestAnimationFrame(() => document.querySelector('textarea')?.focus())
  }

  return <div className="layout">
    <header className="row between">
      <div className="row identity">
        <Logo/>
        <button className={'mode row'+(model&&!needsKey?' live':'')} title={model ? recipient+' · '+model : '了解模拟模式'} onClick={() => setPanel('about')}>
          <i/><span>{needsKey ? recipient+' · 待配置' : modelName || '模拟数据'}</span>
        </button>
      </div>
      <div className="row tools">
        <button className="row history" aria-label="历史对话" title="历史对话" disabled={busy}
          onClick={() => setPanel('history')}><History size={18}/><span>历史对话</span></button>
        <button className="outline row" aria-label="新对话" title="新对话" disabled={busy}
          onClick={start}><SquarePen size={16}/><span>新对话</span></button>
      </div>
    </header>
    {(historyFail || bookmarkFail) && <p role="alert">本地存储不可用，本次修改可能在关闭页面后丢失。</p>}
    <Chat key={active.id} thread={active} {...{archive, update, change, bookmarks, toggle, busy, setBusy}}/>
    {panel === 'history' && <Modal title="历史对话" close={closePanel}>
      <div className="history-list">
        {history.map(t => <div key={t.id} className="row history-item">
          {deleting===t.id ? <>
            <span className="truncate">删除「{t.turns[0].q}」？</span>
            <button onClick={() => setDeleting(null)}>取消</button>
            <button className="accent" onClick={() => remove(t)}>确认删除</button>
          </> : <>
            <button className="row resume" onClick={() => select(t)}>
              <time>{dotted(t.date)}</time><span className="truncate">{t.turns[0].q}</span>
            </button>
            <button className="icon" title="删除对话" aria-label={'删除对话 '+t.turns[0].q}
              onClick={() => setDeleting(t.id)}><Trash2 size={15}/></button>
          </>}
        </div>)}
        {!history.length && <p className="muted">你的第一段对话会留在这里。</p>}
      </div>
    </Modal>}
    {panel === 'about' && <Modal title="关于 Past Me" close={closePanel}>
      <div className="help">
        <p>在时间轴上选一个月末，问问那时的自己。收到回答后，可以展开当时的原话，或把同一个问题交给另外三个时期的自己。</p>
        {model ? <>
          <p>{recipient} · {model} · 模拟记忆</p>
          <p>提问会将问题、相关模拟记忆和最近三轮问答发送给 {recipient}，可能产生费用。比较会分别请求另外三个时期。校验未通过时，每份回信最多重试一次。请勿输入个人信息或 API Key。</p>
          <p>开场信为预写文案。检索只在所选月末以前的虚构发言里进行。其他时期只接收这次的问题和各自的模拟记忆，找不到记忆时不会调用模型。</p>
          <p>模型可能记错，点开记忆可以核对原文。本机服务重启或上下文过期后，历史仍可阅读，继续提问需新开对话。</p>
        </> : <p>这些来信、记忆和示例对话都是虚构的。回信通过本地关键词匹配选取预写文本，未调用大模型。</p>}
        <p>这里不会读取你的 ChatGPT 导出包。提问、回答和收藏以明文保存在当前浏览器，请用虚构内容体验。</p>
      </div>
    </Modal>}
  </div>
}
if(calendar) document.title = 'Past Me · 记忆日历'
createRoot(document.getElementById('root')!).render(calendar ? <Daybook/> : <App/>)
