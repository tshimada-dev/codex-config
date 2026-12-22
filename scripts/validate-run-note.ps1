[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Path
)

$ErrorActionPreference = "Stop"

$allowedPhases = @(
    "intake", "scouting", "planning", "debugging", "implementation",
    "verification", "readiness", "paused", "handoff"
)
$requiredSections = @(
    "Goal",
    "Scope",
    "Expected Outcome and Evidence",
    "Skills Used",
    "Verification",
    "Current State",
    "Handoff",
    "Next Step"
)
$errors = [System.Collections.Generic.List[string]]::new()

function Add-RunNoteError {
    param(
        [Parameter(Mandatory = $true)][string]$Code,
        [Parameter(Mandatory = $true)][string]$RelativePath,
        [Parameter(Mandatory = $true)][string]$Message
    )

    $errors.Add("${Code} ${RelativePath}: $Message")
}

function Get-SectionBody {
    param(
        [Parameter(Mandatory = $true)][string]$Content,
        [Parameter(Mandatory = $true)][string]$Heading
    )

    $match = [regex]::Match(
        $Content,
        "(?ms)^## $([regex]::Escape($Heading))\s*\r?\n(?<body>.*?)(?=^## |\z)"
    )
    if (-not $match.Success) {
        return $null
    }

    return $match.Groups["body"].Value.Trim()
}

function Get-TableCells {
    param([string]$Row)

    $Row.Trim() -replace '^\||\|$', '' -split '(?<!\\)\|' | ForEach-Object { $_.Trim() }
}

function Test-AcceptanceRows {
    param([string]$Expected)

    # Classify each contiguous block once. A later blank or unknown result is
    # still part of the criteria, while unrelated comparison tables are prose.
    $rows = $Expected -split "`n"
    $separator = '^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*){3}\|?\s*$'
    $criteria = $false
    for ($i = 0; $i -lt $rows.Count; $i++) {
        if ($rows[$i] -notmatch '(?<!\\)\|') { $criteria = $false; continue }
        $cells = @(Get-TableCells -Row $rows[$i])
        if ($i + 1 -lt $rows.Count -and $rows[$i + 1] -match $separator) {
            $criteria = $cells[1] -match 'criterion|criteria|受け?入れ?条件|判定基準' -or
                ($cells[0].Trim('`* ') -eq 'ID' -and $cells[2] -match 'evidence|証拠|証跡')
            $i++
            if ($criteria -and ($i + 1 -ge $rows.Count -or $rows[$i + 1] -notmatch '\|')) { return $false }
            continue
        }
        if (!$criteria) {
            $criteria = $cells[0].Trim('`* ') -match '^(?:AC|R)[-_]?\d+$' -or
                ($cells.Count -eq 4 -and $cells[3].Trim('`') -match '^(pass(ed)?|fail(ed)?|pending|skipped|blocked|partial|unknown)$')
            if (!$criteria) { continue }
        }
        if ($cells.Count -ne 4 -or $cells[3].Trim('`') -notin @('pass', 'passed') -or
            !(Test-ConcreteValue $cells[2]) -or !(Test-ConcreteValue $cells[0]) -or !(Test-ConcreteValue $cells[1])) { return $false }
    }
    return $true
}

function Test-ConcreteValue([string]$Value) {
    $plain = $Value -replace '^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$', ''
    return $plain -notmatch '^(none|n/?a|not (applicable|run|tested)|unknown|unspecified|tbd|todo|pending|skipped|null|なし|無し|不明|未実施|未確認|未定|未検証|該当なし)?$'
}

function Test-RequiredEvidence {
    param([string]$Verification, [string]$Readiness, [ref]$RiskCovered)

    $structured = $false
    $passed = 0
    $legacyPassed = 0
    $accepted = $false
    $skipped = $false

    foreach ($line in $Verification -split "`n") {
        if (!$line.Trim() -or $line -match '^-\s*(Readiness|Residual risk or skipped optional evidence):') { continue }
        if ($line -match '^\s*[-*+]\s+(Required|Optional)\s*:\s*(.*)$') {
            $structured = $true
            $required = $Matches[1] -eq 'Required'
            $fields = @($Matches[2] -split '(?<!\\)\|' | ForEach-Object { $_.Trim() })
            if ($fields.Count -lt 3 -or !(Test-ConcreteValue $fields[1]) -or !(Test-ConcreteValue $fields[2])) {
                return $false
            }
            $status = $fields[0].Trim('`')
            if ($status -in @('failed', 'partial', 'blocked')) {
                if ($required -or $Readiness -eq 'ready' -or $fields.Count -ne 5 -or
                    $fields[3] -notmatch '^Accepted by (.+)$' -or !(Test-ConcreteValue $Matches[1]) -or
                    !(Test-ConcreteValue $fields[4])) { return $false }
                $accepted = $true
                continue
            }
            if ($fields.Count -ne 3) { return $false }
            if ($status -eq 'passed') {
                if ($required) { $passed++ }
            }
            elseif ($required -or $Readiness -eq 'ready' -or $status -notin @('skipped', 'pending')) { return $false }
            else { $skipped = $true }
        }
        elseif ($line -match '^\s*[-*+]\s+(Implementation feedback|Format|Lint|Typecheck|Tests?|Build|CI|Checks?)\s*:\s*(.*)$') {
            # Only accept unambiguous legacy summaries. Migrate mixed prose to separate checks.
            $kind = $Matches[1]
            $result = $Matches[2].Trim().TrimEnd('.')
            if ($result -match '^(not applicable|n/?a)$') { continue }
            if ($kind -eq 'Implementation feedback' -and $result -eq 'fail-first reproduced, then passed') { continue }
            if ($result -notmatch '^(?:(?:`[^`]+`|local equivalent|npm test|pytest|go test|cargo test|dotnet test|pnpm test|yarn test)\s+)?`?pass(?:ed)?`?(?:\s+\([a-f0-9]{6,64}\))?$') {
                return $false
            }
            if ($kind -ne 'Implementation feedback') { $legacyPassed++ }
        }
        else { return $false }
    }
    $RiskCovered.Value = $accepted -and !$skipped
    if ($structured) { return $passed -gt 0 }
    return $legacyPassed -gt 0
}

$resolvedPath = Resolve-Path -LiteralPath $Path -ErrorAction Stop
$target = Get-Item -LiteralPath $resolvedPath.Path -Force
if ($target.PSIsContainer) {
    $files = @(Get-ChildItem -LiteralPath $target.FullName -Recurse -File -Filter "*.md")
    $displayRoot = $target.FullName
}
else {
    $files = @($target)
    $displayRoot = Split-Path -Parent $target.FullName
}

if ($files.Count -eq 0) {
    throw "No Markdown files found under $($target.FullName)"
}

$validated = 0
foreach ($file in $files) {
    $content = (Get-Content -LiteralPath $file.FullName -Raw).Replace("`r`n", "`n").Replace("`r", "`n")
    $relativePath = [System.IO.Path]::GetRelativePath($displayRoot, $file.FullName)
    if ($files.Count -eq 1) {
        $relativePath = $file.Name
    }

    if ($content -notmatch '(?m)^# Agent Run:\s*\S') {
        if (-not $target.PSIsContainer) {
            Add-RunNoteError -Code "RUN001" -RelativePath $relativePath -Message "missing '# Agent Run:' title"
        }
        continue
    }
    $validated++

    $phaseMatches = [regex]::Matches($content, '(?m)^Phase:\s*`?(?<phase>[^`\r\n]+)`?\s*$')
    if ($phaseMatches.Count -ne 1) {
        Add-RunNoteError -Code "RUN002" -RelativePath $relativePath -Message "expected exactly one parseable Phase line"
    }
    elseif ($phaseMatches[0].Groups["phase"].Value.Trim() -notin $allowedPhases) {
        Add-RunNoteError -Code "RUN003" -RelativePath $relativePath -Message "Phase must be one of: $($allowedPhases -join ', ')"
    }

    if ($content -match '<[^>\r\n]+>') {
        Add-RunNoteError -Code "RUN004" -RelativePath $relativePath -Message "contains an unresolved angle-bracket placeholder"
    }
    if ($content -match '\\n\\n') {
        Add-RunNoteError -Code "RUN005" -RelativePath $relativePath -Message "contains literal escaped paragraph breaks"
    }

    foreach ($heading in $requiredSections) {
        if ([regex]::Matches($content, "(?m)^## $([regex]::Escape($heading))[ \t]*$").Count -gt 1) {
            Add-RunNoteError -Code "RUN015" -RelativePath $relativePath -Message "duplicate section '## $heading' (replace the previous snapshot)"
        }
        $sectionBody = Get-SectionBody -Content $content -Heading $heading
        if ($null -eq $sectionBody) {
            $code = if ($heading -eq "Skills Used") { "RUN006" } else { "RUN012" }
            Add-RunNoteError -Code $code -RelativePath $relativePath -Message "missing required section '## $heading'"
            continue
        }
        if (-not $sectionBody -or $sectionBody -eq "-") {
            Add-RunNoteError -Code "RUN014" -RelativePath $relativePath -Message "section '## $heading' has no resolved content"
        }
    }

    $skillsBody = Get-SectionBody -Content $content -Heading "Skills Used"
    if ($null -ne $skillsBody) {
        $table = $skillsBody -match '(?m)^\|\s*Skill\s*\|\s*Purpose\s*\|\s*Observable effect\s*\|\s*Evidence\s*\|\s*$'
        if (-not $table -and $skillsBody -match '(?m)^\s*\|') {
            Add-RunNoteError -Code "RUN007" -RelativePath $relativePath -Message "Skills Used table must contain Skill, Purpose, Observable effect, and Evidence columns"
        }
        $skillRows = @($skillsBody -split "`n" | Where-Object { $_.Trim() -and $_ -notmatch '^\s*\|\s*(Skill\s*\||:?-{3,})' })
        $names = @{}
        $invalid = $skillRows.Count -eq 0
        foreach ($row in $skillRows) {
            if ($table -and $row -match '^\s*\|') {
                $cells = @(Get-TableCells -Row $row)
                $name = $cells[0].Trim('`')
                if ($cells.Count -ne 4 -or ($name -ne 'None' -and @($cells | Where-Object { $_ -in @('', '-', '—') }).Count)) {
                    $invalid = $true
                }
            }
            elseif (-not $table -and $row -match '^\s*-\s+None\s*$') {
                $name = 'None'
            }
            elseif (-not $table -and $row -match '^\s*-\s+`?([^\s`]+)`?:\s+(\S.*)$') {
                $name = $Matches[1]
                if ($name -eq 'None' -or $Matches[2].Trim() -in @('-', '—')) { $invalid = $true }
            }
            else {
                $invalid = $true
                continue
            }
            if ($name -notmatch '^[a-z0-9][a-z0-9._-]*(:[a-z0-9][a-z0-9._-]*)?$' -or $names.ContainsKey($name)) {
                $invalid = $true
            }
            $names[$name] = $true
        }
        if ($invalid -or ($names.ContainsKey('None') -and $skillRows.Count -ne 1)) {
            Add-RunNoteError -Code "RUN008" -RelativePath $relativePath -Message "use one complete row per distinct skill (plugin:skill allowed), or a single None row"
        }
    }

    $verification = [string](Get-SectionBody -Content $content -Heading "Verification")
    $expected = [string](Get-SectionBody -Content $content -Heading "Expected Outcome and Evidence")

    $readinessMatches = [regex]::Matches(
        $verification,
        '(?m)^-[ \t]*Readiness:[ \t]*`?(?<state>ready|conditionally-ready|not-ready)`?[ \t]*(?:[.;].*)?$'
    )
    if ($readinessMatches.Count -ne 1 -or [regex]::Matches($content, '(?mi)^-[ \t]*Readiness:').Count -ne 1) {
        Add-RunNoteError -Code "RUN013" -RelativePath $relativePath -Message "use exactly one - Readiness: ready, conditionally-ready or not-ready under ## Verification"
        continue
    }

    $readiness = $readinessMatches[0].Groups["state"].Value
    if ($readiness -eq "not-ready") { continue }
    if (-not (Test-AcceptanceRows -Expected $expected)) {
        Add-RunNoteError -Code "RUN009" -RelativePath $relativePath -Message "$readiness requires evidence and passed status for each criterion. Use ID | Acceptance criterion | Evidence | Status for tables"
    }
    $riskCovered = $false
    if (-not (Test-RequiredEvidence -Verification $verification -Readiness $readiness -RiskCovered ([ref]$riskCovered))) {
        Add-RunNoteError -Code "RUN010" -RelativePath $relativePath -Message "$readiness requires passing evidence for every required check. Use '- Required: passed | command or probe | tested state'. Legacy entries accept simple results like '- Test: passed.' or a backtick-quoted command followed by passed. Migrate other results, e.g. '- Test: pwsh test.ps1 passed.' becomes '- Required: passed | pwsh test.ps1 | HEAD' for a check run on HEAD. Append '| Accepted by owner | risk and action' to each accepted optional failure."
    }
    if ($readiness -eq "conditionally-ready" -and !$riskCovered) {
        $riskMatch = [regex]::Match(
            $verification,
            '(?mi)^-[ \t]*Residual risk or skipped optional evidence:[ \t]*(?<risk>.*)$'
        )
        $risk = if ($riskMatch.Success) { $riskMatch.Groups["risk"].Value.Trim() } else { "" }
        if (!(Test-ConcreteValue $risk)) {
            Add-RunNoteError -Code "RUN011" -RelativePath $relativePath -Message "conditionally-ready requires a concrete residual risk or skipped optional evidence"
        }
    }
}

if ($validated -eq 0 -and $target.PSIsContainer) {
    throw "No Agent Run notes found under $($target.FullName)"
}

if ($errors.Count -gt 0) {
    foreach ($message in $errors) {
        Write-Error $message -ErrorAction Continue
    }
    throw "Run-note validation failed with $($errors.Count) error(s)."
}

Write-Host "Run-note validation passed for $validated note(s)."
