---
source: skills/codex-implementation/SKILL.md
source_blob: 5c90f701644419cbc4cb30f2991674664a1023ab
canonical: false
---

# codex-implementation 日本語参考訳

この文書は `skills/codex-implementation/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

共通の開発ルールに従い、恒久的な変更を担当する。既知の範囲、適用中の指示、有効な検証結果を再利用する。明確な変更なら、期待動作と確認方法を一つずつ決めて進める。

- 境界が不明な場合だけ `codex-repo-scout` を使う。原因不明なら `codex-debug-discipline` を使い、原因が既知なら不具合の経路を直接確かめる。
- 可能なら修正前に対象を絞った検証を行い、想定した理由で失敗することを確かめる。難しければ理由と代わりの検証方法を示す。近くの実装に合わせ、影響先も確認する。
- 変更後の動作を再確認する。UIなら `codex-ui-quality-gate` を使う。最終差分に無関係な変更や調査用コードが残っていないか点検し、各成果の根拠と重要な未確認点を報告する。
