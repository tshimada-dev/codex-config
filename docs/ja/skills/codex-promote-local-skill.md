---
source: skills/codex-promote-local-skill/SKILL.md
source_blob: 666aa9675d1dc73c3f2bc767578553f2a50a5050
canonical: false
---

# codex-promote-local-skill 日本語参考訳

この文書は `skills/codex-promote-local-skill/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

リポジトリ外のlocal Skillを一貫した基準で評価し、repository管理へ昇格する場合の変更、commit、install、旧Skill削除を回復可能かつ監査可能にする。

## 共有開発契約

`rules/development-workflow.md`に従う。repository evidenceには`codex-repo-scout`、永続的な変更には`codex-implementation`、stageとcommit readinessには`codex-pr-readiness`を使う。Skillの新規作成や大幅な再構成では`$skill-creator`を使う。

## Authority mode

userの依頼を変更前に分類する。

- `assess`: `promote`、`merge`、`keep-local`を評価・報告するだけで、編集、commit、install、rename、deleteを行わない。
- `promote`: repository管理Skillを実装してcommitするが、依頼されていなければinstallやlocal source削除を行わない。
- `full-migration`: 完全なworkflowを明示依頼された場合、評価、実装、commit、commitからのinstall、verify、旧Skill削除まで行う。

評価依頼だけから永久削除の権限を推測しない。

## Safety invariant

- original local Skillは、最終削除がverify・承認されるまでuser-ownedとして扱う。
- `.env`、認証ファイルとそのバックアップ、秘密鍵、Cookie、トークンなどの内容を読んだり報告したりしない。
- symbolic link、junction、sensitive-looking file、unexpected fileは追跡・copy・deleteせず拒否する。
- `__pycache__`、`.pyc`、`.DS_Store`、`Thumbs.db`などruntime noiseをrepositoryへ入れない。
- install前にcommitし、repository `HEAD`のtracked contentだけをinstallする。
- 旧Skillは最後に削除する。installed tree、managed manifest、commit、original snapshotのいずれかが一致しなければ削除しない。
- unrelated dirty-worktree changeと無関係なSkillを保持する。

## 1. Local sourceをsnapshotする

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

昇格が許可されている場合は、未使用の絶対パスを指定して `snapshot` を直接実行する。保存前に管理台帳と機密情報を含む可能性のあるファイル名を検査する。台帳が1行に1パスの旧形式と表示されたら、**昇格対象の Skill がまだない作業ツリー**で `scripts/install.ps1 -WhatIf` を実行し、同期範囲を確認する。許可された場合だけ通常の同期を完了し、手順1からやり直す。昇格後のコミットから通常の同期を実行してレビューを省略しない。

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

## 2. 管理価値を判定する

`codex-repo-scout`でlocal Skillとrepository Skillのdescription、role、dependency、script、testを比較する。

次を満たす場合に`promote`を選ぶ。

- 一時的な単発taskを超えて再利用可能
- private data、secret、偶発的な端末状態へ依存しない
- repositoryでの保守、配布、version historyに価値がある
- distinct triggerを持ち、既存Skillと実質重複しない
- deterministic testか明示的なcredible checkを用意できる
- authorityとfailure ruleでoperation riskを限定できる

既存Skillが同じtriggerやworkflowを所有し、有用部分を一貫性を壊さず吸収できる場合は`merge`を選ぶ。

personal、ephemeral、secret-bearing、machine-specific、保守するには狭すぎる、独立してtestできない場合は`keep-local`を選ぶ。

判定とevidenceを報告する。`assess` modeではここで停止する。

## 3. Promotionまたはmergeを実装する

promotionでは次を行う。

1. 64文字未満の簡潔な`codex-*`名を選ぶ。convention、trigger、collision回避を改善する場合だけrenameする。
2. `$skill-creator`で新Skillをscaffoldし、original local directoryをmove・mutationしない。
3. essential instruction、script、reference、assetだけを移行する。absolute machine pathとpersonal assumptionはparameterかdocumented prerequisiteへ置き換える。
4. `agents/openai.yaml`を追加・更新する。
5. scriptと壊れやすいworkflow ruleへfocused testを追加する。
6. `config/development-skills.json`、関連CI、`docs/ja/skills/<skill-name>.md`、`docs/ja/README.md`へ統合する。
7. `scripts/check-ja-source-commits.ps1 -Update`で日本語source metadataを更新する。

mergeでは`codex-implementation`を通じて所有Skillを編集し、regression evidenceを追加して、重複Skillを作らない。

## 4. Install前にverifyしてcommitする

`quick_validate.py`、focused test、repository workflow validation、installer dry run、Copilot packaging、日本語metadata検査を必要に応じて実行する。

`codex-pr-readiness`でscoped diffをreviewし、promotion fileだけをstageする。installed targetへ触れる前にcommitする。uncommittedまたはpartially stagedなSkill treeからinstallしない。

## 5. Commit済みSkillをinstallする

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

適用開始から検証終了まで、通常のインストーラーと共通の `CODEX_HOME/.codex-config-install.lock` を使う。競合した場合は停止する。移行元の記録、既存のインストール先、管理台帳、指定コミットと HEAD の一致を再確認してから、コミットの内容を配置する。PowerShell の改行はリポジトリの指定に従って CRLF にし、POSIX の実行権限を反映する。想定外のファイルがあれば削除せず停止する。台帳には対象 Skill のコミットとスナップショットのハッシュを `skill_commits` と `skill_snapshots` に記録し、全体の出所は変更しない。保存したバックアップのパスを報告する。処理が中断した場合は `CODEX_HOME/.promotion-*/previous` と `incoming` を保持し、双方の内容と台帳を確認する。旧 Skill の削除には進まない。

local sourceが最初からfinal Skill名だった場合はin-place promotionとして扱い、別の旧directory削除を行わない。

## 6. Rename前の旧Skillを最後に削除する

`full-migration` modeで旧Skill削除が明示承認されている場合だけ進む。assessment以降old sourceが変わっておらず、installed targetがcommit済みSkillと完全一致することを確認する。

```powershell
python $Audit verify-removal @InstallArgs @SourceArgs
if ($LASTEXITCODE -ne 0) { throw "Old Skill removal is blocked" }
```

`ready_for_old_skill_removal: true` と、旧 Skill を隔離・削除する明示的な許可を確認してから、下の専用コマンドを使う。Git とインストール先の検証後に移行元を再確認し、監査した `CODEX_HOME/skills` 直下のディレクトリを隔離する。同一のディレクトリで内容も変わっていないことを確認し、記録済みの項目だけを削除する。隔離直後の検査に失敗した場合は、安全に戻せるときだけ元の場所に戻す。不一致や中断があれば停止し、隔離先の残りを保持する。

```powershell
python $Audit remove-old @InstallArgs @SourceArgs --confirm-remove
if ($LASTEXITCODE -ne 0) { throw "Inspect the original and quarantine before proceeding" }
```

削除後は旧ディレクトリが存在せず、リポジトリに想定外の変更がないことを確認する。コミット、インストールしたファイル数、削除した旧パス、保持した無関係な変更を報告する。

## Failure handling

- snapshot後にsourceが変化したら停止し、変更をreviewしてからreplacement snapshotを作る。
- 管理価値が不明なら`keep-local`か`merge`を優先し、local directoryをすべてrepositoryへmirrorしない。
- testかrepository validationが失敗したらcommit・installしない。
- installがcommit済みtreeやmanifestと異なる場合は両Skillを保持して診断する。
- removal verificationが失敗したら旧Skillを保持し、delete scopeを広げない。

## Bundled script

- `scripts/audit_skill_promotion.py` で移行元の記録、Git からの単一 Skill のインストール、配置内容と旧 Skill の削除条件の確認を行う。
- `scripts/test_audit_skill_promotion.py`: sensitive path、runtime noise、tree mismatch、manifest coverage、source preservationのdisposable regression test
