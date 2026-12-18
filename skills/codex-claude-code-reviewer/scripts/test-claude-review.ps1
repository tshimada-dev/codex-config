#requires -Version 7.3
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$helper = Join-Path $PSScriptRoot 'invoke-claude-review.ps1'
$fixture = [IO.Directory]::CreateTempSubdirectory('claude-review-test-').FullName
$repo = Join-Path $fixture 'repo'
$capture = Join-Path $fixture 'capture.json'

function Assert-Refused([scriptblock]$Action, [string]$Pattern) {
    try { & $Action }
    catch {
        if ($_.Exception.Message -match $Pattern) { return }
        throw
    }
    throw "Missing refusal matching $Pattern"
}

# Shadow the CLI even when installed. Let a native process record argv and stdin.
function claude {
    $input | & python -c @'
import json, os, sys
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump([sys.argv[3:], sys.stdin.buffer.read().decode("utf-8"), os.getcwd()], f)
print("fixture response")
sys.exit(int(sys.argv[2]))
'@ $capture $exitCode @args
}

try {
    $PSNativeCommandUseErrorActionPreference = $true
    git init -q $repo
    $source = Join-Path $repo 'selected file.txt'
    Set-Content -LiteralPath $source -Value 'included staged'
    New-Item -ItemType Directory -Path (Join-Path $repo 'other') | Out-Null
    Set-Content -LiteralPath (Join-Path $repo 'other/notes.txt') -Value 'excluded staged'
    git -C $repo add -- 'selected file.txt' 'other/notes.txt'
    Add-Content -LiteralPath $source -Value 'included unstaged'
    Add-Content -LiteralPath (Join-Path $repo 'other/notes.txt') -Value 'excluded unstaged'
    Set-Content -LiteralPath (Join-Path $repo 'untracked.txt') -Value 'excluded untracked'
    $options = @{ RepoPath = $repo; ReviewPath = @('selected file.txt') }
    $exitCode = 0
    $PSNativeCommandUseErrorActionPreference = $false
    $PSNativeCommandArgumentPassing = 'Legacy'
    Assert-Refused { & $helper -RepoPath $repo } 'ReviewPath'
    foreach ($unsafe in @('.', '../outside', 'other', ':(glob)*', '.env.local', '.ssh/config', 'untracked.txt')) {
        Assert-Refused { & $helper -RepoPath $repo -ReviewPath $unsafe -Run } 'path|sensitive|no .*diff'
    }
    Assert-Refused { & $helper @options -Scope 'token: placeholder' -Run } 'sensitive'
    Assert-Refused { & $helper @options -ExtraPrompt '{"password":"placeholder"}' -Run } 'sensitive'
    Assert-Refused { & $helper @options -MaxPromptChars 1 -Run } 'MaxPromptChars'
    $preview = & $helper @options
    $promptFile = @($preview)[0] -replace '^Prompt written to: ', ''
    $prompt = Get-Content -Raw -LiteralPath $promptFile
    Remove-Item -LiteralPath $promptFile
    if (Test-Path -LiteralPath $capture) { throw 'Unexpected external invocation' }
    if ($prompt -notmatch 'included staged' -or $prompt -notmatch 'included unstaged' -or
        $prompt -match 'excluded|notes.txt|untracked.txt|claude-review-test-') { throw 'Incorrect review scope' }
    $result = & $helper @options -Run
    $argv, $body, $cwd = Get-Content -Raw -LiteralPath $capture | ConvertFrom-Json
    if ($result -cne 'fixture response') { throw 'Incorrect CLI response' }
    if ($cwd -eq $repo) { throw 'CLI launched in the worktree' }
    # The PowerShell source uses CRLF even on Unix, where Python stdin can preserve it.
    if ($body.TrimEnd().ReplaceLineEndings("`n") -cne $prompt.TrimEnd().ReplaceLineEndings("`n")) {
        throw 'CLI input differs from the reviewed preview'
    }
    $tools = [array]::IndexOf($argv, '--tools')
    $deny = [array]::IndexOf($argv, '--disallowedTools')
    $sources = [array]::IndexOf($argv, '--setting-sources')
    if ($tools -lt 0 -or $argv[$tools + 1] -cne '' -or $deny -lt 0 -or $argv[$deny + 1] -cne 'mcp__*' -or
        $sources -lt 0 -or $argv[$sources + 1] -cne '' -or '{"disableAllHooks":true}' -notin $argv -or
        '--strict-mcp-config' -notin $argv -or '--disable-slash-commands' -notin $argv) { throw 'Missing tool restrictions' }
    $exitCode = 17
    $response = Join-Path $fixture 'response.txt'
    Assert-Refused { & $helper @options -Run -OutFile $response } 'exit code 17'
    if (Test-Path -LiteralPath $response) { throw 'Published failed review' }
    $PSNativeCommandArgumentPassing = 'Standard'
    $PSNativeCommandUseErrorActionPreference = $true
    Set-Content -LiteralPath $source -Value 'password = placeholder', 'before'
    git -C $repo add -- 'selected file.txt'
    git -C $repo -c user.name=Fixture -c user.email=fixture@example.invalid -c commit.gpgsign=false commit -qm fixture
    Set-Content -LiteralPath $source -Value 'password = placeholder', 'after'
    Assert-Refused { & $helper @options -Run } 'sensitive'
    Write-Output 'Claude review fixture checks passed.'
}
finally {
    $target = (Resolve-Path -LiteralPath $fixture).ProviderPath
    if ($target -ceq $fixture -and (Split-Path -Leaf $target) -like 'claude-review-test-*') {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
}
