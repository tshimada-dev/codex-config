---
source: skills/codex-secure-ssh-doas-ops/SKILL.md
source_blob: 4a4171834917fa60336bd67d30f090603c9b3c1f
canonical: false
---

# codex-secure-ssh-doas-ops 日本語参考訳

この文書は `skills/codex-secure-ssh-doas-ops/SKILL.md` の日本語参考訳です。Codex が実行時に読む canonical な定義は英語版です。

## 目的

SSH transport の自動化と privileged authentication を分離する。password は user が目視できる native SSH / doas prompt にだけ入力し、agent は password を受け取らず、中継もしない。

`codex-cloud-ops-intake` が operation を分類し、approval boundary を確立した後に使う。この Skill は承認済みの SSH / doas execution path だけを実行し、承認された target、command、effect の範囲を広げない。

## 例外を認めないルール

- upload、install、restart、target の編集など remote state を変更する task は、事前に承認を得る。
- user に password を chat へ貼るよう求めない。
- password を command arguments、environment variables、files、scripts、process launch arguments、`sshpass`、`plink -pw`、stdin pipe、captured output に入れない。
- private key の内容を読まない、表示しない、要約しない、copy しない。承認済み private-key path を `ssh` / `scp` に渡すことは許容する。
- public key を `authorized_keys` に追加することは永続的な security change として扱う。内容を説明し、実行前に承認を得る。
- 自動化のために広範な一時 `NOPASS` doas rule を作らない。透明性のある one-shot script を1回だけ対話的に elevate する方法を優先する。
- doas authentication が SSH session や TTY をまたいで保持されると仮定しない。
- host-key checking を維持する。便宜上 `StrictHostKeyChecking=no` を使わない。

## 1. 2つの authentication layer を分離する

SSH login と privilege elevation を別々に診断する。

`-i` だけでは認証に使った鍵を特定できない。特定の鍵が承認条件なら、接続確認、doas の確認、実行、監視のすべてで同じ `-i` と `-o IdentitiesOnly=yes -o PreferredAuthentications=publickey -o ControlPath=none` を使う。実効設定に別の鍵や証明書が含まれる場合は、ホスト鍵検証と経路を維持した承認済みの専用設定を使い、指定鍵だけに限定できなければ停止する。

最初に noninteractive SSH を確認する。

```powershell
ssh -i "<private-key-path>" `
  -o BatchMode=yes `
  -o ConnectTimeout=7 `
  -o StrictHostKeyChecking=yes `
  <user>@<host> hostname
```

結果の解釈:

- 成功: SSH automation を利用できる。doas probe へ進む。
- `Permission denied`: public key が受け入れられていない。後述の public-key registration を使うか、user に interactive SSH session を操作してもらう。
- Host-key error: 停止し、想定する fingerprint または known-host entry と照合する。check を迂回しない。

prompt を出さずに doas を probe する。

まず接続先とログイン環境を確認する。`/usr/bin/doas`、`/usr/bin/env`、`/bin/sh` の実体と親ディレクトリがroot所有で、信頼できないユーザーに書き換えられず、不明な起動処理がないことを確認する。確証がなければ認証前に停止する。以下の確認と起動には同じ絶対パスを用いる。存在しない場合にPATH検索で代用しない。

```powershell
ssh -tt -i "<private-key-path>" `
  -o BatchMode=yes `
  -o StrictHostKeyChecking=yes `
  <user>@<host> "/usr/bin/doas -n /bin/true"
```

結果の解釈:

- 成功: この command は noninteractive elevation が許可されている。
- `a tty is required`: privileged execution では `ssh -tt` を使う。
- `Authentication required`: key-based SSH は維持し、user が doas password を入力できる visible terminal を用意する。

## 2. Login password を露出させず key-based SSH を確立する

既存の dedicated key を優先する。必要なら key filename は一覧してよいが、private key は開かない。

remote host が key を受け入れない場合、public key だけを native SSH prompt に pipe する local command を user に実行してもらう。これが `authorized_keys` を永続的に変更することを伝える。

PowerShell の例:

```powershell
Get-Content "<public-key-path>" |
  ssh <user>@<host> 'umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys'
```

SSH password は user が local prompt に入力する。agent は password を見ない。その後、`BatchMode=yes` probe を再実行する。

既存の承認済み鍵が使えず、鍵登録の承認もない場合や、BatchModeの確認に失敗する場合は停止する。別経路で接続を確認できるまで起動や監視へ進まない。

## 3. 透明性のある one-shot privileged script を作る

doas が password を必要とする場合、何度も prompt を発生させず、承認済みの privileged work を review 可能な1本の script にまとめる。

script は以下を満たすこと。

- `set -eu` で開始する。
- mutation 前に expected hostname、required files、service state、safety gates を assert する。
- sensitive target には明示的な absolute path を使う。
- verification に不要な secrets や configuration contents を読んだり表示したりしない。
- target が対応する場合は、永続化前に安全に stage する。
- user が明示的に承認しない限り、危険な capability は無効のままにする。
- integrated result を verify する。
- 必須の確認に失敗したら非ゼロで終了する。成功の目印は起動側だけが作成する。

例:

```sh
#!/bin/sh
set -eu

umask 077

[ "$(hostname)" = "<expected-hostname>" ]
[ -f "<required-file>" ]

# Authorized install or maintenance steps go here.

<service-status-check>
```

秘密を含まないUTF-8（BOMなし、LF改行）のスクリプト全体を確認し、構文とSHA-256を起動前に独立して記録する。PowerShell 7.3以降で[コマンド作成ツール](../../../skills/codex-secure-ssh-doas-ops/scripts/new-verified-doas-command.ps1)を使う。引数として公開できる短いスクリプト専用で、Base64は誰でも復元できる。認証情報、非公開設定、機密の出力、未検証で差し替え可能な依存物を含めない。条件を満たせない場合やdoasで禁止されている場合は停止し、管理者が用意した同等の検証付き実行手段を別途承認の上で使う。権限を緩めたり一般ユーザーが書き換えられるファイルを直接実行したりしない。

`/run` とその親がroot所有で一般ユーザーに書き込み不可、リンクなしであること、doasの実行先がrootであること、システムのツールとPOSIXシェルが信頼できることを確認する。作成ツール自体も確認する。昇格後、新しいroot専用領域に復元し、固定済みのハッシュと構文を照合したコピーだけを実行する。成功時に外側だけ通過可能にし、作業ディレクトリは0700を維持する。一時ファイルの作成も承認範囲に含める。

## 4. User が制御できる visible terminal で doas を実行する

user が password prompt を確認・操作できるよう、native visible terminal を使う。Windows では、interactive case に限り `Start-Process` で PowerShell を起動してよい。

表示された端末で、確認済みファイルとスキルのパス、事前記録したハッシュ、承認済みの接続先と鍵のパスを指定する。接続先は単独の user@host として確認する。試行ごとに新しいコマンドを作る。起動時にハッシュを取り直して承認済みの値にしない。生成したコマンドを記録せず、エラー時は停止する。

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

terminal を開く前に、user へ以下を伝える。

- どの window が開くか。
- 表示される prompt が remote doas prompt であること。
- password は chat ではなく、その window に入力すること。
- agent から入力内容は見えないこと。

GUI や visible-terminal mechanism がない場合は、exact command を user に渡して confirmation を待つ。password capture へ切り替えない。

## 5. 別の key-based channel から完了を観測する

interactive terminal を credential のために scrape せず、process exit だけにも依存しない。すでに動作している key-based SSH connection から、secret を含まない success marker を poll する。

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

承認済みの作業時間内に収まる監視期限を決め、実行中は間隔を空けて確認する。起動失敗、接続エラー、期限超過で監視を終了する。目印が見えないだけでは成否は不明。承認範囲内の独立した読み取りで、前のプロセスの状態と実際の影響を確認するまで再実行しない。端末入力は取得しない。

marker が現れた後、acceptance criteria を独立して verify する。対象には service status、network state、process liveness、persistence、safety gates、uptime、範囲を限定した recent logs を含める。

## 6. 追加の elevation を安全に扱う

verification により別の privileged change が必要になった場合:

1. evidence と、提案する狭い remediation を説明する。
2. 2本目の小さく review 可能な script を作る。
3. 新しい内容を確認し、ハッシュを記録して検証付きコマンドを作り直す。
4. 新しい visible `ssh -tt ... /usr/bin/doas /usr/bin/env -i /bin/sh -c ...` session を開く。
5. 再度 password prompt が出ることを前提にする。
6. 別の success marker を poll し、再 verify する。

password を再利用または cache せず、2回目の prompt を避けるために doas policy を広げない。

## 7. きれいに終了する

- operation 専用に作成した local temporary script を削除する。
- 一時領域の場所を報告する。削除の許可がなければ揮発性の `/run` の通常の後処理に委ねる。
- output が review に有用なら user の visible terminal は開いたままにし、確認後に閉じてよいと伝える。
- 何を変更したか、何を verify したか、どの safety gate が無効のままか、残存 issue を報告する。
- readiness を正直に分類する。install 成功後の verification で external HTTP、DNS、network、application failure が見つかった場合、その問題は消えたことにしない。
