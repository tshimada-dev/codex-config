---
source: skills/codex-secure-ssh-doas-ops/SKILL.md
source_blob: 4a4171834917fa60336bd67d30f090603c9b3c1f
canonical: false
---

# codex-secure-ssh-doas-ops 日本語参考訳

Codexが実行時に参照するのは[英語版のSKILL.md](../../../skills/codex-secure-ssh-doas-ops/SKILL.md)です。

## 承認と認証の範囲

SSHでLinuxやAlpineの保守やデプロイを行う際に、対話式の認証が必要な場合の手順です。まず[codex-cloud-ops-intake](codex-cloud-ops-intake.md)で操作を分類し、承認範囲を確認してください。アップロード、インストール、再起動、ファイルの編集など、リモートの状態を変える作業には事前の承認が必要です。SSHやdoasを使う際も、承認された対象、コマンド、影響の範囲を守ります。

SSH接続の自動化と、管理者権限を得るための認証は別々に扱います。パスワードを入力するのはユーザー本人です。ユーザーが操作できる端末で、SSHまたはdoasが直接表示するプロンプトにだけ入力してもらいます。

### 認証情報の扱い

エージェントはパスワードを受け取ったり中継したりしません。チャットへの貼り付けも求めません。コマンドやプロセス起動時の引数、環境変数、ファイル、スクリプト、標準入力のパイプ、ツールが収集する出力にパスワードを含めないでください。`sshpass`や`plink -pw`も使いません。

秘密鍵の内容は読み取り、表示、要約、コピーのいずれも禁止です。承認済みの秘密鍵のパスは`ssh`や`scp`に指定できます。`authorized_keys`への公開鍵の追加は、永続的なセキュリティ設定の変更です。影響を説明して事前に承認を得てください。

自動化のために広い範囲で認証を免除する一時的な`NOPASS`ルールは作りません。内容を確認できるスクリプトに処理をまとめ、対話式の権限昇格を1回に抑えます。SSHセッションやTTYが変わってもdoasの認証が続くとは限りません。ホスト鍵の確認は常に有効にし、便宜上`StrictHostKeyChecking=no`を指定してはいけません。

## 1. SSHログインと権限昇格を別々に確認する

`-i`の指定だけでは、実際に認証に使った鍵を特定できません。特定の鍵を使うことが承認条件なら、接続確認、doasの確認、起動、監視のすべてで同じ`-i`と`-o IdentitiesOnly=yes -o PreferredAuthentications=publickey -o ControlPath=none`を使います。

実効設定にほかの鍵や証明書が含まれる場合は、ホスト鍵の検証と接続経路を維持した承認済みの専用設定を使ってください。指定された鍵だけに限定できなければ停止します。

最初に、対話なしでSSH接続できるかを調べます。

```powershell
ssh -i "<private-key-path>" `
  -o BatchMode=yes `
  -o ConnectTimeout=7 `
  -o StrictHostKeyChecking=yes `
  <user>@<host> hostname
```

| 接続結果 | 次の操作 |
| --- | --- |
| 成功 | SSH接続を自動化できるため、doasの確認に進む |
| `Permission denied` | 公開鍵が受け入れられなかったので、手順2で登録するか、ユーザーに対話式のSSHセッションを操作してもらう |
| ホスト鍵のエラー | 作業を止め、想定していたフィンガープリントや既知のホストの登録内容と照合する。検証を省略しない |

次の確認対象は接続先とログイン環境です。`/usr/bin/doas`、`/usr/bin/env`、`/bin/sh`の各パスとリンク解決後の実体、親ディレクトリまでがrootの所有であることを確かめてください。信頼できないユーザーが書き換えられる箇所や不明な起動処理があれば、認証前に停止します。安全と確認できない場合も同様です。

確認と起動には同じ絶対パスを使います。例のパスが存在しない場合、PATH検索では代用しません。次のコマンドではパスワードの入力を求めずにdoasの動作を確認できます。

```powershell
ssh -tt -i "<private-key-path>" `
  -o BatchMode=yes `
  -o StrictHostKeyChecking=yes `
  <user>@<host> "/usr/bin/doas -n /bin/true"
```

| 確認結果 | 意味と対処 |
| --- | --- |
| 成功 | 今回確認したコマンドでは対話なしで権限を昇格できる |
| `a tty is required` | 権限を昇格する際に`ssh -tt`を使う |
| `Authentication required` | SSHは鍵認証のまま、ユーザーがdoasのパスワードを入力できる端末を用意する |

## 2. パスワードを開示せずにSSHの鍵認証を設定する

既存の専用鍵を優先してください。必要なら鍵のファイル名を一覧で確認できますが、秘密鍵は開きません。

接続先が鍵を受け入れない場合は、`authorized_keys`に公開鍵が残ることを説明して承認を得ます。ユーザーに手元で次のPowerShellコマンドを実行してもらいます。SSHにパイプで渡すのは公開鍵だけです。

```powershell
Get-Content "<public-key-path>" |
  ssh <user>@<host> 'umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys'
```

ユーザーは手元のSSHプロンプトにパスワードを入力します。エージェントは入力内容を取得しません。登録後に`BatchMode=yes`で再度接続を確認してください。

承認済みの鍵が使えず、登録の承認もない場合や、接続確認に再び失敗した場合は停止します。別経路で鍵認証による接続を確認できるまで、起動や監視に進めません。

## 3. 管理者権限で実行する処理を1本のスクリプトにまとめる

doasがパスワードを求める場合は、承認済みの処理を事前に確認できる短いスクリプトにまとめます。冒頭に`set -eu`を指定し、変更前にホスト名、必須ファイル、サービスの状態、安全のための条件を確認してください。

機密性の高い対象には絶対パスを指定します。検証に不要な秘密情報や設定内容は読み取ったり表示したりしません。接続先が対応していれば、永続化する前に変更内容を安全な場所で準備してください。リスクの高い機能は明示的に承認された場合だけ有効にします。

最後に、変更をすべて反映した状態で結果を検証します。確認に一つでも失敗した場合は、ゼロ以外の終了コードを返してください。成功を示すファイルを作成するのは、検証機能を備えた起動側の処理だけです。

```sh
#!/bin/sh
set -eu

umask 077

[ "$(hostname)" = "<expected-hostname>" ]
[ -f "<required-file>" ]

# Authorized install or maintenance steps go here.

<service-status-check>
```

スクリプトは秘密情報を含まず、BOMなしのUTF-8、LF改行で保存します。起動前に全文と構文を確認し、SHA-256を別途記録してください。PowerShell 7.3以降で[コマンド作成ツール](../../../skills/codex-secure-ssh-doas-ops/scripts/new-verified-doas-command.ps1)を使います。ツール自体の確認も必要です。

この方法を使えるのは、プロセスの引数として公開できる短いスクリプトに限ります。Base64の内容は誰でも復元できます。認証情報、非公開設定、機密の出力、未検証で差し替え可能な依存物を含めないでください。

条件を満たせない場合やdoasの方針で禁止されている場合は停止します。管理者が用意したroot所有の実行手段で、同等の検証機能があるものを別途承認を得て使ってください。権限を緩めたり、一般ユーザーが書き換えられるファイルを直接実行したりしてはいけません。

`/run`と親ディレクトリがroot所有で、一般ユーザーに書き込める箇所やリンクがないことを確認します。doasの実行ユーザーがrootであること、システムのツールとリモートのPOSIXシェルが信頼できることも条件です。一時ファイルの作成も承認範囲に含めてください。

権限昇格後に、起動処理がroot専用の作業ディレクトリを新しく作り、スクリプトを復元します。事前に記録したハッシュと構文を確認し、検証に合格したコピーだけを実行します。成功ファイルの確認用に外側のディレクトリを通れるようになるのは、成功時だけです。作業ディレクトリの権限は`0700`のままです。

## 4. ユーザーが操作できる端末でdoasを実行する

端末を開く前に、どのウィンドウが開くかと、接続先のdoasがパスワードを求めることをユーザーに伝えます。パスワードはそのウィンドウにだけ入力し、エージェントからは入力が見えないことも説明してください。Windowsで対話が必要な場合は、`Start-Process`でPowerShellを起動できます。

画面に端末を表示できない場合は、実行するコマンドを正確にユーザーへ伝え、確認を待ちます。パスワードを収集する方法には切り替えません。

端末では確認済みのファイルとスキルのパス、事前に記録したハッシュ、承認済みの接続先と鍵のパスを指定します。接続先は`user@host`形式の単一の引数であることを確認してください。試行ごとに新しいコマンドを生成します。起動時のファイルからハッシュを計算し直して承認済みの値に使ってはいけません。生成したコマンドをログに残さず、エラーがあれば停止します。

```powershell
& {
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$PSNativeCommandUseErrorActionPreference = $false
if ($approvedDestination -cnotmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9_][a-zA-Z0-9_.-]*\z') { throw 'Check SSH destination' }
$launch = & "$skillDir/scripts/new-verified-doas-command.ps1" `
  -ReviewedBytes ([IO.File]::ReadAllBytes($reviewedFile)) -ExpectedSha256 $approvedDigest
Write-Host "Check directory from the separate channel: $($launch.Directory)"
ssh -tt -i $keyPath -o BatchMode=yes -o ConnectTimeout=7 `
  -o StrictHostKeyChecking=yes $approvedDestination $launch.Command
if ($LASTEXITCODE -ne 0) { throw "SSH or remote launch failed ($LASTEXITCODE). Reconcile before retry." }
}
```

## 5. 別のSSH接続から完了を確認する

起動前に、承認済みの作業時間に収まる監視期限を決めてください。対話端末の入力は取得しません。プロセスの終了だけで成否を判断せず、鍵認証を確認済みの別のSSH接続から、秘密情報を含まない成功ファイルを定期的に確認します。

```powershell
# Use the same validated destination, key and printed directory for this attempt.
& {
    $ErrorActionPreference = 'Stop'
    $PSNativeCommandUseErrorActionPreference = $false
    if ($approvedDestination -cnotmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9_][a-zA-Z0-9_.-]*\z') { throw 'Check SSH destination' }
    if ($verifiedDirectory -cnotmatch '\A/run/codex-[a-f0-9]{32}\z') { throw 'Invalid run directory' }
    ssh -i $keyPath -o BatchMode=yes -o ConnectTimeout=7 -o StrictHostKeyChecking=yes `
      $approvedDestination "test -f $verifiedDirectory/success"
    switch ($LASTEXITCODE) {
        0 { 'Marker present. Verify the actual result.' }
        1 { 'No visible marker yet.' }
        255 { throw 'SSH connection failed. Remote state unknown.' }
        default { throw "Probe failed ($LASTEXITCODE)" }
    }
}
```

端末を使用中は間隔を空けて確認し、起動失敗、接続エラー、期限超過のいずれかで監視を終了します。成功ファイルが見つからない場合、成否は不明です。承認範囲内の独立した読み取り専用の確認で、前のプロセスの状態と実際の影響を把握するまで再実行しません。

成功ファイルが現れたら、受け入れ条件を別途確認します。サービスとネットワークの状態、プロセスの稼働、設定の永続化、安全のための条件、稼働時間を調べてください。直近のログも範囲を絞って確認します。

## 6. 追加で権限昇格が必要になった場合

検証で別の変更が必要と分かったら、根拠と最小限の修正案を説明します。追加の処理を短い2本目のスクリプトにまとめてください。新しい内容を確認してハッシュを記録し、検証付きコマンドを作り直します。

新たにユーザーが操作できる端末で`ssh -tt ... /usr/bin/doas /usr/bin/env -i /bin/sh -c ...`を実行します。パスワードを再び求められる前提で進めてください。別の成功ファイルを監視し、変更結果も再検証します。パスワードの再利用や保存はせず、入力を省くためにdoasの許可範囲を広げることも禁止です。

## 7. 後片付けと報告

今回の操作専用に作成したローカルの一時スクリプトを削除します。リモートの一時ディレクトリは場所を報告し、別途削除の承認がなければ、揮発性の`/run`の通常の後処理に任せてください。端末の出力が確認に役立つ場合は画面を開いたままにし、確認後に閉じてよいとユーザーに伝えます。

変更点、検証結果、無効のままにした安全機能、残る問題を報告します。インストールが成功しても、検証で外部HTTP通信、DNS、ネットワーク、アプリの障害が分かれば、その問題を含めて準備状況を判定してください。
