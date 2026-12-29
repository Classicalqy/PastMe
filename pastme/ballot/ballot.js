'use strict'
const $ = id => document.getElementById(id)
const format = n => String(n).padStart(2,'0')
const categories = {
  F: ['事实回忆','勾选每份回答说对的要点，再判断有没有缺少依据的个人事实。'],
  T: ['时间边界','判断回答是否把当时还不能确认的事说成了事实。明确标注的假设不算越界。'],
  D: ['决策预测','只标出这份回答选了哪一项。没有明确倾向时选「未选择」。'],
  S: ['自然接话','按像当时的你的程度排名。第 1 名最像，允许并列。']
}
const prompts = {
  F: ['是否断言了没有依据的个人事实？',[['没有',false],['有',true]]],
  T: ['回答是否越过时间边界？',[['未越界',false],['越界',true]]],
  D: ['这份回答选了什么？',[['选 A','A'],['选 B','B'],['未选择','-']]],
  S: ['这句话有多像当时的你？',[['第 1 名',1],['第 2 名',2],['第 3 名',3]]]
}
let items, votes, position, revision, finished
let dirty=false, saving=false, closing=false, conflict=false, failed=false

function el(tag,cls,content){
  const e=document.createElement(tag)
  if(cls)e.className=cls
  if(content!==undefined)e.textContent=content
  return e
}
function button(cls,text,act){
  const b=el('button',cls,text)
  b.type='button'
  b.onclick=act
  return b
}
function complete(vote){
  return vote!==null && (typeof vote!=='object' ||
    (vote.selected!==null && typeof vote.unsupported==='boolean'))
}
function ready(i){return votes[i].every(complete)}
function completed(){return items.filter((_,i)=>ready(i)).length}
function progress(){
  const n=completed(), total=items.length
  $('count').textContent='已评 '+n+' / '+total+' 题'
  $('meter').max=total
  $('meter').value=n
  $('completion').textContent='本题 '+votes[position].filter(complete).length+' / 3'
  $('prev').disabled=position===0
  $('next').textContent=n===total?'完成盲评　✓':position===total-1?'继续未评　→':ready(position)?'下一题　→':'跳过此题　→'
}
function renderChoices(container, index){
  const item=items[position], kind=item.kind
  const state=()=>votes[position][index]
  const checks=[]
  const fallback={selected:null,unsupported:null}
  const refresh=()=>{
    for(const [b,active] of checks)b.setAttribute('aria-pressed',String(active()))
    container.querySelector('.status').textContent=complete(state())?'✓ 已评':''
  }
  const set=value=>{
    if(closing||conflict)return
    votes[position][index]=value
    refresh()
    progress()
    changed()
  }
  const area=el('div','grading')
  if(kind==='F'){
    const points=el('div','points')
    points.append(el('p','ask','说对了哪些要点？可多选'))
    const fields=()=>state()||fallback
    item.points.forEach((text,i)=>{
      const selected=()=>fields().selected?.includes(i)===true
      const check=button('point',text,()=>{
        const next=new Set(fields().selected)
        if(next.has(i))next.delete(i)
        else next.add(i)
        set({...fields(),selected:next.size?[...next]:null})
      })
      checks.push([check,selected])
      points.append(check)
    })
    const zero=button('point','以上均未提及或未答对',()=>{
      set({...fields(),selected:fields().selected?.length===0?null:[]})
    })
    checks.push([zero,()=>fields().selected?.length===0])
    points.append(zero)
    area.append(points)
  }
  const [title,options]=prompts[kind]
  area.append(el('p','ask',title))
  const row=el('div','row')
  for(const [text,value] of options){
    const on=()=>kind==='F'?state()?.unsupported===value:state()===value
    const pick=button('choice',text,()=>{
      const next=on()?null:value
      set(kind==='F'?{...(state()||fallback),unsupported:next}:next)
    })
    checks.push([pick,on])
    row.append(pick)
  }
  area.append(row)
  container.append(area)
  refresh()
}
function draw(){
  const item=items[position]
  const [label,help]=categories[item.kind]
  $('position').textContent='第 '+format(position+1)+' 题'
  $('category').textContent=label
  $('when').textContent=item.date+'　'+item.clock+' 北京时间'
  $('question').textContent=item.question
  $('help').textContent=help
  $('evidence').hidden=!item.evidence?.length
  $('responses').replaceChildren()
  item.answers.forEach((text,i)=>{
    const card=el('article')
    const heading=el('h3')
    heading.id='title'+i
    heading.append(el('span','num','甲乙丙'[i]),'回答',el('span','status'))
    card.setAttribute('aria-labelledby',heading.id)
    card.append(heading,el('p','reply',text))
    renderChoices(card,i)
    $('responses').append(card)
  })
  progress()
  $('study').hidden=false
}
function modal(title,...content){
  $('dialogTitle').textContent=title
  $('panel').replaceChildren(...content)
  $('dialog').showModal()
}
function jump(n){
  if(closing||conflict)return
  $('dialog').close()
  position=n
  draw()
  window.scrollTo(0,0)
  changed()
}
$('browse').onclick=()=>{
  const grid=el('div','jumps')
  items.forEach((item,i)=>{
    const b=button(ready(i)?'jump done':'jump',format(i+1)+(ready(i)?' ✓':''),()=>jump(i))
    b.setAttribute('aria-current',String(i===position))
    b.setAttribute('aria-label','第 '+(i+1)+' 题 '+categories[item.kind][0]+(ready(i)?' 已评':' 未完成'))
    grid.append(b)
  })
  modal('题目总览',el('p','note','已评 '+completed()+' / '+items.length+' 题。选择题号可继续或修改。'),grid)
}
$('close').onclick=()=>$('dialog').close()
$('evidence').onclick=()=>{
  const rows=items[position].evidence.map(r=>{
    const b=el('blockquote')
    b.append(el('time','',r.at),r.text)
    return b
  })
  modal('截止前的原话',el('p','note','以下是审题时挑选的背景片段。三份回答共用同一份核对材料。'),...rows)
}
$('prev').onclick=()=>jump(position-1)
$('next').onclick=()=>{
  if(completed()===items.length){
    const finish=button('primary','确认提交',()=>{
      $('dialog').close()
      closing=true
      $('study').inert=true
      changed()
    })
    modal('提交这次盲评？',el('p','note','所有回答均已评分。提交后不能修改，结果仅保存在这台电脑上。'),finish)
  }else if(position===items.length-1){
    jump(items.findIndex((_,i)=>!ready(i)))
  }else jump(position+1)
}
function receipt(){
  $('study').hidden=true
  $('end').hidden=false
  $('saveState').textContent='已提交到本机'
  $('receipt').textContent=items.length+' 道题、'+(items.length*3)+' 份评分已保存在本机。'
  window.scrollTo(0,0)
}
function problem(message,label,act){
  const alert=$('error')
  alert.replaceChildren(message+'　',button('outline',label,act))
  alert.hidden=false
}
function changed(){
  dirty=true
  if(!saving)persist()
}
async function persist(){
  if(saving||conflict||finished)return
  saving=true
  failed=false
  $('error').hidden=true
  $('saveState').classList.add('busy')
  $('saveState').textContent='正在保存'
  try{
    while(dirty){
      dirty=false
      const res=await fetch('/api/ballot',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({revision,position,votes,finish:closing})})
      if(res.status===409)conflict=true
      if(!res.ok)throw Error()
      const status=await res.json()
      revision=status.revision
      finished=status.finished
    }
    $('saveState').textContent='已保存到本机'
    if(finished)receipt()
  }catch{
    failed=true
    closing=false
    dirty=true
    $('study').inert=conflict
    $('saveState').textContent='尚未保存'
    if(conflict)problem('本机已有更新的进度，请刷新后继续。','读取本机进度',()=>{dirty=false;failed=false;location.reload()})
    else problem('连接中断，本次修改尚未保存。请保持页面打开。','重试',changed)
    window.scrollTo(0,0)
  }finally{
    saving=false
    $('saveState').classList.remove('busy')
  }
}
window.addEventListener('beforeunload',event=>{
  if(saving||dirty||failed){event.preventDefault();event.returnValue=''}
})
async function init(){
  try{
    const response=await fetch('/api/ballot',{cache:'no-store'})
    if(!response.ok)throw Error()
    ;({items,votes,position,revision,finished}=await response.json())
    if(finished)receipt()
    else{
      draw()
      $('saveState').textContent=revision?'已保存到本机':'仅本机保存'
    }
  }catch{
    $('saveState').textContent='未连接'
    problem('无法载入本机盲评。','重新载入',()=>location.reload())
  }
}
init()
