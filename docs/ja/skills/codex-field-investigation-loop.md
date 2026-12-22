---
source: skills/codex-field-investigation-loop/SKILL.md
source_blob: a59a39cc7ddaaf297938009eecd9aec70e53dd96
canonical: false
---

# codex-field-investigation-loop 日本語参考訳

この文書は `skills/codex-field-investigation-loop/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

運用・device 障害を繰り返し観測し、調査継続や引き継ぎのため証拠と仮説の durable state が必要な場合に使う。

## 記録方法を選ぶ

既存の調査一式がある場合、引き継ぎをまたぐ監視、複数システムの調査、監査や帳票の依頼には短時間でも詳細手順を優先する。既存の観測は一度だけ引き継ぐ。調査ファイルを正本とし、作業ノートが必要なら8見出しと監査時のスキル表を維持する。詳細は参照先を示して重複を避ける。

それ以外の短い調査は、作業ノートが必要なときはそこに、不要なら回答に記録する。対象、時刻付きの観測、推論、次に安全に試せること、承認範囲、未確定の原因を残す。操作前に証拠を保存し、実環境では `codex-cloud-ops-intake` を使う。承認を記録し、復旧と原因の特定を区別する。継続観測や調査の拡大が必要になったら、これらを詳細手順へ引き継ぐ。

## Core Loop

1. **Frame**
   - 問題を1文で表す。
   - 対象 system、access path、owner、安全制約、既存 evidence を確認する。
   - 足りない必須情報だけ質問し、それ以外は進める。

2. **Preserve**
   - 変更前に現在状態を保存する。
   - command、timestamp、target、要約 output、direct observation か inference かを記録する。
   - secret は記録しない。危険な output は redact または要約する。

3. **Classify**
   - failure を user symptom、client/device、local network、DNS/time、service process、config、server/cloud、dependency、policy/security、recent changes に分ける。
   - healthy と分かっている layer、unknown な layer、矛盾している layer を明確にする。

4. **Hypothesize**
   - `references/hypothesis-loop.md` を読む。
   - 根拠のある仮説だけを残す。数合わせで増やさない。
   - 仮説は「原因が真なら、probe で特定の observable result が出る」という falsifiable な形で書く。

5. **Probe**
   - 仮説を切り分ける、最も安全で狭い probe を選ぶ。
   - 一度に1つの仮説を test する。
   - cloud、infrastructure、database、deployment、migration probe では、command の前に `codex-cloud-ops-intake` で exact target と approval boundary を確立する。
   - まず read-only probe を優先する。production mutation、restart、destructive command、deployment、migration、secret handling は明示承認が必要。operational intake で確立した既存の承認範囲内なら引き継ぎ、不足・拡大する権限について mutation 前に確認する。

6. **Update**
   - 意味のある結果の直後に investigation state bundle を更新する。
   - hypothesis を supported、weakened、disproved、blocked、still unknown に更新する。
   - `STATE.md` の current snapshot を置換更新し、調査履歴を追記し続けない。
   - `STATE.md` に残す next safe probe は現在の1件だけにする。完了した check は `checks.csv`、重要な履歴は `timeline.csv` に移す。
   - spreadsheet review が必要な場合は workbook view を再生成する。

7. **Transition to Mitigation**
   - investigation と mitigation を分離する。workaround や recovery action が成功しても root cause の証明とはみなさない。
   - mutation または recovery action の前に、移行理由、user approval と承認 scope、未解決の root cause、未解決の調査事項を記録する。
   - 限定的な recovery work は `checks.csv` で `Mitigation` として記録する。大規模または system 横断の mitigation は別の implementation bundle か明示的な mitigation section に分け、`STATE.md` から link する。
   - 未解決の調査事項は、解決するか residual unknown として明示的に受容するまで `STATE.md` に残す。

8. **Hand Off**
   - current symptom、verified facts、top hypotheses、rejected hypotheses、next safe command/action、required approvals、open questions、state bundle path を簡潔に残す。

## Investigation State Bundle

investigation state bundle を作成または再構成する前に `references/investigation-state.md` を読む。

bundle directory は最も永続的で自然な場所に作る。各 investigation が1つの durable bundle を持ち、繰り返し発生する incident が衝突しないよう、leaf directory は `YYYYMMDD-HHMM-<short-task>` という timestamp 付き名前にする。

- Repository investigation: repo の documented notes location、慣習がなければ `docs/investigations/YYYYMMDD-HHMM-<short-task>/`。
- Non-repository investigation: `CODEX_HOME`（既定は `~/.codex`）配下の `runs/<topic>/YYYYMMDD-HHMM-<short-task>/`。
- Long-running work: user の run-note convention があればそれに合わせる。

canonical files:

- `STATE.md`: 置換更新する current snapshot。50行以内に保ち、next safe probe は1件だけ置く。
- `checks.csv`: planned and completed investigation / mitigation checks。
- `command-log.jsonl`: event time と recording time を持つ append-only probe and observation log。
- `hypotheses.csv`: falsifiable hypotheses and status。
- `timeline.csv`: material incident and investigation events。
- `connections.csv`: stable non-secret environment facts。
- `workbook.xlsx`: 任意の generated spreadsheet view。source of truth ではない。

長い調査では、別の Codex session や teammate が再開できるように bundle を chat の外に置く。

親の context 圧迫を減らす場合は、任意の support directories を使う。

- `artifacts/`: summary から参照する raw-safe command outputs、screenshots、excerpts、logs。
- `subagent-results/`: parent integration 待ちの subagent evidence packets と verification notes。

## 状態更新ルール

- `STATE.md` は running diary にせず、古い fact、conclusion、next action を置換する。全体を50行以内に保つ。
- `STATE.md` の next safe probe は現在の1件だけにし、完了した probe は `checks.csv`、重要な履歴は `timeline.csv`、詳細観測は `command-log.jsonl` に移す。
- `command-log.jsonl` の `occurred_at` は probe / observation の発生時刻、`recorded_at` は行の追記時刻とする。両方とも UTC offset 付き ISO 8601 を使う。
- 遅れて得た evidence は元の `occurred_at` と現在の `recorded_at` で追記する。`occurred_at` は行順に前後してよいが、`recorded_at` は追記順で単調非減少に保つ。
- mitigation への移行時は、移行理由、承認された target / action / effect boundary、未解決 root cause、open questions を `STATE.md` に記録する。

## Spreadsheet View

Codex が編集する正本には text files を使い、人間の review には XLSX を使う。

- `STATE.md`、CSV、JSONL files を直接更新する。
- 新しい facts を `workbook.xlsx` だけに置かない。
- spreadsheet が有用なときは `scripts/render_workbook.py <bundle-dir>` で canonical files から `workbook.xlsx` を再生成する。
- workbook 生成には同梱 renderer だけを使う。renderer は snapshot metadata、source line counts、header formatting、実用的な column widths、XML control-character sanitization を追加する。
- renderer は生成開始時刻を `概要` sheet に記録し、その generated view のために canonical files を読み取る。生成 event を記録するために後から canonical files へ追加した entry は、その workbook に含まれないのが意図した動作である。含める場合は workbook を再生成して新しい snapshot を作る。
- 人間が spreadsheet を編集した場合は、続行前に変更を canonical text files に反映する。

## Subagents

許可されていて、独立した検証に利点があるときだけ委譲する。

適した subagent task:

- current investigation state bundle の assumption を challenge する。
- network、device、cloud、app、security、operations など特定視点から hypothesis を提案する。
- 割り当てられた1つの hypothesis を read-only probes または log analysis で verify する。
- 次の probe が本当に hypothesis を切り分けるか review する。
- evidence が current conclusion を支えているか確認する。

Parent Codex は investigation direction、安全、approval boundaries、canonical state updates、integration、final reporting を所有する。

Subagents は parent context load を下げるため hypothesis verification を担当してよいが、parent が割り当てた scope 内に限定する。

- read-only commands、log analysis、local artifact inspection、reasoning checks を優先する。
- subagents に production mutation、service restart、destructive command、deploy、migration、secret handling を任せない。
- large raw-safe outputs は `artifacts/` に保存し、compact evidence packets は `subagent-results/` に返させる。
- canonical CSV/JSONL/Markdown files を直接編集させず、state update recommendation を返させる。
- Parent が evidence packet を review し、interpretation を採択するか決め、accepted updates を canonical bundle に反映する。
