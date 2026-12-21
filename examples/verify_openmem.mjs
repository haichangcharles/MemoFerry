// Exercise the unmodified OpenMem orchestration layer. Only network I/O is simulated.
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const [repo, op] = process.argv.slice(2);
const { memoryExport, memoryImport, parsePmm } = await import(
  pathToFileURL(resolve(repo, "cli/mcp/portability.mjs")).href
);
const ctx = { provider: "hindsight", hindsightUrl: "http://fixture.invalid" };
const rows = Array.from({length:501}, (_, i) => ({id:String(i), text:"Cedar note " + i}));
async function source(total, format) {
  return memoryExport(ctx, {format,bank:"alpha"}, async (url) => {
    const u = new URL(url);
    if (u.pathname.endsWith("/banks")) return Response.json({banks:[{bank_id:"alpha"}]});
    assert(u.pathname.endsWith("/memories/list"));
    const start = Number(u.searchParams.get("offset"));
    const end = start + Number(u.searchParams.get("limit"));
    return Response.json({items:rows.slice(start,end), ...(total?{total:rows.length}:{})});
  });
}
if (op === "export") {
  process.stdout.write(await source(true, "jsonl"));
} else if (op === "import") {
  const raw = readFileSync(0, "utf-8");
  const {pmm} = parsePmm(raw);
  const added = [];
  const report = await memoryImport(ctx,raw,{},async()=>{throw Error("unexpected fetch")},async(_,name,args)=>{
    assert.equal(name, "memory_add");
    assert.equal(args.bank,"destination");
    added.push(args.content);
    return {};
  });
  assert.deepEqual(added.sort(),rows.map(x=>x.text).sort());
  console.log(JSON.stringify({source:pmm.source_provider,imported:report.imported_count}));
} else if (op === "probe") {
  const counts = [];
  for (const total of [true,false]) counts.push((await source(total,"json")).records.length);
  const record = {id:"one",content:"same",scope_key:"alpha"};
  const raw = JSON.stringify({pmm_version:1,scope:{bank:"alpha"},source_provider:"opencma",records:[record,record]});
  const calls = {};
  for(const provider of ["mem0","hindsight","cognee"]){
    calls[provider]=0;
    await memoryImport({provider,mem0:{baseUrl:"http://fixture.invalid"}},raw,{merge_strategy:"skip_duplicates"},
     async()=>Response.json([]),async()=>{calls[provider]++; return {}});
  }
  console.log(JSON.stringify({with_total:counts[0],without_total:counts[1],add_calls:calls}));
} else throw Error("Use probe, export or import");
