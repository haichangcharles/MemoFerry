"""Real CLI executables with a deterministic, local-only model endpoint."""
import os, json, sys, subprocess, threading, pathlib, secrets, tempfile, argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from cma.studio import Studio
from cma import branches, links, continuity
parser=argparse.ArgumentParser()
parser.add_argument("--claude", required=True)
parser.add_argument("--codex")
args=parser.parse_args()
claude=str(pathlib.Path(args.claude).resolve())
codex=str(pathlib.Path(args.codex).resolve()) if args.codex else None
tmp=tempfile.TemporaryDirectory(prefix="memoferry-real-clients-", dir=os.environ.get("RUNNER_TEMP"))
root=pathlib.Path(tmp.name)
project=root/"project"
project.mkdir()
home=root/"home"
home.mkdir()
(home/".codex").mkdir()
(home/".claude").mkdir()
# Explicitly trust only our newly created disposable fixture project.
(home/".codex/config.toml").write_text("[projects."+json.dumps(str(project))+"]\ntrust_level = \"trusted\"\n")
# Never inherit account credentials or the user's agent configuration.
env={k:os.environ[k] for k in ("PATH","LANG","LC_ALL","TMPDIR","LD_LIBRARY_PATH") if k in os.environ}
env.update(HOME=str(home),CODEX_HOME=str(home/".codex"),CLAUDE_CONFIG_DIR=str(home/".claude"),DISABLE_TELEMETRY="1",DISABLE_NONESSENTIAL_TRAFFIC="1",CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",NO_PROXY="127.0.0.1,localhost",ANTHROPIC_API_KEY="local-fixture",LOCAL_PROBE_KEY="local-fixture")
subprocess.run(["git","init","-qb","main",str(project)],env=env,check=True)
python=sys.executable
calls=[]
current_reply=[""]
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"data":[]}')
 def do_POST(self):
  data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
  calls.append((self.path,data))
  if "count_tokens" in self.path:
   self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"input_tokens":100}');return
  anthropic="/messages" in self.path
  reply=current_reply[0]
  self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
  def event(kind,**fields):
   self.wfile.write(("event: "+kind+"\ndata: "+json.dumps({"type":kind,**fields})+"\n\n").encode())
  if anthropic:
   event("message_start",message=dict(id="msg_fixture",type="message",role="assistant",model=data.get("model","local-fixture"),content=[],stop_reason=None,stop_sequence=None,usage=dict(input_tokens=100,output_tokens=0)))
   event("content_block_start",index=0,content_block=dict(type="text",text=""))
   event("content_block_delta",index=0,delta=dict(type="text_delta",text=reply))
   event("content_block_stop",index=0)
   event("message_delta",delta=dict(stop_reason="end_turn",stop_sequence=None),usage=dict(output_tokens=5))
   event("message_stop")
  else:
   rid="resp_"+secrets.token_hex(5); mid="msg_"+secrets.token_hex(5)
   item=dict(id=mid,type="message",role="assistant",status="in_progress",content=[])
   response=dict(id=rid,object="response",status="in_progress",model=data.get("model","local-fixture"),output=[])
   event("response.created",response=response)
   event("response.output_item.added",output_index=0,item=item)
   event("response.content_part.added",item_id=mid,output_index=0,content_index=0,part=dict(type="output_text",text="",annotations=[]))
   event("response.output_text.delta",item_id=mid,output_index=0,content_index=0,delta=reply)
   event("response.output_text.done",item_id=mid,output_index=0,content_index=0,text=reply)
   part=dict(type="output_text",text=reply,annotations=[])
   event("response.content_part.done",item_id=mid,output_index=0,content_index=0,part=part)
   item={**item,"status":"completed","content":[part]}
   event("response.output_item.done",output_index=0,item=item)
   event("response.completed",response={**response,"status":"completed","output":[item],"usage":{"input_tokens":100,"output_tokens":5,"total_tokens":105,"input_tokens_details":{"cached_tokens":0},"output_tokens_details":{"reasoning_tokens":0}}})
server=ThreadingHTTPServer(("127.0.0.1",0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
base="http://127.0.0.1:"+str(server.server_port)
env["ANTHROPIC_BASE_URL"]=base
def launch(name,num):
 before=len(calls)
 current_reply[0]=f"{name.upper()}_COMPLETED_FIXTURE_{num}"
 if name=="claude":
  cmd=[claude,"-p","--model","claude-sonnet-4-6","--output-format","text","--tools","","--max-turns","1","Continue this project task."]
 else:
  opts={"model_provider":"local_probe","model_providers.local_probe.name":"Local probe","model_providers.local_probe.base_url":base+"/v1","model_providers.local_probe.wire_api":"responses","model_providers.local_probe.env_key":"LOCAL_PROBE_KEY","model":"gpt-5.4","model_providers.local_probe.supports_websockets":False,"approval_policy":"never","projects."+json.dumps(str(project))+".trust_level":"trusted"}
  cmd=[codex,"exec","--trust","--sandbox","read-only","--dangerously-bypass-hook-trust","--json"]
  for key,v in opts.items():cmd+=["-c",key+"="+json.dumps(v)]
  cmd+=["Continue this project task."]
 p=subprocess.run(cmd,env=env,cwd=project,capture_output=True,text=True,timeout=100)
 msgs=[d for path,d in calls[before:] if ("/messages" in path or "/responses" in path) and "count_tokens" not in path]
 if p.returncode:
  raise RuntimeError(f"{name} exited {p.returncode}: {p.stderr[-1200:]}")
 assert msgs, f"{name}: no local inference request"
 payload=json.dumps(msgs)
 assert "MEMOFERRY_FIXTURE_BLACK" in payload, f"{name}: grant not injected"
 assert "PRIVATE_FIXTURE_42" not in payload, f"{name}: private fact leaked"
 assert current_reply[0] in p.stdout, f"{name}: synthetic reply not delivered"
 print(f"{name} session {num}: actual CLI, authorized fact only, {len(msgs)} model requests",flush=True)
 return payload
for d in (project/".claude",project/".codex"): d.mkdir(exist_ok=True)
with Studio(root/"state-hosts3",project=project) as s:
 source="cma/local"
 for k,v in [("poster.color","MEMOFERRY_FIXTURE_BLACK"),("private","PRIVATE_FIXTURE_42")]:
  branches.edit(s,source,branches.inspect(s,source)["review_id"],k,v)
 for client in (("claude","codex") if codex else ("claude",)):
  opts=dict(client=client,source=source,keys=["poster.color"],hours=24)
  preview=links.preview(s,**opts);links.install(s,preview["review_id"],**opts)
  item=next(k for k,r in s._bindings.items() if r["client"]==client)
  a=continuity.enable(s,item);continuity.enable(s,item,a["review_id"])
 if codex:
  listed=subprocess.run([codex,"mcp","list"],cwd=project,env=env,capture_output=True,text=True,timeout=30)
  if listed.returncode:
   raise RuntimeError(f"Codex MCP list: {listed.stderr[-1200:]}")
  assert "enabled" in listed.stdout and any(r["link"] in listed.stdout for r in s._bindings.values() if r["client"]=="codex")
  print("Codex MCP registration visible in actual CLI",flush=True)
 previous=None
 for n,client in enumerate(("claude","codex","claude","codex") if codex else ("claude","claude"),1):
  payload=launch(client,n)
  if previous:
   assert previous in payload, f"{client}: previous host reply missing"
  previous=current_reply[0]
  print(f"Session {n}: continuity from previous session verified" if n>1 else "Initial context injected",flush=True)
server.shutdown()
tmp.cleanup()
