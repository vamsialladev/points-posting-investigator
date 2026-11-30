# Switches .env to the live model for the Phase 7 run, or back to mock. It prints names only, never a value.
# Usage (from the repository root):
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1        # asks for the key with a hidden prompt
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Off   # back to mock, and the key is emptied
#
# What it sets (on):  AI_PROVIDER=anthropic, FEATURE_LIVE_AI=true, ANTHROPIC_MODEL=claude-haiku-5-5, ANTHROPIC_API_KEY
# What it sets (off): AI_PROVIDER=mock, FEATURE_LIVE_AI=false, ANTHROPIC_API_KEY= (empty). The model name stays.
#
# Safety:
# - The key is typed or pasted at a hidden prompt. There is no parameter for it, so it can't end up in a command
#   line, the shell history or a log. -KeyFromStdin reads it from standard input instead (tests, password managers).
# - A key with the wrong shape is refused and nothing is changed. The key is not echoed, even when refused.
# - Only these four lines change. Every other line of .env is kept as it is, in order.
# - No backup copy is written: a copy of .env would be a second file of secrets.
# Check afterwards with: scripts\preflight.ps1 -Profile live-ai
param(
    [switch]$Off,
    [switch]$KeyFromStdin,
    [string]$EnvFile = ".env"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path $EnvFile)) { Write-Host "NOT RUN: no $EnvFile here. Create it with scripts\new_env.ps1 first."; exit 3 }

$wanted = [ordered]@{}
if ($Off) {
    $wanted["AI_PROVIDER"] = "mock"
    $wanted["FEATURE_LIVE_AI"] = "false"
    $wanted["ANTHROPIC_API_KEY"] = ""
}
else {
    if ($KeyFromStdin) {
        $key = [Console]::In.ReadLine()
    }
    else {
        $secure = Read-Host "Paste the Anthropic API key for this stage (hidden; nothing is shown)" -AsSecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    }
    if ($null -eq $key) { $key = "" }
    $key = $key.Trim()
    if ($key -cnotmatch '^sk-ant-[A-Za-z0-9_\-]{20,}$') {
        Write-Host "Refused: that is not the shape of an Anthropic API key (it starts with sk-ant-). Nothing was changed."
        exit 2
    }
    $wanted["AI_PROVIDER"] = "anthropic"
    $wanted["FEATURE_LIVE_AI"] = "true"
    $wanted["ANTHROPIC_MODEL"] = "claude-haiku-5-5"
    $wanted["ANTHROPIC_API_KEY"] = $key
}

$existing = @(Get-Content $EnvFile -Encoding UTF8)
$seen = New-Object System.Collections.Generic.List[string]
$lines = New-Object System.Collections.Generic.List[string]
foreach ($line in $existing) {
    $hit = $null
    foreach ($name in $wanted.Keys) {
        if ($line -cmatch "^\s*(export\s+)?$name\s*=") { $hit = $name }
    }
    if ($hit) {
        if (-not $seen.Contains($hit)) { $lines.Add($hit + "=" + $wanted[$hit]); $seen.Add($hit) }  # a repeated name is written once
    }
    else { $lines.Add($line) }
}
foreach ($name in $wanted.Keys) {
    if (-not $seen.Contains($name)) { $lines.Add($name + "=" + $wanted[$name]); $seen.Add($name) }
}
# UTF-8 without a byte-order mark, so python-dotenv and Docker Compose read the first name correctly.
$utf8 = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllLines((Resolve-Path $EnvFile).Path, $lines, $utf8)
$key = $null
$names = (@($wanted.Keys) | Sort-Object) -join ", "
if ($Off) { Write-Host ("Back to mock in {0}: {1}. The key was emptied." -f $EnvFile, $names) }
else { Write-Host ("Set for the live run in {0}: {1}." -f $EnvFile, $names) }
Write-Host "No value was printed. Check it with: scripts\preflight.ps1 -Profile live-ai"
exit 0
