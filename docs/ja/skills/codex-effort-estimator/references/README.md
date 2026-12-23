# 工数見積もりの資料を探す

[見積もりの進め方](../../codex-effort-estimator.md) · [Excelの出力例](../../../../samples/README.md) · [英語の原文](../../../../../skills/codex-effort-estimator/references/)

最初に[見積もりの区分](estimate-tiers.md)で、目的に応じてどこまで調べるかを決めます。
社内向けの概算なら`quick`、通常の計画なら`standard`、見積書や調達に使う場合は`full`が目安です。
区分ごとに必要な手法が決まったら、[共通の計算方法](methods.md)と該当する資料を読んでください。

## 見積もる範囲を決める

| 状況 | 参照する資料 |
| --- | --- |
| 要件が固まっていない | [先に調査の工数を見積もる](discovery-pass.md) |
| 画面、帳票、入出力などの件数が分かる | [対象を数えて規模を把握する](sizing-pass.md) |
| 同じ機能を複数の拠点や部署で使う | [共通化と繰り返しを考慮する](repetition-and-reuse.md) |
| 既存のコードを再構築するか、残りの作業を見積もる | [リポジトリを調査する](repo-cost-pass.md) |
| 公共分野の業務システムを扱う | [要件や成果物の確認項目](public-sector-business-systems.md)と[帳票・受け入れ条件のレビュー](public-review-pass.md) |

## 工数を計算して照らし合わせる

作業別の積み上げと、案件全体からの推定を比較します。
二つの計算で同じ件数や前提を使ったときは、結果が近くても独立した裏付けとして扱えません。

| 分かっていること | 手法 |
| --- | --- |
| 必要な工程と作業内容 | [WBSで作業を分解して積み上げる](wbs-pass.md) |
| 作業ごとの楽観値、最頻値、悲観値 | [PERTで三点から推定する](pert-pass.md) |
| 案件全体の規模や難しさ | [案件全体を三点で見積もる](top-down-three-point-pass.md) |
| 部品の種類と個数 | [部品ごとの標準工数を使う](component-unit-anchor-pass.md) |
| 工数を左右する数量と係数 | [数量を使う計算モデルで推定する](parametric-model-pass.md) |
| 入出力や処理、データの種類 | [ファンクションポイント法](function-point-pass.md) |
| 利用者の役割と操作の流れ | [ユースケースポイント法](use-case-points-pass.md) |
| 似た案件の実績 | [過去の案件と比較する](analogy-calibration-pass.md) |

## 前提を見直して結果をまとめる

| 確かめたいこと | 資料 |
| --- | --- |
| 納期と人員の制約内で実施できるか | [確保できる工数と日程](constraint-capacity-pass.md) |
| リスクをどれだけ見込むか | [発生確率と影響の見積もり](risk-model-pass.md) |
| 生産性の係数が実績と合うか | [公開データと手元の実績による補正](actual-productivity-calibration.md) |
| AIの支援をどの作業に見込むか | [作業別の工数補正](ai-coding-assistance-adjustment.md) |
| 複数の推定をどう統合するか | [手法ごとの結果と依存関係](synthesis.md)、[三点見積もりの集計例](three-point-aggregation-golden.md) |
| 依頼者にどの数値と前提を伝えるか | [報告書のひな形](output-template.md) |
| Excelで何を出力するか | [出力の方針](spreadsheet-output.md)、[シートの構成と書式](workbook-format.md) |
