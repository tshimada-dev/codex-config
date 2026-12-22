---
source: skills/codex-field-investigation-loop/references/hypothesis-loop.md
source_blob: 4201982717ca4c33ec0fa1f424741218ada86104
canonical: false
---

# Hypothesis Loop 日本語参考訳

この文書は `skills/codex-field-investigation-loop/references/hypothesis-loop.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

investigation state bundle を memory として使う。chat summary と generated workbook は二次的なものとして扱う。

## Loop Shape

1. 開始・再開時は調査記録全体を確認する。継続中は現在の仮説と関係する観測結果、前回からの変更だけを読む。
2. 現時点の観測に根拠がある有力な仮説を絞る。
3. 次に test する hypothesis を1つ選ぶ。
4. 最小で安全な probe を定義する。
5. probe を実行するか、user に実行してもらう。
6. raw-safe な result summary を `command-log.jsonl` に append する。
7. 結果が変わった記録だけを更新する。
8. spreadsheet review が有用なときは `workbook.xlsx` を再生成する。
9. 繰り返す。

委譲の許可があり、親のコンテキストが不足している場合は、手順5と初回の解釈をサブエージェントに任せることを検討する。安全上の承認、最終判断、正本の更新は親が担う。

## Hypothesis Format

hypothesis は次の形で書く。

```text
If <cause> is true, then <probe> will show <observable result>.
```

良い例:

```text
If the device is not sending UDP packets to the server, then the server-side peer will continue to have no endpoint/latest handshake while the device-side wg transfer may show sent-only bytes.
```

弱い例:

```text
Network problem.
```

## Subagent Prompts

委譲が許可され、独立したレビューに十分な観測結果があるか、特定の仮説を独立に検証できる場合は、サブエージェントの利用を検討する。調査記録のパスか要点をまとめた資料を渡し、依頼範囲を絞る。望ましい結論は伝えない。

prompt 例:

```text
Use the investigation state bundle at <path>. Review `STATE.md`, `checks.csv`, `command-log.jsonl`, `hypotheses.csv`, `timeline.csv`, and `connections.csv`. Identify assumptions that may be wrong, propose only falsifiable hypotheses supported by the observations, and recommend the next safest probes. Do not request destructive or production-mutating actions.
```

Hypothesis verification prompt:

```text
Use the investigation state bundle at <path>. Verify hypothesis <ID> only. Use read-only probes, local logs, or existing artifacts; do not mutate production, restart services, deploy, migrate, or handle secrets. Save large raw-safe outputs under `artifacts/` and write a compact evidence packet under `subagent-results/<ID>-<short-name>.md`. Recommend canonical state updates, but do not edit `STATE.md`, CSV, or JSONL files directly.
```

複数 subagents を使う場合は視点で分ける。

- Network / routing reviewer
- Device-side reviewer
- Server / cloud-side reviewer
- Procedure / safety reviewer

各 subagent に以下を返させる。

- Challenged assumptions
- Proposed or re-ranked hypotheses
- Investigation state から使った evidence
- Next probes
- Safety concerns

hypothesis verification tasks では、次の evidence packet を返させる。

- Hypothesis ID と exact hypothesis text
- 実行した probe または analysis
- Safety class と mutation / secret handling が無かったことの確認
- Observed result summary
- Evidence artifact paths
- Interpretation: `supported`, `weakened`, `disproved`, or `inconclusive`
- `command-log.jsonl`、`checks.csv`、`hypotheses.csv`、`timeline.csv`、`STATE.md` への recommended updates
- Open questions or blocked probes

## Updating After A Probe

実行記録を追記し、変化のあった確認結果と仮説だけを更新する。重要な出来事は `timeline.csv` に残す。状況や次の確認事項が変わったら `STATE.md` を更新し、引き継ぎ前に内容を照合する。

subagent が probe を実行した場合は、まず evidence packet を review する。Parent Codex が interpretation を採択するか決め、accepted updates を canonical files に反映する。

重要な observation を chat だけ、subagent result だけ、または `workbook.xlsx` だけに残さない。
