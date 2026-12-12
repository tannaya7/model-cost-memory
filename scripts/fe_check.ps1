# Run frontend checks from a mirror OUTSIDE OneDrive.
# Why: inside the OneDrive folder, Vite/Vitest fail to resolve imports ("Failed to resolve import ...").
# The same files outside OneDrive pass. This copies the frontend there (never touching node_modules) and runs the command.
#
# Usage (PowerShell, from the repo root):
#   scripts\fe_check.ps1 test src/screens/NewProject.test.tsx
#   scripts\fe_check.ps1 test            (all tests, one worker)
#   scripts\fe_check.ps1 tsc
param([Parameter(Position = 0)][string]$What = "test", [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest)
$src = Join-Path $PSScriptRoot "..\frontend" | Resolve-Path
$dst = "C:\Users\DELL\mcm-deps\frontend"
New-Item -ItemType Directory -Force $dst | Out-Null
robocopy $src $dst /MIR /XD node_modules node_modules_broken node_modules_broken2 dist .vite /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
Set-Location $dst
if (-not (Test-Path "$dst\node_modules\vitest")) { Write-Host "Installing libraries in $dst ..."; npm ci --no-audit --no-fund --loglevel=error }
if ($What -eq "tsc") { npx tsc --noEmit -p . }
else { npx vitest run --maxWorkers=1 @Rest }
