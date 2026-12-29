import test from 'node:test'
import assert from 'node:assert/strict'
import {datedPortrait,initialSelection,personal,personalError} from '../src/personal.ts'

const point = {date:'2024-03-01',clock:'12:00',question:'今天在看什么？'}
const signal = new AbortController().signal
const records = [
  {date:point.date,at:'09:00',text:'我在看画展',partial:false},
  {date:point.date,at:'10:00',text:'我在写笔记',partial:false}
]
const response = value=>({ok:true,json:async()=>value})

test('dated episodes and decision exceptions respect chronology and selection',async()=>{
  const episode={topic:'画展笔记',steps:[{ref:0,stage:'记录'},{ref:1,stage:'疑问'}],open:1}
  const decision={dimension:'决策方式',when:'观展时',criterion:'会记笔记',refs:[0,1],counter:[]}
  const view={kind:'portrait',id:'complete',generated:true,days:1,total:2,records,use:[0,1],
    groups:['兴趣与日常','兴趣与日常'],events:[episode],choices:[decision],
    notes:[{area:'兴趣与日常',topic:'画展',detail:'看展',kind:'明确表达',refs:[0]}]}
  const read=changes=>datedPortrait(point,{action:'portrait'},signal,async()=>response({...view,...changes}))
  assert.deepEqual(await read({}),view)
  for(const invalid of [{use:[0]},{events:[{...episode,open:0}]},
    {events:[{...episode,steps:[...episode.steps].reverse()}]},
    {choices:[{...decision,counter:[1]}]},{choices:[{...decision,refs:[1]}]},
    {choices:[{...decision,refs:[1,2]}]}]) await assert.rejects(read(invalid),/invalid_reply/)
})

test('statement citations must reproduce the reply and point into its own evidence',async()=>{
  const request={...point,mode:'voice',portraitId:'current'}
  const statement={kind:'事实',text:'我在看画展',refs:[0]}
  const reply={kind:'model',mode:'voice',body:statement.text,context:'u',sources:[records[0]],
    evidence:[records[0]],profile:[{kind:'明确表达',topic:'画展',detail:'看展',relevant:true,sources:[records[0]]}],
    exploration:{rounds:[[{query:'画展',days:3,nearby:false}]],limits:[4],added:0}}
  const send=s=>personal(request,signal,{action:'answer'},async()=>response({...reply,statements:[s]}))
  assert.equal((await send(statement)).body,statement.text)
  for(const change of [{refs:[]},{refs:[1]},{refs:[true]},{kind:'随便猜的'},{text:'已结束'}])
    await assert.rejects(send({...statement,...change}),/invalid_reply/)
})

test('large dated portraits accept the last reference and reject out-of-budget data',async()=>{
  const selected=Array.from({length:384},(_,i)=>({...records[0],text:'画展笔记'+i}))
  const full={kind:'portrait',id:'new',total:3000,days:100,generated:true,records:selected,
    use:selected.map((_,i)=>i),groups:selected.map(()=>'兴趣与日常'),
    notes:Array.from({length:32},(_,i)=>({area:'兴趣与日常',topic:'画展',detail:'画展笔记'+i,kind:'明确表达',refs:[383-i]}))}
  const call=data=>datedPortrait(point,{action:'portrait'},signal,async()=>response(data))
  const portrait=await call(full)
  assert.equal(portrait.notes[0].refs[0],383)
  await assert.rejects(call({...full,notes:[...full.notes,full.notes[0]]}),/invalid_reply/)
  await assert.rejects(call({...full,records:[...selected,records[0]],groups:[...full.groups,'兴趣与日常']}),/invalid_reply/)
})

test('one send accepts a complete automatic answer including additional evidence, never a preview',async()=>{
  const request={...point,mode:'voice',parent:'earlier',portraitId:'snapshot'}
  const rounds=[[{query:'画展',days:30,nearby:false}],[{query:'笔记',days:7,nearby:true}]]
  const answer={kind:'model',mode:'voice',context:'next',body:'我在看画展',sources:[records[0]],style:null,
    exploration:{rounds,limits:[4,2],added:1},evidence:records,
    profile:[{topic:'爱好',kind:'明确表达',detail:'我在看画展',sources:[records[0]],relevant:true}]}
  let calls=0
  const ask=data=>personal(request,signal,{action:'answer'},async(_,opts)=>{
    calls++
    assert.deepEqual(JSON.parse(opts.body),{...request,action:'answer'})
    return response(data)
  })
  assert.deepEqual(await ask(answer),answer)
  assert.equal(calls,1)
  for(const bad of [{...answer,kind:'preview',records,preview:'not-a-letter',required:true},
    {...answer,evidence:undefined},{...answer,evidence:Array(12).fill(records[0])},
    {...answer,evidence:[records[0],{...records[1],at:'12:01'}]},
    {...answer,sources:[records[1]]},{...answer,profile:[]},{...answer,sources:[]}]){
    await assert.rejects(ask(bad),/invalid_reply/)
  }
  await assert.rejects(personal({...point,mode:'voice'},signal,{action:'answer'}),/bad_input/)
})

test('automatic evidence respects the model limits for this question and both hard ceilings',async()=>{
  const request={...point,mode:'voice',portraitId:'snapshot'}
  const rounds=[[{query:'画展',days:30,nearby:false}],[{query:'笔记',days:7,nearby:true}]]
  const evidence=[records[0],...Array.from({length:64},(_,i)=>({...records[1],text:'画展笔记 '+i}))]
  const ask=(initial,added,limits)=>personal(request,signal,{action:'answer'},async()=>response({
    kind:'model',mode:'voice',context:'next',body:'我在看画展',sources:[records[0]],style:null,
    profile:[{topic:'爱好',kind:'明确表达',detail:'我在看画展',sources:[records[0]],relevant:true}],
    evidence:evidence.slice(0,initial+added),exploration:{rounds:added?rounds:rounds.slice(0,1),limits,added}
  }))
  for(const values of [[1,0,[1]],[4,0,[7]],[30,3,[36,5]],[48,0,[48]],[48,16,[48,16]]]){
    assert.equal((await ask(...values)).evidence.length,values[0]+values[1])
  }
  for(const values of [[1,0,[]],[1,0,[true]],[1,0,[1.5]],[2,0,[1]],[2,0,[2,1]],[1,0,[49]],
    [1,2,[1,1]],[1,1,[1,17]],[1,1,[1]],[49,16,[48,16]],[48,17,[48,16]]]){
    await assert.rejects(ask(...values),/invalid_reply/)
  }
})

test('only explicitly conversational follow-ups may omit automatic search results',async()=>{
  const request={...point,mode:'voice',question:'哈哈，加油！',parent:'previous',portraitId:'snapshot'}
  const reply={kind:'model',mode:'voice',body:'好呀',context:'next',sources:[],dialogueOnly:true}
  const send=(data,req=request,action='answer')=>personal(req,signal,{action},async()=>response(data))
  assert.deepEqual(await send(reply),reply)
  for(const bad of [{...reply,dialogueOnly:undefined},{...reply,dialogueOnly:'yes'},{...reply,sources:records},
    {...reply,profile:[]},{...reply,evidence:records},{...reply,exploration:{}},{...reply,excerptsOnly:true},
    {...reply,context:''},{...reply,body:' '}]) {
    await assert.rejects(send(bad),/invalid_reply/)
  }
  await assert.rejects(send(reply,{...request,parent:undefined}),/invalid_reply/)
  await assert.rejects(send(reply,request,'explore'),/invalid_reply/)
})

test('dated portraits are prepared before questions and reused by opaque version only',async()=>{
  const note={area:'兴趣与日常',topic:'画展',detail:'在看画展',kind:'本机归类',refs:[0,1]}
  const local={kind:'portrait',id:'one',total:2,days:1,generated:false,records,use:[0,1],
    groups:['兴趣与日常','兴趣与日常'],notes:[note]}
  const draft=await datedPortrait(point,{action:'portrait'},signal,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{date:point.date,clock:point.clock,action:'portrait'})
    return response(local)
  })
  const build={action:'build_portrait',portraitId:draft.id,use:[0]}
  const generated={...local,generated:true,id:'two',use:[0],notes:[{...note,kind:'明确表达',refs:[0]}]}
  const snapshot=await datedPortrait(point,build,signal,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{date:point.date,clock:point.clock,...build})
    return response(generated)
  })
  await personal({...point,mode:'voice',portraitId:snapshot.id},signal,{action:'explore'},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...point,mode:'voice',portraitId:'two',action:'explore'})
    return response({kind:'no_match'})
  })
  for(const invalid of [local,{...generated,notes:[]},{...generated,notes:[{...note,kind:'明确表达',refs:[1]}]},
    {...generated,records:[{...records[0],at:'12:01'},records[1]]},{...generated,use:[0,0]}])
    await assert.rejects(datedPortrait(point,build,signal,async()=>response(invalid)),/invalid_reply/)
})

test('preview is local and sends no prior quotes or answers',async()=>{
  const result = await personal({...point,parent:'opaque'},signal,undefined,async(path,opts)=>{
    assert.equal(path,'/api/personal')
    assert.equal(opts.cache,'no-store')
    assert.equal(opts.mode,'same-origin')
    assert.equal(opts.signal,signal)
    assert.deepEqual(JSON.parse(opts.body),{...point,action:'preview',parent:'opaque'})
    return response({kind:'preview',preview:'shortlist',style:{},records})
  })
  assert.deepEqual(result.records,records)
  assert.deepEqual(initialSelection(result),[0,1])
})
test('examples are separate from memory and start unchecked even on a follow-up',async()=>{
  const examples=records.map(r=>({...r,purpose:'语气 · 看法'}))
  const request={...point,mode:'voice',parent:'turn4',offerExamples:true}
  const plan={kind:'preview',mode:'voice',preview:'p',style:{},records:[],examples,contextTurns:4}
  const v=await personal(request,signal,undefined,async()=>response(plan))
  assert.deepEqual(initialSelection(v),[])
  assert.equal(v.contextTurns,4)
  const sent=await personal(request,signal,{preview:'p',use:[],useExamples:[1]},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...request,action:'send',preview:'p',use:[],useExamples:[1]})
    return response({kind:'model',mode:'voice',context:'turn5',body:'好啊',sources:[]})
  })
  assert.deepEqual(sent.sources,[])
  for (const invalid of [{...plan,contextTurns:5},{...plan,openIndices:[0]},
                         {...plan,examples:[{...examples[0],text:'x'.repeat(81)}]}]){
    await assert.rejects(personal(request,signal,undefined,async()=>response(invalid)),/invalid_reply/)
  }
  await assert.rejects(personal({...request,offerExamples:false},signal,undefined,async()=>response(plan)),/invalid_reply/)
})
test('send uses only chosen positions and the matching preview',async()=>{
  const answer = await personal(point,signal,{preview:'shortlist',use:[1]},async(path,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...point,action:'send',preview:'shortlist',use:[1]})
    return response({kind:'model',body:'在写笔记。',context:'next',sources:[records[1]]})
  })
  assert.equal(answer.context,'next')
  assert.deepEqual(answer.sources,[records[1]])
})
test('a missing citation never renders as a successful reply',async()=>{
  await assert.rejects(personal(point,signal,{preview:'p',use:[0]},async()=>
    response({kind:'model',context:'next',body:'我想不起来。',sources:[]})),/invalid_reply/)
  assert.match(personalError(new Error('stale_preview')), /预览/)
  assert.match(personalError(new Error('sensitive_input')), /个人信息/)
})
test('voice can still answer hypothetical questions without quotes',async()=>{
  const request = {...point,mode:'voice'}
  const draft = await personal(request,signal,undefined,async(path,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...request,action:'preview'})
    return response({kind:'preview',mode:'voice',preview:'style',records:[],style:{sample:20}})
  })
  assert.equal(draft.style.sample,20)
  const answer = await personal(request,signal,{preview:draft.preview,use:[]},async(path,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...request,action:'send',preview:'style',use:[]})
    return response({kind:'model',mode:'voice',context:'next',body:'去海边',sources:[]})
  })
  assert.equal(answer.mode,'voice')
  assert.deepEqual(answer.sources,[])
  for(const mode of ['voice','memory']) {
    await assert.rejects(personal(request,signal,{preview:'style',use:[]},async()=>
      response({kind:'model',mode,context:'next',body:'回复',sources:records})),/invalid_reply/)
  }
})
test('a lack of evidence is surfaced before generation',async()=>{
  for(const kind of ['insufficient_style','no_match']){
    const result = await personal({...point,mode:'voice'},signal,undefined,async()=>response({kind}))
    assert.equal(result.kind,kind)
  }
})
test('chat includes ranked memories by default and keeps omissions when showing style samples',async()=>{
  const request={...point,mode:'voice',offerExamples:true}
  const examples=[{...records[0],text:'我觉得还是选这个吧',purpose:'取舍依据'}]
  const plan={kind:'preview',mode:'voice',preview:'p',style:{sample:9},required:true,records,examples}
  const v=await personal(request,signal,undefined,async()=>response(plan))
  assert.deepEqual(initialSelection(v),[0,1])
  assert.deepEqual(initialSelection(v,[{...records[0]}]),[1])
  const selection={preview:'p',use:[1],useExamples:[0]}
  const result=await personal(request,signal,selection,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...request,action:'send',...selection})
    return response({kind:'model',mode:'voice',context:'next',body:'写笔记',sources:[records[1]]})
  })
  assert.deepEqual(result.sources,[records[1]])
  for (const sources of [[],records]){
    await assert.rejects(personal(request,signal,selection,async()=>
      response({kind:'model',mode:'voice',context:'next',body:'写笔记',sources})),/invalid_reply/)
  }
})
test('a sparse archive may answer from actual memories without a style profile',async()=>{
  const request={...point,mode:'voice'}
  const plan={kind:'preview',mode:'voice',preview:'p',style:null,required:true,records}
  const v=await personal(request,signal,undefined,async()=>response(plan))
  assert.equal(v.required,true)
  for(const invalid of [{...plan,records:[]},{...plan,required:false},{...plan,records:[{}]}]){
    await assert.rejects(personal(request,signal,undefined,async()=>response(invalid)),/invalid_reply/)
  }
})
test('an expanded follow-up may include eight memories and an identified subject',async()=>{
  const request={...point,mode:'voice',parent:'last',question:'能多说一些吗'}
  const expanded=Array.from({length:8},(_,i)=>({...records[0],text:'历史记忆'+i}))
  const plan={kind:'preview',mode:'voice',preview:'p',style:{},required:true,contextTurns:1,
    expandedFrom:'当时的科研方向呢',records:expanded,retrieval:'hybrid'}
  const v=await personal(request,signal,undefined,async()=>response(plan))
  assert.equal(v.retrieval,'hybrid')
  assert.equal(v.expandedFrom,plan.expandedFrom)
  assert.equal(initialSelection(v).length,8)
  for (const invalid of [{...plan,retrieval:'online'},{...plan,records:[...expanded,records[1]]}]){
    await assert.rejects(personal(request,signal,undefined,async()=>response(invalid)),/invalid_reply/)
  }
  const reply={kind:'model',context:'new',mode:'voice',body:'只展示原话',sources:[records[1]],excerptsOnly:true}
  const r=await personal(request,signal,{preview:'p',use:[1]},async()=>response(reply))
  assert.equal(r.excerptsOnly,true)
  await assert.rejects(personal(request,signal,{preview:'p',use:[]},async()=>
    response({...reply,sources:[]})),/invalid_reply/)
})

test('model exploration sends a question, pauses for fresh evidence and checks the portrait',async()=>{
  const req={...point,mode:'voice'}
  const probes=[{query:'画展',days:7,nearby:false}]
  const draft={kind:'preview',mode:'voice',style:null,required:true,records,preview:'first',
    exploration:{rounds:[probes],limits:[3],added:0}}
  const first=await personal(req,signal,{action:'explore'},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...req,action:'explore'})
    return response(draft)
  })
  const more={...draft,preview:'second',records:[{...records[0],text:'新线索'},records[0]],
    exploration:{rounds:[probes,[{query:'画册',days:7,nearby:true}]],limits:[3,2],added:1}}
  const next=await personal(req,signal,{action:'compose',use:[0],preview:first.preview},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...req,action:'compose',preview:'first',use:[0]})
    return response(more)
  })
  assert.equal(next.exploration.added,1)
  const compose={action:'compose',use:[1],preview:next.preview}
  const answer={kind:'model',mode:'voice',context:'answer',body:'我在看画展',sources:[records[0]],
    exploration:more.exploration,
    profile:[{topic:'爱好',kind:'明确表达',detail:'我在看画展',sources:[records[0]],relevant:true}]}
  const final=await personal(req,signal,compose,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...req,...compose})
    return response(answer)
  })
  assert.deepEqual(final.profile[0].sources,answer.sources)
  for (const bad of [{...answer,profile:[]},{...answer,profile:[{...answer.profile[0],sources:[]}]},
    {...answer,profile:[{...answer.profile[0],relevant:false}]},{...answer,sources:[]},
    {...more,exploration:{rounds:[probes,probes,probes],added:1}},draft]){
    await assert.rejects(personal(req,signal,compose,async()=>response(bad)),/invalid_reply/)
  }
  await assert.rejects(personal(point,signal,{action:'explore'},async()=>response(draft)),/bad_input/)
  await assert.rejects(personal(req,signal,undefined,async()=>response(draft)),/invalid_reply/)
})
