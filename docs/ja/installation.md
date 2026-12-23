# Codexのインストールと更新

[README](../../README.md) · [日本語の手引き](README.md) · [共有設定とプロファイル](../../config/README.md)

このリポジトリでは、[PowerShellスクリプト](../../scripts/install.ps1)で作業ルールとスキルを配布します。
個人の設定に反映する前に、別のフォルダーでファイルの内容を確認できます。

## 既存の設定を変えずに試す

必要なツールはGitとPowerShell 7以上です。リポジトリをすでに取得している場合は、そのルートで次の手順に進んでください。

```powershell
git clone https://github.com/tshimada-dev/codex-config.git
Set-Location codex-config
```

PowerShellで新しい確認用フォルダーの名前を決め、コピー先を指定します。
`-WhatIf`を付けると、フォルダーやファイルを作らずに処理内容を表示できます。

```powershell
$trial = Join-Path ([IO.Path]::GetTempPath()) ("codex-trial-" + [guid]::NewGuid())
./scripts/install.ps1 -CodexHome $trial -WhatIf
```

実際にコピーして内容を確認するには、同じPowerShellで次のコマンドを実行してください。
`-CodexHome`は今回のコピー先だけを指定します。普段使うCodexの参照先は変わりません。

```powershell
./scripts/install.ps1 -CodexHome $trial
Get-ChildItem -LiteralPath $trial -Force
Get-Content -LiteralPath (Join-Path $trial 'AGENTS.md')
```

## 普段使うCodexに導入する

`-CodexHome`を省くと、インストーラーは環境変数`CODEX_HOME`を使います。
未設定の場合は`$HOME/.codex`にコピーします。プレビューで表示されたパスを確かめてから、2行目を実行してください。

```powershell
./scripts/install.ps1 -WhatIf
./scripts/install.ps1
```

| コピーするもの | 用途 |
| --- | --- |
| [AGENTS.md](../../AGENTS.md) | 依頼の範囲、確認が必要な操作、作業手順の選び方 |
| [rules/](../../rules/) | コマンドの実行規則、開発と検証、長い作業の進め方 |
| [templates/](../../templates/) | ランノートとプロジェクト別の指示のひな形 |
| [skills/codex-*/](../../skills/) | スキルごとの手順、参考資料、実行用スクリプト |

インストーラーはGitの追跡対象を調べ、作業ツリーにあるファイルをコピーします。
未追跡のファイルは除外しますが、追跡済みのファイルに加えた未コミットの変更は反映します。
配布する版を確認したいときは、実行前に`git status --short`で差分の有無を調べてください。

処理が終わると、コピーした件数と変更がなかった件数が表示されます。
導入先の`.codex-config-managed-files`には、コピー元、コミット、導入日時、管理対象のパスを記録します。
ファイルごとの変更履歴は保存しません。

## 既存のファイルを更新する

コピー元を使いたい版に更新し、まず`./scripts/install.ps1 -WhatIf`を実行してください。
同じ内容のファイルは`Unchanged`と表示されます。内容が違うファイルがあると処理が止まります。

たとえば手元の`AGENTS.md`に独自の指示がある場合は、上書きする前に差分を確認してください。
`-Overwrite`を指定すると、同じパスにあるファイルを丸ごと置き換えます。

```powershell
./scripts/install.ps1 -Overwrite -Backup -WhatIf
```

プレビューに含まれる置き換えをすべて確認したら、`-WhatIf`を外して実行してください。
`-Backup`を付けると、置き換えや削除の前に元のファイルを退避します。
標準の導入先なら保存先は`$HOME/.codex.backup-YYYYMMDD-HHMMSS`です。

### 廃止したファイルも取り除く場合

`-Prune`を使う場合は、その版への更新時に指定してください。
前回の管理一覧にあり、今回の一覧から外れたファイルが削除対象です。
手元で編集したファイルも対象になるため、削除予定とバックアップ先を確認してください。

```powershell
./scripts/install.ps1 -Overwrite -Prune -Backup -WhatIf
```

`-Prune`を付けずに更新を終えると、古いファイルは残り、管理一覧は今回の内容に置き換わります。
次の更新時に`-Prune`を付けても、すでに一覧から外れたファイルは削除されません。

### 設定も更新する場合

`-InstallConfig`を追加すると、通常のコピーに続いて共有設定とプロファイルを導入します。
既存の設定を置き換えるには別途`-OverwriteConfig`が必要です。
[設定ごとの影響と競合時の対処](../../config/README.md)を確認してください。

## インストールが止まったら

途中で停止しても、それまでにコピーや削除を終えたファイルは元に戻りません。
実行結果とバックアップを確認し、原因を解消してから同じ引数に`-WhatIf`を付けて再確認してください。

| 表示されたメッセージ | 確認すること |
| --- | --- |
| `Refusing to overwrite` | 表示されたファイルや設定値の差分を確認し、どちらを使うか決めます。 |
| `Installer lock exists`、`Cannot acquire installer lock` | 同じ導入先を使う別の処理が動いていないか、書き込み権限があるか確認します。 |
| `Refusing linked path` | コピー元と導入先の親フォルダーを含め、リンクを経由しない場所を選びます。 |
| `sparse checkout`、`missing tracked source` | Gitで全体を取得した作業ツリーを使い、追跡対象に欠落がないか確認します。 |

## スキルを個別に試す

[GitHub CLIの`gh skill install`](https://cli.github.com/manual/gh_skill_install)でもスキルを選べます。
たとえば次のコマンドでは、リポジトリを調査するスキルだけを利用者単位で導入します。

```sh
gh skill install tshimada-dev/codex-config codex-repo-scout --agent codex --scope user
```

この方法では、スキルの外にある[共通の開発手順](../../rules/development-workflow.md)は入りません。
`codex-repo-scout`もこのファイルを参照します。参照先がない環境では、上の一括導入を使ってください。
