# Removes named settings from .env when the project no longer uses them. It prints names only, never a value.
# Usage (from the repository root):
#   powershell -ExecutionPolicy Bypass -File scripts\env_remove_unused.ps1 -Names DESK_DB_PASSWORD,REPLAYER_DB_PASSWORD
#
# Safety:
# - A name that is still in .env.example is still in use: the script refuses the whole request and changes nothing.
# - Only whole lines of the form NAME=... are removed. Every other line is kept as it is, in order.
# - No backup copy is written: a copy of .env would be a second file of secrets.
# Check afterwards with: scripts\preflight.ps1 -Profile core
param(
    [Parameter(Mandatory = $true)][string[]]$Names,
    [string]$EnvFile = ".env"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

# One argument "A,B" (as -File passes it) and two arguments A B both work.
$wanted = @($Names | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($wanted.Count -eq 0) { Write-Host "NOT RUN: no name given."; exit 3 }
foreach ($name in $wanted) {
    if ($name -cnotmatch '^[A-Z][A-Z0-9_]{1,63}$') { Write-Host "Refused: not a setting name (letters, digits, underscore)."; exit 2 }
}
if (-not (Test-Path $EnvFile)) { Write-Host "NOT RUN: no $EnvFile here."; exit 3 }

$template = @(Get-Content .env.example -Encoding UTF8)
$inUse = @($wanted | Where-Object { $name = $_; @($template | Where-Object { $_ -match "^\s*#?\s*$name=" }).Count -gt 0 })
if ($inUse.Count -gt 0) {
    Write-Host ("Refused: still in .env.example, so still in use: {0}. Nothing was changed." -f (($inUse | Sort-Object) -join ", "))
    exit 2
}

$existing = @(Get-Content $EnvFile -Encoding UTF8)
$removed = New-Object System.Collections.Generic.List[string]
$kept = New-Object System.Collections.Generic.List[string]
foreach ($line in $existing) {
    $hit = $null
    foreach ($name in $wanted) {
        if ($line -cmatch "^\s*(export\s+)?$name\s*=") { $hit = $name }
    }
    if ($hit) { $removed.Add($hit) } else { $kept.Add($line) }
}
$absent = @($wanted | Where-Object { $removed -notcontains $_ } | Sort-Object)
if ($removed.Count -eq 0) {
    Write-Host ("Nothing to remove: not in {0}: {1}. File unchanged." -f $EnvFile, ($absent -join ", "))
    exit 0
}
# UTF-8 without a byte-order mark, so python-dotenv and Docker Compose read the first name correctly.
$utf8 = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllLines((Resolve-Path $EnvFile).Path, $kept, $utf8)
Write-Host ("Removed {0} line(s) from {1}: {2}" -f $removed.Count, $EnvFile, ((@($removed) | Sort-Object) -join ", "))
if ($absent.Count -gt 0) { Write-Host ("Not present: {0}" -f ($absent -join ", ")) }
Write-Host ("{0} line(s) kept as they were. No value was printed. Check it with: scripts\preflight.ps1 -Profile core" -f $kept.Count)
exit 0
