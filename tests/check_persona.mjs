// Optional offline UI check. Pass a generated folder. Run only the repository template.
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {runInNewContext} from 'node:vm'
import assert from 'node:assert/strict'

const folder=process.argv[2]
if(!folder) throw Error('Provide the output directory for Phase 1')
const load=name=>readFileSync(join(folder,name),'utf8')
const program=html=>html.split('<script>')[1].split('</script>')[0]
const life=process.argv.includes('--life')
const template=life?'everyday.html':'persona.html'
const source=program(readFileSync(new URL('../dearme/'+template,import.meta.url),'utf8'))
const files=['index','2024-12','2025-12','2026-06','2026-12']
for(const file of files){
  const html=load(file+'.html')
  assert.ok(program(html)===source)
  const textContent=html.match(/<script [^>]*id="data"[^>]*>([\s\S]*?)<\/script>/)[1]
  const {profiles}=JSON.parse(textContent)
  assert.equal(profiles.length,file==='index'?4:1)
  const location={hash:''}, events={}
  const elements={data:{textContent}}
  const on=(k,fn)=>{events[k]=fn}
  const document={addEventListener:on,querySelector:()=>null,getElementById:id=>elements[id]??={}}
  const window={addEventListener:on,scrollTo(){}}
  const click=(group,value)=>events.click({target:{closest:()=>({dataset:{group,value}})}})
  runInNewContext(source,{document,location,window},{timeout:2000})
  if(life){
    const pick=(choice,index)=>events.click({target:{closest:()=>({dataset:{choice,index}})}})
    if(file==='index' && profiles.every(p=>p.reading)){
      for(const i of [0,1,2,3,-1]){
        pick('question',i)
        assert.equal(elements.cards.innerHTML.match(/class="card"/g).length,4)
        for(const {reading:r} of profiles){
          const text=i<0?r.cover.text:r.answers[i].text
          assert.ok(elements.cards.innerHTML.includes(text))
          if(i>=0)assert.ok(elements.cards.innerHTML.includes(r.answers[i].question))
        }
      }
      const names=[...new Set(profiles.flatMap(p=>p.reading.trails.map(t=>t.label)))]
      for(const [i,name] of names.entries()){
        pick('trail',i)
        for(const {reading:r} of profiles){
          const q=r.trails.find(t=>t.label===name)?.quote
          if(q)assert.ok(elements.thread.innerHTML.includes(q.text))
        }
      }
    }
    for(const p of profiles){
      location.hash='#'+p.cutoff
      events.hashchange()
      assert.ok(JSON.stringify(p)===JSON.stringify(JSON.parse(load(p.cutoff+'.json'))))
      const body=elements.main.innerHTML
      assert.ok(!body.includes('undefined'))
      if(p.reading){
        assert.ok(body.includes(p.reading.headline))
        for(const scene of p.reading.scenes){
          assert.ok(body.includes(scene.title))
          for(const q of scene.quotes)assert.ok(body.includes('#'+q.ref))
        }
        for(const a of p.reading.answers)assert.ok(body.includes(a.text))
        for(const other of profiles)if(other!==p)assert.ok(!body.includes(other.reading.headline))
      }
    }
    console.log(file,'OK')
    continue
  }
  if(file==='index'){
    assert.equal(elements.front.innerHTML.match(/class="card"/g).length,4)
    if(profiles.every(p=>p.reading)){
      click('mode','voice')
      assert.ok(profiles.every(p=>elements.front.innerHTML.includes(p.reading.imitation)))
      click('mode','original')
      assert.ok(!elements.front.innerHTML.includes(profiles[0].reading.imitation))
    }
    for(const v of ['short','tech','stage']){
      click('scope',v)
      assert.ok(elements.figures.innerHTML.includes('data-value="'+v+'" aria-pressed="true"'))
    }
  }
  for(const p of profiles){
    assert.ok(JSON.stringify(p)===JSON.stringify(JSON.parse(load(p.cutoff+'.json'))))
    location.hash='#'+p.cutoff
    events.hashchange()
    if(p.reading){
      assert.ok(elements.main.innerHTML.includes(p.reading.headline))
      const n=p.reading.blocks.flatMap(b=>b.quotes).length
      assert.equal(elements.main.innerHTML.match(/<blockquote>/g).length,n)
    }
    for(const v of ['cumulative','recent','stage']){
      click('scope',v)
      const label=p[v].n.toLocaleString('zh-CN')+' 条样本'
      assert.ok(elements.figures.innerHTML.includes(label))
    }
    assert.ok(!elements.main.innerHTML.includes('undefined'))
  }
  console.log(file, 'OK')
}
