[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $PSCommandPath
$Validator = Join-Path $ScriptDir "validate-run-note.ps1"
$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("codex-run-note-validator-" + [guid]::NewGuid().ToString("N"))

function Set-Utf8NoBomContent {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Value
    )

    [System.IO.File]::WriteAllText($Path, $Value, [System.Text.UTF8Encoding]::new($false))
}

function Invoke-ValidatorCase {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Content,
        [Parameter(Mandatory = $true)][bool]$ShouldPass,
        [string]$ExpectedCode
    )

    $path = Join-Path $TempRoot "$Name.md"
    Set-Utf8NoBomContent -Path $path -Value $Content

    # Keep the fixture matrix in-process. The validator emits diagnostics before throwing.
    $output = [System.Collections.Generic.List[string]]::new()
    try {
        & $Validator -Path $path *>&1 | ForEach-Object { $output.Add([string]$_) }
    }
    catch {
        if ($ShouldPass -or -not $ExpectedCode -or ($output -join "`n") -notmatch [regex]::Escape($ExpectedCode)) {
            throw "${Name}: unexpected validation failure: $_`n$($output -join "`n")"
        }
        return
    }
    if (-not $ShouldPass) {
        throw "${Name}: expected validator failure ($ExpectedCode)"
    }
}

$validNote = @'
# Agent Run: valid-note

Location: `$HOME\.codex\runs\sample\20260728-1600-valid-note.md`
Started: `2026-07-28 16:00 +09:00`
Last updated: `2026-07-28 16:10 +09:00`
Phase: `readiness`

## Goal

Keep a structurally valid run note.

## Scope

- In scope: validator regression.
- Out of scope: unrelated changes.

## Expected Outcome and Evidence

| ID | Acceptance criterion | Evidence | Status |
| --- | --- | --- | --- |
| AC1 | The validator accepts this note. | Focused test. | passed |

- Non-goals and constraints: none.
- Open decisions or authority conflicts: none.

## Skills Used

| Skill | Purpose | Observable effect | Evidence |
| --- | --- | --- | --- |
| `codex-implementation` | Exercise the implementation contract. | Added focused regression evidence. | This test. |

## Research

- The validator has a deterministic seam.

## Decisions

- Keep the fixture minimal.

## Implementation Plan

- Run the validator.

## Changes

- Added a fixture.

## Verification

- Implementation feedback: passed.
- Format: passed.
- Lint: passed.
- Typecheck: not applicable.
- Test: passed.
- Build: not applicable.
- CI: local equivalent passed.
- Readiness: `ready`
- Residual risk or skipped optional evidence: none.

## Current State

- Complete.

## Handoff

- None.

## Next Step

- None.
'@

$validNoteLf = $validNote -replace "`r`n", "`n"
$validNoteCrLf = $validNoteLf -replace "`n", "`r`n"

try {
    if (-not (Test-Path -LiteralPath $Validator -PathType Leaf)) {
        throw "Validator is missing: $Validator"
    }

    New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null

    Invoke-ValidatorCase -Name "valid-lf" -Content $validNoteLf -ShouldPass $true
    Invoke-ValidatorCase -Name "valid-crlf" -Content $validNoteCrLf -ShouldPass $true
    Invoke-ValidatorCase -Name "invalid-phase" -Content ($validNote -replace 'Phase: `readiness`', 'Phase: `research`') -ShouldPass $false -ExpectedCode "RUN003"
    Invoke-ValidatorCase -Name "placeholder" -Content ($validNote -replace 'valid-note', '<task-name>') -ShouldPass $false -ExpectedCode "RUN004"
    Invoke-ValidatorCase -Name "escaped-newline" -Content ($validNote -replace '- Test: passed\.', '- Test: passed.\n\n- Build: passed.') -ShouldPass $false -ExpectedCode "RUN005"
    Invoke-ValidatorCase -Name "missing-skills" -Content ($validNote -replace '(?s)## Skills Used.*?(?=## Research)', '') -ShouldPass $false -ExpectedCode "RUN006"
    Invoke-ValidatorCase -Name "pending-ac-ready" -Content ($validNote -replace '\| AC1 \| The validator accepts this note\. \| Focused test\. \| passed \|', '| AC1 | The validator accepts this note. | Focused test. | pending |') -ShouldPass $false -ExpectedCode "RUN009"
    Invoke-ValidatorCase -Name "pending-check-ready" -Content ($validNote -replace '- Test: passed\.', '- Test: pending.') -ShouldPass $false -ExpectedCode "RUN010"
    $conditionalNote = $validNote.Replace('Readiness: `ready`', 'Readiness: `conditionally-ready`').Replace('optional evidence: none.', 'optional evidence: remote CI remains pending.')
    Invoke-ValidatorCase -Name "conditional-pending-test" -Content ($conditionalNote.Replace('Test: passed.', 'Test: pending.')) -ShouldPass $false -ExpectedCode "RUN010"
    Invoke-ValidatorCase -Name "conditional-with-risk" -Content $conditionalNote -ShouldPass $true
    Invoke-ValidatorCase -Name "conditional-without-risk" -Content ($conditionalNote -replace '- Residual risk or skipped optional evidence: remote CI remains pending\.', '- Residual risk or skipped optional evidence:') -ShouldPass $false -ExpectedCode "RUN011"
    Invoke-ValidatorCase -Name 'conditional-placeholder-risk' -Content ($conditionalNote.Replace('remote CI remains pending.', '—')) -ShouldPass $false -ExpectedCode 'RUN011'

    $compact = $validNote -replace '(?ms)^## Research.*?(?=^## Verification)', ''
    Invoke-ValidatorCase -Name 'compact' -Content $compact -ShouldPass $true
    Invoke-ValidatorCase -Name 'qualified-skill' -Content ($compact.Replace('codex-implementation','browser:control-in-app-browser')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'missing-evidence' -Content ($compact.Replace('This test.', '')) -ShouldPass $false -ExpectedCode 'RUN008'
    Invoke-ValidatorCase -Name 'duplicate-state' -Content ($compact + "`n## Current State`nStale status.") -ShouldPass $false -ExpectedCode 'RUN015'
    Invoke-ValidatorCase -Name 'fail-first' -Content ($compact.Replace('feedback: passed.', 'feedback: fail-first reproduced, then passed.')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'failed-final' -Content ($compact.Replace('Test: passed.', 'Test: failed.')) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'wrong-section' -Content ($compact.Replace('- Readiness: `ready`','').Replace('## Current State',"## Current State`n- Readiness: ready")) -ShouldPass $false -ExpectedCode 'RUN013'
    Invoke-ValidatorCase -Name 'conflicting-readiness' -Content ($compact + "`n- Readiness: unknown") -ShouldPass $false -ExpectedCode 'RUN013'
    Invoke-ValidatorCase -Name 'no-skills' -Content ($compact -replace '(?m)^\| `codex-implementation` .*$', '| None | — | — | — |') -ShouldPass $true
    Invoke-ValidatorCase -Name 'mixed-none' -Content ($compact.Replace('## Verification',"| None | — | — | — |`n## Verification")) -ShouldPass $false -ExpectedCode 'RUN008'

    $shortNote = $compact -replace '(?ms)^## Skills Used.*?(?=^## Verification)', "## Skills Used`n- plugin:skill: Added validator fixtures.`n`n"
    $shortNote = $shortNote -replace '(?ms)^- Implementation feedback:.*?(?=^- Readiness:)', "- Required: passed | pwsh test.ps1 | working tree`n"
    $shortNote = $shortNote -replace '(?ms)^## Expected Outcome and Evidence.*?(?=^## Skills Used)', "## Expected Outcome and Evidence`nReject invalid notes with fixture tests.`n`n"
    Invoke-ValidatorCase -Name 'routine' -Content $shortNote -ShouldPass $true
    Invoke-ValidatorCase -Name 'prose-pipeline' -Content ($shortNote.Replace('fixture tests.', '`git ls-files | sort | uniq`.')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'after-table' -Content ($compact.Replace('Non-goals and constraints: none.', 'Use git ls-files | sort | uniq.')) -ShouldPass $true
    $jp = $compact.Replace('ID | Acceptance criterion | Evidence | Status', '番号 | 受入条件 | 証拠 | 状態')
    Invoke-ValidatorCase -Name 'localized-ac' -Content $jp -ShouldPass $true
    Invoke-ValidatorCase -Name 'localized-failed' -Content ($jp.Replace('test. | passed |', 'test. | failed |')) -ShouldPass $false -ExpectedCode RUN009
    foreach ($rows in @("AC1 | first | check | passed`nAC2 | next | test | failed", '| AC1 | smoke | test | pending |')) {
        Invoke-ValidatorCase -Name 'bare-failure' -Content ($shortNote.Replace('Reject invalid notes with fixture tests.', $rows)) -ShouldPass $false -ExpectedCode RUN009
    }
    foreach ($last in @('未確認', 'FAIL', '')) {
        $rows = "R1 | 取込 | 単体試験 | passed`nR2 | 出力 | 未実施 | $last"
        Invoke-ValidatorCase -Name 'continued-unresolved' -Content ($shortNote.Replace('Reject invalid notes with fixture tests.', $rows)) -ShouldPass $false -ExpectedCode RUN009
    }
    $comparison = "| 項目 | 変更前 | 変更後 | 差分 |`n| --- | --- | --- | --- |`n| 処理時間 | 5秒 | 4秒 | -1秒 |"
    $verdict = $jp.Replace('番号 | 受入条件 | 証拠 | 状態', 'ID | 要件 | 証跡 | 合否')
    Invoke-ValidatorCase -Name 'criterion-id-failed' -Content ($verdict.Replace('test. | passed |', 'test. | failed |')) -ShouldPass $false -ExpectedCode RUN009
    foreach ($heading in @('結果', '比較結果', 'Status')) {
        Invoke-ValidatorCase -Name "comparison-$heading" -Content ($shortNote.Replace('Reject invalid notes with fixture tests.', $comparison.Replace('差分', $heading))) -ShouldPass $true
    }
    Invoke-ValidatorCase -Name 'comparison' -Content ($compact.Replace('Non-goals and constraints: none.', "Metrics`n`n$comparison")) -ShouldPass $true
    Invoke-ValidatorCase -Name 'placeholder-ac-evidence' -Content ($compact.Replace('Focused test.', 'TBD')) -ShouldPass $false -ExpectedCode RUN009
    $template = Get-Content -Raw -LiteralPath (Join-Path $ScriptDir '../templates/agent-run.md')
    if ($template -notmatch 'ID \| Acceptance criterion \| Evidence \| Status') { throw 'Template missing table guidance' }
    $template = $template -replace '(?m)^Phase: .*$', 'Phase: verification'
    $template = $template -replace '<[^>\r\n]+>', 'fixture'
    Invoke-ValidatorCase -Name 'template-in-progress' -Content $template -ShouldPass $true
    Invoke-ValidatorCase -Name 'template-ready' -Content ($template.Replace('Required: pending', 'Required: passed').Replace('`not-ready`', '`ready`')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'routine-none' -Content ($shortNote.Replace('plugin:skill: Added validator fixtures.', 'None')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'routine-missing-effect' -Content ($shortNote.Replace('Added validator fixtures.', '')) -ShouldPass $false -ExpectedCode 'RUN008'
    Invoke-ValidatorCase -Name 'routine-duplicate' -Content ($shortNote.Replace('fixtures.', "fixtures.`n- plugin:skill: More.")) -ShouldPass $false -ExpectedCode 'RUN008'
    Invoke-ValidatorCase -Name 'routine-mixed' -Content ($shortNote.Replace('fixtures.', "fixtures.`n- None")) -ShouldPass $false -ExpectedCode 'RUN008'
    Invoke-ValidatorCase -Name 'no-required' -Content ($shortNote.Replace('Required:', 'Optional:')) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'missing-command' -Content ($shortNote.Replace('pwsh test.ps1', '')) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'no-tested-state' -Content ($shortNote.Replace('working tree', '')) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'escaped-pipe' -Content ($shortNote.Replace('pwsh test.ps1', 'pwsh test.ps1 \| Out-String')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'empty-ac-table' -Content ($compact -replace '(?m)^\| AC1 .*$', '') -ShouldPass $false -ExpectedCode 'RUN009'
    Invoke-ValidatorCase -Name 'pending-in-progress' -Content ($shortNote.Replace('passed |', 'pending |').Replace('`ready`','`not-ready`')) -ShouldPass $true
    Invoke-ValidatorCase -Name 'optional-skip-ready' -Content ($shortNote.Replace('- Readiness:', "- Optional: skipped | remote CI | PR pending`n- Readiness:")) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'optional-skip-conditional' -Content ($conditionalNote.Replace('- Test: passed.', '- Required: passed | test | working tree').Replace('- Readiness:', "- Optional: skipped | remote CI | PR pending`n- Readiness:")) -ShouldPass $true
    Invoke-ValidatorCase -Name 'optional-pending-ready' -Content ($shortNote.Replace('- Readiness:', "- Optional: pending | remote CI | PR pending`n- Readiness:")) -ShouldPass $false -ExpectedCode 'RUN010'
    Invoke-ValidatorCase -Name 'optional-passed' -Content ($shortNote.Replace('- Readiness:', "- Optional: passed | lint | working tree`n- Readiness:")) -ShouldPass $true
    Invoke-ValidatorCase -Name 'legacy-command-pass' -Content ($compact.Replace('Test: passed.', 'Test: `npm test` passed.')) -ShouldPass $true
    foreach ($note in @($compact, $conditionalNote)) {
        $state = if ($note -eq $compact) { 'ready' } else { 'conditional' }
        $noEdges = $note.Replace('| AC1 | The validator accepts this note. | Focused test. | passed |', "| AC1 | first | check | passed |`nR2 | second | test | failed")
        Invoke-ValidatorCase -Name "mixed-ids-$state" -Content $noEdges -ShouldPass $false -ExpectedCode 'RUN009'
        foreach ($other in @('+ Required: failed | test | HEAD', 'Required: pending | test | HEAD', '1. Required: failed | test | HEAD', '- **Required:** failed | test | HEAD', 'CI: failed', '- Checks: fail, lint passed.')) {
            Invoke-ValidatorCase -Name "hidden-check-$state" -Content ($note.Replace('- Readiness:', "$other`n- Readiness:")) -ShouldPass $false -ExpectedCode 'RUN010'
        }
        foreach ($status in @('pending', 'partial', 'blocked', '`failed`', 'skipped', 'unknown', '')) {
            Invoke-ValidatorCase -Name "ac-$state-$status" -Content ($note.Replace('test. | passed |', "test. | $status |")) -ShouldPass $false -ExpectedCode 'RUN009'
        }
        foreach ($field in @(
            'Test: `npm test` failed.', 'Test: `npm test` pending.', 'Test: npm test', 'Test: did not pass.',
            'Test: npm test failed, lint passed.', 'Tests: blocked', 'Required: failed | npm test | HEAD',
            'Required: skipped | lint | HEAD', 'Required Test: pending', 'Required: pending | npm test | HEAD'
        )) {
            Invoke-ValidatorCase -Name "unresolved-$state" -Content ($note.Replace('Test: passed.', $field)) -ShouldPass $false -ExpectedCode 'RUN010'
        }
    }

    foreach ($note in @($compact, $conditionalNote)) {
        $onlySec = $note -replace '(?m)^\| AC1 .*$', 'SEC2 | one | test | passed'
        Invoke-ValidatorCase -Name 'no-outer-pipes' -Content $onlySec -ShouldPass $true
        Invoke-ValidatorCase -Name 'legacy-revision' -Content ($note.Replace('Test: passed.', 'Test: npm test passed (abc123)')) -ShouldPass $true
        foreach ($result in @('1 failure, 2 passed.', '1 failed and 9 passed', '1 failure then passed', 'failed pass', 'failure, then 2 passed', '0 of 1 passed.', 'did not pass.')) {
            Invoke-ValidatorCase -Name 'legacy-ambiguous' -Content ($note.Replace('Test: passed.', "Test: $result")) -ShouldPass $false -ExpectedCode RUN010
        }
        foreach ($result in @('Required: passed | ... | HEAD', 'Required: passed | test | TBD', 'Required: passed | test | **none**', 'Required: passed | 未実施 | HEAD', 'Required: passed | N/A | HEAD', 'Required: passed | check | none', 'Required: passed | — | unknown', 'Optional: passed | test | HEAD')) {
            Invoke-ValidatorCase -Name 'missing-required' -Content ($note.Replace('Test: passed.', $result)) -ShouldPass $false -ExpectedCode RUN010
        }
    }
    foreach ($status in @('failed', 'partial', 'blocked')) {
        $adverse = $conditionalNote.Replace('- Test: passed.', "- Required: passed | test | HEAD`n- Optional: $status | slow smoke | HEAD")
        Invoke-ValidatorCase -Name "optional-$status" -Content $adverse -ShouldPass $false -ExpectedCode RUN010
        $accepted = $adverse.Replace('slow smoke | HEAD', 'slow smoke | HEAD | Accepted by team lead | rerun smoke on staging')
        $twoChecks = $accepted.Replace('- Readiness:', "- Optional: failed | browser | HEAD`n- Readiness:")
        Invoke-ValidatorCase -Name "unaccepted-second-$status" -Content $twoChecks -ShouldPass $false -ExpectedCode RUN010
        Invoke-ValidatorCase -Name "accepted-both-$status" -Content ($twoChecks.Replace('browser | HEAD', 'browser | HEAD | Accepted by QA | check in staging')) -ShouldPass $true
        Invoke-ValidatorCase -Name "accepted-$status" -Content $accepted -ShouldPass $true
        $inline = $accepted.Replace('remote CI remains pending.', 'none')
        Invoke-ValidatorCase -Name "inline-$status" -Content $inline -ShouldPass $true
        Invoke-ValidatorCase -Name "inline-plus-skip-$status" -Content ($inline.Replace('- Readiness:', "- Optional: skipped | staging | HEAD`n- Readiness:")) -ShouldPass $false -ExpectedCode RUN011
        Invoke-ValidatorCase -Name "still-not-ready-$status" -Content ($accepted.Replace('conditionally-ready', 'ready')) -ShouldPass $false -ExpectedCode RUN010
    }
    Write-Host "Run-note validator regression tests passed."
}
finally {
    $tempFullPath = [System.IO.Path]::GetFullPath($TempRoot)
    $systemTemp = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    )
    $tempPrefix = $systemTemp + [System.IO.Path]::DirectorySeparatorChar
    if (-not $tempFullPath.StartsWith($tempPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove test directory outside the temp root: $tempFullPath"
    }
    if (Test-Path -LiteralPath $tempFullPath) {
        Remove-Item -LiteralPath $tempFullPath -Recurse -Force
    }
}
