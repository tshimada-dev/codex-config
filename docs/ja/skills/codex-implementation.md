---
source: skills/codex-implementation/SKILL.md
source_blob: 5c90f701644419cbc4cb30f2991674664a1023ab
canonical: false
---

# codex-implementation 日本語参考訳

Codexが実行時に参照するのは[英語版のSKILL.md](../../../skills/codex-implementation/SKILL.md)です。

## 変更前に決めること

[共通の開発ルール](../rules/development-workflow.md)に従い、製品やリポジトリに残す変更を担当します。すでに分かっている作業範囲や適用中の指示、有効な検証結果はそのまま使えます。変更内容が明確なら、期待する動作と確認方法を一つずつ決めてください。

変更範囲が分からない場合だけ[codex-repo-scout](codex-repo-scout.md)を使います。原因が分からない不具合は[codex-debug-discipline](codex-debug-discipline.md)で調べます。原因が分かっていれば、不具合が起きる処理を直接確認してください。

## 実装と検証

可能なら修正前に対象を絞ってテストし、想定した理由で失敗することを確かめます。難しい場合は、理由を説明して代わりの検証方法を選んでください。関連する既存の実装に合わせ、変更の影響を受ける呼び出し側も確認します。

修正後に同じ動作を確かめます。UIを変更した場合は[codex-ui-quality-gate](codex-ui-quality-gate.md)も使ってください。最後に差分を読み、無関係な変更や調査用のコードが残っていないかを確認します。期待した動作ごとに検証結果を示し、重要な未確認点があれば報告します。
