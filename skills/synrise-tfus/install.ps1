<#
.SYNOPSIS
  One-click installer for the Synrise tFUS Agent Skill + Lightweight CLI on Windows.
.DESCRIPTION
  Installs SKILL.md and synrise_tfus_cli.py into:
    - %USERPROFILE%\.agents\skills\synrise-tfus   (Antigravity / Codex / Universal)
    - %USERPROFILE%\.claude\skills\synrise-tfus   (Claude Code)
  And creates a `synrise-tfus.cmd` launcher in %USERPROFILE%\.local\bin (added to User PATH if missing).
#>
param(
    [switch]$SkipPath
)

$ErrorActionPreference = 'Stop'
$SrcDir = Split-Path -Parent $MyInvocation.MyCommand.Path

$Targets = @(
    (Join-Path $env:USERPROFILE '.agents\skills\synrise-tfus'),
    (Join-Path $env:USERPROFILE '.claude\skills\synrise-tfus'),
    (Join-Path $env:USERPROFILE '.codex\skills\synrise-tfus')
)

foreach ($dst in $Targets) {
    $scriptsDst = Join-Path $dst 'scripts'
    New-Item -ItemType Directory -Force -Path $scriptsDst | Out-Null
    Copy-Item -Force (Join-Path $SrcDir 'SKILL.md') (Join-Path $dst 'SKILL.md')
    Copy-Item -Force (Join-Path $SrcDir 'README.md') (Join-Path $dst 'README.md')
    Copy-Item -Force (Join-Path $SrcDir 'scripts\synrise_tfus_cli.py') (Join-Path $scriptsDst 'synrise_tfus_cli.py')
    Copy-Item -Force (Join-Path $SrcDir 'scripts\update_skill.py') (Join-Path $scriptsDst 'update_skill.py')
    Copy-Item -Force (Join-Path $SrcDir 'release.json') (Join-Path $dst 'release.json')
    Write-Host "[OK] Installed Agent Skill -> $dst" -ForegroundColor Green
}

$BinDir = Join-Path $env:USERPROFILE '.local\bin'
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$CliTarget = Join-Path $env:USERPROFILE '.agents\skills\synrise-tfus\scripts\synrise_tfus_cli.py'
$CmdShim = Join-Path $BinDir 'synrise-tfus.cmd'
$ShimBody = "@echo off`r`npython `"%USERPROFILE%\.agents\skills\synrise-tfus\scripts\synrise_tfus_cli.py`" %*`r`n"
Set-Content -Path $CmdShim -Value $ShimBody -Encoding Ascii
Write-Host "[OK] Created CLI shim -> $CmdShim" -ForegroundColor Green

if (-not $SkipPath) {
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $userPath) { $userPath = '' }
    $parts = $userPath -split ';' | Where-Object { $_ -ne '' }
    if ($parts -notcontains $BinDir) {
        $newPath = if ($userPath) { "$userPath;$BinDir" } else { $BinDir }
        [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
        Write-Host "[OK] Added $BinDir to User PATH (open a new terminal to use `synrise-tfus` directly)." -ForegroundColor Cyan
    }
}

Write-Host ""
Write-Host "Next step — sign in once:" -ForegroundColor Yellow
Write-Host "  python `"$CliTarget`" login --server https://tfus.synrise-tech.com"
Write-Host "  (Add --no-proxy if using a local Clash/Meta VPN proxy)"
