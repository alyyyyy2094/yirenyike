#Requires -Version 5.1
<#
.SYNOPSIS
  注册/注销 Windows 登录时的中间件自启动任务（默认只打印命令，不写系统）。

.DESCRIPTION
  注册的任务只执行 start-autostart.ps1，登录后等待 Docker Desktop 就绪并启动
  PostgreSQL/Redis/BGE；不会启动 frontend、backend、AI 或 Agent，也不会改动
  .env、数据卷或现有容器。

  默认 dry-run。确认输出无误后再加 -Register；-Unregister 删除同名任务。
  任务使用当前用户“登录时”触发，延迟 30 秒，权限为 Limited。注册/注销
  需要管理员权限；dry-run 不需要。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/install-autostart.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/install-autostart.ps1 -Register

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File local-run/install-autostart.ps1 -Unregister
#>
[CmdletBinding()]
param(
    [switch]$Register,
    [switch]$Unregister,
    [string]$TaskName = 'YiRenYiKe-DevMiddleware'
)

$ErrorActionPreference = 'Stop'
$localRun = (Resolve-Path $PSScriptRoot).Path
$startScript = Join-Path $localRun 'start-autostart.ps1'

if (-not (Test-Path -LiteralPath $startScript)) {
    throw "找不到 $startScript"
}

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)

if ($Unregister) {
    if (-not $isAdmin) {
        throw '注销登录任务需要管理员权限；请以管理员身份运行 PowerShell。'
    }
    & schtasks.exe /Delete /TN $TaskName /F
    if ($LASTEXITCODE -ne 0) {
        throw "删除计划任务失败：$TaskName（可能不存在）"
    }
    Write-Host "已删除计划任务：$TaskName" -ForegroundColor Green
    exit 0
}

$action = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$startScript`""
$createArgs = @(
    '/Create',
    '/SC', 'ONLOGON',
    '/TN', $TaskName,
    '/TR', $action,
    '/F',
    '/RL', 'LIMITED',
    '/DELAY', '0000:30'
)

if (-not $Register) {
    Write-Host '当前为 dry-run，未写入系统。将注册以下任务：' -ForegroundColor Cyan
    Write-Host "  任务名：$TaskName"
    Write-Host "  触发：当前用户登录时（延迟 30 秒）"
    Write-Host "  动作：$action"
    Write-Host ''
    Write-Host '确认后以管理员身份执行：'
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Register"
    Write-Host ''
    Write-Host '注销：'
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Unregister"
    exit 0
}

if (-not $isAdmin) {
    throw '注册登录任务需要管理员权限；请以管理员身份运行 PowerShell，或仅使用 dry-run。'
}

& schtasks.exe @createArgs
if ($LASTEXITCODE -ne 0) {
    throw "注册计划任务失败：$TaskName"
}

Write-Host "已注册计划任务：$TaskName" -ForegroundColor Green
Write-Host "可手动试跑：$action"
Write-Host '真实重启/登录验证仍需在目标机器上执行。'
