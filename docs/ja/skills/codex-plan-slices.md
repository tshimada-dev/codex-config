---
source: skills/codex-plan-slices/SKILL.md
source_blob: cf33b6ca09c0cce2e9f29fd675a7da77fda6707c
canonical: false
---

# codex-plan-slices 日本語参考訳

この文書は `skills/codex-plan-slices/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

依存順序、担当境界、risk を制御する slice が必要な engineering work、または user が計画・task breakdown を求めた場合に使う。複数 file に触れるだけの小さな一貫した変更は、それだけでは発火せず直接扱う。

## 共通開発契約

`rules/development-workflow.md` に従い、期待結果、non-goals、authority conflict、acceptance criteria と evidence を planning artifact に保持する。

explicit slice が必要な広さの作業で使い、repository context が不足する場合は通常 `codex-repo-scout` の後に使う。恒久 edit は `codex-implementation` に渡す。

## Planning Steps

1. objective と non-goals を明確にする。
2. user、repo、branch、tests、external systems から constraints を列挙する。
3. 候補 slices を作り、initial decomposition を確定する前に次の観点から疑う。
   - 個別の file や component の最適化が system-level outcome を損なっていないか確認する。
   - cross-cutting invariants、duplicated ownership、長期的な負債になる一時的解決を特定する。
   - immediate implementation cost と maintenance、extension、operational、migration costs を比較する。
   - task に見合う分析に留め、仮想的な将来ニーズのために speculative architecture を作らない。
4. acceptance criteria に安定した ID を付け、各 ID を named focused evidence に対応付ける。
5. slices を確定し、slice ごとに intent、write scope、dependencies、`acceptance_ids`、evidence、risk を持たせる。
6. slices を `serial`、`parallel-safe`、`human-decision` に分類する。重要な specification/test/current-behavior conflict は `human-decision` とする。
7. parent-owned work を明確にする。integration、final verification、release judgment、user report は parent が持つ。

## Slice Design

良い slice は以下を満たす。

- 単独で理解できる。
- 変更ファイルの範囲が明確。
- stable ID の acceptance criteria がある。
- acceptance criteria に対応する named evidence がある。
- 他の slice への依存が見える。

## Subagent Use

委譲が許可され、親が有用な作業を進める間に bounded assignment を独立して実行できる場合に subagent を使う。file 数だけでは委譲しない。小さな変更、一本道の緊急修正、tooling が使えない場合、user が使わないよう求めた場合は使わない。

- 現在使える機能と委譲方針に従う。依存関係、変更可能なパス、完了条件、確認方法を伝え、書き込みの競合を避ける。委譲できない場合は依存順に進める。終了操作は対応している場合に限り、追加作業がない段階で行う。
- worker には実装または調査だけを任せる。
- parent は objective、slice list、ownership map、dependency graph、final verification plan、unresolved risks を保持する。
- worker 結果を統合し、conflicts を解消し、final verification を実行する。
- 小さな作業や一本道の作業では、subagent が使える場合でも parent session で直接進める。

## Output

planはplanningが所有するworkflow/evidence artifactである。write scopeを割り当てても、恒久的なproduct/repository behavior editは `codex-implementation` が所有する。

小さな edits や skill evaluation では、conversation 内の checklist で十分。広い work では、JSON など再利用しやすい structured plan を使う。
