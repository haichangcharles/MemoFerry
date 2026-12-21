// Single-grant, in-memory reference provider. Runs on loopback with Node.js only.
import { createServer } from 'node:http'
import { createHash, randomUUID } from 'node:crypto'

const token = process.env.OPENCMA_TOKEN
if (!token || token.length < 24) throw Error('Set OPENCMA_TOKEN for this disposable server')
const [user_id = 'test', thread_id = 'design'] = process.argv.slice(2)
const binding = 'ocma-' + createHash('sha256').update(JSON.stringify([user_id, thread_id])).digest('hex').slice(0,32)
const provider = 'notebook'
const name = 'notebook/native'
const records = []
const operations = ['add','search','get_all']
const server = createServer(async (req,res) => {
  const reply = (code,data) => {
    res.writeHead(code, {'Content-Type':'application/json','Cache-Control':'no-store'})
    res.end(JSON.stringify(data))
  }
  if (req.headers.authorization !== 'Bearer '+token) return reply(401,{})
  if (req.method === 'GET' && req.url === '/v1/engines') {
    return reply(200,{api_version:1, binding, default:name, engines:{[name]:{mode:'native',provider,operations,metadata_filters:false}}})
  }
  if (req.method !== 'POST') return reply(404,{})
  if (req.headers['x-opencma-scope'] !== binding) return reply(403,{})
  const operation = new Map([['/v1/memories','add'],['/v1/search','search'],['/v1/list','get_all']]).get(req.url)
  if (!operation) return reply(404,{})
  req.setEncoding('utf8')
  let payload=''
  for await (const chunk of req) {
    payload+=chunk
    if (payload.length>100000) return reply(413,{})
  }
  let body
  try { body=JSON.parse(payload) } catch { return reply(400,{}) }
  if (body?.engine !== name || body.where != null || body.fallback?.length ||
      Object.keys(body).some(k=>!['engine','text','query','limit','where','fallback'].includes(k))) return reply(422,{})
  const routing = {api_version:1, id:randomUUID(),engine:name,requested:name,provider,operation}
  if (operation==='add') {
    if (typeof body.text !== 'string' || !body.text.trim()) return reply(422,{})
    const id=randomUUID()
    records.unshift({id,user_id,thread_id,memory:body.text})
    return reply(200,{results:[{id,event:'ADD'}],routing})
  }
  const q=operation==='get_all'?'':body.query
  if (typeof q!=='string' || !Number.isInteger(body.limit) || body.limit<1 || body.limit>128) return reply(422,{})
  const results=records.filter(r=>r.memory.toLowerCase().includes(q.toLowerCase())).slice(0,body.limit)
  reply(200,{results,routing})
})
server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port))
