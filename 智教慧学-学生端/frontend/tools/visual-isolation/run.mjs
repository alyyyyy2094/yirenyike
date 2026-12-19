import {spawn,execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {fileURLToPath,pathToFileURL} from 'node:url'

// 基于 microsoft/playwright v1.65.2 utils/docker/seccomp_profile.json，额外允许沙箱内 chroot，容器能力全部移除。
export function command(name) {
  return ['run','--rm','--pull=never','--name',name,'--network=none','--read-only',
    '--user=pwuser','--cap-drop=ALL','--security-opt=no-new-privileges','--init',
    '--security-opt=seccomp='+fileURLToPath(new URL('./chromium-seccomp.json',import.meta.url)),
    '--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777','--shm-size=256m',
    '--memory=1g','--memory-swap=1g','--cpus=1','--pids-limit=128',
    '--ulimit=nofile=1024:1024','--log-driver=none','-i','gui-visual-check:v1']
}

export async function validate(stream,timeoutMs=85000) {
  let bytes=0
  const chunks=[]
  for await(const chunk of stream){
    bytes+=chunk.length
    if(bytes>1048576) throw Error('input_limit')
    chunks.push(chunk)
  }
  const input=Buffer.concat(chunks)
  const data=JSON.parse(input.toString())
  if(typeof data?.html!=='string'||!Array.isArray(data.cases)||!data.cases.length) throw Error('input_invalid')
  const name='gui-check-'+randomUUID()
  const child=spawn('docker',command(name),{windowsHide:true,stdio:['pipe','pipe','ignore']})
  const output=[]
  let size=0, failure=''
  function stop(reason){
    if(failure)return
    failure=reason
    child.kill()
  }
  const timer=setTimeout(()=>stop('timeout'),Math.min(85000,timeoutMs))
  const code=await new Promise(resolve=>{
    child.once('error',()=>resolve(-1))
    child.once('close',resolve)
    child.stdin.on('error',()=>{})
    child.stdout.on('data',chunk=>{
      size+=chunk.length
      if(size>2097152)stop('output_limit')
      else output.push(chunk)
    })
    child.stdin.end(input)
  })
  clearTimeout(timer)
  if(failure){
    try{execFileSync('docker',['rm','-f',name],{timeout:5000,windowsHide:true,stdio:'ignore'})}catch{}
    throw Error(failure)
  }
  if(code!==0) throw Error(code===124?'timeout':'environment_unavailable')
  const result=JSON.parse(Buffer.concat(output).toString())
  if(!(Array.isArray(result)&&result.length)||result.failed){
    if(result?.failed!==true)throw Error('invalid_response')
  }
  return result
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{process.stdout.write(JSON.stringify(await validate(process.stdin)))}
  catch(error){
    const reason=error instanceof SyntaxError?'invalid_json':error.message
    process.stdout.write(JSON.stringify({failed:true,environment:true,reason}))
    process.exitCode=2
  }
}
