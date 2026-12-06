#Requires -Version 5.1
<#
.SYNOPSIS
  Windows 登录后的中间件自启动入口：先等 Docker Desktop 就绪，再启动 local-run 中间件。

.DESCRIPTION
  由 install-autostart.ps1 注册到“登录时”计划任务，不启动 frontend/backend/AI/Agent，
  只恢复 PostgreSQL/Redis/BGE。脚本始终从自身位置定位项目根目录，不依赖调用者
  当前目录；如果 Docker Desktop 未运行会尝试拉起并等待最多 180 秒。

  该脚本只调用现有 start-dev.ps1 -Services middleware，不改变令牌、端口或数据卷。
#>
[CmdletBinding()]
param(
    [int]$DockerTimeoutSeconds = 180
)

$ErrorActionPreference = 'Stop'
$localRun = (Resolve-Path $PSScriptRoot).Path
$projectRoot = (Resolve-Path (Join-Path $localRun '..')).Path
$logDirectory = Join-Path $projectRoot '.run'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$logPath = Join-Path $logDirectory 'autostart.log'

function Write-Log([string]$Message) {
    $line = "{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    Write-Host $line
}

function Test-DockerEngine {
    & docker info 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Find-DockerDesktop {
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Docker\Docker\Docker Desktop.exe'),
        (Join-Path $env:LOCALAPPDATA 'Docker\Docker Desktop.exe')
    )
    return $candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
}

Write-Log "autostart begin project=$projectRoot"

if (-not (Test-DockerEngine)) {
    $desktop = Find-DockerDesktop
    if ($desktop) {
        Write-Log "Docker Desktop not ready; starting $desktop"
        Start-Process -FilePath $desktop | Out-Null
    } else {
        Write-Log 'Docker Desktop executable not found; waiting for Docker engine only.'
    }

    $deadline = (Get-Date).AddSeconds($DockerTimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-DockerEngine) { break }
        Start-Sleep -Seconds 3
    }
}

if (-not (Test-DockerEngine)) {
    Write-Log "Docker engine still unavailable after ${DockerTimeoutSeconds}s; abort."
    exit 1
}

try {
    & (Join-Path $localRun 'start-dev.ps1') -Services middleware
    Write-Log 'autostart middleware completed.'
    exit 0
} catch {
    Write-Log "autostart failed: $($_.Exception.Message)"
    exit 1
}
