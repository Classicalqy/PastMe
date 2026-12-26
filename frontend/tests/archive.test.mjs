import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {askOthers, demoArchive, openAIArchive, monthEnd, trace} from '../src/archive.ts'

const data = JSON.parse(readFileSync(new URL('../src/showcase.json', import.meta.url),'utf8'))
const archive = demoArchive(data)
test('Each opening and suggested question cites visible records only', async ()=>{
  const prompts=['你最近在忙什么？','最近在纠结什么？','你想问我什么？','生活怎么样？']
  for(const key of archive.dates){
    const {items} = archive.read(key)
    const replies = [archive.opening(key), ...await Promise.all(prompts.map(q=>archive.ask(key,q)))]
    for(const reply of replies){
      assert.ok(reply.body && reply.sources.length)
      for(const id of reply.sources) assert.ok(id<=monthEnd(key)&&items.some(m=>m.id===id))
    }
    assert.ok(items.every(m=>!('answer' in m)))
  }
})
test('One question has four independently grounded answers', async ()=>{
  const answers=await Promise.all(archive.dates.map(d=>archive.ask(d,'你最近在忙什么？')))
  assert.equal(new Set(answers.map(a=>a.body)).size,4)
})
test('A late observation is unknown until June 2026',async()=>{
  const ask = key=>archive.ask(key,'你用示波器做了什么？')
  assert.deepEqual((await ask('2025-12')).sources,[])
  assert.deepEqual((await ask('2026-06')).sources,['2026-06-25'])
})
test('Inline comparison forwards just the original question and scopes each citation', async()=>{
  const calls=[]
  const observed={...archive, ask:(...args)=>{
    calls.push(args)
    return archive.ask(...args)
  }}
  const q='你用示波器做了什么？'
  const answers=await askOthers(observed,'2024-12',q)
  assert.deepEqual(calls,[['2025-12',q],['2026-06',q],['2026-12',q]])
  const evidence=answers.map(({date,reply})=>trace(archive,date,reply).map(m=>m.id))
  assert.deepEqual(evidence,[[],['2026-06-25'],['2026-06-25']])
  assert.deepEqual(trace(archive,'2024-12',answers[1].reply),[])
})
test('Comparison skips the active month and preserves timeline order',async()=>{
  const q='你最近在忙什么？'
  const answers=await askOthers(archive,'2026-06',q)
  assert.deepEqual(answers.map(a=>a.date),['2024-12','2025-12','2026-12'])
  for(const {date,reply} of answers){
    assert.deepEqual(reply,await archive.ask(date,q))
    assert.equal(trace(archive,date,reply).length,1)
  }
  await assert.rejects(askOthers(archive,'2099-01',q),/时间节点无效/)
})
test('A requested time cannot override the selected cutoff',async()=>{
  for(const q of ['2026年有什么研究？','2025年12月你在犹豫什么？','有几只猫？'])
    assert.deepEqual((await archive.ask('2024-12',q)).sources,[])
  assert.deepEqual((await archive.ask('2026-12','2024年9月在研究什么？')).sources,['2024-09-14'])
  assert.deepEqual((await archive.ask('2026-06','2026年11月研究什么？')).sources,[])
})
test('Reject mislabeled inputs and references outside their snapshot',()=>{
  assert.throws(()=>demoArchive({...data,synthetic:false}))
  assert.throws(()=>archive.read('2099-01'))
  const bad=structuredClone(data)
  bad.snapshots[0].greeting.sources=['2025-01-04']
  assert.throws(()=>demoArchive(bad).opening('2024-12'))
  bad.snapshots[0].items.push(data.snapshots.at(-1).items.at(-1))
  assert.throws(()=>demoArchive(bad).read('2024-12'))
})
test('Live replies send a handle only for follow-ups and never forward it across dates', async()=>{
  const sent=[]
  const live=openAIArchive(archive,'test',async (url,opts)=>{
    assert.equal(url,'/api/ask/openai')
    sent.push(JSON.parse(opts.body))
    return Response.json({kind:'model',body:'测试',sources:['2024-03-16'],context:'session'})
  })
  const {context}=await live.ask('2024-12','第一问')
  await live.ask('2024-12','继续',context)
  const received=[]
  await askOthers(live,'2024-12','继续',r=>received.push(r.date))
  assert.deepEqual(sent,[
    {date:'2024-12',question:'第一问'},
    {date:'2024-12',question:'继续',parent:'session'},
    ...archive.dates.slice(1).map(date=>({date,question:'继续'}))
  ])
  assert.deepEqual(received.sort(),archive.dates.slice(1))
})
test('Reject unavailable, expired and misdated live answers without calling demo.ask', async()=>{
  for(const response of [
    new Response(null,{status:503}), new Response(null,{status:409}),
    Response.json({kind:'model',body:'测试',sources:['2026-06-25'],context:'session'})
  ]){
    const live=openAIArchive(archive,'test',async()=>response)
    await assert.rejects(live.ask('2024-12','研究什么？'))
  }
})
test('No match returns a retrieval status without inventing an AI reply or context',async()=>{
  const status={kind:'no_match',body:'没有相关记录',sources:[]}
  const live=openAIArchive(archive,'test',async()=>Response.json(status))
  assert.deepEqual(await live.ask('2024-12','你用示波器做了什么？'),status)
})
test('Only chat inputs are sent to the OpenAI gateway', async()=>{
  const live=openAIArchive(archive,'test',async(url,opts)=>{
    assert.equal(url,'/api/ask/openai')
    assert.deepEqual(opts.headers,{'Content-Type':'application/json'})
    assert.deepEqual(JSON.parse(opts.body),{date:'2024-12',question:'你好'})
    return Response.json({kind:'model',body:'你好',sources:[],context:'session'})
  })
  await live.ask('2024-12','你好')
})
test('Partial retry keeps successful answers and only asks for missing dates',async()=>{
  const requested=[]
  const cached={}
  const live={...archive,ask:async(date,q)=>{
    requested.push(date)
    if(date==='2026-06' && requested.length<=3) throw new Error('api_rate')
    return archive.ask(date,q)
  }}
  const ask=()=>askOthers(live,'2024-12','你最近在好奇什么？',r=>{cached[r.date]=r.reply},cached)
  await assert.rejects(ask(),/api_rate/)
  assert.deepEqual((await ask()).map(r=>r.date),archive.dates.slice(1))
  assert.deepEqual(requested,['2025-12','2026-06','2026-12','2026-06'])
})
