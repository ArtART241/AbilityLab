# Runs the experiments overnight with one command: checks, a smoke test, then the real run.
#
# Usage, from a PowerShell window of its own (not from Claude), in the repository:
#     .\scripts\run-experiments.ps1                       # E1, E1-rerun, E2, E3 (about 6 hours)
#     .\scripts\run-experiments.ps1 -Experiments E4       # the hosted models, once API access is set up
#
# What it does:
#   1. Checks: the corpus isn't empty, no llama-server or game is running, Claude Desktop is closed,
#      the prereg-v1 tag exists and nothing is uncommitted. It asks before going on if one isn't met.
#   2. A smoke test: one call per model and setting (a few minutes). If that fails, it stops.
#   3. The real run, with scripts\log-gpu.ps1 logging GPU and RAM once a second into
#      experiments\runs\usage-<time>-gpu.csv and -ram.csv. If something breaks during the night,
#      start this script again: it continues where it stopped (calls already done are kept).
# Keeps Windows from going to sleep while it runs. Afterwards: .\scripts\run-experiments.ps1 -Status
param(
    [string[]]$Experiments = @("E1", "E1-rerun", "E2", "E3"),
    [string]$Descriptions = "",  # instead of the corpus, for trying the script out
    [switch]$SmokeOnly,
    [switch]$SkipSmoke,
    [switch]$Status,
    [switch]$Yes                 # don't ask, go on (for testing)
)

$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
$extra = @()
if ($Descriptions) { $extra = @("--descriptions", $Descriptions) }

if ($Status) {
    & $python -m harness.experiment status
    exit $LASTEXITCODE
}

function Confirm-OrStop([string]$question) {
    if ($Yes) { return }
    $answer = Read-Host "$question [y/N]"
    if ($answer -notmatch '^(y|yes|j|ja)$') { "Stopped."; exit 1 }
}

function Step([string]$text) { "`n=== $(Get-Date -Format 'HH:mm:ss')  $text" }

# ---- 1. checks ----------------------------------------------------------------------------------
Step "Checks"
$corpus = if ($Descriptions) { $Descriptions } else { "experiments\corpus\descriptions.jsonl" }
$count = @(Get-Content $corpus -ErrorAction SilentlyContinue | Where-Object { $_.Trim() }).Count
if ($count -eq 0) { "No descriptions in $corpus. Write the corpus first."; exit 2 }
"Descriptions: $count in $corpus"

if (Get-Process llama-server -ErrorAction SilentlyContinue) {
    "A llama-server is already running. Close it first (it holds the GPU and port 8080)."; exit 2
}
if (Get-Process -Name "AbilityLab*", "UnrealEditor*" -ErrorAction SilentlyContinue) {
    Confirm-OrStop "The game or the Unreal editor is running and uses the GPU. Go on anyway?"
}
if (Get-Process -Name "claude*" -ErrorAction SilentlyContinue) {
    "Claude Desktop is running (about 2 GB of RAM and some GPU). Close it for clean numbers;"
    "this window keeps running without it."
    Confirm-OrStop "Go on with Claude Desktop open?"
}
if (-not (git tag --list prereg-v1)) {
    Confirm-OrStop "There is no prereg-v1 tag yet, so these runs don't count as the study's. Go on anyway?"
}
if (git status --porcelain) {
    Confirm-OrStop "There are uncommitted changes; the runs record that. Go on anyway?"
}

& $python -m harness.experiment plan @Experiments @extra
if ($LASTEXITCODE -ne 0) { "The plan failed; nothing was run."; exit $LASTEXITCODE }

# ---- keep Windows awake while this script runs ------------------------------------------------
Add-Type -Namespace Spell -Name Power -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint flags);
'@
$ES_CONTINUOUS = [uint32]"0x80000000"; $ES_SYSTEM_REQUIRED = [uint32]"0x00000001"
[void][Spell.Power]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED)

try {
    # ---- 2. smoke test ------------------------------------------------------------------------
    if (-not $SkipSmoke) {
        Step "Smoke test: one call per model and setting"
        Remove-Item -Recurse -Force "experiments\runs\smoke" -ErrorAction SilentlyContinue
        & $python -m harness.experiment run @Experiments --smoke @extra
        if ($LASTEXITCODE -ne 0) {
            "The smoke test failed; the real run was not started. See experiments\runs\smoke\runner.log."
            exit $LASTEXITCODE
        }
        "Smoke test passed."
    }
    if ($SmokeOnly) { exit 0 }

    # ---- 3. the real run ----------------------------------------------------------------------
    # GPU and RAM once a second alongside (FF1: each model's VRAM and RAM without the game)
    $usage = Join-Path $root ("experiments\runs\usage-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    $logger = Start-Process powershell -PassThru -WindowStyle Hidden -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $root "scripts\log-gpu.ps1"),
        "-Output", "`"$usage`"", "-IntervalMs", "1000")
    "GPU and RAM are logged to $usage-gpu.csv and -ram.csv"
    Step "The real run: $($Experiments -join ', '). Safe to leave now."
    & $python -m harness.experiment run @Experiments @extra
    $code = $LASTEXITCODE
    Step ("Finished" + $(if ($code -eq 0) { "." } else { " with problems (exit code $code)." }))
    & $python -m harness.experiment status
    exit $code
}
finally {
    [void][Spell.Power]::SetThreadExecutionState($ES_CONTINUOUS)
    if ($logger -and -not $logger.HasExited) {
        # its nvidia-smi first, which would otherwise outlive it; the files are flushed line by line
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($logger.Id)" |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $logger.Id -Force -ErrorAction SilentlyContinue
    }
}
