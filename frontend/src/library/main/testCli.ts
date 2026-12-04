import { chmodSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { setBridgeLoader, setLauncher } from './connection'

/** Run fixture scripts through Node so tests behave the same on Windows and POSIX. */
export const installNodeLauncher = (): void => {
  setBridgeLoader(() => import('@nikhilvijayakumar/adhara-bridge'))
  setLauncher((p) => ({ command: process.execPath, args: [p, '--persistent'] }))
}

/**
 * A fixture CLI speaking the adhara persistent protocol. `body` runs for every action except system.hello with
 * `q` (the request), `ok(data)` and `err(code, message)` in scope; by default it echoes the action and payload.
 */
export const writeCli = (dir: string, name: string, body?: string): string => {
  const p = join(dir, name)
  const echo = `if(q.action==='meta.version')return ok({version:'1',apiVersion: 4});if(q.action==='meta.doctor')return ok({checks:[]});ok({argv:q.action.replace(/_/g,'-').split('.'),body:q.payload})`
  writeFileSync(p, `#!/usr/bin/env node
const rl=require('readline').createInterface({input:process.stdin});
rl.on('line',l=>{const q=JSON.parse(l);
const send=o=>console.log(JSON.stringify({kind:'response',protocol_version:'1.0',request_id:q.request_id,...o}));
const ok=data=>send({success:true,data,error:null});
const err=(code,message)=>send({success:false,data:null,error:{code,category:'internal',message,retryable:false}});
if(q.action==='system.hello')return ok({protocol_version:'1.0',supported_protocol_versions:['1.0'],framework_version:'1',name:'stub',version:'1'});
${body ?? echo}});
`)
  chmodSync(p, 0o755)
  return p
}
