---
source: skills/codex-clean-local-state/SKILL.md
source_blob: a5586d096815f7810943379a70cb8ea35de41d00
canonical: false
---

# codex-clean-local-state 日本語参考訳

この文書は `skills/codex-clean-local-state/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

最近の作業を保護しながら、肥大化した Codex Desktop の local state を診断・整理する。transcript本文、`auth.json`、secret、config値、log本文は読まず、aggregate metadata だけを扱う。

## Safety contract

- 最初はread-onlyで調査し、userが永久削除を明示承認するまでlocal stateを変更しない。
- `CODEX_HOME` 全体を削除しない。config、auth、skills、plugins、attachments、worktrees、memories、goals、その他無関係なapplication dataは対象外とする。
- shutdown前にtimezone付きcutoffを1つ固定し、app終了待ちの間にretention windowを動かさない。
- transcript mtimeと`threads.updated_at_ms`の両方がcutoffより古いthreadだけを候補にする。
- recent、missing、root外、timestamp不明、job参照中のthreadが含まれるparent/child spawn component全体を保護する。
- プロジェクトで絞り込む前に、同じファイルを指すすべてのスレッドと、親子関係でつながるスレッド全体を保護する。バックアップ後にDBの書き込みロックを取得して候補を再確認し、変更があればファイルを移動する前に停止する。
- `agent_job_items`をschema generationによっては存在しないoptional tableとして扱う。存在する場合は`assigned_thread_id`を必須とし、参照されるthreadをすべて保護する。table全体が存在しない場合だけreference sourceをunavailableとして記録し、spawn graphによる保護を継続する。存在するが非互換なtableは受け入れない。
- DB evidenceと対応しないtranscript fileは保持する。
- 実行候補のID、パス、ファイルの識別情報、サイズ、更新時刻、DBの更新日時、アーカイブ状態を承認済みの計画と照合する。候補の追加や変更があれば停止する。
- normalized project working directoryごとに最新sessionを特定する。execution candidateにそのprojectの最新sessionが含まれる場合は、project、thread ID、最終更新時刻、sizeを明示し、そのsessionを含む明示的な削除承認を得るまで実行しない。この開示より前に得た一般的なretention cleanup承認だけでは不十分とする。
- mutation前にCodex Desktop processを停止し、live SQLiteを編集しない。
- output directoryは`CODEX_HOME/backups`直下の一意なchildに限定する。
- output作成やtranscript移動より前に、state/log DBの必須table・column・integrity・foreign keyを検証する。
- transcript候補が0件で、どちらのdatabaseも回収可能領域が64 MiB以上かつ10%以上という条件を満たさない場合は、output directory作成前にno-opで終了する。
- backup作成前に、両database backup、session index、最大databaseの2倍のVACUUM作業領域、plan metadata、および見積もりの10%（最低64 MiB）の安全余裕を満たす空き容量を要求する。
- mutation前に`state_5.sqlite`、`logs_2.sqlite`、`session_index.jsonl`をbackupする。recent workを正常に開けるまでbackupを保持する。
- post-restart verificationが通るまでtranscriptをexact quarantineに残す。quarantine purgeは別の明示承認後に行う。
- 小さなnamed setでは、installed CLIが対応していればofficial `codex delete`を優先する。bundled bulk cleanerはretention-based cleanupでofficial CLIが使えない、または非実用的な場合だけ使う。

## 1. 変更せずに診断する

`CODEX_HOME`を解決する。defaultは`~/.codex`。

```powershell
python scripts/inspect_codex_state.py --root "$CodexHome" --days 14 --output "$AuditDir\inventory.json"
```

以下を報告する。

- `sessions`と`archived_sessions`のtotal/old transcript数とsize
- `logs_2.sqlite`のsizeと回収可能free-page見積もり
- `state_5.sqlite`のsize
- process toolが利用可能ならCodex/ChatGPT process数とmemory

古いtranscript fileが存在するだけで安全に削除できるとは判断しない。

## 2. Guarded baseline planを作る

`inventory.json`のexact `cutoff`を再利用する。

```powershell
python scripts/cleanup_stale_codex_sessions.py --root "$CodexHome" --cutoff "$Cutoff" --plan-output "$BaselinePlan"
```

新しい計画ファイルを使う。レビュー時に、試行結果の `baseline_sha256` を、基準日時、対象プロジェクト、候補、承認済みの最新セッション ID とともに計画ファイルとは別に記録する。レビューしたファイルの SHA-256 と照合し、記録した値を `$BaselineSha256` として待機スクリプトまたは実行コマンドに渡す。承認後にファイルから計算し直した値で代用しない。値や対象範囲が変わった場合は停止し、新しい計画をユーザーと確認する。

userが承認したprojectだけをcleanupする場合は、承認済みprojectごとに`--project-cwd <absolute-project-path>`を1つ追加する。`selection.project_cwds`に正規化済みの承認済みpathだけが含まれることを確認する。executionはこのselectionをbaselineから再読込して不一致を拒否する。subsetを作る目的でcandidateを手編集しない。

次を確認する。

- `cross_boundary_edges`が0
- `latest_project_session_candidates`に、normalized project working directoryごとの最新sessionであるcandidateがすべて列挙される
- candidateのfile timestampとDB timestampが両方old
- recentまたはconnected workがprotectedとして数えられている
- unmapped fileが保持される
- candidate数とbytesがuserに提示する内容と一致する

cutoff、永久削除数、transcript回収見積もり、log compaction見積もり、一時backup/quarantine容量、二段階purgeを説明する。`latest_project_session_candidates`が空でなければ、各candidateのproject、thread ID、最終更新時刻、sizeを示し、そのprojectで最後に使用されたsessionであることを明言する。そのsessionを明示的に含む削除承認を得るまで停止する。それ以外で削除承認をまだ得ていなければ、停止して明示承認を求める。

実行結果が`status: no-op`の場合、output directoryとbackupは作成されていない。retention cleanupが定常状態にあると報告し、変更を発生させる目的でVACUUMや安全閾値の引き下げを強制しない。

## 3. App終了後だけ実行する

`CODEX_HOME/backups` の下に、未作成で一意の出力先を指定する。親ディレクトリを含めてリンクを経由しないパスを使う。各プロジェクトの最新セッションについて、明示承認を得た ID ごとに Python コマンドへ `--approve-latest-id <thread-id>` を追加する。Windows の待機スクリプトでは、引数一覧に `'-ApprovedLatestIds', 'id1,id2'` を追加する。同時刻の最新セッションも含め、承認済みの対象 ID を過不足なく指定する。該当がなければ省略する。計画から承認 ID を自動入力しない。

Windows では、Codex 終了後も処理を継続できるよう、付属の待機スクリプトを非表示の PowerShell プロセスで起動する。

```powershell
Start-Process -FilePath powershell.exe -WindowStyle Hidden -ArgumentList @(
  '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$SkillRoot\scripts\wait_and_execute.ps1`"",
  '-Execute', '-CodexHome', "`"$CodexHome`"", '-BaselinePlan', "`"$BaselinePlan`"",
  '-BaselineSha256', $BaselineSha256, '-OutputDir', "`"$OutputDir`"", '-Cutoff', "`"$Cutoff`""
)
```

終了前に、状態ファイル（既定は `$BaselinePlan.status.txt`）と実行ログ（既定は `$BaselinePlan.runner.log`）の実際のパスを伝える。親ディレクトリにリンクを含まない、互いに異なる未使用のパスを使う。タスクトレイから Codex を完全終了し、アプリの外で状態ファイルを確認してもらう。待機対象は `ChatGPT`、`codex`、`codex-code-mode-host`。 `ChatGPT Classic` は対象外とする。

`cleanup-succeeded` または `cleanup-skipped` なら再起動して作業を再開する。タイムアウトや再起動検知を含む `cleanup-failed` の場合は、待機スクリプトの終了と、変更処理が始まっていたかを確認してから再起動する。状態が不明または処理中なら、書き込みが続いている可能性があるため再起動しない。再試行時は状態ファイル、実行ログ、出力先に新しいパスを使う。

Windows以外ではPowerShell waiterを使わず、すべてのCodex Desktop process終了を待つ外部processを用意するか、別terminalからexecutorを実行してもらう。

```text
python scripts/cleanup_stale_codex_sessions.py --root <CODEX_HOME> --cutoff <CUTOFF> --execute --ack-app-stopped --baseline <PLAN> --baseline-sha256 <APPROVED_SHA256> --output-dir <NEW_OUTPUT_DIR>
```

app実行中に`--ack-app-stopped`を渡さない。

## 4. 再起動後に検証する

再開時も、実行時に記録した `$OutputDir` を大文字・小文字までそのまま使う。

```powershell
python scripts/verify_cleanup.py --root "$CodexHome" --output-dir "$OutputDir"
```

以下をすべて通す。

- removed IDがexecution candidateと完全一致する
- protected/recent rowやfileが欠落していない
- 元の場所に削除対象のファイルやインデックス項目が残っていない
- インデックスをバックアップした場合は、現在もインデックスが存在し、バックアップにある保護対象 ID がすべて残っている
- 隔離ファイルのパス、デバイス ID、ファイル ID、サイズ、ナノ秒単位の更新時刻が実行計画と一致し、ディレクトリの識別情報がバックアップの記録と一致する
- state、logs、backup hash検査が通る
- 状態 DB とログ DB の両方で SQLite の外部キーエラーが 0 件
- VACUUM前後でlog row signatureが不変で、restart後のlog数は減少していない

removed thread row、quarantine中のtranscript bytes、DB前後size、backup path、主観的なprocess/memory改善を報告する。quarantine purge前にrecent workを1、2件開いてもらう。

## 5. 検証成功後だけquarantineをpurgeする

`verification.json` が `passed: true` で最近のセッションを開けたら、実行計画にある各プロジェクトの最新セッションも含めて、完全削除の明示承認を別途得る。以下のコマンドに、承認済みの最新セッションの ID ごとに `--approve-latest-id <thread-id>` を追加する。該当がなければ省略する。

```powershell
python scripts/cleanup_stale_codex_sessions.py --root "$CodexHome" --purge-quarantine --ack-verified --output-dir "$OutputDir"
```

再検証時は、同じ実行計画の前回の検証結果を「未完了」に更新してから検査する。更新できない場合は古い合格記録が残ることがあるため、停止して原因を確認する。完全削除の処理では、削除記録を作る前に、現在の状態 DB、ログ DB、保護対象ファイル、インデックスを改めて検査する。検査に失敗した場合や読み取れない場合は削除しない。

完全削除の前に、バックアップ先、両 DB と保存済みインデックスの識別情報とハッシュ、検証記録、隔離先全体を再検査する。各ファイルと親ディレクトリの識別情報は削除直前にも確認する。リンク、Windows の再解析ポイント、想定外の項目、計画やバックアップの記録との不一致、既存の `PURGED`、二重削除は拒否する。会話ファイルの検査にはファイルシステムのメタデータだけを使う。削除中は他のプロセスからの書き込みを避ける。識別情報のない旧版の隔離データはそのまま保持して調査する。削除後に再検証し、DB とインデックスのバックアップは別途削除の承認を得るまで保持する。

## Failure handling

- planning/preflightが必須table、column、integrity、foreign keyの不足で失敗したら停止する。欠落を許容するtableは、上記で明示したoptionalな`agent_job_items`だけとする。DBをその場しのぎでpatchしない。
- 空き容量preflightが失敗した場合はrequired bytesとavailable bytesを報告し、mutation前に停止する。この検査を迂回せず、skillの保護範囲外で先に空き容量を確保する。
- waiter失敗時はstatus、runner log、`FAILED.json`、backup、quarantineを確認する。同じoutput directoryで2回目を開始しない。
- DB の確定前に失敗すると、各会話ファイルとインデックスを個別に復元する。ファイルや移動元・隔離先の親ディレクトリが変わった場合、元の場所にファイルが再作成された場合は隔離を維持する。今回の `FAILED.json` または標準エラーで復元失敗を確認し、両方の場所を保全して手動復元前に明示承認を得る。
- metadata commit後の失敗では、backupとquarantineを保持してretry/restore前に診断する。
- 完全削除が止まったら出力先と残ったファイルを保全する。排他的に作成する `purge-journal.jsonl` に、計画のハッシュ、対象 ID、各削除の着手と完了を記録する。この記録があれば自動再実行は拒否される。再検証が返すのは現在のファイルの状態である。`absent`（見つからない）、`retained`（隔離中）、`unresolved`（確認不能）の各 ID を、作業者がジャーナルの削除記録と照合する。見つからないだけで削除済みと断定しない。`recovery-required` の場合は差異を報告し、復旧方針について別途承認を得る。再実行のために記録やマーカーを消さない。DB のバックアップには会話本文が含まれない。
- cleanup成功後もappが遅い場合は、renderer/process数、app cache、extension/plugin、current-version supportを別途調査し、削除範囲を自動拡張しない。

## Bundled scripts

- `scripts/inspect_codex_state.py`: read-only aggregate inventoryと回収見積もり
- `scripts/cleanup_stale_codex_sessions.py`: guarded plan、destructive executor、exact verified purge
- `scripts/wait_and_execute.ps1`: Windows app-exit waiterとexecutor launcher
- `scripts/verify_cleanup.py`: backup-to-current post-restart auditとverification artifact
- `scripts/test_cleanup_stale_codex_sessions.py`: preflight、protection、rollback、quarantine、verification、purgeのdisposable integration tests
- `scripts/test_wait_and_execute.ps1`: 使い捨てデータを使う Windows 待機スクリプトのテスト
