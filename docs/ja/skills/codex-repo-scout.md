---
source: skills/codex-repo-scout/SKILL.md
source_blob: 1bc777498539a9b003d630904ba7a28aa517d790
canonical: false
---

# codex-repo-scout 日本語参考訳

この文書は `skills/codex-repo-scout/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

relevant files、conventions、ownership boundaries、executable checks が不明な場合だけ、実装に必要な repository context を集める。通常の file search や inspection に formal scouting pass は不要。

## 共通開発契約

`rules/development-workflow.md` に従う。scouting は constraints と executable evidence を発見し、trust、worktree preservation、expected outcome、verification は共通契約を正とする。

作業場所、適用される指示、既存変更を確認する。関連コード、テスト、設定を絞り、近くの実装で命名やエラー処理、責任範囲を確認する。再発時は同じプロジェクトの過去の記録を手掛かりにし、現在の状態と照合する。

## Explorer Evidence Packets

委譲が許可され、独立した調査を分担する価値があれば、bounded explorer question を割り当てる。

- explorer ごとに subsystem、feature path、question を1つ割り当てる。
- pasted file bodies ではなく、file paths、symbols、commands、relevance、confidence を求める。
- integration decision と critical-path verification は parent が持つ。
- conflicting、low-confidence、implementation-blocking finding だけ再確認する。

## 返す証拠

- likely files、symbols、ownership boundaries。
- existing patterns と変更を制約する repository instructions。
- 結果を証明できる build、test、CI、manual checks。
- 必要な runtime、package manager、service、明確に不足する dependency。
- 重要な uncertainty と、それを解決する最小の次の read-only inspection。

## Stop Conditions

likely write scope、従う pattern、credible verification path が明確になったら停止する。focused pass 後も material gap が残る場合は、安全な読み取りで確認し、重要な判断が残る場合に限り1つ質問する。

通常の model behavior を言い直すため、または exhaustive repository inventory を集めるためだけに scouting を続けない。
