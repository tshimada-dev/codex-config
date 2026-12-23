---
source: skills/codex-promote-local-skill/SKILL.md
source_blob: 666aa9675d1dc73c3f2bc767578553f2a50a5050
canonical: false
---

# codex-promote-local-skill 日本語参考訳

Codexが実行時に参照するのは[英語版のSKILL.md](../../../skills/codex-promote-local-skill/SKILL.md)です。

## 依頼の範囲を確認する

リポジトリの外で使っているスキルを調べ、今後どこで管理するかを判断します。移行する場合は、変更、コミット、インストール、旧スキルの削除までを記録します。問題が起きたときに復旧できることが前提です。

[共通の開発ルール](../rules/development-workflow.md)に従い、リポジトリの調査には[codex-repo-scout](codex-repo-scout.md)、恒久的な変更には[codex-implementation](codex-implementation.md)、ステージとコミットの準備には[codex-pr-readiness](codex-pr-readiness.md)を使います。新規作成や大幅な再構成には`$skill-creator`を使ってください。

| 依頼の範囲 | 実施すること |
| --- | --- |
| `assess` | `promote`、`merge`、`keep-local`のどれが適切かを報告する。編集、コミット、インストール、名前の変更、削除は行わない |
| `promote` | リポジトリで管理するスキルを実装してコミットする。インストールと移行元の削除は依頼がある場合だけ行う |
| `full-migration` | 一連の作業を明示的に依頼された場合に、評価、実装、コミット、コミットからのインストール、検証、旧スキルの削除まで進める |

評価だけの依頼に削除の許可は含まれません。削除条件を検証し、明示的な承認を得るまで、移行元はユーザーのファイルとして保護します。作業ツリーにある無関係な変更やほかのスキルも維持してください。

## 移行時の安全条件

`.env`、認証ファイルとそのバックアップ、秘密鍵、Cookie、トークンなどの内容は読み取ったり報告したりしません。シンボリックリンク、ジャンクション、機密情報を含むおそれのあるファイル、想定外のファイルは、参照先をたどらず、コピーも削除もせずに停止します。`__pycache__`、`.pyc`、`.DS_Store`、`Thumbs.db`などの自動生成物はリポジトリに含めません。

インストールの対象は、コミットを済ませたリポジトリの`HEAD`で追跡している内容だけです。旧スキルの削除は最後に行います。インストール結果、管理台帳、コミット、移行元のスナップショットに一つでも不一致があれば削除しません。

## 1. 移行元の内容を記録する

リポジトリ、`CODEX_HOME`、昇格元のSkill、リポジトリ内の移行先、インストール先には、リンク解決前の絶対パスを渡す。パスを解決する前と各ディレクトリに入る前に、シンボリックリンクやジャンクションがあれば停止する。スナップショットは昇格元のSkillとリポジトリの追跡対象の外に保存する。

```powershell
$Audit = "$RepoRoot/skills/codex-promote-local-skill/scripts/audit_skill_promotion.py"
if (-not [IO.Path]::IsPathFullyQualified($Audit) -or !(Test-Path -LiteralPath $Audit -PathType Leaf)) {
    throw "Expected an absolute audit script path in the trusted repository"
}
$ExpectedRoot = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($OldSkill))
```

評価だけの `assess` では、次の読み取り専用コマンドを実行して手順2に進む。

```powershell
$Report = python -B $Audit inspect --path "$OldSkill" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $Report.root -ne $ExpectedRoot -or $Report.sensitive_paths.Count) {
    throw "Source inspection blocked"
}
```

昇格が許可されている場合は、未使用の絶対パスを指定して `snapshot` を直接実行する。保存前に管理台帳と機密情報を含む可能性のあるファイル名を検査する。台帳が1行に1パスの旧形式と表示されたら、昇格対象のスキルがまだない作業ツリーで `scripts/install.ps1 -WhatIf` を実行し、同期範囲を確認する。許可された場合だけ通常の同期を完了し、手順1からやり直す。昇格後のコミットから通常の同期を実行してレビューを省略しない。

```powershell
$Snapshot = python -B $Audit snapshot --codex-home "$CodexHome" --path "$OldSkill" --output "$AuditSnapshot" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $Snapshot.root -ne $ExpectedRoot -or
    $Snapshot.output -ne [IO.Path]::GetFullPath($AuditSnapshot) -or
    $Snapshot.sensitive_paths.Count -or $Snapshot.source_sha256 -notmatch '^[a-f0-9]{64}$') {
    throw "Source snapshot blocked"
}
$SourceDigest = $Snapshot.source_sha256
```

保存先の絶対パスとハッシュを承認記録に残す。移行を続けるためにどちらも再取得しない。移行元が変わった場合は再度レビューし、別の移行として扱う。

通常のファイルは相対パス、サイズ、ハッシュを記録する。機密情報を含む可能性があるファイルはパス名だけを記録し、開いたりハッシュを計算したりしない。機密情報の疑いがあるパスや未対応のリンクがあれば停止する。昇格のために移行元のファイルを黙って除外しない。

## 2. 管理方法を選ぶ

`codex-repo-scout`で、ローカルとリポジトリのスキルを比較します。説明、役割、依存関係、スクリプト、テストを照合してください。

| 判定 | 選ぶ条件 |
| --- | --- |
| `promote` | 繰り返し使え、私的なデータ、秘密情報、偶然の端末状態に依存しない。リポジトリで保守、配布、履歴管理を行う利点がある。既存スキルと実質的に重複せず、使う条件も明確である。結果が安定するテストか信頼できる具体的な確認方法があり、権限と失敗時の規則でリスクを限定できる |
| `merge` | 既存スキルと使う条件や手順が同じで、有用な部分を既存スキルに無理なく取り込める |
| `keep-local` | 個人用または一時的な用途に限られる。機密情報を含む場合や特定の端末に依存する場合、保守に見合う用途がない場合、単独で検証できない場合も該当する |

判定と根拠を報告し、`assess`の場合はここで終了します。

## 3. 新規登録または統合を実装する

新たに管理するスキルには、64文字未満で`codex-*`形式の簡潔な名前を付けてください。名前の変更は、命名規則に合わせる場合、利用条件を明確にする場合、名前の衝突を避ける場合に限ります。

`$skill-creator`で新しいスキルのひな型を作り、元のディレクトリは移動も変更もしません。必要な指示やスクリプト、参考資料、素材だけを移してください。端末固有の絶対パスや個人の環境に依存する前提は、引数にするか必要条件として明記します。

`agents/openai.yaml`を追加または更新し、スクリプトや誤りやすい手順に対象を絞ったテストを追加します。`config/development-skills.json`、関連するCI、`docs/ja/skills/<skill-name>.md`、`docs/ja/README.md`に反映してください。`scripts/check-ja-source-commits.ps1 -Update`で日本語訳の参照情報を更新します。

既存スキルに統合する場合は、`codex-implementation`で該当するスキルを修正し、回帰がないことを確認します。重複するスキルは作りません。

## 4. インストール前に検証してコミットする

必要に応じて`quick_validate.py`、対象を絞ったテスト、リポジトリの手順の検証、インストーラーの試行、Copilot向けのパッケージ作成、日本語訳の参照情報の検査を行います。

`codex-pr-readiness`で対象の差分をレビューし、移行に必要なファイルだけをステージしてください。インストール先を変更する前にコミットを済ませます。未コミットの内容や、一部しかステージしていないスキルはインストールしません。

## 5. コミットしたスキルをインストールする

昇格には次の専用コマンドを使う。通常の `install.ps1 -Overwrite` は管理対象全体に作業ツリーをコピーするため、今回の承認範囲を検証できない。信頼できる監査スクリプトをインストール先の外から実行する。`$ExpectedCommit` には手順4でレビューしたコミットIDの全文を設定し、削除の確認まで同じ値を使う。

```powershell
$InstallArgs = @("--repo-root", $RepoRoot, "--skill-name", $SkillName,
                 "--codex-home", $CodexHome, "--expected-commit", $ExpectedCommit)
$SourceArgs = @("--old-skill-path", $OldSkill, "--source-snapshot", $AuditSnapshot,
                "--source-sha256", $SourceDigest)
python $Audit install @InstallArgs @SourceArgs
if ($LASTEXITCODE -ne 0) { throw "Promotion preview failed" }
```

プレビューでインストール先、既存ファイルの一覧とハッシュ（新規なら未作成であること）、追加・上書きの対象を確認する。想定外の内容がある場合やユーザーの許可がない場合は停止する。確認後に限り、プレビューの `approval` を `$ApprovedDigest` に設定する。この値は状態の照合に使う。値の取得だけで許可を得たと判断したり、確認を省いて自動適用・再取得したりしない。

```powershell
python $Audit install @InstallArgs @SourceArgs --apply $ApprovedDigest
if ($LASTEXITCODE -ne 0) { throw "Promotion install failed" }
```

適用時にインストール結果の検証も行う。作業再開時に単独で確認する場合は `python $Audit verify-install @InstallArgs` を使う。

適用開始から検証終了まで、通常のインストーラーと共通の `CODEX_HOME/.codex-config-install.lock` を使う。競合した場合は停止する。移行元の記録、既存のインストール先、管理台帳、指定コミットとHEADの一致を再確認してから、コミットの内容を配置する。PowerShellの改行はリポジトリの指定に従ってCRLFにし、POSIXの実行権限を反映する。想定外のファイルがあれば削除せず停止する。台帳には対象スキルのコミットとスナップショットのハッシュを `skill_commits` と `skill_snapshots` に記録し、全体の出所は変更しない。保存したバックアップのパスを報告する。処理が中断した場合は `CODEX_HOME/.promotion-*/previous` と `incoming` を保持し、双方の内容と台帳を確認する。旧スキルの削除には進まない。

移行元が初めから移行後と同じ名前なら、同じ場所で管理方法を切り替えます。別の旧ディレクトリを削除する処理は不要です。

## 6. 名前を変更した場合は最後に旧スキルを削除する

`full-migration`で旧スキルの削除が明示的に承認された場合だけ進みます。評価後に移行元が変わっていないことと、インストール結果がコミット済みのスキルと完全に一致することを確認してください。

```powershell
python $Audit verify-removal @InstallArgs @SourceArgs
if ($LASTEXITCODE -ne 0) { throw "Old Skill removal is blocked" }
```

`ready_for_old_skill_removal: true` と、旧スキルを隔離・削除する明示的な許可を確認してから、下の専用コマンドを使う。Git とインストール先の検証後に移行元を再確認し、監査した `CODEX_HOME/skills` 直下のディレクトリを隔離する。同一のディレクトリで内容も変わっていないことを確認し、記録済みの項目だけを削除する。隔離直後の検査に失敗した場合は、安全に戻せるときだけ元の場所に戻す。不一致や中断があれば停止し、隔離先の残りを保持する。

```powershell
python $Audit remove-old @InstallArgs @SourceArgs --confirm-remove
if ($LASTEXITCODE -ne 0) { throw "Inspect the original and quarantine before proceeding" }
```

削除後は旧ディレクトリが存在せず、リポジトリに想定外の変更がないことを確認する。コミット、インストールしたファイル数、削除した旧パス、保持した無関係な変更を報告する。

## 失敗したときの対応

スナップショットを保存した後に移行元が変わったら停止し、変更をレビューしてから記録を取り直します。リポジトリで管理する利点が不明なら`keep-local`か`merge`を優先し、ローカルのディレクトリ全体をそのまま複製しません。

テストやリポジトリの検証に失敗したら、コミットやインストールに進まないでください。インストール結果がコミット内容や管理台帳と異なる場合は、両方のスキルを保持して原因を調べます。削除条件を確認できない場合は、対象を広げず旧スキルを残します。

## 付属のスクリプト

移行元の記録とGitからの単一スキルのインストールには、`scripts/audit_skill_promotion.py`を使ってください。配置内容と旧スキルの削除条件の確認にも使えます。

`scripts/test_audit_skill_promotion.py`は使い捨てのデータで回帰を検証します。検査対象は機密性の高いパス、自動生成物、ファイル構成の不一致、台帳の記載範囲、移行元の保護です。
