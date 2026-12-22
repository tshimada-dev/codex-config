[CmdletBinding()]
param(
    [string]$Fixture,
    [string]$Scenario
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$waiter = Join-Path $PSScriptRoot 'wait_and_execute.ps1'

if ($Fixture) {
    # Run the actual entry point in an isolated shell, with no desktop or real cleaner.
    $plan = Join-Path $Fixture 'plan.json'
    $settledFlag = Join-Path $Fixture 'settled'
    function Get-Process {
        if ($Scenario -eq 'timeout' -or ($Scenario -eq 'restart' -and [IO.File]::Exists($settledFlag))) {
            [pscustomobject]@{ ProcessName = 'codex' }
        }
    }
    function Start-Sleep {
        param([int]$Seconds)
        [IO.File]::WriteAllText($settledFlag, 'yes')
        if ($Scenario -eq 'changed') { [IO.File]::AppendAllText($plan, 'altered') }
    }
    $digest = (Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash.ToLowerInvariant()
    $options = @{
        Execute = $true
        CodexHome = $Fixture
        BaselinePlan = $plan
        BaselineSha256 = $digest
        OutputDir = (Join-Path $Fixture 'result')
        Cutoff = '2026-12-01T00:00:00Z'
        CleanupScript = (Join-Path $Fixture 'fake.py')
        ApprovedLatestIds = 'id-a,id-b'
        WaitHours = 0
    }
    switch ($Scenario) {
        'malformed' { $options.BaselineSha256 = 'bad' }
        'mismatch' { $options.BaselineSha256 = '0' * 64 }
        'missing' { $options.Remove('BaselineSha256') }
        'linked' { $options.RunnerLog = Join-Path $Fixture 'linked/log' }
        'linked-status' { $options.StatusPath = Join-Path $Fixture 'linked/status' }
        'success' { $options.BaselineSha256 = $digest.ToUpperInvariant() }
    }
    & $waiter @options
    exit $LASTEXITCODE
}

$hostPath = (Get-Process -Id $PID).Path
$root = Join-Path ([IO.Path]::GetTempPath()) ('waiter-' + [guid]::NewGuid().ToString('N'))
$fake = @'
import hashlib
from pathlib import Path
import sys

root = Path(__file__).parent
(root / "invoked").touch()
args = sys.argv[1:]
plan = Path(args[args.index("--baseline") + 1])
digest = hashlib.sha256(plan.read_bytes()).hexdigest()
assert args[args.index("--baseline-sha256") + 1] == (digest.upper() if root.name == "success" else digest)
assert [a for a in args if a.startswith("--approve-latest-id=")] == ["--approve-latest-id=id-a", "--approve-latest-id=id-b"]
print("offline runner")
if root.name == "native-failure":
    print("fixture error", file=sys.stderr)
    sys.exit(23)
if root.name == "success":
    Path(args[args.index("--output-dir") + 1]).mkdir()
'@

function Test-WaiterCase {
    param([string]$Name, [int]$ExitCode, [string]$Status)

    $dir = Join-Path $root $Name
    [void][IO.Directory]::CreateDirectory($dir)
    $plan = Join-Path $dir 'plan.json'
    [IO.File]::WriteAllText($plan, '{}')
    [IO.File]::WriteAllText((Join-Path $dir 'fake.py'), $fake)
    $log = "$plan.runner.log"
    $state = "$plan.status.txt"
    if ($Name -eq 'existing-log') { [IO.File]::WriteAllText($log, 'preserve') }
    if ($Name -eq 'existing-status') { [IO.File]::WriteAllText($state, 'preserve') }
    if ($Name -eq 'duplicate') { [void][IO.Directory]::CreateDirectory((Join-Path $dir 'result')) }
    if ($Name -like 'linked*') {
        $physical = Join-Path $dir 'physical'
        [void][IO.Directory]::CreateDirectory($physical)
        $kind = if ($env:OS -eq 'Windows_NT') { 'Junction' } else { 'SymbolicLink' }
        New-Item -ItemType $kind -Path (Join-Path $dir 'linked') -Target $physical | Out-Null
    }
    $ErrorActionPreference = 'Continue'
    $output = & $hostPath -NoProfile -NonInteractive -File $PSCommandPath -Fixture $dir -Scenario $Name 2>&1
    $actual = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($actual -ne $ExitCode) { throw "$Name expected exit $ExitCode, got $actual. $output" }
    if ($Status -and [IO.File]::ReadAllText($state) -notmatch $Status) {
        throw "$Name expected $Status, got $([IO.File]::ReadAllText($state)). $output"
    }
    if ((Test-Path -LiteralPath (Join-Path $dir 'invoked')) -ne ($Name -in @('success', 'skipped', 'native-failure'))) {
        throw "$Name unexpected runner invocation state"
    }
    if ($Name -eq 'existing-log' -and [IO.File]::ReadAllText($log) -ne 'preserve') { throw 'Overwrote existing log' }
    if ($Name -like 'linked*' -and @(Get-ChildItem -LiteralPath $physical -Force).Count) { throw 'Wrote through a link' }
    if ($Name -eq 'native-failure' -and [IO.File]::ReadAllText($log) -notmatch 'fixture error') { throw 'Lost native stderr' }
}

try {
    Test-WaiterCase 'success' 0 'cleanup-succeeded'
    Test-WaiterCase 'skipped' 0 'cleanup-skipped'
    Test-WaiterCase 'native-failure' 23 'cleanup-failed .*exit_code=23'
    Test-WaiterCase 'malformed' 1 'cleanup-failed reason=baseline'
    Test-WaiterCase 'mismatch' 1 'cleanup-failed reason=baseline'
    Test-WaiterCase 'changed' 1 'cleanup-failed reason=baseline'
    Test-WaiterCase 'timeout' 1 'cleanup-failed reason=timeout'
    Test-WaiterCase 'restart' 1 'cleanup-failed reason=app-restarted'
    Test-WaiterCase 'duplicate' 1 'cleanup-failed reason=output'
    Test-WaiterCase 'existing-log' 1 'cleanup-failed reason=runner-log'
    Test-WaiterCase 'existing-status' 1 '^preserve$'
    Test-WaiterCase 'linked' 1 'cleanup-failed reason=runner-log'
    Test-WaiterCase 'linked-status' 1 ''
    Test-WaiterCase 'missing' 1 ''
    Write-Host 'Offline waiter regression tests passed.'
}
finally {
    if ((Test-Path -LiteralPath $root) -and (Resolve-Path -LiteralPath $root).Path -eq [IO.Path]::GetFullPath($root)) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
# Expected negative cases must not leak a native exit code to the CI runner.
exit 0
