[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [switch]$Execute,
    [Parameter(Mandatory = $true)]
    [string]$CodexHome,
    [Parameter(Mandatory = $true)]
    [string]$BaselinePlan,
    [Parameter(Mandatory = $true)]
    [string]$BaselineSha256,
    [Parameter(Mandatory = $true)]
    [string]$OutputDir,
    [Parameter(Mandatory = $true)]
    [string]$Cutoff,
    [string]$ApprovedLatestIds,
    [string]$CleanupScript = (Join-Path $PSScriptRoot 'cleanup_stale_codex_sessions.py'),
    [string]$StatusPath = ($BaselinePlan + '.status.txt'),
    [string]$RunnerLog = ($BaselinePlan + '.runner.log'),
    [int]$WaitHours = 12
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-PhysicalFilePath {
    param([string]$Path)
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    $parent = [IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($full))
    while ($null -ne $parent) {
        if (-not $parent.Exists -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Missing or linked parent directory: $parent"
        }
        $parent = $parent.Parent
    }
    if ($env:OS -eq 'Windows_NT' -and ($full.Substring([IO.Path]::GetPathRoot($full).Length).Contains(':') -or
        $full -match '^\\\\[?.]\\|\\(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)')) {
        throw 'Device and alternate data stream paths are not allowed.'
    }
    return $full
}

function New-RunWriter {
    param([string]$Path)
    $full = Get-PhysicalFilePath $Path
    # Reserve once. Never reopen an existing path by name for truncation or redirection.
    $file = [IO.File]::Open($full, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    $writer = [IO.StreamWriter]::new($file, [Text.UTF8Encoding]::new($false))
    $writer.AutoFlush = $true
    return $writer
}

function Assert-ReviewedBaseline {
    $full = Get-PhysicalFilePath $BaselinePlan
    if ($BaselineSha256 -notmatch '\A[0-9a-f]{64}\z' -or -not [IO.File]::Exists($full) -or
        ([IO.File]::GetAttributes($full) -band [IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash -ne $BaselineSha256) {
        throw 'Baseline must be a plain file matching the reviewed SHA-256.'
    }
}

function Write-Status {
    param([string]$Message)
    $line = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'), $Message
    $statusWriter.BaseStream.Position = 0
    $statusWriter.WriteLine($line)
    $statusWriter.BaseStream.SetLength($statusWriter.BaseStream.Position)
}

function Get-CodexAppProcesses {
    @(Get-Process -ErrorAction Stop | Where-Object {
        $_.ProcessName -in @('ChatGPT', 'codex', 'codex-code-mode-host')
    })
}

$statusWriter = $null
$logWriter = $null
$exitCode = 1
$reason = 'status-path'
try {
    $statusWriter = New-RunWriter $StatusPath
    $reason = 'runner-log'
    $logWriter = New-RunWriter $RunnerLog
    $reason = 'preflight'
    if (-not $Execute) { throw 'The explicit -Execute switch is required.' }
    $Python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $reason = 'output'
    if (Test-Path -LiteralPath $OutputDir) { throw "Output already exists: $OutputDir" }
    $reason = 'baseline'
    Assert-ReviewedBaseline

    $reason = 'process-check'
    $deadline = (Get-Date).AddHours($WaitHours)
    while ($true) {
        $running = @(Get-CodexAppProcesses)
        if ($running.Count -eq 0) { break }
        if ((Get-Date) -ge $deadline) {
            $reason = 'timeout'
            throw "Timed out waiting $WaitHours hours for the Codex app to exit."
        }
        Write-Status ("waiting-for-app-exit process_count={0}" -f $running.Count)
        Start-Sleep -Seconds 2
    }

    Write-Status 'app-exited; allowing file handles to settle'
    Start-Sleep -Seconds 3
    $reason = 'baseline'
    Assert-ReviewedBaseline
    $reason = 'process-check'
    if (@(Get-CodexAppProcesses).Count -ne 0) {
        $reason = 'app-restarted'
        throw 'Codex restarted while cleanup was preparing; no changes were made.'
    }

    $reason = 'executor'
    Write-Status 'cleanup-started'
    $approvalArgs = @()
    if ($ApprovedLatestIds) {
        foreach ($threadId in $ApprovedLatestIds.Split(',')) {
            $approvalArgs += "--approve-latest-id=$threadId"
        }
    }
    # Windows PowerShell treats redirected native stderr as ErrorRecords. Keep the native exit code.
    $ErrorActionPreference = 'Continue'
    & $Python $CleanupScript --root $CodexHome --cutoff $Cutoff --execute --ack-app-stopped `
        --baseline $BaselinePlan --baseline-sha256 $BaselineSha256 --output-dir $OutputDir @approvalArgs 2>&1 |
        ForEach-Object { $logWriter.WriteLine([string]$_) }
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -ne 0) {
        $exitCode = $LASTEXITCODE
        throw "Executor returned exit code $exitCode."
    }
    if (Test-Path -LiteralPath $OutputDir -PathType Container) {
        Write-Status 'cleanup-succeeded; quarantine retained pending post-restart verification'
    }
    else {
        Write-Status 'cleanup-skipped; no candidates or meaningful database reclaim'
    }
    $exitCode = 0
}
catch {
    if ($statusWriter) { Write-Status "cleanup-failed reason=$reason exit_code=$exitCode" }
    [Console]::Error.WriteLine($_.Exception.Message)
}
finally {
    if ($logWriter) { $logWriter.Dispose() }
    if ($statusWriter) { $statusWriter.Dispose() }
}
exit $exitCode
