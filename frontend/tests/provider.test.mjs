import test from 'node:test'
import assert from 'node:assert/strict'

test('provider labels and restart checks never put credentials or a destination into chat requests',async t=>{
  const tags = {
    'provider':'qwen', 'provider-label':'通义千问', 'key-name':'DASHSCOPE_API_KEY', 'target':'server-instance'
  }
  globalThis.document={querySelector:selector=>{
    const tag=selector.match(/pastme-([a-z-]+)/)?.[1]
    return tag in tags ? {content:tags[tag]} : null
  }}
  t.after(()=>{delete globalThis.document})
  const {recipient,keyName,keyFile,modelLabel}=await import('../src/provider.ts')
  const {openAIArchive,failureText}=await import('../src/archive.ts')
  const {personal,datedPortrait}=await import('../src/personal.ts')
  assert.equal(recipient,'通义千问')
  assert.equal(keyName,'DASHSCOPE_API_KEY')
  assert.equal(keyFile,'private/providers.env')
  assert.equal(modelLabel('qwen-plus'),'qwen-plus')
  assert.match(failureText(new Error('api_auth')),/通义千问/)
  assert.match(failureText(new Error('provider_changed')),/刷新/)
  const requests=[]
  const post=async(url,options)=>{
    requests.push(url)
    assert.deepEqual(options.headers,{'Content-Type':'application/json','X-PastMe-Target':'server-instance'})
    assert.doesNotMatch(options.body,/API_KEY|provider|base_url|model|Authorization/)
    return Response.json({error:'provider_changed'},{status:409})
  }
  const demo=openAIArchive({read:()=>({items:[]})},'qwen-plus',post)
  const point={date:'2025-06-10',clock:null}
  const signal=new AbortController().signal
  await assert.rejects(demo.ask('2025-06','最近在忙什么？'),/provider_changed/)
  await assert.rejects(datedPortrait(point,{action:'portrait'},signal,post),/provider_changed/)
  await assert.rejects(personal({...point,question:'最近呢？'},signal,undefined,post),/provider_changed/)
  assert.deepEqual(requests,['/api/ask','/api/personal','/api/personal'])
})
