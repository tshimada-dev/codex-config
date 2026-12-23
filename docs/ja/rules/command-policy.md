---
source: rules/command-policy.rules
source_blob: c20b761b987b4d7bc847ffa04b3547d3227d1194
canonical: false
---

# コマンドの実行可否と審査の基準

Codexは[英語版のcommand-policy.rules](../../../rules/command-policy.rules)で、コマンドの先頭に一致する規則を調べます。どの規則にも一致しない場合は、実行環境やサンドボックスの既定の設定が適用されます。

| 判定 | 扱い | このファイルでの指定 |
| --- | --- | --- |
| `allow` | 実行を許可する | `git status`のみ |
| `prompt` | 実行前に審査する | 以下の表にあるコマンドや引数の組み合わせ |
| `forbidden` | 実行を禁止する | 個別の指定なし |

`allow`に追加できるのは、日常的に使って安全を確認した読み取り専用のコマンドだけです。コマンドを具体的に指定してください。リポジトリが定義するビルドやテストでは任意のコードを実行できるため、ユーザー設定では`prompt`を使います。

共有設定では、自動審査の対象になる`prompt`の判定を承認審査機能に送ります。手動の確認画面を省くために`allow`へ変更してはいけません。信頼済みのリポジトリでプロジェクト設定も信頼済みになれば、プロジェクト内に限り、対象をさらに絞った`allow`を追加できます。

パッケージの導入、ネットワークを使うツール、公開、デプロイ、マイグレーション、リモートの変更、費用が発生するクラウド操作、破壊的なコマンドは`prompt`か`forbidden`のままにしてください。実行環境の審査を通っても、ユーザーが承認した範囲は広がりません。

## Gitの共通オプションと参照操作

Gitの共通オプションで参照先を変更したり、審査が必要な操作を続けて指定したりできます。`git`の直後に次のいずれかがあれば、共通オプションが複数続く場合も審査の対象です。

`-C`、`-c`、`--no-pager`、`--paginate`、`-p`、`-P`、`--bare`、`--git-dir`、`--work-tree`、`--no-optional-locks`、`--literal-pathspecs`、`--no-replace-objects`

たとえば`git -C repo push`と`git -c color.ui=false diff`が該当します。任意の`--名前=値`や、オプションと値を連結した書き方をすべて判別することはできません。

検索や差分の表示でも、設定やオプションによって外部のプログラムが動きます。実行前にリポジトリが信頼済みか確認してください。

| 審査するコマンド | 理由と例 |
| --- | --- |
| `rg` | `--pre`で任意の前処理を実行できます。`rg workflow`も`rg --pre pwsh workflow`も対象です。 |
| `git diff` | `git diff --ext-diff`のほか、`textconv`や外部の差分ドライバーを使う設定で外部コマンドを実行できます。 |
| `git log`、`git show` | パッチの表示、`textconv`、外部の差分ドライバーを使うオプションで外部コマンドを実行できます。 |

## スクリプト、テスト、ビルド

リポジトリが定義した処理や、取得したツールを実行できるコマンドです。リポジトリの信頼状態を先に確認してください。

| 審査するコマンド | 実行できる処理や該当例 |
| --- | --- |
| `npm run <script>` | `npm run build`、`npm run lint`、`npm run typecheck`など、リポジトリのスクリプトを実行 |
| `npm test` | `npm test -- --watch=false`など、引数の有無を問わずテストスクリプトを実行 |
| `uv run` | `uv run pytest`、`uv run ruff check .`、`uv run mypy src`など、テストや依存先、ツール、プラグインのコードを実行 |
| `npm exec`、`npx`、`bun` | リポジトリ内のコードやダウンロードしたコードを実行 |
| `pnpm`、`yarn` | スクリプトを実行したり依存関係を変更したりする |
| `deno` | プロジェクトのコードを実行し、設定で許可された機能を使用 |
| `uvx` | ツールをダウンロードして実行 |
| `make` | リポジトリ内のターゲットに定義された任意のコマンドを実行 |
| `cargo` | ビルド、テスト、プラグイン、ビルドスクリプトを実行 |
| `go` | テスト、生成ツール、ツールチェーンのフックを実行 |
| `dotnet` | ビルド、テスト、ツールを実行 |
| `mvn`、`gradle`、`gradlew`、`./gradlew` | Mavenのゴール、Gradleのビルドやラッパー、プラグインでリポジトリ内の処理を実行 |

## ファイルの削除、リモートの変更、公開

次の操作は手元の変更を失ったり、リモートの状態を変えたりするため、ユーザーの明示的な承認が必要です。

| 審査するコマンド | 影響 |
| --- | --- |
| `git push` | リモートリポジトリを更新する |
| `git reset --hard`、`git checkout --`、`git restore` | 手元の編集内容を破棄することがある |
| `git clean` | Gitが追跡していないファイルを削除することがある |
| `rm -rf` | ファイルやディレクトリを再帰的に削除する |
| `Remove-Item`、`rm` | PowerShellのコマンドや別名で手元のファイルを削除することがある |
| `del`、`erase`、`rmdir`、`rd`、`cmd /c del`、`cmd /c rmdir` | Windowsでファイルやディレクトリを削除することがある |
| `gh release`、`npm publish` | リモートのリリース情報や外部のパッケージを更新する |
| `gh pr create`、`gh pr merge` | プルリクエストを作成またはマージする |

## パッケージと実行環境の変更

| 審査するコマンド | 影響 |
| --- | --- |
| `npm install` | ロックファイルを更新したり依存パッケージを取得したりすることがある |
| `pip install`、`python -m pip install` | 依存パッケージを取得し、ローカル環境を変更する |
| `uv sync`、`uv add` | 依存パッケージを取得し、環境やプロジェクトの設定を変更することがある |
| `winget install` | パッケージをインストールし、端末の環境を変更する |

## クラウドとインフラ

クラウドの操作には参照と変更の両方があります。アカウント、ワークスペース、リージョン、コンテキスト、対象環境が分かるまでは、各社のCLIや計画を表示するコマンドも`prompt`のままにしてください。適用、デプロイ、破棄、削除はリモートの変更や課金、データの消失につながるため、必ず明示的な承認を得ます。

| 審査するコマンド | 確認する内容 |
| --- | --- |
| `gcloud`、`gsutil`、`aws` | 参照または変更するリソースと課金の可能性 |
| `terraform` | ディレクトリ、ワークスペース、バックエンド、プロバイダー、操作の影響 |
| `kubectl` | クラスター、コンテキスト、名前空間、認証に使う設定、操作内容 |
| `helm upgrade`、`helm uninstall` | クラスター内で更新または削除するリリース |
| `cdk deploy`、`sam deploy`、`serverless deploy`、`pulumi up` | インフラの変更内容と課金の可能性 |
| `cdk destroy`、`pulumi destroy` | 削除するインフラの範囲 |

`terraform`と`kubectl`はオプションの位置を問わず、参照操作も含めて審査します。`terraform plan`、`terraform apply`、`terraform destroy`、`terraform -chdir=example apply`はいずれも対象です。Kubernetesでは`kubectl apply`、`kubectl delete pod example`、`kubectl --context=example get pods`などが該当します。

## データベースとDocker

| 審査するコマンド | 影響と確認事項 |
| --- | --- |
| `psql`、`mysql`、`influx` | リモートのデータを参照、変更できるため接続先を確認する |
| `docker compose up` | ローカルでサービスが起動し、処理が続くことがある |
| `docker compose down -v` | ボリュームを削除するため、サービスのデータが失われることがある |
| `docker system prune`、`docker volume prune` | ローカルのリソースや永続データを含むボリュームを削除するため、明示的な承認を得る |
| `alembic upgrade`、`alembic downgrade` | データベースのマイグレーションを実行するため、ユーザーの明示的な指示を確認する |
