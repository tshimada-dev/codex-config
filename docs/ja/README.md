# Codexの使い方と日本語参考訳

[README](../../README.md) · [インストールと更新](installation.md) · [共有設定とプロファイル](../../config/README.md) · [GitHub Copilotへの導入](copilot.md)

このページでは、やりたい作業からルールやスキルを探せます。
Codexに配布するのはリポジトリ直下にある英語の定義です。日本語訳と内容が異なる場合は、英語の原文を優先してください。

## 依頼の範囲を決める

[共通ルール](AGENTS.md)には、Codexがそのまま進めてよい作業と、利用者に確認する作業をまとめています。
たとえば「原因を調べて報告して」と頼んだ場合、コードの修正まで任せるかどうかは利用者が決めます。
プロジェクト固有のテスト方法や作業範囲は、[リポジトリ用のひな形](templates/repo-agents.md)を参考に`AGENTS.md`に書いてください。

[開発手順](rules/development-workflow.md)では、仕様とテストが食い違うときの判断方法や、修正後にどこまで検証するかを定めています。
作業中は[調査](rules/checklists/research.md)、[実装](rules/checklists/implementation.md)、[CIの修正](rules/checklists/ci-fix.md)のチェックリストを活用してください。

## 開発中に使うスキル

変更箇所と確認方法が分かっている場合は、すぐに修正に進めます。
判断に迷ったときは、次の表で状況に合う手順を探してください。

| こんなとき | 参照するスキル |
| --- | --- |
| 対象や権限について指示が食い違い、安全に進められない | [依頼内容の確認](skills/codex-task-intake.md) |
| 設定の参照先や、どのテストを使うかが分からない | [リポジトリの調査](skills/codex-repo-scout.md) |
| 複数の変更をどの順に進めるか決めたい | [作業の分割](skills/codex-plan-slices.md) |
| 現象が再現しにくい、原因の候補が複数ある | [不具合の原因調査](skills/codex-debug-discipline.md) |
| コードやドキュメントを変更し、影響範囲を確認したい | [実装と検証](skills/codex-implementation.md) |
| 画面幅や入力操作で表示が変わる | [ブラウザでのUI検証](skills/codex-ui-quality-gate.md) |
| コミット前の差分を確認したい、レビューの指摘に対応したい | [PRの準備](skills/codex-pr-readiness.md) |

## 作業を引き継ぐ

[長い作業の進め方](rules/long-running-workflow.md)に該当するときは、[ランノートのひな形](templates/agent-run.md)を使います。
作業ごとに1件のノートを更新し、中断した時点で確認できたことと、次に誰が何をするかを残します。

再開時は`Current State`、`Handoff`、`Next Step`を読み、`Verification`に記録した結果が今の差分にも当てはまるか確認してください。
リポジトリに保存場所の指定がなければ、Codexのホームにある`runs/<リポジトリ名>/`から探せます。

このリポジトリの[検査スクリプト](../../scripts/validate-run-note.ps1)で、ランノートの書式や検証結果と完了判定の整合性を確認できます。
次の例では、指定したパスを手元のノートに置き換えてください。

```powershell
./scripts/validate-run-note.ps1 -Path "$HOME/.codex/runs/my-project/20260719-1030-search.md"
```

## コマンドの実行と障害調査

[コマンドの実行規則](rules/command-policy.md)と[既定の許可範囲](rules/default.md)には、コマンドごとの扱いをまとめています。
読み取りと書き込み、外部通信の可否は[プロファイルの比較表](../../config/README.md)で確認してください。

| 作業 | 参照する手順 |
| --- | --- |
| クラウドや稼働中のデータベースを操作する | [対象環境と承認範囲の確認](skills/codex-cloud-ops-intake.md) |
| SSHで接続し、`doas`で権限を切り替える | [リモートでの保守作業](skills/codex-secure-ssh-doas-ops.md) |
| 複数日にわたって機器やサービスの障害を追う | [現地調査](skills/codex-field-investigation-loop.md)、[仮説の検証](skills/codex-field-investigation-loop/references/hypothesis-loop.md)、[調査記録](skills/codex-field-investigation-loop/references/investigation-state.md) |
| Codexのローカルデータが増えて動作が重い | [保存データの調査と整理](skills/codex-clean-local-state.md) |
| 個人用のスキルをリポジトリで共有したい | [共有の判断と移行手順](skills/codex-promote-local-skill.md) |

## 他のツールやエージェントに依頼する

[Claude Codeによる外部レビュー](skills/codex-claude-code-reviewer.md)を利用する場合は、送ってよい情報と依頼範囲を確認してください。
複数の立場から論点を検討する場合は、[討論の進め方](skills/codex-autonomous-debate.md)と[会話記録の表示仕様](skills/codex-autonomous-debate/references/group-chat-ui.md)を参照できます。

## 工数見積もりと検証記録

[見積もりの進め方](skills/codex-effort-estimator.md)では、概算から見積書の作成まで、目的に応じて手法を選びます。
計算の根拠をたどるには、[手法別の資料](skills/codex-effort-estimator/references/README.md)と[Excel出力例](../samples/README.md)を併せてご覧ください。

| 確認したいこと | 記録 |
| --- | --- |
| 経験者と見積もりを比較したときに、何が違ったか | [見積もりの比較事例](case-studies/estimator-vs-veteran.md) |
| 推定に使う生産性をどう見直したか | [実績に基づく補正](evaluations/estimator-actual-calibration.md) |
| 複数の手法で似た見積もりが出たときに、どう扱うか | [見かけ上の一致の検証](evaluations/estimator-false-convergence.md) |
| 原因調査のスキルを使うと、調査結果や手数が変わるか | [デバッグの比較実験](evaluations/debug-discipline-ab.md) |

## 日本語訳を更新する人へ

作業ルールを変える場合は英語の原文を修正し、その内容を日本語訳にも反映してください。
各訳の冒頭にある`source`は原文のパスです。原文の版を`source_commit`か`source_blob`のどちらかで記録します。
確定済みのコミットを参照するときは前者、原文と訳を同時に追加・変更するときは後者を使います。

原文の版と訳の記録を照合するには、リポジトリのルートで次のコマンドを実行してください。

```powershell
./scripts/check-ja-source-commits.ps1
```

訳文の本文に未コミットの変更があるうちに、次のコマンドで版の記録を更新してください。
実行後は差分を読み、上の照合をもう一度実行します。

```powershell
./scripts/check-ja-source-commits.ps1 -Update
```

原文の変更を読んで訳文を変える必要がないと確認した場合だけ、`-Update -AllowMetadataOnlyUpdate`で版の記録だけを更新できます。
