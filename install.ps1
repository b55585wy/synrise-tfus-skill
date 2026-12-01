param([switch]$SkipPath)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $Root 'skills\synrise-tfus\install.ps1') -SkipPath:$SkipPath
