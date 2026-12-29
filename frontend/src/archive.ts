// The UI speaks only to Archive. API calls go through the local gateway.
// Never use this bundled demo as a delivery mechanism for real personal records.
import {apiHeaders, keyName, provider, recipient} from './provider.ts'
export type Memory = { id:string; title:string; topic:string; text:string }
export type Snapshot = { key:string; items:Memory[] }
export type Reply = { body:string; sources:string[]; context?:string; kind?:'no_match'|'model' }
export interface Archive {
  readonly dates: string[]
  readonly model?: string
  readonly needsKey?: boolean
  read(key:string): Snapshot
  ask(key:string, question:string, parent?:string): Promise<Reply>
  opening(key:string): Reply
}

// Only the local server injects the model tag. Static files never call an API.
export function openAIArchive(demo:Archive, model:string, request:typeof fetch=fetch):Archive {
  return {
    ...demo, model,
    async ask(date,question,parent) {
      const {items} = demo.read(date)
      const response = await request(provider==='openai'?'/api/ask/openai':'/api/ask',{
        method:'POST', headers:apiHeaders(),
        body:JSON.stringify({date,question,parent}),
        signal:AbortSignal.timeout(120_000)
      })
      if(!response.ok) {
        const {error} = await response.json().catch(()=>({}))
        throw new Error(error || 'generation_failed')
      }
      const reply = await response.json()
      if(typeof reply?.body!=='string' || !reply.body.trim() ||
         !(reply.kind==='no_match' ? !reply.context && reply.sources?.length===0 :
           reply.kind==='model' && typeof reply.context==='string' && !!reply.context) ||
         !Array.isArray(reply.sources) || !reply.sources.every((id:unknown)=>items.some(m=>m.id===id))){
        throw new Error('invalid model reply')
      }
      return reply
    }
  }
}

const messages:Record<string,string> = {
  expired:'这段对话的上下文已过期，请复制问题后开启新对话。',
  invalid_reply:'回信的格式或内容未通过检查，请再问一次。',
  missing_key:'请在本机配置 '+keyName+'，然后刷新页面。',
  api_auth:'认证失败，请检查 '+recipient+' 的密钥、地区和权限。',
  provider_changed:'本机服务已重启。请刷新页面，确认当前服务商和模型后再发送。',
  api_balance:'API 账户余额或可用额度不足，请检查计费设置。',
  api_rate:'请求过于频繁，请稍后再试。',
  api_request:recipient+' 未接受请求，请检查模型、接口地址与 JSON 输出格式。',
  api_model:'该模型不可用，请确认 API 项目有访问权限。',
  api_refusal:'模型无法回答这个问题，请换个问法。',
  api_timeout:'模型响应超时，请稍后再试。',
  api_unavailable:'暂时无法连接模型，请检查网络和服务状态。',
  sensitive_input:'请勿在对话中输入 API Key。'
}

export function failureText(error:unknown) {
  const code = error instanceof Error ? error.message : ''
  return Object.hasOwn(messages,code) ? messages[code] : '回信没有送达，请确认本机服务正在运行，再试一次。'
}

type Story = Memory & { answer:string }
type Fixture = {synthetic:boolean; snapshots:{key:string;items:Story[];greeting:Reply}[]}
const topics: [RegExp,string][] = [
  [/想问|给.*信|将来|期待|愿望|未来|以后|希望|梦想|两年后/,'未来'],
  [/困惑|选择|纠结|决定|犹豫|烦恼|迷茫|焦虑|担心|取舍/,'选择'],
  [/生活|开心|放松|休息|周末|闲暇|过得|快乐|爱好|日常|散步/,'生活'],
  [/忙|研究|科研|兴趣|着迷|最近|问题|在做|探索|学什么|好奇|物理|实验|方向/,'研究']
]
const noMatch = '这件事我暂时想不起来。那时留下的记录里没有足够的线索。可以问问我最近在忙什么，或是正在犹豫的选择。'
const terms = /Ising|Hopfield|神经网络|自旋|相变|电路|示波器|温漂|光变|望远镜|星图|天台|星星|海边|相机|底片|拍雪|胶片|湖边|模型|实验室|暑研|进组|选课|序列|火车|路灯|脉冲|代码|暗房|耳机|噪声/gi

function match(items:Story[], question:string):Reply {
  const q = question.trim().toLowerCase()
  // Dates in a question can narrow the search, never extend the current archive.
  const when = q.match(/(20\d{2})(?:\s*[年./-]\s*(1[0-2]|0?[1-9])(?:月|\b))?/)
  const scope = when ? when[1] + (when[2] ? '-' + when[2].padStart(2,'0') : '') : ''
  const words = q.match(terms)
  const topic = topics.find(([rx])=>rx.test(q))?.[1]
  const latest = items.filter(item=>item.id.startsWith(scope)).reverse()
  const found = latest.find(s=> q.includes(s.title)) || (words
    ? latest.find(s=>words.every(w=>(s.title+s.text+s.answer).toLowerCase().includes(w)))
    : latest.find(s=>s.topic===topic))
  if(!found) return {body:noMatch,sources:[]}
  return {body:found.answer,sources:[found.id]}
}

export function demoArchive(fixture:Fixture): Archive {
  if(!fixture.synthetic) throw new Error('演示版只接受模拟数据')
  const dates = fixture.snapshots.map(s=>s.key)
  function snapshot(key:string) {
    const snap = fixture.snapshots.find(s=>s.key===key)
    if(!snap || !snap.items.length || snap.items.some(s=>s.id.slice(0,7)>key))
      throw new Error('时间节点无效')
    return snap
  }
  return {
    dates,
    read(key) {
      return {key,items:snapshot(key).items.map(({id,title,topic,text})=>({id,title,topic,text}))}
    },
    async ask(key,q) { return match(snapshot(key).items,q) },
    opening(key) {
      const {items,greeting} = snapshot(key)
      if(!greeting.sources.every(id=>items.some(s=>s.id===id))) throw new Error('引用不可用')
      return greeting
    }
  }
}

export const dotted=(key:string)=>key.replaceAll('-','.')
export const period=(key:string)=>key.slice(0,4)+' 年 '+Number(key.slice(5,7))+' 月'
export const monthEnd=(key:string)=>key+'-'+new Date(Date.UTC(+key.slice(0,4),+key.slice(5,7),0)).getUTCDate()

export type DatedReply = { date: string; reply: Reply }

// A comparison is a view of the same question. Never forward a reply, conversation
// history, or an earlier search result to another snapshot.
export async function askOthers(archive: Archive, current: string, question: string,
    receive?:(result:DatedReply)=>void, existing:Record<string,Reply>={}): Promise<DatedReply[]> {
  if (!archive.dates.includes(current)) throw new Error('时间节点无效')
  const settled = await Promise.allSettled(archive.dates.filter(date => date !== current).map(async date => {
    if(existing[date]) return {date,reply:existing[date]}
    const result = {date, reply:await archive.ask(date, question)}
    receive?.(result)
    return result
  }))
  return settled.map(item=>{
    if(item.status==='rejected') throw item.reason
    return item.value
  })
}

export function trace(archive: Archive, date: string, reply: Reply): Memory[] {
  if (!reply.sources.length) return []
  const records = archive.read(date).items
  return reply.sources.flatMap(id => {
    const memory = records.find(item => item.id === id)
    return memory ? [memory] : []
  })
}
