#requires -Version 7.0
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$CodexHome,

    [switch]$Overwrite,

    [switch]$Backup,

    [switch]$Prune,

    [switch]$InstallConfig,

    [switch]$OverwriteConfig
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $PSCommandPath
$RepoRoot = Split-Path -Parent $ScriptDir

if (-not $CodexHome) {
    if ($env:CODEX_HOME) {
        $CodexHome = $env:CODEX_HOME
    }
    else {
        $CodexHome = Join-Path $HOME ".codex"
    }
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "git is required because the installer copies only tracked managed files."
}

if ($OverwriteConfig -and -not $InstallConfig) {
    throw "-OverwriteConfig can only be used with -InstallConfig."
}

if ($Backup -and -not ($Overwrite -or $Prune -or $InstallConfig)) {
    throw "-Backup can only be used with -Overwrite, -Prune, or -InstallConfig."
}

$script:CopiedFileCount = 0
$script:OverwrittenFileCount = 0
$script:UnchangedFileCount = 0
$script:UnchangedPaths = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
$script:CheckoutEol = @{}
$script:BackedUpFileCount = 0
$script:PrunedFileCount = 0
$script:ConfigAddedKeyCount = 0
$script:ConfigUpdatedKeyCount = 0
$script:ConfigUnchangedKeyCount = 0
$script:ConfigProfileCopiedCount = 0
$script:ConfigProfileOverwrittenCount = 0
$script:ConfigProfileUnchangedCount = 0

$ManifestRelativePath = ".codex-config-managed-files"
$ManifestVersion = 1
$CodexHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($CodexHome)
$lockPath = Join-Path $CodexHome ".codex-config-install.lock"

function Invoke-Git {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $output = & git -C $RepoRoot @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "git $($Arguments -join ' ') failed"
    }

    return $output
}

function Get-InstallerSourceCommit {
    # -C alone does not override a caller's repository, index or pathspec settings.
    foreach ($name in @(
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS",
        "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS", "GIT_NAMESPACE"
    )) {
        if ($null -ne [Environment]::GetEnvironmentVariable($name)) {
            throw "Refusing installer Git override: $name"
        }
    }
    $identity = @(Invoke-Git -Arguments @("rev-parse", "--is-inside-work-tree", "--show-prefix", "--verify", "HEAD"))
    if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot ".git")) -or
        $identity.Count -ne 3 -or $identity[0] -cne "true" -or $identity[1] -or
        $identity[2] -cnotmatch '\A[0-9a-f]{40}(?:[0-9a-f]{24})?\z') {
        throw "Expected a Git worktree rooted at $RepoRoot"
    }
    $sparse = Invoke-Git -Arguments @("config", "--type=bool", "--default=false", "--get", "core.sparseCheckout")
    if ($sparse -cne "false") { throw "Refusing to install from a sparse checkout" }
    return $identity[2]
}

function Join-ManagedPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,

        [Parameter(Mandatory = $true)]
        [string]$RelativePath
    )

    return Join-Path $Root ($RelativePath -replace "/", [System.IO.Path]::DirectorySeparatorChar)
}

function Assert-ManagedPath {
    param($Path, [switch]$Profile)
    $scope = if ($Profile) { '\Aconfig/profiles/[^/]+\.config\.toml\z' }
             else { '\A(?:AGENTS\.md|(?:rules|templates|skills/codex-[a-z0-9-]+)/.+)\z' }
    if ($Path -isnot [string] -or $Path -cnotmatch $scope -or
        $Path -match '[\\:*?"<>|\x00-\x1f]|//|/$|(^|/)\.git(/|$)|[. ](/|$)|~[0-9]+(\.|/|$)' -or
        $Path -match '(^|/)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|/|$)') {
        throw "Invalid managed path: $Path"
    }
    # Screen credential filenames before Git opens files for line ending detection.
    $sensitive = '(^|[._#-])(o?auth2?|authrc|authentication|authorization|credentials?|secrets?|passwords?|passwd|cookies?|(?:access|refresh|bearer|session|id)?[_-]?tokens?|' +
        '(client|app)[_-]?secrets?|api[_-]?key|private[_-]?key|id_(rsa|dsa|ecdsa|ed25519)|netrc|npmrc|pypirc)' +
        '(\.(json|ya?ml|toml|txt|ini|csv|sqlite3?|db))?(\.(bak|old))?[~#]?$|\.(pem|key|p12|pfx|ppk)($|[.~#])'
    if ($Path -match '(^|/)\.env|\.env($|[^a-z0-9])' -or [IO.Path]::GetFileName($Path) -match $sensitive) {
        throw "Refusing sensitive managed path: $Path"
    }
}

function Assert-InstallPath {
    param([string]$Path, [switch]$Directory)
    # Inspect parents before touching their children, including the home itself.
    $full = [IO.Path]::GetFullPath($Path)
    $current = [IO.Path]::GetPathRoot($full)
    foreach ($part in $full.Substring($current.Length).Split([IO.Path]::DirectorySeparatorChar, [StringSplitOptions]::RemoveEmptyEntries)) {
        $current = [IO.Path]::Combine($current, $part)
        $attributes = [IO.FileInfo]::new($current).Attributes
        if ($attributes -eq -1) { return }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Refusing linked path: $current" }
        if ($current -ne $full -or $Directory) {
            if (-not ($attributes -band [IO.FileAttributes]::Directory)) { throw "Expected directory: $current" }
        }
        elseif (($attributes -band [IO.FileAttributes]::Directory) -or (Get-Item -LiteralPath $current -Force).LinkType) {
            throw "Refusing directory or linked file: $current"
        }
    }
}

function Invoke-GitFileList {
    param([string[]]$Arguments, [switch]$Literal)

    # PowerShell's native pipeline splits lines and uses the console encoding.
    # Keep Git's NUL boundaries and reject invalid UTF-8 before considering prune.
    $start = [Diagnostics.ProcessStartInfo]::new("git")
    $start.WorkingDirectory = $RepoRoot
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false, $true)
    if ($Literal) { $start.ArgumentList.Add("--literal-pathspecs") }
    foreach ($argument in @("ls-files", "-z") + $Arguments) {
        $start.ArgumentList.Add($argument)
    }
    $gitProcess = [Diagnostics.Process]::Start($start)
    try {
        $output = $gitProcess.StandardOutput.ReadToEnd()
        $gitProcess.WaitForExit()
        if ($gitProcess.ExitCode -ne 0 -or ($output -and -not $output.EndsWith([char]0))) {
            throw "git ls-files -z failed or returned an incomplete file list"
        }
        return $output.Split([char]0, [StringSplitOptions]::RemoveEmptyEntries)
    }
    finally {
        $gitProcess.Dispose()
    }
}

function Get-GitTrackedFiles {
    param([switch]$Profile)
    $roots = if ($Profile) { "config/profiles/*.config.toml" } else { @("AGENTS.md", "rules", "templates", "skills/codex-*") }
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($entry in Invoke-GitFileList -Arguments (@("-t", "--stage", "--") + $roots)) {
        $metadata, $path = $entry -split "\t", 2
        if ($metadata -cnotmatch '\AH 100(?:644|755) [0-9a-f]{40}(?:[0-9a-f]{24})? 0\z') {
            throw "Refusing sparse, unmerged or unsupported Git index entry"
        }
        Assert-ManagedPath $path -Profile:$Profile
        if (-not $seen.Add($path.Normalize())) { throw "Duplicate or aliased Git path: $path" }
        $source = Join-ManagedPath -Root $RepoRoot -RelativePath $path
        Assert-InstallPath $source
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
            throw "Refusing to install with missing tracked source: $path"
        }
        $path
    }
}

function Read-CheckoutEol {
    # --eol opens worktree files. Pass only literal paths already screened above.
    for ($i = 0; $i -lt $managedRelativeFiles.Count; $i += 64) {
        $last = [Math]::Min($i + 63, $managedRelativeFiles.Count - 1)
        $batch = $managedRelativeFiles[$i..$last]
        foreach ($entry in Invoke-GitFileList -Literal -Arguments (@("--eol", "--") + $batch)) {
            $eol, $path = $entry -split "\t", 2
            if ($eol -cmatch ' w/(lf|crlf|mixed) +attr/[^\t]*eol=(lf|crlf) *$' -and $Matches[1] -cne $Matches[2]) {
                $script:CheckoutEol[$path] = $Matches[2]
            }
        }
    }
}

function Get-SourceRepository {
    $remote = & git -C $RepoRoot remote get-url origin 2>$null
    if ($LASTEXITCODE -eq 0 -and $remote) {
        return ($remote | Select-Object -First 1)
    }

    return $null
}

function Get-ManifestPath {
    return Join-ManagedPath -Root $CodexHome -RelativePath $ManifestRelativePath
}

function Read-ManagedManifest {
    $manifestPath = Get-ManifestPath
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        return @{ managed_files = @() }
    }

    $content = Get-Content -LiteralPath $manifestPath -Raw
    if (-not $content) {
        return @{ managed_files = @() }
    }

    if ($content.TrimStart().StartsWith("{")) {
        $previous = $content | ConvertFrom-Json -AsHashtable
        if ($previous.schema_version -ne 1 -or $previous.managed_files -isnot [array]) {
            throw "Invalid managed manifest"
        }
        return $previous
    }

    return @{ managed_files = @($content -split "\r?\n" | Where-Object { $_ }) }
}

function Copy-UnchangedPromotionRecords {
    param([Collections.IDictionary]$Previous, [Collections.IDictionary]$Current)

    # The digest identifies the approved old Skill, not the newly installed files.
    # Carry it forward only for an unchanged installation of the same Git tree.
    if ($Previous.skill_snapshots -isnot [Collections.IDictionary]) { return }
    $snapshots = @{}
    $commits = @{}
    foreach ($name in $Previous.skill_snapshots.Keys) {
        $digest = $Previous.skill_snapshots[$name]
        $commit = $Previous.source_commit
        if ($Previous.skill_commits -is [Collections.IDictionary] -and $Previous.skill_commits.Contains($name)) {
            $commit = $Previous.skill_commits[$name]
        }
        if ($name -cnotmatch '\Acodex-[a-z0-9-]+\z' -or $digest -isnot [string] -or
            $digest -cnotmatch '\A[0-9a-f]{64}\z' -or $commit -isnot [string] -or
            $commit -cnotmatch '\A[0-9a-f]{40}(?:[0-9a-f]{24})?\z') { continue }

        $prefix = "skills/$name/"
        $old = [string[]]@($Previous.managed_files | Where-Object { $_ -clike "$prefix*" })
        $paths = [string[]]@($Current.managed_files | Where-Object { $_ -clike "$prefix*" })
        $all = [Collections.Generic.HashSet[string]]::new($paths, [StringComparer]::Ordinal)
        if (-not $all.Contains("${prefix}SKILL.md") -or -not $all.SetEquals($old) -or
            -not $all.IsSubsetOf($script:UnchangedPaths)) { continue }

        # An edited checkout and destination can have identical bytes but no
        # longer correspond to the promoted commit.
        & git --no-replace-objects -C $RepoRoot diff --quiet --no-ext-diff --no-textconv $commit -- $prefix
        if ($LASTEXITCODE -ne 0) { continue }
        $snapshots[$name] = $digest
        $commits[$name] = $commit
    }
    if ($snapshots.Count) {
        $Current.skill_snapshots = $snapshots
        $Current.skill_commits = $commits
    }
}

function Write-ManagedManifest {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$RelativePaths
    )

    $manifestPath = Get-ManifestPath
    $manifestParent = Split-Path -Parent $manifestPath
    if ($manifestParent -and -not (Test-Path -LiteralPath $manifestParent)) {
        if ($PSCmdlet.ShouldProcess($manifestParent, "Create manifest directory")) {
            New-Item -ItemType Directory -Path $manifestParent -Force | Out-Null
        }
    }

    $manifest = [ordered]@{
        schema_version = $ManifestVersion
        tool = "codex-config install.ps1"
        source_repo = $sourceRepository
        source_commit = $sourceCommit
        installed_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        managed_files = @($RelativePaths | Sort-Object)
    }
    Copy-UnchangedPromotionRecords -Previous $previousManifest -Current $manifest
    $json = $manifest | ConvertTo-Json -Depth 4

    if ($PSCmdlet.ShouldProcess($manifestPath, "Write managed file manifest")) {
        Set-Content -LiteralPath $manifestPath -Value $json -Encoding utf8
        if ([IO.File]::ReadAllText($manifestPath).TrimEnd() -cne $json) {
            throw "Managed manifest verification failed: $manifestPath"
        }
    }
}

function Test-SameFileContent {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Left,

        [Parameter(Mandatory = $true)]
        [string]$Right
    )

    return (Get-FileHash -LiteralPath $Left).Hash -eq (Get-FileHash -LiteralPath $Right).Hash
}

function Test-ConfigTemplateIsShareable {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $sensitivePattern = "(?i)(api[_-]?key|token|password|secret|credential|private[_-]?key)"
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) {
            continue
        }

        if ($trimmed -match $sensitivePattern) {
            throw "Refusing to install config template with sensitive-looking key or value: $Path"
        }
    }
}

function Get-ManagedConfigEntries {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    Test-ConfigTemplateIsShareable -Path $Path

    $entries = @()
    $seen = @{}
    $table = ""
    $blockedTablePattern = "^(projects|mcp_servers|marketplaces|plugins|otel)(\.|$)"

    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) {
            continue
        }

        if ($trimmed -match "^\[([^\]]+)\]$") {
            $table = $Matches[1]
            if ($table -match $blockedTablePattern) {
                throw "Refusing to install non-shareable config table [$table] from $Path"
            }

            continue
        }

        if ($trimmed -match "^([A-Za-z0-9_.-]+)\s*=") {
            $key = $Matches[1]
            $entryId = "$table`n$key"
            if ($seen.ContainsKey($entryId)) {
                throw "Duplicate managed config key in ${Path}: $key"
            }
            $seen[$entryId] = $true

            $entries += [pscustomobject]@{
                Table = $table
                Key = $key
                Line = $line
            }
        }
    }

    return @($entries)
}

function Get-ConfigLineInfo {
    param(
        [System.Collections.Generic.List[string]]$Lines
    )

    $keyIndexes = @{}
    $tableIndexes = @{}
    $table = ""

    for ($i = 0; $i -lt $Lines.Count; $i++) {
        $trimmed = $Lines[$i].Trim()
        if ($trimmed -match "^\[([^\]]+)\]$") {
            $table = $Matches[1]
            if (-not $tableIndexes.ContainsKey($table)) {
                $tableIndexes[$table] = $i
            }
            continue
        }

        if ($trimmed -match "^([A-Za-z0-9_.-]+)\s*=") {
            $key = $Matches[1]
            $entryId = "$table`n$key"
            if (-not $keyIndexes.ContainsKey($entryId)) {
                $keyIndexes[$entryId] = $i
            }
        }
    }

    return [pscustomobject]@{
        KeyIndexes = $keyIndexes
        TableIndexes = $tableIndexes
    }
}

function Get-FirstTableIndex {
    param(
        [System.Collections.Generic.List[string]]$Lines
    )

    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i].Trim() -match "^\[[^\]]+\]$") {
            return $i
        }
    }

    return $Lines.Count
}

function Get-TableEndIndex {
    param(
        [System.Collections.Generic.List[string]]$Lines,

        [Parameter(Mandatory = $true)]
        [int]$TableStartIndex
    )

    for ($i = $TableStartIndex + 1; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i].Trim() -match "^\[[^\]]+\]$") {
            return $i
        }
    }

    return $Lines.Count
}

function Copy-ManagedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RelativePath,

        [string]$BackupRoot
    )

    $source = Join-ManagedPath -Root $RepoRoot -RelativePath $RelativePath
    $destination = Join-ManagedPath -Root $CodexHome -RelativePath $RelativePath
    $destinationExists = Test-Path -LiteralPath $destination

    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
        throw "Missing source file: $source"
    }

    # Convert line endings only, without running filters or recoding bytes.
    $normalized = $null
    if ($script:CheckoutEol.ContainsKey($RelativePath)) {
        $encoding = [Text.Encoding]::GetEncoding(28591) # one-to-one byte mapping
        $raw = $encoding.GetString([IO.File]::ReadAllBytes($source))
        if (-not $raw.Contains([char]0)) {
            $text = $raw.Replace("`r`n", "`n")
            if ($script:CheckoutEol[$RelativePath] -eq "crlf") { $text = $text.Replace("`n", "`r`n") }
            $normalized = $encoding.GetBytes($text)
        }
    }

    if ($destinationExists) {
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
            throw "Destination exists and is not a file: $destination"
        }

        # Older installs copied raw worktree bytes. Both representations are valid.
        $same = (Test-SameFileContent -Left $source -Right $destination) -or
            ($null -ne $normalized -and [Linq.Enumerable]::SequenceEqual($normalized, [IO.File]::ReadAllBytes($destination)))
        if ($same) {
            $script:UnchangedFileCount++
            [void]$script:UnchangedPaths.Add($RelativePath)
            Write-Host "Unchanged: $RelativePath"
            return
        }

        if (-not $Overwrite) {
            throw "Refusing to overwrite existing file with different content: $destination. Re-run with -Overwrite to replace managed files."
        }

        if ($Backup) {
            $backupDestination = Join-ManagedPath -Root $BackupRoot -RelativePath $RelativePath
            $backupParent = Split-Path -Parent $backupDestination
            if ($backupParent -and -not (Test-Path -LiteralPath $backupParent)) {
                if ($PSCmdlet.ShouldProcess($backupParent, "Create backup directory")) {
                    New-Item -ItemType Directory -Path $backupParent -Force | Out-Null
                }
            }

            if ($PSCmdlet.ShouldProcess($backupDestination, "Back up existing $RelativePath")) {
                Copy-Item -LiteralPath $destination -Destination $backupDestination -Force
                $script:BackedUpFileCount++
            }
        }
    }

    $destinationParent = Split-Path -Parent $destination
    if ($destinationParent -and -not (Test-Path -LiteralPath $destinationParent)) {
        if ($PSCmdlet.ShouldProcess($destinationParent, "Create directory")) {
            New-Item -ItemType Directory -Path $destinationParent -Force | Out-Null
        }
    }

    $action = if ($destinationExists) { "Overwrite with $source" } else { "Copy from $source" }
    if ($PSCmdlet.ShouldProcess($destination, $action)) {
        Copy-Item -LiteralPath $source -Destination $destination -Force
        if ($null -ne $normalized) { [IO.File]::WriteAllBytes($destination, $normalized) }
        if ($destinationExists) {
            $script:OverwrittenFileCount++
        }
        else {
            $script:CopiedFileCount++
        }
    }
}

function Backup-ManagedFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Source,

        [Parameter(Mandatory = $true)]
        [string]$RelativePath,

        [string]$BackupRoot
    )

    if (-not $Backup) {
        return
    }

    $backupDestination = Join-ManagedPath -Root $BackupRoot -RelativePath $RelativePath
    $backupParent = Split-Path -Parent $backupDestination
    if ($backupParent -and -not (Test-Path -LiteralPath $backupParent)) {
        if ($PSCmdlet.ShouldProcess($backupParent, "Create backup directory")) {
            New-Item -ItemType Directory -Path $backupParent -Force | Out-Null
        }
    }

    if ($PSCmdlet.ShouldProcess($backupDestination, "Back up existing $RelativePath")) {
        Copy-Item -LiteralPath $Source -Destination $backupDestination -Force
        $script:BackedUpFileCount++
    }
}

function Get-PruneCandidates {
    # Validate the complete plan before a single backup, deletion or copy.
    $current = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($path in $managedRelativeFiles) {
        $current.Add($path.Normalize(), $path)
        $destination = Join-ManagedPath $CodexHome $path
        Assert-InstallPath $destination
        if ($Backup) { Assert-InstallPath (Join-ManagedPath $backupRoot $path) }
    }
    if ($InstallConfig) {
        foreach ($path in @("config.toml") + $configProfileRelativeFiles) {
            $leaf = [IO.Path]::GetFileName($path)
            Assert-InstallPath (Join-Path $CodexHome $leaf)
            if ($Backup) { Assert-InstallPath (Join-Path $backupRoot $leaf) }
        }
    }
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($path in $previousManifest.managed_files) {
        Assert-ManagedPath $path
        $key = $path.Normalize()
        if (-not $seen.Add($key)) { throw "Duplicate or aliased managed path: $path" }
        if ($current.ContainsKey($key)) {
            if (-not $path.Equals($current[$key], [StringComparison]::Ordinal)) { throw "Refusing managed path alias: $path" }
            continue
        }
        if (-not $Prune) { continue }
        $destination = Join-ManagedPath $CodexHome $path
        Assert-InstallPath $destination
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) { continue }
        if ($Backup) { Assert-InstallPath (Join-ManagedPath $backupRoot $path) }
        $path
    }
}

function Remove-PrunedManagedFiles {
    param([string[]]$Paths, [string]$BackupRoot)
    foreach ($relativePath in $Paths) {
        $destination = Join-ManagedPath $CodexHome $relativePath
        Backup-ManagedFile -Source $destination -RelativePath $relativePath -BackupRoot $BackupRoot

        if ($PSCmdlet.ShouldProcess($destination, "Prune previously managed file no longer tracked")) {
            Remove-Item -LiteralPath $destination -Force
            $script:PrunedFileCount++
            Write-Host "Pruned: $relativePath"
        }
    }
}

function Merge-BaseConfig {
    param(
        [string]$BackupRoot
    )

    if (-not $InstallConfig) {
        return
    }

    $baseConfigPath = Join-ManagedPath -Root $RepoRoot -RelativePath "config/config.base.toml"
    if (-not (Test-Path -LiteralPath $baseConfigPath -PathType Leaf)) {
        throw "Missing base config template: $baseConfigPath"
    }

    $entries = @(Get-ManagedConfigEntries -Path $baseConfigPath)
    if ($entries.Count -eq 0) {
        throw "Base config template has no managed keys: $baseConfigPath"
    }

    $configPath = Join-Path $CodexHome "config.toml"
    $lines = [System.Collections.Generic.List[string]]::new()
    $configExists = Test-Path -LiteralPath $configPath -PathType Leaf
    if ($configExists) {
        foreach ($line in Get-Content -LiteralPath $configPath) {
            $lines.Add($line)
        }
    }

    $changed = $false
    $info = Get-ConfigLineInfo -Lines $lines
    foreach ($entry in $entries) {
        $entryId = "$($entry.Table)`n$($entry.Key)"
        if (-not $info.KeyIndexes.ContainsKey($entryId)) {
            continue
        }

        $index = [int]$info.KeyIndexes[$entryId]
        if ($lines[$index].Trim() -eq $entry.Line.Trim()) {
            $script:ConfigUnchangedKeyCount++
            continue
        }

        if (-not $OverwriteConfig) {
            $displayKey = if ($entry.Table) { "[$($entry.Table)].$($entry.Key)" } else { $entry.Key }
            throw "Refusing to overwrite existing config key with different value: $displayKey. Re-run with -InstallConfig -OverwriteConfig to replace shared config keys."
        }

        $lines[$index] = $entry.Line
        $script:ConfigUpdatedKeyCount++
        $changed = $true
    }

    $missingEntries = @($entries | Where-Object {
        $entryId = "$($_.Table)`n$($_.Key)"
        -not $info.KeyIndexes.ContainsKey($entryId)
    })

    $rootEntries = @($missingEntries | Where-Object { -not $_.Table })
    if ($rootEntries.Count -gt 0) {
        $insertIndex = Get-FirstTableIndex -Lines $lines
        foreach ($entry in $rootEntries) {
            $lines.Insert($insertIndex, $entry.Line)
            $insertIndex++
            $script:ConfigAddedKeyCount++
            $changed = $true
        }

        if ($insertIndex -lt $lines.Count -and $lines[$insertIndex].Trim()) {
            $lines.Insert($insertIndex, "")
        }
    }

    $tables = @($missingEntries | Where-Object { $_.Table } | Select-Object -ExpandProperty Table -Unique)
    foreach ($table in $tables) {
        $tableEntries = @($missingEntries | Where-Object { $_.Table -eq $table })
        $info = Get-ConfigLineInfo -Lines $lines

        if ($info.TableIndexes.ContainsKey($table)) {
            $insertIndex = Get-TableEndIndex -Lines $lines -TableStartIndex ([int]$info.TableIndexes[$table])
            foreach ($entry in $tableEntries) {
                $lines.Insert($insertIndex, $entry.Line)
                $insertIndex++
                $script:ConfigAddedKeyCount++
                $changed = $true
            }
            continue
        }

        if ($lines.Count -gt 0 -and $lines[$lines.Count - 1].Trim()) {
            $lines.Add("")
        }
        $lines.Add("[$table]")
        foreach ($entry in $tableEntries) {
            $lines.Add($entry.Line)
            $script:ConfigAddedKeyCount++
            $changed = $true
        }
    }

    if (-not $changed) {
        return
    }

    if ($configExists) {
        Backup-ManagedFile -Source $configPath -RelativePath "config.toml" -BackupRoot $BackupRoot
    }

    $configParent = Split-Path -Parent $configPath
    if ($configParent -and -not (Test-Path -LiteralPath $configParent)) {
        if ($PSCmdlet.ShouldProcess($configParent, "Create config directory")) {
            New-Item -ItemType Directory -Path $configParent -Force | Out-Null
        }
    }

    if ($PSCmdlet.ShouldProcess($configPath, "Merge shared config keys from config/config.base.toml")) {
        Set-Content -LiteralPath $configPath -Value $lines.ToArray() -Encoding utf8
    }
}

function Copy-ConfigProfileFiles {
    param(
        [string]$BackupRoot
    )

    if (-not $InstallConfig) {
        return
    }

    foreach ($relativePath in $configProfileRelativeFiles) {
        $source = Join-ManagedPath -Root $RepoRoot -RelativePath $relativePath
        $profileName = Split-Path -Leaf $source
        $destination = Join-Path $CodexHome $profileName
        $destinationExists = Test-Path -LiteralPath $destination

        Test-ConfigTemplateIsShareable -Path $source

        if ($destinationExists) {
            if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
                throw "Destination profile exists and is not a file: $destination"
            }

            if (Test-SameFileContent -Left $source -Right $destination) {
                $script:ConfigProfileUnchangedCount++
                Write-Host "Unchanged profile: $profileName"
                continue
            }

            if (-not $OverwriteConfig) {
                throw "Refusing to overwrite existing config profile with different content: $destination. Re-run with -InstallConfig -OverwriteConfig to replace shared config profiles."
            }

            Backup-ManagedFile -Source $destination -RelativePath $profileName -BackupRoot $BackupRoot
        }

        if ($PSCmdlet.ShouldProcess($destination, "Install config profile from $source")) {
            Copy-Item -LiteralPath $source -Destination $destination -Force
            if ($destinationExists) {
                $script:ConfigProfileOverwrittenCount++
            }
            else {
                $script:ConfigProfileCopiedCount++
            }
        }
    }
}

# Complete source preflight before creating even the destination or its lock.
$sourceCommit = Get-InstallerSourceCommit
$sourceRepository = Get-SourceRepository
$managedRelativeFiles = @(Get-GitTrackedFiles | Sort-Object)
if ($managedRelativeFiles.Count -eq 0) {
    throw "Refusing to install with an empty managed file list"
}
if ($InstallConfig) {
    Assert-InstallPath (Join-Path $RepoRoot "config/config.base.toml")
    $configProfileRelativeFiles = @(Get-GitTrackedFiles -Profile | Sort-Object)
}
Read-CheckoutEol

Assert-InstallPath $CodexHome -Directory
if (-not (Test-Path -LiteralPath $CodexHome)) {
    if ($PSCmdlet.ShouldProcess($CodexHome, "Create Codex home")) {
        New-Item -ItemType Directory -Path $CodexHome -Force | Out-Null
    }
    elseif (-not $WhatIfPreference) {
        return
    }
}

# Shared with audit_skill_promotion.py. Never reclaim existing locks, including
# dangling links. A preview only checks the directory entry and takes no lock.
$lockStream = $null
try {
    if ($WhatIfPreference) {
        if ([IO.Directory]::Exists($CodexHome) -and
            [IO.Directory]::GetFileSystemEntries($CodexHome, [IO.Path]::GetFileName($lockPath)).Length -gt 0) {
            throw "Installer lock exists: $lockPath"
        }
    }
    else {
        $owner = [Guid]::NewGuid().ToString("N")
        try {
            $lockStream = [IO.File]::Open($lockPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        }
        catch {
            throw "Cannot acquire installer lock at $lockPath. $($_.Exception.Message)"
        }
        $bytes = [Text.Encoding]::ASCII.GetBytes($owner)
        $lockStream.Write($bytes, 0, $bytes.Length)
        $lockStream.Flush()
    }

    Assert-InstallPath (Get-ManifestPath)
    $previousManifest = Read-ManagedManifest
    $backupRoot = $null
    if ($Backup) {
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backupRoot = "${CodexHome}.backup-$timestamp"
    }

    $prunePaths = @(Get-PruneCandidates)
    Remove-PrunedManagedFiles -Paths $prunePaths -BackupRoot $backupRoot

    foreach ($relativePath in $managedRelativeFiles) {
        Copy-ManagedFile -RelativePath $relativePath -BackupRoot $backupRoot
    }

    Merge-BaseConfig -BackupRoot $backupRoot
    Copy-ConfigProfileFiles -BackupRoot $backupRoot
    Write-ManagedManifest -RelativePaths $managedRelativeFiles
}
finally {
    if ($null -ne $lockStream) {
        $lockStream.Dispose()
        $lockInfo = [IO.FileInfo]::new($lockPath)
        if (-not $lockInfo.Exists -or ($lockInfo.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            $lockInfo.Length -ne $owner.Length -or [IO.File]::ReadAllText($lockPath) -cne $owner) {
            throw "Installer lock ownership changed, refusing to remove: $lockPath"
        }
        [IO.File]::Delete($lockPath)
    }
}

if ($WhatIfPreference) {
    Write-Host "WhatIf completed for Codex config install to $CodexHome"
}
elseif ($Overwrite -or $OverwriteConfig) {
    $enabledOverwriteModes = @()
    if ($Overwrite) {
        $enabledOverwriteModes += "managed file overwrite"
    }
    if ($OverwriteConfig) {
        $enabledOverwriteModes += "config overwrite"
    }
    Write-Host "Installed Codex config to $CodexHome with $($enabledOverwriteModes -join ', ') enabled"
    Write-Host "Copied: $CopiedFileCount; overwritten: $OverwrittenFileCount; unchanged: $UnchangedFileCount; pruned: $PrunedFileCount"
    if ($InstallConfig) {
        Write-Host "Config keys added: $ConfigAddedKeyCount; updated: $ConfigUpdatedKeyCount; unchanged: $ConfigUnchangedKeyCount"
        Write-Host "Config profiles copied: $ConfigProfileCopiedCount; overwritten: $ConfigProfileOverwrittenCount; unchanged: $ConfigProfileUnchangedCount"
    }
    if ($Backup -and $BackedUpFileCount -gt 0) {
        Write-Host "Backed up $BackedUpFileCount file(s) to $backupRoot"
    }
}
else {
    Write-Host "Installed Codex config to $CodexHome without overwriting existing files"
    Write-Host "Copied: $CopiedFileCount; unchanged: $UnchangedFileCount; pruned: $PrunedFileCount"
    if ($InstallConfig) {
        Write-Host "Config keys added: $ConfigAddedKeyCount; updated: $ConfigUpdatedKeyCount; unchanged: $ConfigUnchangedKeyCount"
        Write-Host "Config profiles copied: $ConfigProfileCopiedCount; overwritten: $ConfigProfileOverwrittenCount; unchanged: $ConfigProfileUnchangedCount"
    }
}
