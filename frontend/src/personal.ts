import {failureText} from './archive.ts'
import type {Point} from './day.ts'

export type Quote = {date:string,at:string,text:string,partial:boolean}
export type Example = Quote & {purpose:string}
export type Style = {
  近30天中文短句:number, 提问方式:[string,number][], 表达习惯:[string,number][], 常用表情:string[], 脱敏句式:string[]
}
export type Mode = 'voice'|'memory'
export type Voice = {
  days:number,sample:number,followups:number,basis:string,associations:string[],
  thinking:{name:string,count:number,cue:string}[], speaking:string[],
  median:number,bare:number,firstPerson:number,phrases:[string,number][],emoji:[string,number][]
  decisionDays:number,habits:{cue:string,count:number}[],
  preferences:{topic:string,cue:string,condition:string,count:number,counter:number,
    strength:string,last:string,alternative?:string}[],
  stateDays:number,state:{topic:string,focus:string,kind:string,daysAgo:number}[],
  patterns:{scene:string,pattern:string}[]
}
// Match FIRST and EXTRA in pastme/exploration.py for disclosure and validation.
export const evidenceLimits = {initial:48, additional:16} as const
export type Exploration = {rounds:{query:string,days:number,nearby:boolean}[][],limits:number[],added:number}
export type Facet = {topic:string,detail:string,kind:'明确表达'|'提问线索'|'可能的倾向',relevant:boolean,sources:Quote[]}
export type Statement = {kind:'事实'|'推测'|'回应'|'追问',text:string,refs:number[]}
export type Preview = {kind:'preview',preview:string,records:Quote[],examples:Example[],exploration?:Exploration,
  retrieval:'hybrid'|'lexical',expandedFrom:string|null,
  contextTurns:number,openIndices:number[],required:boolean} &
  ({mode:'memory',style:Style}|{mode:'voice',style:Voice|null})
export type Letter = {kind:'model',mode:Mode,body:string,context:string,sources:Quote[],excerptsOnly?:boolean,dialogueOnly?:true,
  exploration?:Exploration,profile?:Facet[],style?:Voice|null,evidence?:Quote[],statements?:Statement[]}
type Request = Point & {question:string, parent?:string,mode?:Mode,offerExamples?:boolean,portraitId?:string}
type Status = {kind:'no_match'|'unsupported'}|{kind:'insufficient_style',minimum:number}
type Selection = {action:'answer'} | {action:'explore'} | {action?:'compose',preview:string,use:number[],useExamples?:number[]}

export function validRecords(items:unknown,limit=8):items is Quote[] {
  return Array.isArray(items) && items.length<=limit && items.every(r=>r && typeof r.date==='string'
    && typeof r.at==='string' && typeof r.text==='string' && r.text.length>0 && [...r.text].length<=120
    && typeof r.partial==='boolean')
}

function withinPoint(item:Quote,point:Point) {
  return item.date<point.date || (item.date===point.date && item.at<=(point.clock||'23:59'))
}

export type DatedNote = {area:string,topic:string,detail:string,kind:Facet['kind']|'本机归类',refs:number[]}
export type Episode = {topic:string,steps:{ref:number,stage:string}[],open:number|null}
export type Choice = {dimension:string,when:string,criterion:string,refs:number[],counter:number[]}
export type Snapshot = {kind:'portrait',id:string,generated:boolean,total:number,days:number,discarded?:number,
  records:Quote[],groups:string[],use:number[],notes:DatedNote[],events?:Episode[],choices?:Choice[]}
type PortraitAction = {action:'portrait'}|{action:'build_portrait',portraitId:string,use:number[]}|
  {action:'clear_portrait',portraitId:string}

export async function datedPortrait(point:Point, change:PortraitAction, signal:AbortSignal, post:typeof fetch=fetch):Promise<Snapshot> {
  const response=await post('/api/personal',{method:'POST',mode:'same-origin',referrerPolicy:'same-origin',
    cache:'no-store',signal,headers:{'Content-Type':'application/json'},
    body:JSON.stringify({date:point.date,clock:point.clock,...change})})
  const result:Snapshot & {error?:string}=await response.json()
  if(!response.ok) throw new Error(result.error||'generation_failed')
  const {records,use,notes,groups,generated}=result
  const validIndex=(i:number)=>Number.isInteger(i)&&i>=0&&i<records.length
  if(result.kind!=='portrait'|| !result.id || typeof result.id!=='string' || typeof generated!=='boolean' ||
    (change.action==='build_portrait' && !generated)||(change.action==='clear_portrait' && generated) ||
    !validRecords(records,384) || !records.every(m=>withinPoint(m,point)) ||
    !Number.isInteger(result.total)||result.total<records.length||!Number.isInteger(result.days)||result.days<0 ||
    !Array.isArray(groups)||groups.length!==records.length||groups.some(g=>!g||typeof g!=='string') ||
    !Array.isArray(use)||use.some(i=>!validIndex(i))||new Set(use).size!==use.length ||
    !Array.isArray(notes)||notes.length>32||(generated&&!notes.length) ||
    notes.some(n=>!n||!n.area||!n.topic||!n.detail||[n.area,n.topic,n.detail].some(v=>typeof v!=='string')||
      !(generated?['明确表达','提问线索','可能的倾向']:['本机归类']).includes(n.kind)||
      !Array.isArray(n.refs)||!n.refs.length||(generated&&n.refs.length>3)||n.refs.some(i=>!use.includes(i))) ||
    !validConnections(result))
    throw new Error('invalid_reply')
  return result
}

function validConnections({events=[],choices=[],records,use,generated}:Snapshot) {
  const text=(s:unknown)=>typeof s==='string' && !!s.trim()
  const at=(i:number)=>records[i].date+records[i].at
  if(!Array.isArray(events)||events.length>8||!Array.isArray(choices)||choices.length>(generated?7:0)) return false
  return events.every(e=>e && text(e.topic) && Array.isArray(e.steps) && e.steps.length>=2 && e.steps.length<=6 &&
    e.steps.every((s,i)=>s && use.includes(s.ref) && ['记录','打算','进展','困难','疑问'].includes(s.stage)
      && (!i||at(s.ref)>=at(e.steps[i-1].ref))) &&
    new Set(e.steps.map(s=>s.ref)).size===e.steps.length &&
    (e.open===null||e.steps.some(s=>s.ref===e.open && ['疑问','困难'].includes(s.stage)))) &&
    choices.every(c=>c && [c.dimension,c.when,c.criterion].every(text) &&
      Array.isArray(c.refs) && c.refs.length>=2 && c.refs.length<=3 &&
      Array.isArray(c.counter) && c.counter.length<=2 &&
      [...c.refs,...c.counter].every(i=>use.includes(i)) &&
      new Set([...c.refs,...c.counter]).size===c.refs.length+c.counter.length)
}

function validStatements({statements,body,sources,excerptsOnly,dialogueOnly}:Letter) {
  if(statements===undefined) return true
  return !excerptsOnly && !dialogueOnly && Array.isArray(statements) && !!statements.length &&
    statements.length<=10 && Array.isArray(sources) &&
    statements.every(s=>s && typeof s.text==='string' && s.text.trim() && Array.isArray(s.refs) &&
      ['事实','推测','回应','追问'].includes(s.kind) && (s.kind!=='事实'||s.refs.length>0) &&
      s.refs.every(i=>Number.isInteger(i) && i>=0 && i<sources.length)) &&
    statements.map(s=>s.text).join('').trim()===body &&
    sources.every((_,i)=>statements.some(s=>s.refs.includes(i)))
}

function validExploration(value:Exploration) {
  return value && Array.isArray(value.rounds) && [1,2].includes(value.rounds.length)
    && Array.isArray(value.limits) && value.limits.length===value.rounds.length
    && value.limits.every((n,i)=>Number.isInteger(n) && n>=1 &&
      n<=(i?evidenceLimits.additional:evidenceLimits.initial))
    && Number.isInteger(value.added) && (value.rounds.length===1 ? value.added===0 :
      value.added>0 && value.added<=value.limits[1])
    && value.rounds.every((step,i)=>Array.isArray(step) && step.length>0 && step.length<=(i?3:6)
      && step.every(q=>q && typeof q.query==='string' && q.query.length && [...q.query].length<=80 &&
        Number.isInteger(q.days) && q.days>=0 && q.days<=36500 && typeof q.nearby==='boolean'))
}

function validProfile(items:Facet[],count:number) {
  return Array.isArray(items) && items.length<=8 && items.some(f=>f?.relevant)
    && items.every(f=>f && typeof f.topic==='string' && f.topic && typeof f.detail==='string' && f.detail
      && ['明确表达','提问线索','可能的倾向'].includes(f.kind) && typeof f.relevant==='boolean'
      && validRecords(f.sources,Math.min(3,count)) && f.sources.length)
}

function validEvidence(records:Quote[],profile:Facet[],sources:Quote[],search:Exploration,point:Point) {
  if(!validRecords(records,search.limits[0]+search.added) || records.length<=search.added ||
     !records.every(m=>withinPoint(m,point)) || !validProfile(profile,records.length) ||
     !validRecords(sources,records.length) || !sources.length) return false
  const contains=(items:Quote[],m:Quote)=>items.some(q=>q.date===m.date && q.at===m.at &&
    q.text===m.text && q.partial===m.partial)
  return profile.every(f=>f.sources.every(m=>contains(records,m))) &&
    sources.every(m=>profile.some(f=>f.relevant && contains(f.sources,m)))
}

export async function personal(request:Request, signal:AbortSignal, selection?:Selection,
                               post:typeof fetch=fetch):Promise<Preview|Letter|Status> {
  const action=selection?.action ?? (selection?'send':'preview')
  const guided=action==='explore'||action==='compose'||action==='answer'
  if(action==='answer' && !request.portraitId) throw new Error('bad_input')
  if(guided && (request.mode!=='voice'||request.offerExamples)) throw new Error('bad_input')
  const response = await post('/api/personal',{
    method:'POST', mode:'same-origin', referrerPolicy:'same-origin', cache:'no-store',
    signal, headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...request,...selection,action})
  })
  const result = await response.json()
  if(!response.ok) throw new Error(result.error || 'generation_failed')
  if(['no_match','unsupported','insufficient_style'].includes(result.kind)) return result
  const mode = request.mode ?? 'memory'
  if((result.mode??'memory')!==mode) throw new Error('invalid_reply')
  if(!validStatements(result)) throw new Error('invalid_reply')
  if(result.dialogueOnly!==undefined) {
    if(action!=='answer'||(!request.parent && result.opening!==true)||result.kind!=='model'||result.dialogueOnly!==true||
      !validRecords(result.sources,0)||typeof result.context!=='string'||!result.context||
      typeof result.body!=='string'||!result.body.trim()||result.excerptsOnly||
      result.exploration||result.profile||result.evidence) throw new Error('invalid_reply')
    return result
  }
  if(guided ? !validExploration(result.exploration) : result.exploration || result.profile) throw new Error('invalid_reply')
  const limit=guided ? result.exploration.limits[0]+result.exploration.added : 8
  if(action!=='send' && action!=='answer' && result.kind==='preview' && typeof result.preview==='string'
    && validRecords(result.records,limit)) {
    const {examples=[],contextTurns=request.parent?1:0,openIndices=[],required=mode==='memory',
      retrieval='lexical',expandedFrom=null} = result
    if(typeof required!=='boolean' || (required && !result.records.length) ||
      (guided && (!required || (action==='explore')!==(result.exploration.rounds.length===1) ||
        result.exploration.added>=result.records.length)) ||
      !['hybrid','lexical'].includes(retrieval) ||
      (expandedFrom!==null && (!request.parent || typeof expandedFrom!=='string' || !expandedFrom)) ||
      (mode==='memory' && (!required || !result.style)) ||
      (!result.style && !(mode==='voice' && required && result.style===null)) ||
      !Array.isArray(examples) || examples.length>5 ||
      (examples.length && (mode!=='voice' || !request.offerExamples)) ||
      examples.some(e=>!e || typeof e.text!=='string' || [...e.text].length>80 || typeof e.purpose!=='string') ||
      !Number.isInteger(contextTurns) || contextTurns<0 || contextTurns>(request.parent?4:0) ||
      !Array.isArray(openIndices) || openIndices.some(i=>!Number.isInteger(i) || i<0 || i>=result.records.length))
      throw new Error('invalid_reply')
    return {...result,mode,examples,contextTurns,openIndices,required,retrieval,expandedFrom}
  }
  if(selection && selection.action!=='explore' && result.kind==='model' && typeof result.context==='string' && typeof result.body==='string'
    && (result.excerptsOnly===undefined || typeof result.excerptsOnly==='boolean')) {
    if(selection.action==='answer') {
      if(validEvidence(result.evidence,result.profile,result.sources,result.exploration,request)) return {...result,mode}
    } else if((!guided || validProfile(result.profile,selection.use.length))
      && validRecords(result.sources,limit) && result.sources.length<=selection.use.length &&
      (result.sources.length>0 || (!result.excerptsOnly && mode==='voice' && selection.use.length===0))) return {...result,mode}
  }
  throw new Error('invalid_reply')
}

export function initialSelection(plan:Preview, omitted:Quote[]=[]):number[] {
  return plan.records.flatMap((r,i)=>omitted.some(m=>m.date===r.date && m.at===r.at && m.text===r.text)?[]:[i])
}

export function personalError(e:unknown) {
  const code = e instanceof Error ? e.message : ''
  if(code==='sensitive_input') return '可能含有个人信息或密钥，请删去敏感内容再试。'
  if(code==='stale_preview') return '记忆已变化，请重新预览后再发送。'
  if(code==='stale_portrait') return '这个时刻的画像已更新或已过期，请回到日历重新载入。'
  if(code==='empty_portrait') return '这组原话没有形成可核对的画像。可以调整原话或使用本机画像。'
  if(code==='portrait_busy') return '这个时刻的画像正在生成，稍后可重新载入。'
  if(code==='expired') return '上一轮已过期，请点右上角的「重新聊」开始新对话。'
  if(code==='bad_input') return '请用不超过 500 字的一段话提问。'
  return failureText(e)
}
