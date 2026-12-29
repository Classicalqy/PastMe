import {failureText} from './archive.ts'
import {apiHeaders} from './provider.ts'
import {validDay,type Point} from './day.ts'

export type Quote = {date:string,at:string,text:string,partial:boolean}
export type Example = Quote & {purpose:string}
export type Style = {
  近30天中文短句:number, 提问方式:[string,number][], 表达习惯:[string,number][], 常用表情:string[], 脱敏句式:string[]
}
export type Mode = 'voice'|'memory'
export const ragLimit = 8
export const styleLimit = 5
export const backgroundLimit = 12
export type Hint = {area:string,topic:string,detail:string,kind:DatedNote['kind'],date:string,
  records?:number[],examples?:number[]}
export type Statement = {kind:'事实'|'推测'|'回应'|'追问',text:string,refs:number[]}
type ProfileFields = {
  mode:'voice',engine:'profile',scene:string,portraitId:string,background:Hint[],examples:Example[],
  retrieval:'hybrid'|'lexical'
}
export type Preview = {kind:'preview',preview:string,records:Quote[],retrieval:'hybrid'|'lexical',
  expandedFrom:string|null,contextTurns:number,openIndices:number[]} &
  ((ProfileFields & {style:null,required:false}) |
   {mode:'memory',style:Style,required:true,examples:[],background?:never,scene?:never})
export type Letter = {kind:'model',body:string,context:string,sources:Quote[],excerptsOnly?:boolean,
  statements?:Statement[]} & ((ProfileFields & {evidence:Quote[]}) | {mode:'memory'})
type Request = Point & {question:string,parent?:string,mode?:Mode,portraitId?:string}
type Status = {kind:'no_match'|'unsupported'}
type ProfileSelection = {action:'profile_preview'|'profile',preview?:never,use?:never,useExamples?:never} |
  {action:'profile',preview:string,use:number[],useExamples:number[]}
type Selection = ProfileSelection | {action?:never,preview:string,use:number[],useExamples?:never}

export function validRecords(items:unknown,limit=8):items is Quote[] {
  return Array.isArray(items) && items.length<=limit && items.every(r=>r && typeof r.date==='string'
    && typeof r.at==='string' && typeof r.text==='string' && r.text.length>0 && [...r.text].length<=120
    && typeof r.partial==='boolean')
}

function withinPoint(item:Quote,point:Point) {
  return validDay(item.date) && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(item.at) &&
    (item.date<point.date || (item.date===point.date && item.at<=(point.clock||'23:59')))
}

export type DatedNote = {area:string,topic:string,detail:string,kind:'明确表达'|'提问线索'|'可能的倾向'|'本机归类',refs:number[]}
export type Episode = {topic:string,steps:{ref:number,stage:string}[],open:number|null}
export type Choice = {dimension:string,when:string,criterion:string,refs:number[],counter:number[]}
export type Snapshot = {kind:'portrait',id:string,generated:boolean,total:number,days:number,discarded?:number,
  records:Quote[],groups:string[],use:number[],notes:DatedNote[],events?:Episode[],choices?:Choice[]}
type PortraitAction = {action:'portrait'}|{action:'build_portrait',portraitId:string,use:number[]}|
  {action:'clear_portrait',portraitId:string}

export async function datedPortrait(point:Point, change:PortraitAction, signal:AbortSignal, post:typeof fetch=fetch):Promise<Snapshot> {
  const response=await post('/api/personal',{method:'POST',mode:'same-origin',referrerPolicy:'same-origin',
    cache:'no-store',signal,headers:apiHeaders(),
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

function validStatements({statements,body,sources,excerptsOnly}:Letter) {
  if(statements===undefined) return true
  return !excerptsOnly && Array.isArray(statements) && !!statements.length &&
    statements.length<=10 && Array.isArray(sources) &&
    statements.every(s=>s && typeof s.text==='string' && s.text.trim() && Array.isArray(s.refs) &&
      ['事实','推测','回应','追问'].includes(s.kind) && (s.kind!=='事实'||s.refs.length>0) &&
      s.refs.every(i=>Number.isInteger(i) && i>=0 && i<sources.length)) &&
    statements.map(s=>s.text).join('').trim()===body &&
    sources.every((_,i)=>statements.some(s=>s.refs.includes(i)))
}

function contains(items:Quote[],m:Quote) {
  return items.some(q=>q.date===m.date && q.at===m.at && q.text===m.text && q.partial===m.partial)
}

export function selectedHints(hints:Hint[], use:number[], samples:number[]) {
  return hints.filter(h=>h.records?.every(i=>use.includes(i)) && h.examples?.every(i=>samples.includes(i)))
}

type ProfileResult = (Preview|Letter) & ProfileFields

function validBackground(r:ProfileResult,request:Request) {
  const indices=(list:number[]|undefined,n:number)=>Array.isArray(list) && new Set(list).size===list.length &&
    list.every(i=>Number.isInteger(i)&&i>=0&&i<n)
  return r.portraitId===request.portraitId && Array.isArray(r.background) && r.background.length<=backgroundLimit &&
    r.background.every(h=>h && [h.area,h.topic,h.detail].every(t=>typeof t==='string'&&t.trim()&&[...t].length<=200) &&
      ['明确表达','提问线索','可能的倾向','本机归类'].includes(h.kind) &&
      typeof h.date==='string'&&validDay(h.date)&&h.date<=request.date &&
      (r.kind==='preview' ? indices(h.records,r.records.length)&&indices(h.examples,r.examples.length) :
        h.records===undefined&&h.examples===undefined))
}

function profileResult(r:ProfileResult,request:Request,selection:ProfileSelection) {
  if(!r || r.engine!=='profile' || r.mode!=='voice' || !['hybrid','lexical'].includes(r.retrieval))
    throw new Error('invalid_reply')
  const records=r.kind==='preview'?r.records:r.evidence
  if(!validRecords(records,ragLimit) || !records.every(m=>withinPoint(m,request))) throw new Error('invalid_reply')
  const examples=r.examples
  if(typeof r.scene!=='string'||!r.scene.trim()||!validRecords(examples,styleLimit) ||
    examples.some(e=>e.partial||!withinPoint(e,request)||[...e.text].length>80||
      typeof e.purpose!=='string'||!e.purpose.trim()||records.some(m=>m.text===e.text)) ||
    new Set(examples.map(e=>e.text)).size!==examples.length ||
    (selection.useExamples!==undefined && selection.useExamples.length!==examples.length) ||
    !validBackground(r,request)) throw new Error('invalid_reply')
  if(selection.action==='profile_preview') {
    if(r.kind==='preview' && typeof r.preview==='string' && r.preview && r.required===false && r.style===null &&
      Array.isArray(r.openIndices) && !r.openIndices.length &&
      Number.isInteger(r.contextTurns) && r.contextTurns>=0 && r.contextTurns<=(request.parent?4:0) &&
      (r.expandedFrom===null || (request.parent && typeof r.expandedFrom==='string'))) return r
  } else if(r.kind==='model' && !r.statements && !r.excerptsOnly &&
    typeof r.context==='string' && r.context && typeof r.body==='string' && r.body.trim() &&
    (selection.use===undefined || selection.use.length===records.length) &&
    validRecords(r.sources,records.length) && r.sources.every(m=>contains(records,m))) return r
  throw new Error('invalid_reply')
}

export async function personal(request:Request, signal:AbortSignal, selection?:Selection,
                               post:typeof fetch=fetch):Promise<Preview|Letter|Status> {
  const action=selection?.action ?? (selection?'send':'preview')
  if(request.mode==='voice') {
    if(!selection || (selection.action!=='profile' && selection.action!=='profile_preview') ||
       typeof request.portraitId!=='string' || !request.portraitId ||
       (selection.preview===undefined ? selection.use!==undefined || selection.useExamples!==undefined :
        selection.action!=='profile' || !selection.preview || !Array.isArray(selection.use) ||
        !Array.isArray(selection.useExamples))) throw new Error('bad_input')
  } else if(selection && (selection.action!==undefined || !selection.preview || !Array.isArray(selection.use)
    || selection.useExamples!==undefined)) throw new Error('bad_input')
  const response = await post('/api/personal',{
    method:'POST', mode:'same-origin', referrerPolicy:'same-origin', cache:'no-store',
    signal, headers:apiHeaders(),
    body:JSON.stringify({...request,...selection,action})
  })
  const result = await response.json()
  if(!response.ok) throw new Error(result.error || 'generation_failed')
  if(selection?.action) return profileResult(result,request,selection)
  if(result.engine || (result.mode??'memory')!=='memory') throw new Error('invalid_reply')
  if(['no_match','unsupported'].includes(result.kind)) return result
  if(!selection && result.kind==='preview' && typeof result.preview==='string' && result.preview &&
    result.style && validRecords(result.records) && result.records.length &&
    result.records.every((m:Quote)=>withinPoint(m,request))) {
    const {examples=[],contextTurns=request.parent?1:0,openIndices=[],required=true,
      retrieval='lexical',expandedFrom=null} = result
    if(required!==true || !Array.isArray(examples) || examples.length ||
      !['hybrid','lexical'].includes(retrieval) ||
      (expandedFrom!==null && (!request.parent || typeof expandedFrom!=='string' || !expandedFrom)) ||
      !Number.isInteger(contextTurns) || contextTurns<0 || contextTurns>(request.parent?4:0) ||
      !Array.isArray(openIndices) || openIndices.some(i=>!Number.isInteger(i) || i<0 || i>=result.records.length))
      throw new Error('invalid_reply')
    return {...result,mode:'memory',examples,contextTurns,openIndices,required,retrieval,expandedFrom}
  }
  if(selection && result.kind==='model' && typeof result.context==='string' && result.context &&
    typeof result.body==='string' && result.body.trim() && validStatements(result) &&
    (result.excerptsOnly===undefined || typeof result.excerptsOnly==='boolean') &&
    validRecords(result.sources,Math.min(selection.use.length,ragLimit)) && result.sources.length &&
    result.sources.every((m:Quote)=>withinPoint(m,request))) return {...result,mode:'memory'}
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
