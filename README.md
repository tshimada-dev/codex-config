# Codex Config

[English](README.en.md) · [日本語の手引き](docs/ja/README.md) · [インストールと更新](docs/ja/installation.md) · [設定と権限](config/README.md)

Codexに開発を依頼するときの作業ルールとスキルをまとめた個人用の設定集です。
依頼した範囲に変更を絞り、何を確かめて作業を終えたかを後から追えるようにしています。

検索条件をクリアすると並び順まで戻ってしまう。そんなときは、変えたい動作と残したい動作を一緒に伝えてください。

> 検索条件をクリアしても、選んだ並び順は残してください。
> 初回表示の並び順は今のままにしてください。

Codexは並び順を初期化する箇所を調べ、可能ならテストで不具合を再現してから修正します。
画面を変更した場合、ブラウザで確かめるのは初回表示と条件をクリアした後の並び順です。
最後に差分を見て、依頼と無関係な変更が混ざっていないか確認します。

## まず試す

GitとPowerShell 7以上が必要です。Windows、macOS、Linuxのいずれでも、まずコピー先と対象ファイルを確認してください。

```sh
git clone https://github.com/tshimada-dev/codex-config.git
cd codex-config
pwsh ./scripts/install.ps1 -WhatIf
```

標準の導入先は`~/.codex`です。環境変数`CODEX_HOME`を設定している場合はその場所を使います。
ここに置く`AGENTS.md`は他のプロジェクトでも有効です。[共通ルールの日本語訳](docs/ja/AGENTS.md)を読み、適用範囲を確認してください。

```sh
pwsh ./scripts/install.ps1
```

通常の導入では、Gitで管理している`AGENTS.md`、`rules/`、`templates/`、`skills/codex-*/`をコピーします。
既存のファイルと内容が違うと、上書きする前に停止します。`config.toml`とプロファイルの変更には[別の指定](config/README.md)が必要です。

導入後は作業先で新しいチャットを開き、「このプロジェクトで読み込んだ作業ルールと、テスト方法を教えて。ファイルは変更しないで」と依頼してみてください。
既存の設定を残して試す方法や更新手順は[インストールと更新](docs/ja/installation.md)にまとめました。

## 状況に応じてスキルを使う

小さな修正なら、変更してほしい内容と期待する動作をそのまま伝えます。
調査だけで終えてほしいときや、レビューで直す指摘を絞りたいときは、その範囲も明記してください。

| 依頼の例 | スキルと役割 |
| --- | --- |
| 「この設定を読む箇所とテストを探して。調査だけでいい」 | [`repo-scout`](docs/ja/skills/codex-repo-scout.md)で呼び出し元と影響範囲を確認 |
| 「APIと画面を別々にリリースできる順に分けて」 | [`plan-slices`](docs/ja/skills/codex-plan-slices.md)で依存関係と各段階の完了条件を整理 |
| 「二重送信がときどき起きる。発生条件を調べて」 | [`debug-discipline`](docs/ja/skills/codex-debug-discipline.md)で原因の候補を一つずつ検証 |
| 「空欄でも保存できるようにして。入力済みの値は維持して」 | [`implementation`](docs/ja/skills/codex-implementation.md)で修正し、両方の条件をテスト |
| 「スマホ幅でも保存ボタンを押せるか確認して」 | [`ui-quality-gate`](docs/ja/skills/codex-ui-quality-gate.md)で表示と操作をブラウザで確認 |
| 「レビューの指摘のうち、二重送信の件だけ直して」 | [`pr-readiness`](docs/ja/skills/codex-pr-readiness.md)で対象を絞り、修正後の差分と検証結果を確認 |

表ではスキル名の`codex-`を省いています。明示的に呼ぶときは`$codex-repo-scout`のように指定してください。
[スキル一覧](docs/ja/README.md)には、工数見積もりや障害調査、クラウド操作の手順もあります。

## チームで使うとき

全員で守るルールは、[ひな形](templates/repo-agents.md)を参考に、対象リポジトリの`AGENTS.md`に書きます。
テストコマンドや変更してよい範囲、レビューで修正を求める基準を具体的に決めてください。
「軽微な指摘は保留」といった優先度の基準は、チームごとに指定できます。

作業が30分を超える見込みなら、Codexは[ランノート](docs/ja/rules/long-running-workflow.md)を1件作り、決定事項、検証結果、再開時の作業を記録します。
複数のリポジトリやサブシステムにまたがる作業、CIの修正、中断に備える作業も対象です。

## 検証記録と出力例

[デバッグの比較実験](docs/ja/evaluations/debug-discipline-ab.md)では、2つの課題でスキルの有無による採点差はありませんでした。
[実装手順を短くした実験](docs/evaluations/implementation-loop-lightweight-ab.md)では、課題によって所要時間の差が逆転しました。
評価の条件は各記録を、別の課題で比較する方法は[ベンチマークの手引き](benchmarks/README.md)をご覧ください。

工数見積もりでは、[架空案件のExcelファイル](docs/samples/estimator-synthetic-sample.xlsx)で作業別の見積もりから合計までを追えます。
[シートの読み方](docs/samples/README.md)と、[経験者の見積もりと比較した事例](docs/case-studies/estimator-vs-veteran.md)も公開しています。

## GitHub Copilotとの連携

表にある6つのスキルをGitHub Copilotで使いたい場合は、[Copilot用の変換手順](docs/ja/copilot.md)に従ってください。

## ライセンス

[MIT License](LICENSE)
