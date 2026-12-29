import test from 'node:test'
import assert from 'node:assert/strict'
import {datedPortrait,initialSelection,personal,personalError,selectedHints} from '../src/personal.ts'

const point = {date:'2024-03-01',clock:'12:00',question:'今天在看什么？'}
const signal = new AbortController().signal
const records = [
  {date:point.date,at:'09:00',text:'我在看画展',partial:false},
  {date:point.date,at:'10:00',text:'我在写笔记',partial:false}
]
const response = value=>({ok:true,json:async()=>value})

test('profile chat binds a dated snapshot and accepts speculative replies with no citations',async()=>{
  const request={...point,mode:'voice',portraitId:'chosen'}
  const note={area:'研究与项目',topic:'绘画',detail:'打算学习水彩',kind:'明确表达',date:point.date}
  const reply={kind:'model',mode:'voice',engine:'profile',scene:'权衡选择',retrieval:'hybrid',
    portraitId:'chosen',background:[note],examples:[],sources:[],evidence:[],context:'h',body:'我想先试试这个'}
  const ask=(changes={},req=request,action='profile')=>personal(req,signal,{action},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...req,action})
    return response({...reply,...changes})
  })
  assert.deepEqual(await ask(),reply)
  assert.deepEqual((await ask({background:[]})).background,[])
  for(const change of [{portraitId:'wrong'},{portraitId:undefined},{background:undefined},
    {background:Array(13).fill(note)},{background:[{...note,date:'2024-03-02'}]},
    {background:[{...note,detail:''}]},{background:[{...note,kind:'未知'}]},
    {background:[{...note,records:[0]}]},{engine:'dual'},{sources:[records[0]]}]){
    await assert.rejects(ask(change),/invalid_reply/)
  }
  await assert.rejects(ask({},{...point,mode:'voice'}),/bad_input/)
})

test('retired chat actions are rejected before a network request',async()=>{
  const request={...point,mode:'voice',portraitId:'chosen'}
  for (const action of ['rag','rag_preview','dual','dual_preview','answer','explore','compose','preview','send']){
    await assert.rejects(personal(request,signal,{action},async()=>assert.fail('unexpected request')),/bad_input/)
  }
  await assert.rejects(personal(request,signal,undefined,async()=>assert.fail('unexpected request')),/bad_input/)
})

test('review shows only portrait hints whose supporting selections remain checked',async()=>{
  const req={...point,mode:'voice',portraitId:'snapshot'}
  const base={mode:'voice',engine:'profile',retrieval:'lexical',scene:'回顾近况',portraitId:req.portraitId}
  const hint={area:'学习与知识',topic:'绘画',detail:'在看水彩画展',kind:'提问线索',date:point.date}
  const example={...records[0],text:'我更喜欢安静的地方',purpose:'说出取舍'}
  const background=[{...hint,records:[1],examples:[]},{...hint,records:[],examples:[0]}]
  const draft={...base,kind:'preview',preview:'check',records,background,examples:[example],
    required:false,style:null,contextTurns:0,expandedFrom:null,openIndices:[]}
  const preview=changes=>personal(req,signal,{action:'profile_preview'},async()=>response({...draft,...changes}))
  const plan=await preview({})
  assert.deepEqual(selectedHints(plan.background,[0,1],[]),background.slice(0,1))
  assert.deepEqual(selectedHints(plan.background,[0],[0]),background.slice(1))
  assert.deepEqual(selectedHints(plan.background,[],[]),[])
  await assert.rejects(preview({background:[{...background[0],examples:[1]}]}),/invalid_reply/)
  await assert.rejects(preview({background:[{...background[1],records:[-1]}]}),/invalid_reply/)
  const selection={action:'profile',preview:plan.preview,use:[1],useExamples:[]}
  const result=await personal(req,signal,selection,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...req,...selection})
    return response({...base,kind:'model',body:'我在写笔记',context:'ctx',sources:[records[1]],
      evidence:[records[1]],examples:[],background:[hint]})
  })
  assert.deepEqual(result.background,[hint])
})

test('profile chat keeps real expressions apart from factual evidence',async()=>{
  const request={...point,mode:'voice',portraitId:'chosen'}
  const sample={...records[0],text:'会不会是换了个角度🤔',purpose:'提出一种解释'}
  const base={mode:'voice',engine:'profile',portraitId:'chosen',scene:'遇到反常结果',background:[],retrieval:'hybrid'}
  const reply={...base,kind:'model',examples:[sample],sources:[records[0]],evidence:records,context:'next',body:'我在看画展'}
  const ask=(changes={},selection={action:'profile'})=>personal(request,signal,selection,async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...request,...selection})
    return response({...reply,...changes})
  })
  assert.deepEqual(await ask(),reply)
  for(const bad of [{sources:[sample]},{scene:''},{engine:'rag'},
    {examples:[{...sample,partial:true}]},{examples:[{...sample,at:'12:01'}]},
    {examples:[{...sample,text:records[1].text}]},{examples:[{...sample,text:'呀'.repeat(81)}]},
    {examples:[sample,sample]},{examples:[{...sample,purpose:undefined}]},
    {examples:Array.from({length:6},(_,i)=>({...sample,text:'样例'+i}))}]) {
    await assert.rejects(ask(bad),/invalid_reply/)
  }
  await assert.rejects(ask({},{action:'profile',useExamples:[0]}),/bad_input/)
  for(const useExamples of [[],[0]]){
    const selection={action:'profile',preview:'check',use:[0],useExamples}
    const examples=useExamples.map(()=>sample)
    const selected={evidence:records.slice(0,1),examples}
    assert.deepEqual((await ask(selected,selection)).examples,examples)
    await assert.rejects(ask({...selected,examples:examples.length?[]:[sample]},selection),/invalid_reply/)
    await assert.rejects(ask({...selected,evidence:records},selection),/invalid_reply/)
  }
})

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
  const request={...point,mode:'memory',portraitId:'current'}
  const statement={kind:'事实',text:'我在看画展',refs:[0]}
  const reply={kind:'model',mode:'memory',body:statement.text,context:'u',sources:[records[0]]}
  const send=s=>personal(request,signal,{preview:'checked',use:[0]},async()=>response({...reply,statements:[s]}))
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
  await personal({...point,mode:'voice',portraitId:snapshot.id},signal,{action:'profile_preview'},async(_,opts)=>{
    assert.deepEqual(JSON.parse(opts.body),{...point,mode:'voice',portraitId:'two',action:'profile_preview'})
    return response({kind:'preview',mode:'voice',engine:'profile',portraitId:'two',scene:'回顾近况',
      preview:'check',records,examples:[],background:[],style:null,required:false,contextTurns:0,
      retrieval:'lexical',expandedFrom:null,openIndices:[]})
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

test('strict recall reports missing evidence and rejects invalid dates',async()=>{
  const noMatch={kind:'no_match'}
  assert.deepEqual(await personal(point,signal,undefined,async()=>response(noMatch)),noMatch)
  const plan={kind:'preview',preview:'check',style:{},records}
  for(const invalid of [{records:[{...records[0],at:'12:01'}]}, {records:[]}, {required:false},
    {examples:records},{mode:'voice'},{engine:'rag'}]){
    await assert.rejects(personal(point,signal,undefined,async()=>response({...plan,...invalid})),/invalid_reply/)
  }
})

test('profile follow-up may include up to eight memories with the original subject',async()=>{
  const request={...point,mode:'voice',portraitId:'chosen',parent:'last',question:'能多说一些吗'}
  const expanded=Array.from({length:8},(_,i)=>({...records[0],text:'历史记忆'+i}))
  const plan={kind:'preview',mode:'voice',preview:'p',style:null,required:false,contextTurns:4,examples:[],
    engine:'profile',portraitId:'chosen',background:[],openIndices:[],scene:'回顾近况',
    expandedFrom:'当时的科研方向呢',records:expanded,retrieval:'hybrid'}
  const read=changes=>personal(request,signal,{action:'profile_preview'},async()=>response({...plan,...changes}))
  const v=await read({})
  assert.deepEqual(initialSelection(v,[expanded[0]]),[1,2,3,4,5,6,7])
  for(const invalid of [{records:expanded.concat(records)}, {records:[{...records[0],at:'12:01'}]},
      {contextTurns:5},{contextTurns:-1},{expandedFrom:11},{retrieval:'other'},{required:true}])
    await assert.rejects(read(invalid),/invalid_reply/)
})
