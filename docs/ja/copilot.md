# GitHub Copilotで開発スキルを使う

[README](../../README.md) · [日本語の手引き](README.md) · [スキルの定義一覧](../../config/development-skills.json)

[変換スクリプト](../../scripts/install-copilot-skills.ps1)で、Codex用のスキルをGitHub Copilotに導入できます。
コピー先は既定で`$HOME/.copilot/skills`です。リポジトリにある元のスキルは変更しません。

この機能は試験段階です。Codexのプロファイルやサンドボックスの設定はCopilotに引き継がれません。

## 導入するスキルを選ぶ

Gitで取得したリポジトリのルートでPowerShell 7を開きます。
最初に`-WhatIf`で対象を確認し、問題がなければ2行目を実行してください。

```powershell
./scripts/install-copilot-skills.ps1 -WhatIf
./scripts/install-copilot-skills.ps1
```

既定では調査、計画、デバッグ、実装、UI検証、PR準備の6つを選びます。
`codex-implementation`の導入先は`copilot-implementation`です。
スキル同士の参照も導入先の名前に合わせます。

一部を選ぶ場合は、次のようにPowerShellから名前を渡してください。
依存するスキルも自動で加わるため、指定した数より多くなる場合があります。

```powershell
./scripts/install-copilot-skills.ps1 -SkillName repo-scout,implementation -WhatIf
```

[開発手順](../../rules/development-workflow.md)を参照するスキルには、同じ内容を`references/development-workflow.md`として同梱します。
`task-intake`やClaude Codeの外部レビューなどは既定の対象外です。
全件を指定する`-AllSkills`は、各スキルに必要なツールや権限を確認したうえで使ってください。

## 更新する

既存の内容が異なる場合は処理が止まります。
手元のファイルを退避して置き換えるには、変更予定を確認してから`-WhatIf`を外してください。

```powershell
./scripts/install-copilot-skills.ps1 -Overwrite -Backup -WhatIf
```

一部だけを更新しても、以前に導入したファイルは管理一覧に残ります。
`-Prune`を付けると、今回選んだスキルと依存先に含まれない管理ファイルを削除します。
`-SkillName`と組み合わせる場合は、残したいスキルをすべて指定してください。

スクリプトはコピー元、コピー先、競合、退避先を調べてからファイルをコピーします。
削除処理の後、最後に管理一覧`.codex-config-copilot-managed-files`を置き換えます。

### 定義にあるスキルが見つからないとき

`Skill definition has no tracked source files`と表示されたら、[定義一覧](../../config/development-skills.json)とGitの追跡対象を照合してください。
変換対象に選ばなかったスキルも検査します。ファイルが手元にあっても、未追跡のままでは検査を通りません。

```powershell
git status --short -- config/development-skills.json skills
git ls-files -- 'skills/codex-*/SKILL.md'
```

## 破壊的な操作の前に確認を求める

[確認用の指示](../../config/copilot/guardrails/copilot-destructive-ops.instructions.md)を導入すると、強制プッシュや一括削除、公開、デプロイ、認証情報の取り扱いなどの前に利用者へ確認するようCopilotに指示できます。
通常の編集やテスト、差分の確認はそのまま続けられます。

```powershell
./scripts/install-copilot-guardrails.ps1
```

既定の導入先は`$HOME/.copilot/instructions`です。
VS Codeのターミナルでも対象コマンドを自動承認から外すには、次の指定を加えます。

```powershell
./scripts/install-copilot-guardrails.ps1 -ApplyVSCodeSettings -Backup -WhatIf
```

対象を確認したら`-WhatIf`を外してください。`settings.json`にJSONCのコメントがあると、既定では書き換えを中止します。
コメントを削除して通常のJSONに書き換えてよい場合だけ、`-AllowJsoncRewrite`を追加してください。
