# Codexの共有設定とプロファイル

通常の[インストール](../README.md)では、`config.toml`とプロファイルを変更しません。
端末間でサンドボックスや承認の設定をそろえるには、`-InstallConfig`を指定してください。
共有設定では、ワークスペースへの書き込みとネットワーク通信を許可します。

## 導入前に変更内容を確認する

Gitでリポジトリ全体を取得し、ルートディレクトリでPowerShell 7以降を使って実行してください。
`-WhatIf`を付けると、ファイルを書き換えずに処理内容と競合を確認できます。

```powershell
./scripts/install.ps1 -InstallConfig -Backup -WhatIf
```

[インストーラー](../scripts/install.ps1)の既定の導入先は、環境変数`CODEX_HOME`の値です。
未設定なら`~/.codex`を使います。別の場所に導入するには`-CodexHome`で指定してください。

| 処理順 | 対象 | 処理内容 |
| --- | --- | --- |
| 1 | `AGENTS.md`、`rules/`、`templates/`、`skills/codex-*/` | 通常のインストールと同じく、Gitで追跡中のファイルをコピー |
| 2 | [config.base.toml](config.base.toml) | 導入先の`config.toml`に不足するキーを追加。ファイルがなければ作成 |
| 3 | [profiles/](profiles/) | 導入先の直下に`<名前>.config.toml`としてコピー |

既存のファイルや設定に差があると、その時点で処理が止まります。
先に反映した変更は残るため、プレビューで競合がないことを確かめてから`-WhatIf`を外してください。

```powershell
./scripts/install.ps1 -InstallConfig -Backup
```

`-Backup`を付けると、変更前のファイルを導入先と同じ階層に保存します。
保存先の名前は`<導入先名>.backup-yyyyMMdd-HHmmss`です。
バックアップには端末固有の設定も含まれるため、リポジトリには追加しないでください。

## 既存の設定と競合したとき

`config.toml`の共有キーは行単位で比較します。値が同じでも行末のコメントや等号の前後の空白が違うと、競合することがあります。
端末側の設定を残す場合は、`-InstallConfig`を外して通常のファイルだけを導入してください。

| 上書きしたい対象 | 指定するオプション |
| --- | --- |
| 通常の管理ファイル | `-Overwrite` |
| `config.toml`の共有キー、導入先にある同名のプロファイル | `-InstallConfig -OverwriteConfig` |

`-OverwriteConfig`を付けると、`config.toml`では共有キーの行を置き換えます。
対象のプロファイルはファイルごと置き換わるため、独自の追記がないか確認してください。

```powershell
./scripts/install.ps1 -InstallConfig -OverwriteConfig -Backup -WhatIf
```

## 作業に合わせて起動する

| 起動コマンド | 用途 | サンドボックス | 外部通信 |
| --- | --- | --- | --- |
| [`codex --profile safe`](profiles/safe.config.toml) | 初めて開くリポジトリの調査やレビュー | `read-only` | 許可しない |
| [`codex --profile local-check`](profiles/local-check.config.toml) | 導入済みの依存パッケージでテスト | `workspace-write` | 許可しない |
| [`codex --profile workspace`](profiles/workspace.config.toml) | 依存パッケージの取得を伴う開発 | `workspace-write` | 許可する |

初めて開くリポジトリでは、まず`safe`でコードと手順を確認してください。
ビルドやテストでも、リポジトリ内の任意のコードが動く可能性があります。
[開発手順](../rules/development-workflow.md#repository-trust)に沿って、実行環境や権限設定でリポジトリが信頼済みかどうかを確認してください。
信頼済みと確認できない場合は、実行前に利用者の明示的な許可が必要です。

## コマンドの承認と自動審査

共有設定とすべてのプロファイルで、`approval_policy = "on-request"`と`approvals_reviewer = "auto_review"`を使います。
サンドボックスや[コマンドの実行規則](../rules/command-policy.rules)が承認を求めると、Codexは対象の操作を自動審査に回します。

たとえば`git status`は`allow`、`npm test`や`git push`は`prompt`です。
`rg`や`git diff`も外部プログラムを呼び出せるため、`prompt`の対象です。
確認の手間を減らすために`prompt`を`allow`に変えると、操作ごとの審査を省いてしまいます。

自動審査を通っても、[作業ルール](../AGENTS.md)で定めた利用者の承認は必要です。
破壊的な操作やリモートへの変更、公開、デプロイなどは、利用者が明示的に許可した範囲で実行してください。

## 端末ごとに管理する情報

Codexは`config.toml`にプロジェクトごとの信頼設定`[projects.*]`を書き込むことがあります。
共有ファイルには、信頼設定や端末固有の絶対パス、認証情報、`.env`の値を含めないでください。
MCPサーバーの接続設定、プラグインや自動化の実行状態、ログも各端末で管理します。

## スキルとCopilotの設定

[development-skills.json](development-skills.json)は、開発用スキルの役割や担当工程、成果物を編集できるかどうかを記した一覧です。
[Copilot用のインストーラー](../scripts/install-copilot-skills.ps1)もこの一覧を参照し、導入時の名前や既定のスキル、依存関係を確認します。

Copilotにも破壊的な操作の前に確認を求めるには、[専用スクリプト](../scripts/install-copilot-guardrails.ps1)で[copilot/guardrails/](copilot/guardrails/)の指示を導入してください。
VS Codeの設定も反映する場合は`-ApplyVSCodeSettings`を指定します。
