#Requires -Version 5.1
<#
.SYNOPSIS
  从当前检出目录启动一人一课本地开发栈，并拒绝旧 worktree / 端口冲突 / 令牌不一致。

.DESCRIPTION
  默认启动中间件（PostgreSQL/Redis/BGE）、AI、backend 和 frontend。脚本以自身
  位置定位项目根目录，不依赖调用者当前目录；检测到当前目录是 git 链接
  worktree 时默认拒绝，避免从旧工作树拉起使用旧路径的容器或旧 .env。

  启动前检查：
  - .env 是否存在，AI_SERVICE_TOKEN / SERVICE_TOKEN 是否一致且足够长；
  - PostgreSQL/Redis/BGE 端口是否被非 Docker 进程占用；
  - 已有容器是否由另一个 worktree 的 compose 创建（-ForceRecreate 可重建）；
  - backend/AI/frontend 端口是否已被占用，已占用则跳过对应进程。

.PARAMETER Services
  all（默认）/ middleware / backend / ai / frontend / agent 的任意组合。
  agent 不包含在 all 中，需要外部解释器与 planning.env，必须显式指定。

.PARAMETER Preflight
  只检查不启动，返回非零退出码表示有问题。

.PARAMETER ForceRecreate
  删除由其他 worktree 创建的已知容器后重新拉起中间件；不删除数据卷。

.PARAMETER AllowWorktree
  允许在 git 链接 worktree 中运行；仅用于隔离验收，不建议日常使用。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/start-dev.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/start-dev.ps1 -Preflight

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/start-dev.ps1 -Services backend,frontend
#>
[CmdletBinding()]
param(
    [string[]]$Services = @('all'),
    [switch]$Preflight,
    [switch]$ForceRecreate,
    [switch]$AllowWorktree,
    [string]$AgentPython = $env:AGENT_PYTHON,
    [string]$AgentEnvFile = $env:AGENT_ENV_FILE
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [Console]::OutputEncoding = $utf8
    $OutputEncoding = $utf8
} catch {
    # 旧终端不允许改编码时保持默认；不影响启动流程。
}

function Write-Step([string]$Message) {
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "    $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "    $Message" -ForegroundColor Yellow
}

function Fail([string]$Message) {
    throw "启动前检查失败：$Message"
}

function Resolve-ProjectRoot {
    $localRun = (Resolve-Path $PSScriptRoot).Path
    $projectRoot = (Resolve-Path (Join-Path $localRun '..')).Path
    $gitRoot = (& git -C $projectRoot rev-parse --show-toplevel 2>$null)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($gitRoot)) {
        Fail "找不到 git 根目录：$projectRoot"
    }
    return [pscustomobject]@{
        Root = $projectRoot
        LocalRun = $localRun
        GitRoot = (Resolve-Path $gitRoot.Trim()).Path
    }
}

function Assert-WorktreeLocation([string]$ProjectRoot, [string]$GitRoot) {
    $gitEntry = Get-Item (Join-Path $GitRoot '.git') -Force
    if ($gitEntry.PSIsContainer) {
        Write-Ok "项目根目录：$ProjectRoot（git 根：$GitRoot）"
        return
    }
    $message = "当前目录是 git 链接 worktree（$GitRoot/.git 为文件）"
    if ($AllowWorktree) {
        Write-Warn "$message；已按 -AllowWorktree 继续。"
        return
    }
    Fail "$message。请从主工作树启动，或显式加 -AllowWorktree 做隔离验收。"
}

function Read-DotEnv([string]$Path) {
    $values = @{}
    if (-not (Test-Path $Path)) {
        Fail "缺少 $Path；请先复制 .env.example 为 .env 并填写密钥。"
    }
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        if ($line -match '^\s*#' -or $line -match '^\s*$') { continue }
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
            $key = $Matches[1]
            $value = $Matches[2].Trim()
            if (($value.StartsWith('"') -and $value.EndsWith('"')) -or
                ($value.StartsWith("'") -and $value.EndsWith("'"))) {
                $value = $value.Substring(1, $value.Length - 2)
            } elseif ($value -match '^(.*?)\s+#') {
                $value = $Matches[1].Trim()
            }
            $values[$key] = $value
        }
    }
    return $values
}

function Assert-ServiceTokens([hashtable]$EnvValues) {
    $aiToken = [string]$EnvValues['AI_SERVICE_TOKEN']
    $backendToken = [string]$EnvValues['SERVICE_TOKEN']
    if ([string]::IsNullOrWhiteSpace($aiToken) -or [string]::IsNullOrWhiteSpace($backendToken)) {
        Fail '.env 缺少 AI_SERVICE_TOKEN 或 SERVICE_TOKEN。'
    }
    if ($aiToken.StartsWith('dev-only-') -or $backendToken.StartsWith('dev-only-')) {
        Fail '服务令牌仍是 .env.example 的开发占位；请用 openssl rand -hex 32 生成。'
    }
    if ($aiToken.Length -lt 32 -or $backendToken.Length -lt 32) {
        Fail 'AI_SERVICE_TOKEN / SERVICE_TOKEN 至少 32 位。'
    }
    if ($aiToken -ne $backendToken) {
        Fail 'AI_SERVICE_TOKEN 与 SERVICE_TOKEN 不一致；backend / ai / 轮换过程必须使用同一令牌，否则 /ready 会返回 503。'
    }
    Write-Ok '服务令牌一致且长度合格。'
}

function Get-PortOwner([int]$Port) {
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $connection) {
        return $null
    }
    $ownerProcessId = [int]$connection.OwningProcess
    $process = Get-Process -Id $ownerProcessId -ErrorAction SilentlyContinue
    return [pscustomobject]@{
        Port = $Port
        ProcessId = $ownerProcessId
        Name = if ($process) { $process.ProcessName } else { 'unknown' }
        Path = if ($process) { $process.Path } else { '' }
    }
}

function Test-DockerPortOwner([object]$Owner) {
    if (-not $Owner) { return $true }
    return $Owner.Name -match 'docker|vpnkit|wslrelay|com\.docker'
}

function Assert-MiddlewarePort([int]$Port, [string]$Label) {
    $owner = Get-PortOwner $Port
    if (-not $owner) {
        Write-Ok "$Label 端口 $Port 空闲。"
        return
    }
    if (Test-DockerPortOwner $owner) {
        Write-Warn "$Label 端口 $Port 已由 Docker 相关进程占用（PID $($owner.ProcessId)），继续检查容器归属。"
        return
    }
    Fail "$Label 端口 $Port 被 $($owner.Name)（PID $($owner.ProcessId)）占用；请先停止该进程。"
}

function Assert-AppPort([int]$Port, [string]$Label) {
    $owner = Get-PortOwner $Port
    if (-not $owner) {
        Write-Ok "$Label 端口 $Port 空闲。"
        return $false
    }
    $origin = if ([string]::IsNullOrWhiteSpace($owner.Path)) { '路径未知' } else { $owner.Path }
    Write-Warn "$Label 端口 $Port 已被 $($owner.Name)（PID $($owner.ProcessId)，$origin）占用，跳过启动该服务。"
    return $true
}

function Normalize-Path([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return '' }
    return ([System.IO.Path]::GetFullPath($Path)).Replace('\', '/').TrimEnd('/').ToLowerInvariant()
}

function Assert-ComposeOwnership([string]$LocalRun) {
    $expected = Normalize-Path $LocalRun
    $mismatched = @()
    foreach ($name in @('chuma-db', 'chuma-redis', 'chuma-bge-embed', 'chuma-bge-reranker')) {
        $null = & docker inspect $name 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        $labelsJson = (& docker inspect -f '{{ json .Config.Labels }}' $name 2>$null)
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($labelsJson)) { continue }
        try {
            $labels = $labelsJson | ConvertFrom-Json
        } catch {
            continue
        }
        $workingDir = [string]$labels.'com.docker.compose.project.working_dir'
        if ([string]::IsNullOrWhiteSpace($workingDir)) { continue }
        if ((Normalize-Path $workingDir) -ne $expected) {
            $mismatched += [pscustomobject]@{ Name = $name; WorkingDir = $workingDir }
        }
    }
    if ($mismatched.Count -eq 0) {
        Write-Ok '已有容器均属于当前 local-run 目录（或尚未创建）。'
        return
    }
    foreach ($item in $mismatched) {
        Write-Warn "容器 $($item.Name) 由旧目录创建：$($item.WorkingDir)"
    }
    if (-not $ForceRecreate) {
        Fail '检测到旧 worktree 创建的容器。请加 -ForceRecreate 重建容器（数据卷保留），或手工 docker rm -f 后重试。'
    }
    foreach ($item in $mismatched) {
        Write-Step "重建容器 $($item.Name)"
        & docker rm -f $item.Name | Out-Null
        if ($LASTEXITCODE -ne 0) { Fail "删除容器 $($item.Name) 失败。" }
    }
}

function Wait-ContainerHealthy([string]$Name, [int]$TimeoutSeconds = 90) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        $status = (& docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' $Name 2>$null)
        if ($LASTEXITCODE -eq 0 -and $status -eq 'healthy') {
            Write-Ok "$Name healthy"
            return
        }
        Start-Sleep -Milliseconds 800
    } while ((Get-Date) -lt $deadline)
    Fail "$Name 在 ${TimeoutSeconds}s 内未 healthy；请查看 docker logs $Name。"
}

function Wait-Http([string]$Url, [int]$TimeoutSeconds = 90, [string]$Label = '') {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
                Write-Ok "$Label $Url 就绪。"
                return
            }
        } catch {
            # 服务仍在启动；继续等待。
        }
        Start-Sleep -Milliseconds 800
    } while ((Get-Date) -lt $deadline)
    Fail "$Label $Url 在 ${TimeoutSeconds}s 内未就绪。"
}

function Start-BackgroundService {
    param(
        [string]$Name,
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [string]$LogDirectory
    )
    $outLog = Join-Path $LogDirectory "$Name.out.log"
    $errLog = Join-Path $LogDirectory "$Name.err.log"
    $process = Start-Process -FilePath $FilePath -ArgumentList $Arguments `
        -WorkingDirectory $WorkingDirectory -RedirectStandardOutput $outLog `
        -RedirectStandardError $errLog -WindowStyle Hidden -PassThru
    Set-Content -LiteralPath (Join-Path $LogDirectory "$Name.pid") -Value $process.Id -Encoding ASCII
    Write-Ok "$Name 已启动（PID $($process.Id)）；日志：$outLog / $errLog"
}

function Get-ServiceSet([string[]]$Requested) {
    $allowed = @('all', 'middleware', 'backend', 'ai', 'frontend', 'agent')
    $set = New-Object System.Collections.Generic.HashSet[string]
    foreach ($item in $Requested) {
        foreach ($part in ([string]$item).Split(',')) {
            $name = $part.Trim().ToLowerInvariant()
            if ([string]::IsNullOrWhiteSpace($name)) { continue }
            if ($allowed -notcontains $name) {
                Fail "未知服务 $name；可选：$($allowed -join ', ')。"
            }
            if ($name -eq 'all') {
                foreach ($base in @('middleware', 'ai', 'backend', 'frontend')) {
                    $null = $set.Add($base)
                }
            } else {
                $null = $set.Add($name)
            }
        }
    }
    return $set
}

$resolved = Resolve-ProjectRoot
$root = $resolved.Root
$localRun = $resolved.LocalRun
$gitRoot = $resolved.GitRoot
$selected = Get-ServiceSet $Services

Write-Step '定位项目与检查 worktree'
Assert-WorktreeLocation $root $gitRoot

Write-Step '读取 .env 并检查服务令牌'
$envValues = Read-DotEnv (Join-Path $root '.env')
Assert-ServiceTokens $envValues

if ($selected.Contains('middleware')) {
    Write-Step '检查中间件端口与容器归属'
    Assert-MiddlewarePort 5432 'PostgreSQL'
    Assert-MiddlewarePort 6379 'Redis'
    Assert-MiddlewarePort 8010 'BGE 嵌入'
    Assert-MiddlewarePort 8011 'BGE 精排'
    & docker info 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail 'Docker 引擎不可用，请先启动 Docker Desktop。' }
    Assert-ComposeOwnership $localRun
}

$backendBusy = $false
$aiBusy = $false
$frontendBusy = $false
$agentBusy = $false
if ($selected.Contains('ai')) { $aiBusy = Assert-AppPort 8001 'AI' }
if ($selected.Contains('backend')) { $backendBusy = Assert-AppPort 8006 'backend' }
if ($selected.Contains('frontend')) { $frontendBusy = Assert-AppPort 8008 'frontend' }
if ($selected.Contains('agent')) { $agentBusy = Assert-AppPort 8081 'Agent' }

if ($Preflight) {
    Write-Step '预检完成'
    Write-Ok '未启动任何进程（-Preflight）。'
    exit 0
}

if ($selected.Contains('middleware')) {
    Write-Step '启动中间件'
    $composeFile = Join-Path $localRun 'docker-compose.yml'
    & docker compose --project-directory $localRun -f $composeFile up -d
    if ($LASTEXITCODE -ne 0) { Fail 'docker compose up -d 失败。' }
    Wait-ContainerHealthy 'chuma-db'
    Wait-ContainerHealthy 'chuma-redis'
}

$logDirectory = Join-Path $root '.run'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null

if ($selected.Contains('ai') -and -not $aiBusy) {
    Write-Step '启动 AI :8001'
    $python = Join-Path $root 'ai/.venv/Scripts/python.exe'
    if (-not (Test-Path $python)) { Fail "缺少 $python；请先按部署指南创建 ai/.venv。" }
    Start-BackgroundService 'ai' $python @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8001') `
        (Join-Path $root 'ai') $logDirectory
    Wait-Http 'http://127.0.0.1:8001/health' 120 'AI'
}

if ($selected.Contains('backend') -and -not $backendBusy) {
    Write-Step '启动 backend :8006'
    $python = Join-Path $root 'backend/.venv/Scripts/python.exe'
    if (-not (Test-Path $python)) { Fail "缺少 $python；请先按部署指南创建 backend/.venv。" }
    Start-BackgroundService 'backend' $python @('-m', 'uvicorn', 'app.main:app', '--port', '8006') `
        (Join-Path $root 'backend') $logDirectory
    Wait-Http 'http://127.0.0.1:8006/health' 120 'backend'
    if ($selected.Contains('ai') -or (Get-PortOwner 8001)) {
        Wait-Http 'http://127.0.0.1:8006/ready' 120 'backend 就绪'
    } else {
        Write-Warn '未启动 AI；backend /ready 会返回 503（服务令牌/下游检查），当前只等到 /health。'
    }
}

if ($selected.Contains('frontend') -and -not $frontendBusy) {
    Write-Step '启动 frontend :8008'
    $frontendDir = Join-Path $root 'frontend'
    if (-not (Test-Path (Join-Path $frontendDir 'node_modules'))) {
        Fail '缺少 frontend/node_modules；请先在 frontend 目录执行 npm install。'
    }
    $npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
    if (-not $npm) { Fail '找不到 npm.cmd；请安装 Node.js 并加入 PATH。' }
    Start-BackgroundService 'frontend' $env:ComSpec @('/c', $npm, 'run', 'dev') $frontendDir $logDirectory
    Wait-Http 'http://127.0.0.1:8008/' 120 'frontend'
}

if ($selected.Contains('agent') -and -not $agentBusy) {
    Write-Step '启动 Agent :8081'
    if ([string]::IsNullOrWhiteSpace($AgentPython) -or -not (Test-Path $AgentPython)) {
        Fail '未设置有效的 AGENT_PYTHON 或 -AgentPython；Agent 解释器在工程外。'
    }
    if ([string]::IsNullOrWhiteSpace($AgentEnvFile) -or -not (Test-Path $AgentEnvFile)) {
        Fail '未设置有效的 AGENT_ENV_FILE 或 -AgentEnvFile；Agent 配置在工程外。'
    }
    Start-BackgroundService 'agent' $AgentPython `
        @('-B', '-m', 'learning_agent.service', '--env-file', $AgentEnvFile, '--port', '8081') `
        (Join-Path $root 'agents/learning_agent') $logDirectory
    Wait-Http 'http://127.0.0.1:8081/health' 120 'Agent'
}

Write-Step '启动完成'
Write-Host "项目根目录：$root"
Write-Host "日志目录：$logDirectory"
Write-Host '前端入口：http://localhost:8008'
