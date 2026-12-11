# E5, the runtime cost in the game (FF1): the packaged game builds spells while llama-server runs
# next to it, at three frame caps, with the baselines the plan asks for. One command, unattended.
#
# Usage, at the machine (not over a remote connection, O8), from a PowerShell window of its own,
# with Claude Desktop and everything else closed, in the repository:
#     .\scripts\run-e5.ps1 -DryRun          # a few minutes: one model, cap 60, 2 spells, short baselines
#     .\scripts\run-e5.ps1                  # the real run
#     .\scripts\run-e5.ps1 -Out <folder>    # continue a run that stopped; finished parts are kept
#
# What it does:
#   1. Checks, a hardware snapshot (nvidia-smi -q) and one question: the driver's CUDA system-memory
#      fallback setting, as found in the NVIDIA Control Panel (O10; recorded, not changed).
#   2. scripts\log-gpu.ps1 for the whole run: GPU, RAM and shared GPU memory per process.
#   3. The game alone, idle, at each frame cap (no model loaded).          label game__cap<c>__idle
#   4. Per model: llama-server starts with the settings of experiments\matrix.json and gets one warm-up
#      call, so the fixed part of the prompt is cached for every measured spell; then per frame cap
#      the game idle next to the loaded model, and the spells.            <model>__cap<c>__idle / __spells
#      The spells: the 10 descriptions of experiments\corpus\e5-descriptions.tsv, 3 repetitions with
#      seeds 42, 43, 44 (as in E1), constrained, a pause of 15 s after each.
# The game runs borderless fullscreen at the desktop's resolution (1920x1080) with VSync off (O8).
# Everything goes to experiments\runs\E5\<time>\ (E5-dryrun for -DryRun). Keeps Windows awake.
param(
    [string]$Game = (Join-Path (Split-Path $PSScriptRoot -Parent) "Packaged\Windows\AbilityLab.exe"),
    [string[]]$Models = @("gemma-3-4b-it-Q4_K_M.gguf", "Qwen3.5-9B-Q4_K_M.gguf", "gemma-4-12b-it-qat-q4_0.gguf"),
    [int[]]$Caps = @(30, 60, 0),
    [int]$Reps = 3,
    [int]$IdleSeconds = 300,
    [int]$PauseSeconds = 15,
    [int]$WarmupSeconds = 20,
    [string]$Out = "",
    [switch]$DryRun,
    [switch]$Yes                 # don't ask, go on (for testing)
)

$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$descriptions = Join-Path $root "experiments\corpus\e5-descriptions.tsv"
$matrix = Get-Content (Join-Path $root "experiments\matrix.json") -Raw | ConvertFrom-Json
$server = Join-Path $root "third_party\llama.cpp\$($matrix.server.build)\llama-server.exe"
$port = $matrix.server.port

function Step([string]$text) { "`n=== $(Get-Date -Format 'HH:mm:ss')  $text" }
function Confirm-OrStop([string]$question) {
    if ($Yes) { return }
    $answer = Read-Host "$question [y/N]"
    if ($answer -notmatch '^(y|yes|j|ja)$') { "Stopped."; exit 1 }
}
function Stop-Tree([int]$id) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}

if ($DryRun) {
    $Models = @($Models[0]); $Caps = @(60); $Reps = 1; $IdleSeconds = 20; $PauseSeconds = 5
}
if (-not $Out) {
    $Out = Join-Path $root ("experiments\runs\" + $(if ($DryRun) { "E5-dryrun" } else { "E5" }) + "\" + (Get-Date -Format "yyyyMMdd-HHmmss"))
}
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
if ($DryRun) {
    # two descriptions only, a level 1 and a level 3
    $lines = @(Get-Content $descriptions | Where-Object { $_ -and -not $_.StartsWith("#") })
    $descriptions = Join-Path $Out "dryrun-descriptions.tsv"
    [IO.File]::WriteAllLines($descriptions, [string[]]@($lines[0], $lines[-1]), (New-Object Text.UTF8Encoding $false))
}

# ---- 1. checks --------------------------------------------------------------------------------
Step "Checks"
if (-not (Test-Path $Game)) { "No packaged game at $Game. Run scripts\package-game.ps1 first."; exit 2 }
if (-not (Test-Path $server)) { "No llama-server at $server."; exit 2 }
foreach ($m in $Models) { if (-not (Test-Path (Join-Path $root "models\$m"))) { "Missing model: models\$m"; exit 2 } }
$spellCount = @(Get-Content $descriptions | Where-Object { $_ -and -not $_.StartsWith("#") }).Count
"Game: $Game"
"Models: $($Models -join ', ')"
"Frame caps: $(($Caps | ForEach-Object { if ($_ -eq 0) { 'none' } else { $_ } }) -join ', ')"
"Spells per model and cap: $spellCount descriptions x $Reps repetitions; idle baselines of $IdleSeconds s"
"Output: $Out"

if (Get-Process llama-server -ErrorAction SilentlyContinue) {
    "A llama-server is already running. Close it first (it holds the GPU and port $port)."; exit 2
}
if (Get-Process -Name "AbilityLab*", "UnrealEditor*" -ErrorAction SilentlyContinue) {
    "The game or the Unreal editor is running. Close it first."; exit 2
}
if (Get-Process -Name "claude*" -ErrorAction SilentlyContinue) {
    "Claude Desktop is running (RAM and some GPU). Close it for clean numbers; this window keeps running."
    Confirm-OrStop "Go on with Claude Desktop open?"
}
if (git status --porcelain) {
    Confirm-OrStop "There are uncommitted changes; the run records the commit. Go on anyway?"
}

$hardware = Join-Path $Out "hardware.txt"
if (-not (Test-Path $hardware)) {
    $fallback = if ($Yes) { "not asked (-Yes)" } else {
        Read-Host "NVIDIA Control Panel > Manage 3D settings > CUDA - Sysmem Fallback Policy: what does it say? (e.g. Driver Default)"
    }
    @(
        "E5 session started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
        "commit: $(git rev-parse HEAD)$(if (git status --porcelain) { ' (with uncommitted changes)' })"
        "CUDA sysmem fallback policy (NVIDIA Control Panel, as found): $fallback"
        "desktop: $((Get-CimInstance Win32_VideoController | ForEach-Object { "$($_.Name) $($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution) @ $($_.CurrentRefreshRate) Hz" }) -join '; ')"
        "CPU: $((Get-CimInstance Win32_Processor).Name)"
        "RAM: $([math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)) GB"
        "server: $server $($matrix.server.args -join ' ') --ctx-size $($matrix.server.context) --reasoning off"
        "game: $Game"
        ""
        (nvidia-smi -q | Out-String)
    ) | Set-Content -Encoding utf8 $hardware
}

function Test-Done([string]$label) {
    $session = Join-Path $Out "$label-session.csv"
    (Test-Path $session) -and (Select-String -Path $session -Pattern '^end_reason,"(baseline done|all spells done)"' -Quiet)
}

function Invoke-Game([string]$label, [int]$cap, [string[]]$extra, [int]$timeoutSeconds) {
    if (Test-Done $label) { "  $label already done, kept"; return }
    # leftovers of an interrupted try go aside, not away
    $old = @(Get-ChildItem $Out -Filter "$label-*")
    if ($old) {
        $aside = Join-Path $Out ("incomplete\" + (Get-Date -Format "HHmmss"))
        New-Item -ItemType Directory -Force $aside | Out-Null
        $old | Move-Item -Destination $aside
    }
    $arguments = @("-SpellE5Out=`"$Out`"", "-SpellE5Label=$label", "-SpellMaxFPS=$cap", "-SpellBorderless",
                   "-SpellE5Warmup=$WarmupSeconds") + $extra
    "  $(Get-Date -Format 'HH:mm:ss') $label"
    $process = Start-Process $Game -ArgumentList $arguments -PassThru
    if (-not $process.WaitForExit($timeoutSeconds * 1000)) {
        "  $label took longer than $timeoutSeconds s; stopped"
        Stop-Tree $process.Id
        Get-Process -Name "AbilityLab*" -ErrorAction SilentlyContinue | Stop-Process -Force
        return
    }
    Start-Sleep -Seconds 2  # the game's own process may outlive the launcher for a moment
    Get-Process -Name "AbilityLab*" -ErrorAction SilentlyContinue | Wait-Process -Timeout 60 -ErrorAction SilentlyContinue
    $spells = Join-Path $Out "$label-spells.csv"
    $reason = (Select-String -Path (Join-Path $Out "$label-session.csv") -Pattern '^end_reason,(.*)$' -ErrorAction SilentlyContinue |
               Select-Object -Last 1).Matches.Groups[1].Value
    $rows = if (Test-Path $spells) { (Import-Csv $spells).Count } else { 0 }
    "  $(Get-Date -Format 'HH:mm:ss') ended: $reason$(if ($rows) { ", $rows spells" })"
}

function Idle([string]$label, [int]$cap) {
    Invoke-Game $label $cap @("-SpellE5Idle=$IdleSeconds") ($WarmupSeconds + $IdleSeconds + 180)
}

function Spells([string]$label, [int]$cap) {
    # generous: a spell in an uncapped game took up to 130 s in development (C-32)
    $timeout = $WarmupSeconds + 180 + $spellCount * $Reps * ($PauseSeconds + 400)
    Invoke-Game $label $cap @("-SpellE5=`"$descriptions`"", "-SpellE5Reps=$Reps", "-SpellE5Pause=$PauseSeconds") $timeout
}

# One call before measuring, so the fixed part of the prompt is in the server's cache for every
# measured spell, the first one included, as it was for all but the first call of each E1 cell.
# Without it, the first spell computes the whole prompt (about 3,200 tokens) while the others don't.
function Send-WarmUp {
    $runtime = Get-Content (Join-Path $root "AbilityLab\Content\SpellData\runtime.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $messages = @($runtime.messages | ForEach-Object { @{ role = $_.role; content = $_.content } }) + @(@{ role = "user"; content = "warm-up" })
    $body = @{ messages = $messages; max_tokens = 1; temperature = 0; cache_prompt = $true } | ConvertTo-Json -Depth 5 -Compress
    $answer = Invoke-RestMethod "http://127.0.0.1:$port/v1/chat/completions" -Method Post -TimeoutSec 600 `
        -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($body))
    Write-Host "  warm-up call: $($answer.usage.prompt_tokens) prompt tokens"
}

function Start-Server([string]$model) {
    $log = Join-Path $Out ("server-" + [IO.Path]::GetFileNameWithoutExtension($model) + ".log")
    $arguments = @("--model", "`"$(Join-Path $root "models\$model")`"", "--ctx-size", $matrix.server.context, "--port", $port,
                   "--reasoning", "off") + @($matrix.server.args)
    $process = Start-Process $server -ArgumentList $arguments -PassThru -WindowStyle Hidden -RedirectStandardError $log -RedirectStandardOutput "$log.out"
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 300) {
        if ($process.HasExited) { throw "llama-server stopped while loading $model; see $log" }
        try {
            if ((Invoke-WebRequest "http://127.0.0.1:$port/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) {
                Send-WarmUp
                return $process
            }
        } catch { }
        Start-Sleep -Seconds 1
    }
    Stop-Tree $process.Id
    throw "llama-server didn't get ready with $model within 300 s; see $log"
}

function Cap-Name([int]$cap) { if ($cap -eq 0) { "none" } else { "$cap" } }

# ---- keep Windows awake while this script runs ------------------------------------------------
Add-Type -Namespace Spell -Name Power -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint flags);
'@
$ES_CONTINUOUS = [uint32]"0x80000000"; $ES_SYSTEM_REQUIRED = [uint32]"0x00000001"; $ES_DISPLAY_REQUIRED = [uint32]"0x00000002"
[void][Spell.Power]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED -bor $ES_DISPLAY_REQUIRED)

$logger = $null
$llama = $null
try {
    # ---- 2. logging ---------------------------------------------------------------------------
    $usage = Join-Path $Out ("usage-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    $logger = Start-Process powershell -PassThru -WindowStyle Hidden -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $root "scripts\log-gpu.ps1"),
        "-Output", "`"$usage`"", "-IntervalMs", "250")
    "GPU, RAM and shared GPU memory are logged to $usage-*.csv"

    # ---- 3. the game alone --------------------------------------------------------------------
    Step "The game alone, no model. Don't touch the mouse or keyboard from here on."
    foreach ($cap in $Caps) { Idle "game__cap$(Cap-Name $cap)__idle" $cap }

    # ---- 4. per model -------------------------------------------------------------------------
    foreach ($model in $Models) {
        $name = [IO.Path]::GetFileNameWithoutExtension($model)
        $labels = foreach ($cap in $Caps) { "${name}__cap$(Cap-Name $cap)__idle"; "${name}__cap$(Cap-Name $cap)__spells" }
        if (@($labels | Where-Object { -not (Test-Done $_) }).Count -eq 0) { Step "${name}: already done"; continue }
        Step "${name}: starting llama-server"
        $llama = Start-Server $model
        "  ready"
        foreach ($cap in $Caps) {
            Idle "${name}__cap$(Cap-Name $cap)__idle" $cap
            Spells "${name}__cap$(Cap-Name $cap)__spells" $cap
        }
        Stop-Tree $llama.Id
        $llama = $null
        Start-Sleep -Seconds 5
    }
    Step "Finished. Results in $Out"
}
finally {
    [void][Spell.Power]::SetThreadExecutionState($ES_CONTINUOUS)
    if ($llama -and -not $llama.HasExited) { Stop-Tree $llama.Id }
    if ($logger -and -not $logger.HasExited) { Stop-Tree $logger.Id }  # with its nvidia-smi and its shared-memory job
}
