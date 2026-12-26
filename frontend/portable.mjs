// Package the built, synthetic-only preview for local use without a server.
import { readFile, writeFile } from 'node:fs/promises'
const read = file => readFile('dist/' + file, 'utf8')
let html = await read('index.html')
const js = html.match(/<script [^>]*src="\/?([^"]+\.js)"[^>]*><\/script>/)[1]
const css = html.match(/<link [^>]*href="\/?([^"]+\.css)"[^>]*>/)[1]
const art = (await readFile('dist/seasons.png')).toString('base64')
const sheet = (await read(css)).replaceAll('/seasons.png', 'data:image/png;base64,' + art)
const code = (await read(js)).replace(/<\/script/gi, '<\\/script')
const licenses = await Promise.all(['react','react-dom','scheduler','lucide-react'].map(async pkg =>
  pkg+'\n'+await readFile('node_modules/'+pkg+'/LICENSE','utf8')
))
const notices = licenses.join('\n\n')
await writeFile('dist/NOTICE.txt',notices)
html = html.replace('</head>', ()=>'<!--\n'+notices+'\n-->\n</head>')
html = html.replace(/<link [^>]*href="[^"]+\.css"[^>]*>/, () => '<style>'+sheet+'</style>')
  .replace(/<script [^>]*src="[^"]+\.js"[^>]*><\/script>/, () => '<script type="module">'+code+'</script>')
if (!sheet.includes(art) || html.includes('src="/assets/')) throw Error('Unexpected build layout')
await writeFile('dist/PastMe.html', html)
