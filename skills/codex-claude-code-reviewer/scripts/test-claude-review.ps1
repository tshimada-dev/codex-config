#requires -Version 7.3
param([switch]$FixtureWorker)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Strip all caller Git overrides before any fixture commands. Keep the caller's
# environment intact even if compilation, Git or a test assertion fails.
$start = [Diagnostics.ProcessStartInfo]::new()
$gitKeys = @($start.Environment.Keys -like 'GIT_*')
if (-not $FixtureWorker) {
    foreach ($key in $gitKeys) { [void]$start.Environment.Remove($key) }
    $start.FileName = Join-Path $PSHOME $(if ($IsWindows) { 'pwsh.exe' } else { 'pwsh' })
    foreach ($arg in '-NoProfile', '-NonInteractive', '-File', $PSCommandPath, '-FixtureWorker') {
        $start.ArgumentList.Add($arg)
    }
    $worker = [Diagnostics.Process]::Start($start)
    try {
        $worker.WaitForExit()
        if ($worker.ExitCode -ne 0) { throw "Claude fixture failed with exit code $($worker.ExitCode)." }
    }
    finally { $worker.Dispose() }
    return
}
if ($gitKeys.Count) { throw 'Fixture worker inherited Git overrides.' }
$helper = Join-Path $PSScriptRoot 'invoke-claude-review.ps1'
$gitExe = (Get-Command git -CommandType Application | Select-Object -First 1).Source
$originalPath = $env:PATH
$originalFixture = $env:CODEX_REVIEW_TEST_DIR
$fixture = [IO.Directory]::CreateTempSubdirectory('claude-review-test-').FullName
$repo = Join-Path $fixture 'repo'
$capture = Join-Path $fixture 'stdin.bin'
$nativeName = if ($IsWindows) { 'claude.exe' } else { 'claude' }
$native = Join-Path $fixture $nativeName

function Assert-Refused([scriptblock]$Action, [string]$Pattern) {
    try { & $Action }
    catch {
        if ($_.Exception.Message -match $Pattern) { return }
        throw
    }
    throw "Missing refusal matching $Pattern"
}

# Compile a local, network-free recorder. No test-only transport in the helper.
function New-FixtureExecutable {
    if ($IsWindows) {
        $src = Join-Path $fixture 'fixture.cs'
        Set-Content -LiteralPath $src -Value @'
using System;
using System.IO;
class Fixture {
    static int Main(string[] args) {
        string dir = Environment.GetEnvironmentVariable("CODEX_REVIEW_TEST_DIR");
        File.WriteAllText(Path.Combine(dir, "cwd"), Environment.CurrentDirectory);
        File.WriteAllLines(Path.Combine(dir, "args"), args);
        using (var f = File.Create(Path.Combine(dir, "stdin.bin"))) Console.OpenStandardInput().CopyTo(f);
        Console.WriteLine("fixture response");
        return File.Exists(Path.Combine(dir, "fail")) ? 17 : 0;
    }
}
'@
        & "$env:WINDIR/Microsoft.NET/Framework/v4.0.30319/csc.exe" /nologo /noconfig "/out:$native" $src
    }
    else {
        $src = Join-Path $fixture 'fixture.c'
        Set-Content -LiteralPath $src -Value @'
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    char cwd[4096];
    if (!getcwd(cwd, sizeof cwd) || chdir(getenv("CODEX_REVIEW_TEST_DIR"))) return 1;
    FILE *f = fopen("cwd", "w"); fputs(cwd, f); fclose(f);
    f = fopen("args", "w");
    for (int i = 1; i < argc; ++i) fprintf(f, "%s\n", argv[i]);
    fclose(f);
    f = fopen("stdin.bin", "wb");
    for (int c; (c = getchar()) != EOF;) fputc(c, f);
    fclose(f);
    puts("fixture response");
    return access("fail", F_OK) == 0 ? 17 : 0;
}
'@
        & cc -o $native $src
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not compile local fixture' }
}

try {
    New-FixtureExecutable
    $env:CODEX_REVIEW_TEST_DIR = $fixture
    Set-Alias -Scope Local -Name git -Value $gitExe
    function Invoke-FixtureTrap { throw 'Untrusted alias or function invoked' }
    Set-Alias -Scope Local -Name claude -Value Invoke-FixtureTrap
    # Even a PATH fallback can find only the recorder.
    $env:PATH = $fixture
    $PSNativeCommandUseErrorActionPreference = $true
    $empty = [IO.Directory]::CreateDirectory((Join-Path $fixture 'empty')).FullName
    $env:GIT_CONFIG_NOSYSTEM = '1'
    $env:GIT_CONFIG_GLOBAL = Join-Path $empty 'no-global-config'
    $env:GIT_ATTR_NOSYSTEM = '1'
    $env:GIT_CONFIG_COUNT = '0'
    git init -q "--template=$empty" $repo
    if (-not [IO.File]::Exists((Join-Path $repo '.git/config'))) { throw 'Missing disposable Git repository.' }
    git -C $repo config --local core.hooksPath $empty
    $source = Join-Path $repo 'selected file.txt'
    Set-Content -LiteralPath $source -Value 'included staged'
    New-Item -ItemType Directory -Path (Join-Path $repo 'other') | Out-Null
    Set-Content -LiteralPath (Join-Path $repo 'other/notes.txt') -Value 'excluded staged'
    git -C $repo add -- 'selected file.txt' 'other/notes.txt'
    Add-Content -LiteralPath $source -Value 'included unstaged'
    Add-Content -LiteralPath (Join-Path $repo 'other/notes.txt') -Value 'excluded unstaged'
    Set-Content -LiteralPath (Join-Path $repo 'untracked.txt') -Value 'excluded untracked'
    $options = @{ RepoPath = $repo; ReviewPath = @('selected file.txt') }
    $PSNativeCommandUseErrorActionPreference = $false
    $PSNativeCommandArgumentPassing = 'Legacy'
    Assert-Refused { & $helper -RepoPath $repo } 'ReviewPath'
    foreach ($unsafe in @('.', '../outside', 'other', ':(glob)*', '.env.local', '.ssh/config', 'untracked.txt')) {
        Assert-Refused { & $helper -RepoPath $repo -ReviewPath $unsafe -Run } 'path|sensitive|no .*diff'
    }
    Assert-Refused { & $helper @options -Scope 'token: placeholder' -Run } 'sensitive'
    Assert-Refused { & $helper @options -ExtraPrompt '{"password":"placeholder"}' -Run } 'sensitive'
    Assert-Refused { & $helper @options -MaxPromptChars 1 -Run } 'MaxPromptChars'
    $options.Scope = "regression`r`ncheck"
    $options.ExtraPrompt = "追加`ncontext"
    $preview = & $helper @options
    $promptFile = @($preview)[0] -replace '^Prompt written to: ', ''
    $promptDir = [IO.Directory]::GetParent($promptFile)
    try {
        if ($promptDir.Name -notlike 'codex-claude-code-review-*') { throw 'No private preview directory' }
        if (-not $IsWindows -and (([int][IO.File]::GetUnixFileMode($promptFile) -ne 384) -or
            ([int][IO.File]::GetUnixFileMode($promptDir.FullName) -ne 448))) {
            throw 'Expected private preview file (0600) and directory (0700)'
        }
        $prompt = Get-Content -Raw -LiteralPath $promptFile
        $expected = (Get-FileHash -Algorithm SHA256 -LiteralPath $promptFile).Hash
    }
    finally {
        Remove-Item -LiteralPath $promptFile
        if ($promptDir.Name -like 'codex-claude-code-review-*') { $promptDir.Delete() }
    }
    if (Test-Path -LiteralPath $capture) { throw 'Unexpected external invocation' }
    if ("Prompt SHA256: $expected" -notin @($preview)) { throw 'Preview hash does not match file bytes' }
    if (-not $prompt.Contains($options.Scope) -or -not $prompt.Contains($options.ExtraPrompt) -or
        $prompt -notmatch 'included staged' -or $prompt -notmatch 'included unstaged' -or
        $prompt -match 'excluded|notes.txt|untracked.txt|claude-review-test-') { throw 'Incorrect review scope' }
    Assert-Refused { & $helper @options -Run } 'ExpectedPromptSha256'
    Assert-Refused { & $helper @options -Run -ExpectedPromptSha256 ('0' * 64) } 'preview.*match'
    $options.ExpectedPromptSha256 = $expected
    $original = [IO.File]::ReadAllBytes($source)
    Add-Content -LiteralPath $source -Value 'later edit'
    Assert-Refused { & $helper @options -Run } 'preview.*match'
    [IO.File]::WriteAllBytes($source, $original)
    foreach ($key in 'Scope', 'ExtraPrompt') {
        $saved = $options[$key]
        $options[$key] = if ($key -eq 'Scope') { $saved.ReplaceLineEndings("`n") } else { $saved + ' changed' }
        Assert-Refused { & $helper @options -Run } 'preview.*match'
        $options[$key] = $saved
    }
    if (Test-Path -LiteralPath $capture) { throw 'Invoked CLI without a matching preview' }
    Assert-Refused { & $helper @options -Run } 'ClaudeExecutable'
    $pin = (Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash
    foreach ($bad in 'claude', 'Invoke-FixtureTrap', './claude', (Join-Path $fixture 'claude.ps1'), (Join-Path $fixture 'claude.cmd')) {
        Assert-Refused { & $helper @options -Run -ClaudeExecutable $bad -ExpectedClaudeSha256 $pin } 'ClaudeExecutable'
    }
    Assert-Refused { & $helper @options -Run -ClaudeExecutable $native } 'ExpectedClaudeSha256'
    Assert-Refused { & $helper @options -Run -ClaudeExecutable $native -ExpectedClaudeSha256 ('0' * 64) } 'executable.*hash'
    $wrapper = Join-Path $repo $nativeName
    Set-Content -LiteralPath $wrapper -Value "#!/bin/sh`nexit 1"
    $wrapperHash = (Get-FileHash -LiteralPath $wrapper).Hash
    Assert-Refused { & $helper @options -Run -ClaudeExecutable $wrapper -ExpectedClaudeSha256 $wrapperHash } 'native'
    $link = Join-Path $fixture 'link'
    $linkKind = if ($IsWindows) { 'Junction' } else { 'SymbolicLink' }
    $bin = New-Item -ItemType Directory -Path (Join-Path $fixture 'bin')
    Copy-Item -LiteralPath $native -Destination $bin.FullName
    New-Item -ItemType $linkKind -Path $link -Target $bin.FullName | Out-Null
    Assert-Refused { & $helper @options -Run -ClaudeExecutable (Join-Path $link $nativeName) -ExpectedClaudeSha256 $pin } 'link'
    if (Test-Path -LiteralPath $capture) { throw 'Launched an unverified executable' }
    $options.ClaudeExecutable = $native
    $options.ExpectedClaudeSha256 = $pin
    $OutputEncoding = [Text.Encoding]::ASCII
    $result = & $helper @options -Run
    $argv = @(Get-Content -LiteralPath (Join-Path $fixture 'args'))
    $cwd = Get-Content -Raw -LiteralPath (Join-Path $fixture 'cwd')
    $inputHash = (Get-FileHash -LiteralPath $capture).Hash
    if ($result -cne 'fixture response') { throw 'Incorrect CLI response' }
    if ($cwd -eq $repo) { throw 'CLI launched in the worktree' }
    if ($inputHash -ne $expected) {
        throw 'CLI input differs from the reviewed preview'
    }
    $tools = [array]::IndexOf($argv, '--tools')
    $deny = [array]::IndexOf($argv, '--disallowedTools')
    $sources = [array]::IndexOf($argv, '--setting-sources')
    if ($tools -lt 0 -or $argv[$tools + 1] -cne '' -or $deny -lt 0 -or $argv[$deny + 1] -cne 'mcp__*' -or
        $sources -lt 0 -or $argv[$sources + 1] -cne '' -or '{"disableAllHooks":true}' -notin $argv -or
        '--strict-mcp-config' -notin $argv -or '--disable-slash-commands' -notin $argv) { throw 'Missing tool restrictions' }
    New-Item -ItemType File -Path (Join-Path $fixture 'fail') | Out-Null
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
    foreach ($key in 'GIT_CONFIG_NOSYSTEM', 'GIT_CONFIG_GLOBAL', 'GIT_ATTR_NOSYSTEM', 'GIT_CONFIG_COUNT') {
        [Environment]::SetEnvironmentVariable($key, $null)
    }
    $env:PATH = $originalPath
    $env:CODEX_REVIEW_TEST_DIR = $originalFixture
    $target = (Resolve-Path -LiteralPath $fixture).ProviderPath
    if ($target -ceq $fixture -and (Split-Path -Leaf $target) -like 'claude-review-test-*') {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
}
