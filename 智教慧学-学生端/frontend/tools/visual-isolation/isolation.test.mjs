import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {Readable} from 'node:stream'
import {fileURLToPath} from 'node:url'
import {command,validate} from './run.mjs'

function docker(args){
  return execFileSync('docker',args,{windowsHide:true,timeout:15000,encoding:'utf8'}).trim()
}

test('受限进程只有回环网卡，不能写根目录或接触业务凭据',()=>{
  const args=command('gui-check-'+randomUUID())
  args.splice(-1,0,'--entrypoint=node')
  const probe=`
    const assert=require('node:assert/strict')
    assert.ok(process.getuid()>0)
    assert.deepEqual(Object.keys(require('node:os').networkInterfaces()),['lo'])
    assert.throws(()=>require('node:fs').writeFileSync('/check/probe','x'))
    for(const key of ['DATABASE_URL','AI_SERVICE_TOKEN','SERVICE_TOKEN','DEEPSEEK_API_KEY'])
      assert.equal(process.env[key],undefined)
    const socket=require('node:net').connect(443,'192.0.2.1')
    socket.on('connect',()=>process.exit(1))
    socket.on('error',err=>{assert.equal(err.code,'ENETUNREACH');console.log('ok')})
  `
  assert.equal(docker([...args,'-e',probe]),'ok')
})

test('隔离镜像构建清单包含 W14 诊断模块',()=>{
  const dockerfile=readFileSync(fileURLToPath(new URL('./Dockerfile',import.meta.url)),'utf8')
  const ignore=readFileSync(fileURLToPath(new URL('./Dockerfile.dockerignore',import.meta.url)),'utf8')
  assert.match(dockerfile,/visual-action-diagnostics\.mjs/)
  assert.match(ignore,/^!tools\/visual-action-diagnostics\.mjs$/m)
})

test('隔离镜像真实浏览器失败产出 W14 结构化诊断且保留原结果',async()=>{
  const html='<div><button id="go" disabled>禁用</button><output id="out">就绪</output></div>'+
    '<script>LearningUI.stateChanged({ready:false})</script>'
  const input={html,cases:[{name:'禁用控件',steps:[
    {action:'click',selector:'#go',value:''}
  ],expected:{}}]}
  const result=await validate(Readable.from([Buffer.from(JSON.stringify(input))]),15000)
  assert.ok(Array.isArray(result)&&result.length===4)
  for(const row of result){
    assert.equal(row.ok,false)
    assert.equal(row.diagnostic.schema,'visual_browser_diagnostic.v1')
    assert.equal(row.diagnostic.code,'control_disabled')
    assert.equal(row.diagnostic.stage,'action')
    assert.equal(row.diagnostic.step_index,1)
    assert.equal(row.diagnostic.first_divergence,true)
    assert.ok(Array.isArray(row.diagnostics)&&row.diagnostics.length>=1)
    assert.ok(!('html' in row))
  }
})

test('受控延时任务超限后回收本次容器',async()=>{
  const input=Buffer.from(JSON.stringify({html:'<div>测试</div>',cases:Array(20).fill({name:'静态',steps:[],expected:{}})}))
  const list=()=>docker(['ps','-a','--filter','name=gui-check-','--format','{{.Names}}']).split('\n')
  const before=new Set(list())
  const result=validate(Readable.from([input]),3500)
  const rejected=assert.rejects(result,/timeout/)
  await new Promise(resolve=>setTimeout(resolve,1800))
  const running=list().filter(name=>name&&!before.has(name))
  await rejected
  assert.ok(running.length>0)
  assert.ok(running.every(name=>!list().includes(name)))
})

test('独立参考计算隔离每个输入，死循环和环境访问均不给出结果',async()=>{
  const run=program=>validate(Readable.from([Buffer.from(JSON.stringify({
    program,inputs:[[4,3,2],[1,2,3]]
  }))]),12000,true)
  const result=await run('xs=>({sum:xs.reduce((a,b)=>a+b,0), count:globalThis.n=(globalThis.n||0)+1})')
  assert.deepEqual(result,[{sum:9,count:1},{sum:6,count:1}])
  for(const source of ['()=>{while(true){}}','()=>process.env']){
    assert.equal((await run(source)).reason,'reference_invalid')
  }
})
