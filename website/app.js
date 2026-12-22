'use strict'
const $ = id => document.getElementById(id)
const repo = 'https://github.com/haichangcharles/MemoFerry'
const clone = 'git clone '+repo+'.git MemoFerry\ncd MemoFerry\n'
const modes = {
  sdk: {
    commands: 'python3 -m venv .venv\nsource .venv/bin/activate\npip install memoferry\nmemoferry --version',
    help: ['The local SDK needs Python 3.10+ and SQLite. Install from PyPI without a model or API key.', '本地 SDK 需要 Python 3.10+ 和 SQLite。通过 PyPI 安装，无需模型或 API 密钥。'],
    label: ['Python reference', 'Python 接口文档'], path:'docs/sdk.md'
  },
  studio: {
    commands: 'pip install memoferry\ncd /path/to/your/project\nmemoferry studio',
    help: ['Launch Studio in your project. Save a fact, then connect a coding agent. No model key is needed for the local workspace.', '在项目目录启动工作台，保存事实并连接编程客户端。本地工作区无需模型密钥。'],
    label: ['Studio guide', '工作台指南'], path:'docs/studio.md'
  }
}
let cn = new URLSearchParams(location.search).get('lang')==='zh'
let active='sdk', timer
const translated=[...document.querySelectorAll('[data-cn]')]
for(const el of translated) el.dataset.en=el.textContent
function setup(key){
 active=key
 const choice=modes[key], n=Number(cn)
 for(const name of Object.keys(modes)) $(name).setAttribute('aria-pressed',String(key===name))
 $('commands').textContent=choice.commands
 $('setup').textContent=choice.help[n]
 $('guide').textContent=choice.label[n]
 $('guide').href=repo+'/blob/main/'+choice.path
 reset()
}
function reset(){
 clearTimeout(timer)
 $('copy').querySelector('span').textContent=cn?'复制':'Copy'
}
function language(){
 document.documentElement.lang=cn?'zh-CN':'en'
 $('language').textContent=cn?'English':'中文'
 $('language').lang=cn?'en':'zh-CN'
 document.querySelector('h1').innerHTML=cn?'Git 式 Agent<br>上下文运行时':'Git-style Agent<br>Context Runtime'
 document.querySelector('h1').lang=cn?'zh-CN':'en'
 document.title=cn?'MemoFerry · Git 式 Agent 上下文运行时':'MemoFerry · Git-style Agent Context Runtime'
 for(const el of translated) el.textContent=el.dataset[cn?'cn':'en']
 setup(active)
}
$('language').onclick=()=>{
 cn=!cn
 language()
 const u=new URL(location.href)
 if(cn)u.searchParams.set('lang','zh')
 else u.searchParams.delete('lang')
 history.replaceState(null,'',u)
}
for(const name of Object.keys(modes))$(name).onclick=()=>setup(name)
$('copy').onclick=async()=>{
 const value=$('commands').textContent
 try{
  await navigator.clipboard.writeText(value)
  if(value!==$('commands').textContent)return
  $('copy').querySelector('span').textContent=cn?'已复制':'Copied'
 }catch{
  const selection=window.getSelection()
  selection.selectAllChildren($('commands'))
  $('copy').querySelector('span').textContent=cn?'请手动复制':'Copy selected'
 }
 clearTimeout(timer);timer=setTimeout(reset,2300)
}
for(const name of ['current','original'])$(name).onclick=()=>{
 const current=name==='current'
 $('current').setAttribute('aria-pressed',String(current))
 $('original').setAttribute('aria-pressed',String(!current))
 $('revision').textContent='"'+name+'"'
 $('answer').textContent='Use '+(current?'black':'red')+' for the poster.'
}
language()
