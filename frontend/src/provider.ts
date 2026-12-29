// Only non-secret labels and a per-server identifier cross the browser boundary.
const meta = (name:string) => typeof document==='undefined' ? undefined :
  document.querySelector<HTMLMetaElement>('meta[name="pastme-'+name+'"]')?.content

export const provider = meta('provider') || 'openai'
export const recipient = meta('provider-label') || 'OpenAI'
export const keyName = meta('key-name') || 'OPENAI_API_KEY'
export const keyFile = provider==='openai' ? 'private/openai.env' : 'private/providers.env'
const target = meta('target')

export function apiHeaders():Record<string,string> {
  const headers:Record<string,string> = {'Content-Type':'application/json'}
  if(target) headers['X-PastMe-Target'] = target
  return headers
}

export function modelLabel(model:string) {
  if(provider==='openai') {
    if(model==='gpt-6-luna') return 'GPT-6 Luna'
    if(model==='gpt-6-sol') return 'GPT-6 Sol'
  }
  return model
}
