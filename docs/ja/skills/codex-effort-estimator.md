---
source: skills/codex-effort-estimator/SKILL.md
source_blob: ecd9409e63c02172f2a8826066b361ed6386c4a3
canonical: false
---

# codex-effort-estimator 日本語参考訳

Codexが実行時に参照するのは[英語版のSKILL.md](../../../skills/codex-effort-estimator/SKILL.md)です。

## 見積もりの前提

ソフトウェア開発の工数を人日で見積もり、作業の内訳や日程の実現性、見積書の根拠を示すときに使います。資料から読み取れる事実と見積もる人の判断を分け、不確かな数値は幅を持たせてください。前提、対象外の作業、リスク、確度も明記します。

人が開発する場合の工数から、AIエージェントの実行時間は推定しません。価格、単価、通貨を扱うのは依頼された場合だけです。

## 見積もりの詳しさを選ぶ

最初に[見積もりの区分](codex-effort-estimator/references/estimate-tiers.md)を読み、必要な手法を決めます。最終結果には選んだ区分と理由、必須の手順ごとの実施状況を記してください。

| 区分 | 実施する範囲 |
| --- | --- |
| `quick` | 最小限の必須手順とユーザーが指定した手法に限定する。親エージェントだけで完了できる |
| `standard` | 必須手順に加え、指定された独立の手法を一つ使って規模を照合する。依頼や区分の引き上げ条件がなければ、ほかの手法まで広げない |
| `full` | 対象となる確認をすべて実施し、各項目の状況を記録する。区分の資料に定めた根拠がある場合に限り省略できる |

資料に定めた条件に該当したら、より詳しい区分に切り替えます。実装規模を見積もれないほど要件が不安定な場合は、先に調査の工数を見積もってください。

## 対象に合う手法を選ぶ

[手法の選び方](codex-effort-estimator/references/methods.md)で、三点見積もりの統合方法、同じ前提に依存する手法のまとめ方、計算上の注意を確認します。個別の資料は必要なものだけを読みます。

| 見積もりの対象や目的 | 参照する手法 |
| --- | --- |
| 数えられる作業対象 | [規模の算定](codex-effort-estimator/references/sizing-pass.md)の後に、[部品単位の見積もり](codex-effort-estimator/references/component-unit-anchor-pass.md)など区分に応じた手法で照合 |
| 機能や文書 | [WBSによる作業分解](codex-effort-estimator/references/wbs-pass.md) |
| 分解済みの作業 | [PERT](codex-effort-estimator/references/pert-pass.md) |
| 計測できる要因、機能の境界、業務の流れ | 区分に応じて[パラメトリックモデル](codex-effort-estimator/references/parametric-model-pass.md)、[ファンクションポイント](codex-effort-estimator/references/function-point-pass.md)、[ユースケースポイント](codex-effort-estimator/references/use-case-points-pass.md) |
| プロジェクト全体からの妥当性確認 | [トップダウンの三点見積もり](codex-effort-estimator/references/top-down-three-point-pass.md) |
| 人員や日程の制約 | [作業可能量の確認](codex-effort-estimator/references/constraint-capacity-pass.md) |
| 結果を大きく左右する不確実性 | [リスクの見積もり](codex-effort-estimator/references/risk-model-pass.md) |
| 過去の実績 | [類似案件による補正](codex-effort-estimator/references/analogy-calibration-pass.md) |
| 対象範囲が未確定の案件 | [事前調査](codex-effort-estimator/references/discovery-pass.md) |
| 既存コード | [リポジトリからの算定](codex-effort-estimator/references/repo-cost-pass.md) |
| AIによる実装支援 | [実装支援による補正](codex-effort-estimator/references/ai-coding-assistance-adjustment.md) |
| 公共案件、報告、受け入れ作業 | [確認項目の点検](codex-effort-estimator/references/public-review-pass.md)と[公共分野の業務システム](codex-effort-estimator/references/public-sector-business-systems.md) |
| 共通の構造を使う派生版や反復作業 | [繰り返しと再利用](codex-effort-estimator/references/repetition-and-reuse.md) |

三点見積もりのデータがあれば、必ず範囲を統合してください。`WBS-derived variance aggregation`はWBSの不確実性を別の形で表した値です。独立した手法の結果として数えません。件数、生産性、工程、リスクの前提を共有する手法も、独立した根拠として重複計上しないでください。

## 独立した見積もりを依頼する場合

結果を統合するまでは各手法の独立性を保ちます。別の視点を得る利点があるときだけ、見積もりの規模に応じて分担してください。

独立した見積もりを依頼する場合は[委譲時の入力設計](../../../skills/codex-effort-estimator/references/delegation-input-design.md)に従い、元資料か機械的に抽出した事実だけを渡します。親の結論やほかの手法の合計値は渡しません。先行する結果を使う補正やレビューには、入力として指定された資料を渡せます。

## 結果の統合と提出

各手法で見積もった後に[統合の手順](codex-effort-estimator/references/synthesis.md)を読みます。対象範囲と前提の違いを調整してから、計画に使う代表値を選んでください。公共案件や報告作業のレビューでは、作業の漏れを点検します。既存の見積もりと重複しないことを示せる分だけ加算できます。

関係者への説明には[出力テンプレート](codex-effort-estimator/references/output-template.md)を使ってください。複雑なブックには[表計算ファイルの出力手順](codex-effort-estimator/references/spreadsheet-output.md)と[書式の指定](codex-effort-estimator/references/workbook-format.md)を使い、生成後に`scripts/format_estimate_workbook.py`で整形します。概算の確認やテキストだけの依頼なら、ブックは不要です。

## 過大・過小評価を防ぐ

要件が不完全な段階で実装範囲を断定しないでください。自動生成コード、外部提供のコード、サンプル、テンプレートをすべて新規開発と同じ工数で計上するには根拠が必要です。共通部分は一度だけ見積もり、派生版では再利用分を差し引きます。同じリスクも一度だけ数えます。

AIによる実装支援を工数に反映できるのは、前提として明示された場合だけです。明細ごとに所定の方法で補正してください。実装支援だけを理由に、関係者との調整、受け入れ、画面の品質確認、データ検証、デプロイ、未解決の業務課題に必要な工数を減らしてはいけません。
