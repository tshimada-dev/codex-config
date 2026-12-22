#requires -Version 7.0
[CmdletBinding()]
param([switch]$IsolatedFixture)

$ErrorActionPreference = "Stop"
# Keep caller state untouched, including repository/index overrides inherited from
# hooks. Never run fixture Git commands in a process with caller Git settings.
if (-not $IsolatedFixture) {
    $start = [Diagnostics.ProcessStartInfo]::new((Get-Process -Id $PID).Path)
    $start.UseShellExecute = $false
    foreach ($key in @($start.Environment.Keys)) {
        if ($key -like "GIT_*") { [void]$start.Environment.Remove($key) }
    }
    foreach ($argument in "-NoProfile", "-NonInteractive", "-File", $PSCommandPath, "-IsolatedFixture") {
        $start.ArgumentList.Add($argument)
    }
    $child = [Diagnostics.Process]::Start($start)
    try {
        $child.WaitForExit()
        if ($child.ExitCode -ne 0) { throw "Isolated installer guard tests failed." }
    }
    finally { $child.Dispose() }
    exit 0
}
if (@([Environment]::GetEnvironmentVariables().Keys | Where-Object { $_ -like "GIT_*" }).Count) {
    throw "Unexpected Git environment in installer fixture"
}
$tempRoot = (Resolve-Path -LiteralPath ([IO.Path]::GetTempPath())).ProviderPath
$testRoot = Join-Path $tempRoot ("codex-install-" + [Guid]::NewGuid().ToString("N"))
$env:GIT_CONFIG_NOSYSTEM = "1"
$env:GIT_CONFIG_GLOBAL = Join-Path $testRoot "empty.gitconfig"
$env:GIT_TEMPLATE_DIR = Join-Path $testRoot "empty-template"
$env:GIT_CONFIG_COUNT = "1"
$env:GIT_CONFIG_KEY_0 = "core.hooksPath"
$env:GIT_CONFIG_VALUE_0 = Join-Path $testRoot "no-hooks"
$repo = Join-Path $testRoot "fixture repo"
$installer = Join-Path $repo "scripts/install.ps1"
$destination = Join-Path $testRoot "codex home"
$lock = Join-Path $destination ".codex-config-install.lock"
$manifest = Join-Path $destination ".codex-config-managed-files"
$relative = "skills/codex-test/資料 一覧.md"
$installed = Join-Path $destination $relative
$profileName = "確認 用.config.toml"

function Invoke-FixtureGit {
    & git -C $repo @args
    if ($LASTEXITCODE -ne 0) { throw "Fixture git failed: $args" }
}

function Assert-Refused {
    param([scriptblock]$Action, [string]$Expected)
    try { & $Action }
    catch {
        if ($_.Exception.Message -notlike "*$Expected*") { throw }
        return
    }
    throw "Expected refusal matching '$Expected'"
}

function Assert-PruneBarrier {
    param([string[]]$Paths, [string]$Reason)
    @{ schema_version = 1; source_commit = $commit; managed_files = $Paths } |
        ConvertTo-Json | Set-Content -LiteralPath $guardManifest
    $before = (Get-FileHash -LiteralPath $guardManifest).Hash
    Assert-Refused { & $installer -CodexHome $guardHome -Prune } $Reason
    if ((Get-FileHash -LiteralPath $guardManifest).Hash -ne $before -or
        (Test-Path -LiteralPath (Join-Path $guardHome "AGENTS.md"))) { throw "Partial install on refusal" }
}

try {
    New-Item -ItemType Directory -Path $env:GIT_TEMPLATE_DIR -Force | Out-Null
    foreach ($subdir in "scripts", "config/profiles", "skills/codex-test", "skills/codex-other", "skills/codex-new") {
        New-Item -ItemType Directory -Path (Join-Path $repo $subdir) -Force | Out-Null
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "install.ps1") -Destination $installer
    Copy-Item -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) ".gitignore") -Destination (Join-Path $repo ".gitignore")
    Set-Content -LiteralPath (Join-Path $repo "AGENTS.md") -Value "fixture"
    Set-Content -LiteralPath (Join-Path $repo "skills/codex-test/SKILL.md") -Value "fixture skill"
    $otherFile = "skills/codex-other/SKILL.md"
    Set-Content -LiteralPath (Join-Path $repo $otherFile) -Value "other skill"
    $newScript = "skills/codex-new/確認.ps1"
    $ignoreFile = "skills/codex-new/.gitignore"
    $keepFile = "skills/codex-new/.gitkeep"
    $newDoc = "skills/codex-new/SKILL.md"
    Set-Content -LiteralPath (Join-Path $repo ".gitattributes") -Value @("skills/codex-new/** text=auto eol=lf", "*.ps1 text eol=crlf")
    [IO.File]::WriteAllText((Join-Path $repo $newDoc), "new skill`r`n")
    [IO.File]::WriteAllText((Join-Path $repo $keepFile), "")
    $authDocs = "skills/codex-api-auth/references/auth"
    New-Item -ItemType Directory -Path (Join-Path $repo $authDocs) -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $repo "skills/codex-api-auth/SKILL.md") -Value "Authentication guide"
    Set-Content -LiteralPath (Join-Path $repo "$authDocs/setup.md") -Value "Setup guide"
    $setupDoc = "skills/codex-new/env-setup.md"
    [IO.File]::WriteAllText((Join-Path $repo $setupDoc), "setup`n")
    $dummyPaths = @(".env", ".env.local", "prod.env", "backup.env.local", "#.env#") |
        ForEach-Object { "skills/codex-new/$_" }
    foreach ($dummy in $dummyPaths) { [IO.File]::WriteAllBytes((Join-Path $repo $dummy), [byte[]]::new(0)) }
    [IO.File]::WriteAllText((Join-Path $repo $newScript), "Write-Output 1`n")
    Set-Content -LiteralPath (Join-Path $repo $ignoreFile) -Value "*.pyc"
    Set-Content -LiteralPath (Join-Path $repo $relative) -Value "managed"
    Set-Content -LiteralPath (Join-Path $repo "config/config.base.toml") -Value 'model = "fixture"'
    Set-Content -LiteralPath (Join-Path $repo "config/profiles/$profileName") -Value 'model = "profile"'
    Invoke-FixtureGit init -q
    Invoke-FixtureGit config core.quotePath true
    Invoke-FixtureGit add -- .gitattributes AGENTS.md skills config
    if (Invoke-FixtureGit ls-files -- @dummyPaths) { throw "Ordinary git add staged a dummy environment file" }
    Invoke-FixtureGit -c user.name=Fixture -c user.email=fixture@example.invalid -c commit.gpgSign=false commit -qm initial

    foreach ($name in @(
        "#.env#", "backup.env.local", "credentials.json", "auth.json", "AUTH.yaml", "oauth2.json",
        "auth.json.bak", "cookies.sqlite", "passwords.csv", "accessToken.json", "client_secret.json", "id_ed25519~"
    )) {
        $dummy = "skills/codex-new/$name"
        [IO.File]::WriteAllBytes((Join-Path $repo $dummy), [byte[]]::new(0))
        Invoke-FixtureGit add -f -- $dummy
        $trace = Join-Path $testRoot "fixture.git-trace"
        $env:GIT_TRACE = $trace.Replace("\", "/")
        try { Assert-Refused { & $installer -CodexHome $destination -WhatIf } "sensitive" }
        finally { $env:GIT_TRACE = $null }
        $commands = Get-Content -LiteralPath $trace -Raw
        if ($commands -notmatch "ls-files" -or $commands -match "--eol") { throw "Probed content before path screening" }
        Invoke-FixtureGit read-tree HEAD
    }

    & $installer -CodexHome $destination -WhatIf -Prune
    if (Test-Path -LiteralPath $destination) { throw "Preview created the destination" }

    # Simulate a manifest left by the Python promotion path before a normal -Prune.
    New-Item -ItemType Directory -Path (Split-Path -Parent $installed) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $repo $relative) -Destination $installed
    $skillFile = "skills/codex-test/SKILL.md"
    Copy-Item -LiteralPath (Join-Path $repo $skillFile) -Destination (Join-Path $destination $skillFile)
    New-Item -ItemType Directory -Path (Join-Path $destination "skills/codex-other") | Out-Null
    Copy-Item -LiteralPath (Join-Path $repo $otherFile) -Destination (Join-Path $destination $otherFile)
    $commit = Invoke-FixtureGit rev-parse HEAD
    $guardHome = Join-Path $testRoot "guard"
    $guardManifest = Join-Path $guardHome ".codex-config-managed-files"
    New-Item -ItemType Directory -Path (Join-Path $guardHome "skills/codex-test") -Force | Out-Null
    $privateFile = Join-Path $guardHome "personal.md"
    Set-Content -LiteralPath $privateFile -Value "private"
    Assert-PruneBarrier @("personal.md") "managed path"
    Assert-PruneBarrier @("rules/../personal.md") "managed path"
    if ((Get-Content -LiteralPath $privateFile) -cne "private") { throw "Pruned an unmanaged file" }
    $caseAlias = "skills/codex-test/skill.md"
    Set-Content -LiteralPath (Join-Path $guardHome $caseAlias) -Value "local edits"
    Assert-PruneBarrier @($caseAlias) "alias"
    if ((Get-Content -LiteralPath (Join-Path $guardHome $caseAlias)) -cne "local edits") { throw "Pruned case alias" }
    Remove-Item -LiteralPath (Join-Path $guardHome $caseAlias)
    $external = Join-Path $testRoot "outside"
    New-Item -ItemType Directory -Path $external | Out-Null
    $externalFile = Join-Path $external "old.md"
    Set-Content -LiteralPath $externalFile -Value "outside"
    $link = Join-Path $guardHome "rules"
    $linkKind = if ($IsWindows) { "Junction" } else { "SymbolicLink" }
    New-Item -ItemType $linkKind -Path $link -Target $external -ErrorAction Stop | Out-Null
    Assert-PruneBarrier @("rules/old.md") "link"
    Remove-Item -LiteralPath $link -Force
    $hardLink = Join-Path $guardHome $skillFile
    New-Item -ItemType HardLink -Path $hardLink -Target $externalFile | Out-Null
    Assert-Refused { & $installer -CodexHome $guardHome -Overwrite } "link"
    if ((Get-Content -LiteralPath $externalFile) -cne "outside") { throw "Changed linked file" }
    Remove-Item -LiteralPath $hardLink

    $digest = "b" * 64
    @{
        schema_version = 1
        managed_files = @($relative, $skillFile, $otherFile)
        skill_commits = @{ "codex-test" = $commit; "codex-other" = $commit }
        skill_snapshots = @{ "codex-test" = $digest; "codex-other" = ("a" * 64) }
    } | ConvertTo-Json | Set-Content -LiteralPath $manifest
    $baseline = (Get-FileHash -LiteralPath $manifest).Hash
    $savedIndex = $env:GIT_INDEX_FILE
    try {
        $env:GIT_INDEX_FILE = Join-Path $testRoot "partial.index"
        Invoke-FixtureGit add -- AGENTS.md
        Assert-Refused { & $installer -CodexHome $destination -Prune } "GIT_INDEX_FILE"
    }
    finally { $env:GIT_INDEX_FILE = $savedIndex }
    if (-not (Test-Path -LiteralPath $installed) -or (Get-FileHash -LiteralPath $manifest).Hash -ne $baseline) {
        throw "Alternate Git index changed the install"
    }
    $emptyHome = Join-Path $testRoot "rejected home"
    $savedLiteral = $env:GIT_LITERAL_PATHSPECS
    try {
        $env:GIT_LITERAL_PATHSPECS = "1"
        Assert-Refused { & $installer -CodexHome $emptyHome -Prune } "GIT_LITERAL_PATHSPECS"
    }
    finally { $env:GIT_LITERAL_PATHSPECS = $savedLiteral }
    $savedDir = $env:GIT_DIR
    try {
        $env:GIT_DIR = Join-Path $repo ".git"
        Assert-Refused { & $installer -CodexHome $emptyHome -Prune } "GIT_DIR"
    }
    finally { $env:GIT_DIR = $savedDir }
    Invoke-FixtureGit update-index --skip-worktree -- $relative
    Assert-Refused { & $installer -CodexHome $emptyHome -Prune } "sparse"
    Invoke-FixtureGit update-index --no-skip-worktree -- $relative
    Invoke-FixtureGit read-tree --empty
    Assert-Refused { & $installer -CodexHome $emptyHome -Prune } "empty managed file list"
    Invoke-FixtureGit read-tree HEAD
    if (Test-Path -LiteralPath $emptyHome) { throw "Invalid inventory created the destination" }

    & $installer -CodexHome $destination -Prune
    if (-not (Test-Path -LiteralPath $installed -PathType Leaf)) { throw "Pruned tracked Japanese file" }
    $state = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    $paths = $state.managed_files
    if ($paths.Count -ne 11 -or $paths -cnotcontains "$authDocs/setup.md" -or $paths -cnotcontains $setupDoc -or $paths -cnotcontains $relative -or $paths -cnotcontains $ignoreFile -or
        $paths -cnotcontains $keepFile) { throw "Manifest lost a managed path" }
    if ([IO.File]::ReadAllText((Join-Path $destination $newDoc)) -cne "new skill`n" -or
        [IO.File]::ReadAllText((Join-Path $repo $newDoc)) -cne "new skill`r`n") {
        throw "Install should honor LF without modifying the new CRLF source"
    }
    if ([IO.File]::ReadAllText((Join-Path $destination $newScript)) -cne "Write-Output 1`r`n" -or
        [IO.File]::ReadAllText((Join-Path $repo $newScript)) -cne "Write-Output 1`n") {
        throw "Install should honor CRLF without modifying the new LF source"
    }
    if ($state.skill_snapshots.'codex-test' -cne $digest -or $state.skill_commits.'codex-test' -cne $commit) {
        throw "Normal sync lost promotion evidence"
    }
    if (Test-Path -LiteralPath $lock) { throw "Installer left a lock behind" }

    # Earlier releases copied the raw checkout, before EOL normalization.
    Copy-Item -LiteralPath (Join-Path $repo $newDoc) -Destination (Join-Path $destination $newDoc) -Force
    & $installer -CodexHome $destination -Prune
    if ([IO.File]::ReadAllText((Join-Path $destination $newDoc)) -cne "new skill`r`n") {
        throw "Legacy raw copy should remain unchanged without -Overwrite"
    }

    $before = (Get-FileHash -LiteralPath $manifest).Hash
    & $installer -CodexHome $destination -WhatIf -Overwrite -Prune -Backup -InstallConfig
    if ((Get-FileHash -LiteralPath $manifest).Hash -ne $before -or (Test-Path -LiteralPath $lock)) {
        throw "Preview changed the manifest or left a lock"
    }
    # Observe actual writes in the child scope, including the final manifest.
    & {
        function Set-Content {
            if (-not (Test-Path -LiteralPath $lock -PathType Leaf)) { throw "Unlocked install write" }
            Microsoft.PowerShell.Management\Set-Content @args
        }
        & $installer -CodexHome $destination -Prune -InstallConfig
    }
    if (-not (Test-Path -LiteralPath (Join-Path $destination $profileName))) { throw "Missing Japanese profile" }
    if ((Get-Content -LiteralPath $installed) -cne "managed") { throw "Reinstall changed managed content" }

    Remove-Item -LiteralPath (Join-Path $repo $relative)
    Assert-Refused { & $installer -CodexHome $destination -Prune } "missing tracked source"
    if (-not (Test-Path -LiteralPath $installed)) { throw "Missing source triggered prune" }
    Copy-Item -LiteralPath $installed -Destination (Join-Path $repo $relative)

    Set-Content -LiteralPath $installed -Value "user edit"
    Assert-Refused { & $installer -CodexHome $destination } "Refusing to overwrite"
    if (Test-Path -LiteralPath $lock) { throw "Failed install left a lock behind" }

    Set-Content -LiteralPath (Join-Path $repo $relative) -Value "updated source"
    & $installer -CodexHome $destination -Overwrite -Prune
    $updated = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    if ($updated.skill_snapshots.'codex-test' -or $updated.skill_commits.'codex-test' -or
        $updated.skill_snapshots.'codex-other' -cne ("a" * 64) -or $updated.skill_commits.'codex-other' -cne $commit) {
        throw "Sync should invalidate only the changed Skill's approval"
    }

    # A held lock must win even over a malformed manifest, before any writes.
    Set-Content -LiteralPath $manifest -Value "{"
    Set-Content -LiteralPath $lock -Value "other writer"
    Assert-Refused { & $installer -CodexHome $destination -Overwrite -Prune } ".codex-config-install.lock"
    Assert-Refused { & $installer -CodexHome $destination -WhatIf } ".codex-config-install.lock"
    if ((Get-Content -LiteralPath $lock) -cne "other writer" -or
        (Get-Content -LiteralPath $installed) -cne "updated source" -or
        (Get-Content -LiteralPath $manifest) -cne "{") { throw "Lock conflict changed existing files" }
    if (-not $IsWindows) {
        Remove-Item -LiteralPath $lock -Force
        $target = Join-Path $testRoot "missing"
        Set-Content -LiteralPath $target -Value "fixture"
        New-Item -ItemType SymbolicLink -Path $lock -Target $target | Out-Null
        Remove-Item -LiteralPath $target
        Assert-Refused { & $installer -CodexHome $destination } ".codex-config-install.lock"
        Assert-Refused { & $installer -CodexHome $destination -WhatIf } ".codex-config-install.lock"
        if (-not (Get-Item -LiteralPath $lock -Force).LinkType) { throw "Removed another writer's link" }
    }
    Write-Host "Installer guard regression tests passed."
}
finally {
    if (Test-Path -LiteralPath $testRoot) {
        $resolved = (Resolve-Path -LiteralPath $testRoot).ProviderPath
        if ($resolved -cne $testRoot -or (Split-Path -Parent $resolved) -cne $tempRoot.TrimEnd([IO.Path]::DirectorySeparatorChar)) {
            throw "Refusing to clean unexpected test root: $resolved"
        }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
# Expected negative cases must not leak a native exit code to the CI runner.
exit 0
