# TimemachineDocker

外部 NAS の SMB 共有を Ubuntu 24.04 上の Samba から再共有し、Mac の Time Machine バックアップ先として使う Docker Compose プロジェクトです。

Mac → SMB → Docker 上の Samba（共有名 `TimeMachine`）→ SMB 3.0 → NAS

Docker の local ボリュームドライバーが CIFS で NAS をマウントします。コンテナに特権は不要です。Samba は `vfs_fruit` で Time Machine 対応を通知します。Bonjour（mDNS）の通知は専用の Ubuntu コンテナが担当します。ホストへの常駐プログラムの追加は不要です。

> **検証状況**　Apple Silicon の Mac と Docker Desktop で、NAS への書き込み、拡張属性 DB の保存と復元、Time Machine の初回コピー開始まで確認しました。初回バックアップの完了と、Time Machine からのファイル復元は未確認です。復元を確認するまで、従来のバックアップを残してください。

[準備](#準備) · [起動と接続](#起動と接続) · [トラブルシューティング](#トラブルシューティング) · [ライセンス](#ライセンス)

## 準備

- NAS にバックアップ専用の SMB 共有と、その共有だけに読み書きできるユーザーを用意します。容量制限は NAS 側で設定してください。同じバックアップを別経路から同時に開かないでください。
- NAS には SMB 3.0 が必要です。拡張属性に対応しない場合は下記の `TM_XATTR=tdb` を使用します。Docker Engine 側には CIFS 対応が必要です。Docker ホストから NAS の TCP 445 に接続できるようにします。
- Docker ホストの公開ポート（設定例では TCP 1445）が空いていることを確認します。macOS の「ファイル共有」と競合する場合があります。公開先は信頼できる LAN 内に限定してください。

初回のみ、プロジェクトのディレクトリで実行します。

```sh
(umask 077 && cp -n .env.example .env)
```

`.env` を編集します。

| 項目 | 値 |
| --- | --- |
| LISTEN_IP | 同じ Mac からだけ使う場合は 127.0.0.1。他の Mac から使う場合は Docker ホストの LAN 側 IPv4 アドレス |
| SMB_PORT | Docker Desktop と同じ Mac からは 1445。LAN サーバーなら通常は 445 |
| NAS_IP | NAS の IPv4 アドレス |
| NAS_SHARE | NAS 上の共有名のみ。例 MacBackups |
| NAS_USER / NAS_PASSWORD | NAS 側の専用ユーザー名とパスワード |
| TM_USER / TM_PASSWORD | Mac から接続するユーザー名とパスワード |

NAS の認証情報にはマウントオプションの区切り文字であるカンマを使わないでください。パスワードは例のように単一引用符で囲みます。NAS のパスワードは Docker のボリューム設定に平文で残り、Docker 管理者から参照できます。`docker compose config` の出力やマウントエラーを共有する前に伏せてください。Mac 用の `TM_PASSWORD` は Compose のシークレットとして Samba コンテナだけに渡します。`.env` は平文のため、所有者だけが読めるようにし、Git とビルド対象から除外しています。

## Mac からの接続アカウント

```dotenv
TM_USER=tmbackup
TM_PASSWORD='ここを自分のパスワードに変更'
```

`TM_USER` は半角英小文字かアンダースコアで始め、半角英小文字・数字・ハイフン・アンダースコアで 32 文字以内にします。既存のシステムユーザー名は指定できません。`TM_PASSWORD` には空でない 1 行のパスワードを設定します。NAS 用の認証情報やバックアップの暗号化パスワードとは別に管理してください。

変更時はバックアップを終了して共有を取り出し、`docker compose up -d --build --force-recreate` で反映します。Mac が古い資格情報を使う場合は、キーチェーンに保存した接続情報も更新してください。

## NAS_SHARE の指定例

Finder で接続する URL が `smb://192.168.1.20/MacBackups` なら、`NAS_IP=192.168.1.20`、`NAS_SHARE=MacBackups` です。NAS の管理画面の「共有フォルダー」で SMB が有効な共有名を確認します。URL 全体、先頭のスラッシュ、共有内のサブフォルダーは含めません。Mac に再公開する共有名は常に `TimeMachine` です。NAS が同じ保存先を直接 Time Machine 用に公開している場合は、競合を避けるため Docker 用に別の共有を用意してください。

## 拡張属性の保存先

`TM_XATTR=native`（初期値）は NAS に直接保存します。起動時に `setfattr: ... Operation not supported` が出る場合は、初回バックアップの前に `TM_XATTR=tdb` を設定します。[Samba xattr_tdb](https://www.samba.org/samba/docs/current/man-html/vfs_xattr_tdb.8.html) が拡張属性を Docker の `metadata` ボリューム内の `xattr.tdb` に保存し、ファイル本体は引き続き NAS に保存します。

### DB の自動バックアップと復元（tdb のみ）

- NAS 共有直下の `.tm-metadata/` に保存します。このディレクトリは Mac 向け Samba 共有でアクセス禁止にしています。NAS に直接接続できるユーザーの権限は NAS 側で制限してください。
- 起動時はローカル DB を優先します。DB がない場合は NAS の新しい世代から順に SHA-256 と TDB の読み込みを確認し、最初の正常な世代を復元してから Samba を起動します。ローカル DB が読めない場合や保存済みの全世代が破損している場合は起動を中止します。どちらにも DB がない初回は Samba が必要時に作成します。
- DB が存在する場合、起動時、定期実行時、正常終了時に保存します。`.env` の `TM_BACKUP_INTERVAL=3600` は定期実行の間隔（秒）です。直近 3 回分を保持します。稼働中は `tdbbackup` でローカルのコピーを作り、NAS への書き込みとチェックサムの確認後に正式な名前に変更します。
- 正常終了には Mac のバックアップ終了後に `docker compose stop` または `docker compose down` を使います。Samba 停止後に最終保存します。強制終了、電源断、NAS 障害、停止猶予の 2 分を超える処理では保存できない場合があります。定期保存失敗時は Samba を継続し、次の周期に再試行します。`docker compose logs timemachine` で `backed up` や `Metadata backup failed` を確認してください。
- 通常は `docker compose down -v` を避け、ローカル DB を保全してください。ホストを再構築するときは同じ NAS 共有を指定し、`TM_XATTR=tdb` と空の metadata ボリュームで起動します。NAS 側のファイル ID が変わると属性を参照できない場合があります。DB とバックアップ本体は同一時点のスナップショットではありません。NAS 自体の障害にも備えて別途保全してください。

テストは `docker compose build timemachine` の後、`sh tests/metadata-cycle.sh` で実行できます。独立した一時ボリュームを使い、定期保存・終了時保存・世代数・最新世代の破損時の復元を確認します。

## Bonjour の自動検出

`docker compose up` で Samba と Bonjour が起動します。Bonjour コンテナは NAS の認証情報や Docker ソケットを使いません。Samba のヘルスチェックが更新するファイルを読み、`_smb._tcp` と `_adisk._tcp` を通知します。更新が約 30 秒止まると通知を解除します。

- **Linux の Docker Engine** では `LISTEN_IP` にホストの固定 LAN IPv4 を指定します。Bonjour コンテナは host ネットワークでそのアドレスを使います。同一 LAN で mDNS（UDP 5353）と SMB（TCP 445）を許可してください。`127.0.0.1` はループバック限定で、`0.0.0.0` は通知に使えません。
- **Mac の Docker Desktop** では Linux VM 内のネットワークと Mac の LAN は別です。VM 内のループバック通知は Mac に届かず、Mac の LAN IP を VM に割り当てられない場合もあります。自動検出を使うには LAN に直接接続した Linux ホストでの実行を推奨します。Docker Desktop では下記の Finder での接続を利用できます。
- `docker compose logs bonjour` で登録状況を、Mac の `dns-sd -B _adisk._tcp local` で受信状況を確認します（終了は Ctrl+C）。コンテナ内で登録済みでも、LAN から検出できるとは限りません。

## 起動と接続

```sh
docker compose up -d --build --wait --wait-timeout 90
docker compose ps
```

1. Mac の「システム設定」→「一般」→「Time Machine」→「バックアップディスクを追加」で `Time Machine (IPアドレス)` の共有 `TimeMachine` を選びます。
2. 表示されない場合は Finder で ⌘K を押し、`smb://127.0.0.1:1445/TimeMachine` に接続してから再度ディスクを追加します。LAN 公開時はホストの LAN アドレスと SMB_PORT を使います。NAS に直接接続した共有と混同しないよう、サーバー名も確認します。
3. 認証を求められたら、`.env` の `TM_USER` と `TM_PASSWORD` を入力します。暗号化を有効にする場合は復元用パスワードを別途保管してください。
4. 「今すぐバックアップを作成」を実行し、完了後にテストファイルを復元して内容を確認します。SMB の再共有では NAS ごとにロックや同期書き込みの挙動が異なるため、検証中は既存のバックアップを保持してください。

## 運用

- 起動できない場合は `docker compose logs --tail 50 timemachine` を確認します。マウント失敗は Docker 側のエラーも確認してください。起動時の書き込みテスト（native では拡張属性も確認）に失敗した場合は Samba を開始しません。起動後のヘルスチェックは Samba の応答のみを確認します。
- バックアップが終了し、Mac で共有を取り出してから `docker compose down` で停止します。ホストのスリープ中は利用できません。
- NAS 接続設定の変更時は `docker compose down` で停止し、既存の CIFS マウント定義（通常は `timemachinedocker_nas`）だけを削除してから、`.env` を更新して再起動します。`metadata` は削除しないでください。

参考資料は [Docker の CIFS ボリューム](https://docs.docker.com/engine/storage/volumes/#create-cifssamba-volumes)、[Samba vfs_fruit](https://www.samba.org/samba/docs/current/man-html/vfs_fruit.8.html)、[Apple の Time Machine 対応ディスク](https://support.apple.com/ja-jp/102423) です。

## トラブルシューティング

### NAS と Docker で日本語の名前が違う、既存のバックアップが見つからない

NAS に直接接続したときと Docker 経由で接続したときで、日本語の「の」が `?` になったり文字化けしたりすると、Time Machine が既存のイメージを見つけられずに新しいバックアップを作ることがあります。CIFS マウントに `iocharset=utf8` を指定して解消しました。既存の Docker ボリュームには設定変更が自動で反映されません。

1. `tmutil stopbackup` で停止し、`tmutil status` で `Running = 0` を確認します。使用中のイメージと共有を取り出し、`docker compose down` で停止します。
2. `docker volume inspect --format '{{.Options.type}}' timemachinedocker_nas` で対象が `cifs` であることを確認します。プロジェクト名が異なる場合はボリューム名を読み替えます。マウント定義だけを `docker volume rm timemachinedocker_nas` で削除し、`metadata` は保持します。
3. `docker compose up -d --build --wait` で再作成します。複数のイメージがある場合は名前だけで判断せず、更新日時、MachineID、スナップショット履歴を照合します。未完了のイメージを退避する場合は、使用中でないことを確認してください。NAS 直下の `.tm-paused/` は Mac 向けの共有から除外されます。退避したデータも NAS の容量を消費します。
4. 再開後は `hdiutil info` と `tmutil status` で実際の接続先を確認します。既存のイメージが見えても、復元を確認するまでは過去のデータを削除しないでください。

### ビルド成功後に Samba が unhealthy になり、Bonjour も起動しない

`docker compose logs --tail 50 timemachine` で最初のエラーを確認します。検証環境では NAS へのファイル作成は成功し、拡張属性の書き込みで `setfattr: Operation not supported` が発生しました。Bonjour は Samba の正常起動を待つため、両方が止まって見えます。

初回バックアップ前に `.env` で `TM_XATTR=tdb` を指定し、`docker compose up -d --build --wait` を実行しました。コンテナを再作成してもファイルと拡張属性を読み戻せることを確認しました。[拡張属性の保存先](#拡張属性の保存先)も参照してください。

### 利用可能な Time Machine バックアップ先がない

1. `docker compose ps` で Samba が `healthy` か確認します。Docker Desktop ではコンテナ内の Bonjour 登録が成功しても Mac の一覧に表示されない場合があります。
2. 検証環境では同じ Mac の `127.0.0.1:445` に TCP 接続できても SMB マウントが失敗しました。`.env` の `SMB_PORT=1445` を反映し、Finder の ⌘K で `smb://127.0.0.1:1445/TimeMachine` に接続するとマウントできました。
3. `mount | grep smbfs` で接続先に `127.0.0.1:1445` があるか確認します。NAS に直接接続した共有も同名に見えることがあります。「バックアップディスクを追加」で Docker 側の共有を選びます。

### Finder では接続できるのに Time Machine で認証エラー 80 が出る

Finder では接続できても Time Machine が失敗するときは、`tmutil destinationinfo` の接続先と、システムキーチェーンに保存されたポート番号を確認します。検証環境では宛先を再登録してもエラーが続きました。Samba には別ユーザーでの認証失敗が記録され、macOS のログには `Unable to find matching items -25300` と `BACKUP_FAILED_AUTHENTICATION_ERROR (29)` が残っていました。

以下はパスワードを表示せずに登録内容を確認するコマンドです。出力を共有するときはユーザー名やホスト名などを伏せてください。

```sh
tmutil destinationinfo
security find-internet-password -s 127.0.0.1 -a tmbackup -p /TimeMachine \
  /Library/Keychains/System.keychain | grep -E '"(acct|path|port|srvr)"'
```

接続先は `smb://tmbackup@127.0.0.1:1445/TimeMachine` でしたが、システムキーチェーンの `port` は `0x00000000`（未指定）でした。ポートだけを `1445`（`0x000005A5`）に修正すると認証が通り、`tmutil status` が `MountingDiskImage` から `Copying` に進みました。認証できている場合や既にポートが一致する場合は変更不要です。

[修正ツール](tools/tm-port.c) はこの設定例専用です。管理者権限で実行する前にソースを確認してください。システムキーチェーンの SMB 項目でサーバーが `127.0.0.1`、アカウントが `tmbackup`、パスが `/TimeMachine`、ポートが 0 の項目が 1 件だけある場合に限り、ポートを 1445 に変更します。パスワードやアクセス権は変更しません。設定値が異なる環境では使用しないでください。

```sh
cc -Wno-deprecated-declarations -framework Security tools/tm-port.c -o ./tm-port
./tm-port                     # 対象の確認のみ
sudo ./tm-port --apply        # 変更が必要な場合のみ
tmutil startbackup
tmutil status
```

### 停止時にボリュームも削除してよいか

通常は `docker compose down` を使います。`-v` を付けると NAS 上のバックアップ本体は残りますが、Docker 内の拡張属性 DB は削除されます。復元できるのは NAS に保存済みの世代までです。終了時の保存が失敗する可能性もあるため、トラブル対応で安易に `-v` を付けないでください。

## ライセンス

本リポジトリの自作コードとドキュメントは [MIT License](LICENSE) で公開しています。Ubuntu、Samba、その他の依存ソフトウェアには、それぞれのライセンスが適用されます。
