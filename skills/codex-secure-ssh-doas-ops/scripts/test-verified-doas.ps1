#requires -Version 7.3
# Run the emitted command through a local shell in a disposable directory.
# Remove the doas prefix before execution. No SSH or elevation.
$ErrorActionPreference = 'Stop'
$builder = Join-Path $PSScriptRoot 'new-verified-doas-command.ps1'
$sh = if ($IsWindows) { Join-Path $env:ProgramFiles 'Git/bin/sh.exe' } else { '/bin/sh' }
$payload = [Text.Encoding]::UTF8.GetBytes("set -eu`nprintf ok > ran`n")
$hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($payload))
try {
    & $builder -ReviewedBytes $payload -ExpectedSha256 ('0' * 64)
    throw 'Expected local rejection'
} catch { if ($_.Exception.Message -notmatch 'digest mismatch') { throw } }
foreach ($invalid in @("`u{FEFF}set -eu`nfalse`nprintf bad > ran`n", "#!/bin/sh`n`u{FEFF}set -eu`nfalse`ntrue`n")) {
    $data = [Text.Encoding]::UTF8.GetBytes($invalid)
    try {
        $null = & $builder -ReviewedBytes $data -ExpectedSha256 ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($data)))
        throw 'Accepted a byte order mark'
    } catch { if ($_.Exception.Message -notmatch 'BOM') { throw } }
}
$launch = & $builder -ReviewedBytes $payload -ExpectedSha256 $hash
$fixture = [IO.Directory]::CreateTempSubdirectory('doas-fixture-').FullName
$oldCdPath = $env:CDPATH
function Invoke-OfflineLaunch($Launch, [string]$Name, [int]$ExpectedExit) {
    $prefix = '/usr/bin/doas /usr/bin/env -i /bin/sh -c '
    if ($Launch.Directory -cnotmatch '^/run/codex-[a-f0-9]{32}$' -or !$Launch.Command.StartsWith($prefix)) {
        throw 'Missing trusted launcher or unsafe directory'
    }
    # Strip elevation and inject a hostile CDPATH into the inner shell.
    $cmd = $Launch.Command.Substring($prefix.Length).Replace($Launch.Directory, '"$PWD/' + $Name + '"')
    if ($cmd.Contains('/run/') -or $cmd.Contains('doas ')) { throw 'Unsafe fixture' }
    & $sh -c ("/bin/sh -c " + $cmd) 2>$null
    if ($LASTEXITCODE -ne $ExpectedExit) { throw "Unexpected exit for $Name ($LASTEXITCODE)" }
}
function Assert-Mode([string]$Path, [string]$Expected) {
    if ($IsLinux) {
        $actual = & /usr/bin/stat -c '%a' -- $Path
        if ($LASTEXITCODE -ne 0 -or $actual -ne $Expected) { throw "Unsafe mode for $Path ($actual)" }
    }
}
Push-Location -LiteralPath $fixture
try {
    $PSNativeCommandUseErrorActionPreference = $false
    $PSNativeCommandArgumentPassing = 'Standard'
    New-Item -ItemType Directory -Path 'decoy/work' -Force | Out-Null
    $env:CDPATH = '../decoy'
    Invoke-OfflineLaunch $launch stage 0
    if (!(Test-Path ./stage/work/ran) -or !(Test-Path ./stage/success) -or (Get-ChildItem ./decoy/work -Force)) {
        throw 'Valid launch escaped the intended directory or failed'
    }
    Assert-Mode stage 711
    Assert-Mode stage/work 700
    Assert-Mode stage/work/install.sh 600
    Invoke-OfflineLaunch $launch stage 1
    $launch.Command = $launch.Command.Replace($hash.ToLowerInvariant(),('0' * 64))
    Invoke-OfflineLaunch $launch tampered 1
    if ((Test-Path ./tampered/work/ran) -or (Test-Path ./tampered/success)) { throw 'Tampered payload accepted' }
    foreach ($case in @(
        @{ Name='unchecked'; Script="false`nprintf bad > ran`n"; Code=1 },
        @{ Name='failed'; Script="exit 17`n"; Code=17 },
        @{ Name='invalid'; Script="printf bad > ran`nif then`n"; Code=2 }
    )) {
        $bytes = [Text.Encoding]::UTF8.GetBytes($case.Script)
        $bad = & $builder -ReviewedBytes $bytes -ExpectedSha256 ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)))
        Invoke-OfflineLaunch $bad $case.Name $case.Code
        if ((Test-Path "$($case.Name)/success") -or (Test-Path "$($case.Name)/work/ran")) { throw 'Failed script had effects' }
        Assert-Mode $case.Name 700
        Assert-Mode "$($case.Name)/work" 700
    }
    Write-Output 'Offline verified launch checks passed.'
} finally {
    $env:CDPATH = $oldCdPath
    Pop-Location
    $resolved = (Resolve-Path -LiteralPath $fixture).ProviderPath
    if ($resolved -ceq $fixture -and (Split-Path -Leaf $resolved) -like 'doas-fixture-*') {
        Remove-Item -LiteralPath $resolved -Force -Recurse
    }
}
# Do not propagate the intentional failures to the Actions pwsh wrapper.
exit 0
