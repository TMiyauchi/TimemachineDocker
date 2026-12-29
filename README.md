# TimemachineDocker

[日本語](#日本語) · [English](#english)

## 日本語

外部 NAS の SMB 共有を Debian 13 (Trixie) 上の Samba から再共有し、Mac の Time Machine バックアップ先として使う Docker Compose プロジェクトです。

Mac → SMB → Docker 上の Samba（共有名 `TimeMachine`）→ SMB → NAS

Docker の local ボリュームドライバーが CIFS で NAS をマウントします。コンテナに特権は不要です。Samba は `vfs_fruit` で Time Machine 対応を通知します。Bonjour（mDNS）の通知は専用の Ubuntu コンテナが担当します。ホストへの常駐プログラムの追加は不要です。

> **検証状況**　Apple Silicon の Mac と Docker Desktop で、NAS への書き込み、拡張属性 DB の保存と復元、Time Machine の初回コピー開始まで確認しました。初回バックアップの完了と、Time Machine からのファイル復元は未確認です。復元を確認するまで、従来のバックアップを残してください。

[準備](#準備) · [起動と接続](#起動と接続) · [トラブルシューティング](#トラブルシューティング) · [ライセンス](#ライセンス)

### 準備

- NAS にバックアップ専用の SMB 共有と、その共有だけに読み書きできるユーザーを用意します。容量制限は NAS 側で設定してください。同じバックアップを別経路から同時に開かないでください。
- NAS への接続は既定で SMB 3.0 です。拡張属性に対応しない場合は下記の `TM_XATTR=tdb` を使用します。Docker Engine 側には CIFS 対応が必要です。Docker ホストから NAS の TCP 445 に接続できるようにします。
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
| NAS_SMB_VERSION | 省略時は 3.0。対応する NAS では 3.1.1 を指定できます。 |
| NAS_USER / NAS_PASSWORD | NAS 側の専用ユーザー名とパスワード |
| TM_USER / TM_PASSWORD | Mac から接続するユーザー名とパスワード |

NAS の認証情報にはマウントオプションの区切り文字であるカンマを使わないでください。パスワードは例のように単一引用符で囲みます。NAS のパスワードは Docker のボリューム設定に平文で残り、Docker 管理者から参照できます。`docker compose config` の出力やマウントエラーを共有する前に伏せてください。Mac 用の `TM_PASSWORD` は Compose のシークレットとして Samba コンテナだけに渡します。`.env` は平文のため、所有者だけが読めるようにし、Git とビルド対象から除外しています。

### Mac からの接続アカウント

```dotenv
TM_USER=tmbackup
TM_PASSWORD='ここを自分のパスワードに変更'
```

`TM_USER` は半角英小文字かアンダースコアで始め、半角英小文字・数字・ハイフン・アンダースコアで 32 文字以内にします。既存のシステムユーザー名は指定できません。`TM_PASSWORD` には空でない 1 行のパスワードを設定します。NAS 用の認証情報やバックアップの暗号化パスワードとは別に管理してください。

変更時はバックアップを終了して共有を取り出し、`docker compose up -d --build --force-recreate` で反映します。Mac が古い資格情報を使う場合は、キーチェーンに保存した接続情報も更新してください。

### NAS のファイル識別番号（inode）

Docker はコンテナ起動前に NAS をマウントするため、CIFS の設定は `compose.yaml` にあります。`TM_XATTR=native`（既定）と `disabled` では `noserverino` を自動で指定し、Linux が inode 番号を割り当てます。`tdb` では拡張属性 DB との対応を保つため NAS 側の番号を使います。以前の `NAS_NOSERVERINO` は不要です。

HDL2-AAX4 の既存の sparsebundle では、アクセス拒否（err 13）でディスクイメージが切断されました。`NAS_SMB_VERSION=3.1.1` と `TM_XATTR=disabled` のまま `noserverino` を有効にしたところ、差分バックアップと中断データの整理が完了しました。

### NAS 側の SMB バージョンを切り替える

バックアップが停止し、Mac がディスクイメージを取り外したことを確認してから `docker compose down` を実行します。`.env` に `NAS_SMB_VERSION=3.1.1` を追加し、`docker compose up -d` で起動します。元に戻すときは同じ手順でこの行を削除します。

Docker はマウント設定を保持するため、バージョンを明示すると別名のマウント定義を使います。どちらも同じ NAS 共有を参照し、拡張属性 DB は共通です。設定を戻しても NAS 上の変更は戻りません。`down -v` は使わないでください。

### NAS_SHARE の指定例

Finder で接続する URL が `smb://192.168.1.20/MacBackups` なら、`NAS_IP=192.168.1.20`、`NAS_SHARE=MacBackups` です。NAS の管理画面の「共有フォルダー」で SMB が有効な共有名を確認します。URL 全体、先頭のスラッシュ、共有内のサブフォルダーは含めません。Mac に再公開する共有名は常に `TimeMachine` です。NAS が同じ保存先を直接 Time Machine 用に公開している場合は、競合を避けるため Docker 用に別の共有を用意してください。

### 拡張属性の保存先

`TM_XATTR=native`（初期値）は NAS に直接保存します。起動時に `setfattr: ... Operation not supported` が出る場合は、初回バックアップの前に `TM_XATTR=tdb` を設定します。[Samba xattr_tdb](https://www.samba.org/samba/docs/current/man-html/vfs_xattr_tdb.8.html) が拡張属性を Docker の `metadata` ボリューム内の `xattr.tdb` に保存し、ファイル本体は引き続き NAS に保存します。

#### 既存イメージ向けの実験設定

`TM_XATTR=disabled` は Raspberry Pi で使っていた共有設定です。通常の読み書きは起動時に確認します。拡張属性の検査、Samba の EA サポート、DOS 属性の保存、アーカイブビットの割り当てを無効にします。`catia fruit streams_xattr` を使うため、名前付きストリームには制約が残ります。隔離試験では既存の sparsebundle を再接続してデータを読み戻せましたが、共有上での新規作成はエラー 512 で失敗しました。

切り替え前にバックアップ終了とイメージの取り外しを確認し、`docker compose stop` を実行します。`.env` を変更して `docker compose up -d --build --wait` で起動します。既存の DB と NAS 上の保存世代は残りますが、使用も更新もされません。`tdb` に戻しても、この期間の属性は復元できません。設定のテストは `sh tests/disabled.sh` で実行できます。

#### DB の自動バックアップと復元（tdb のみ）

- NAS 共有直下の `.tm-metadata/` に保存します。このディレクトリは Mac 向け Samba 共有でアクセス禁止にしています。NAS に直接接続できるユーザーの権限は NAS 側で制限してください。
- 起動時はローカル DB を優先します。DB がない場合は NAS の新しい世代から順に SHA-256 と TDB の読み込みを確認し、最初の正常な世代を復元してから Samba を起動します。ローカル DB が読めない場合や保存済みの全世代が破損している場合は起動を中止します。どちらにも DB がない初回は Samba が必要時に作成します。
- DB が存在する場合、起動時、定期実行時、正常終了時に保存します。`.env` の `TM_BACKUP_INTERVAL=3600` は定期実行の間隔（秒）です。直近 3 回分を保持します。稼働中は `tdbbackup` でローカルのコピーを作り、NAS への書き込みとチェックサムの確認後に正式な名前に変更します。
- 正常終了には Mac のバックアップ終了後に `docker compose stop` または `docker compose down` を使います。Samba 停止後に最終保存します。強制終了、電源断、NAS 障害、停止猶予の 2 分を超える処理では保存できない場合があります。定期保存失敗時は Samba を継続し、次の周期に再試行します。`docker compose logs timemachine` で `backed up` や `Metadata backup failed` を確認してください。
- 通常は `docker compose down -v` を避け、ローカル DB を保全してください。ホストを再構築するときは同じ NAS 共有を指定し、`TM_XATTR=tdb` と空の metadata ボリュームで起動します。NAS 側のファイル ID が変わると属性を参照できない場合があります。DB とバックアップ本体は同一時点のスナップショットではありません。NAS 自体の障害にも備えて別途保全してください。

**`TM_XATTR=tdb` では CIFS の `noserverino` を避けてください。** HDL2-AAX4 と SMB 3.1.1 を使った隔離試験では、再マウント後にテストファイルの inode が変わり、Mac から拡張属性を読み出せなくなりました。ローカル DB を保持した場合も、NAS から DB を復元した場合も同じ結果でした。テスト用ディスクイメージ内のデータはハッシュが一致しました。DB の復元後は、既知のファイルの属性も確認してください。

テストは `docker compose build timemachine` の後、`sh tests/metadata-cycle.sh` で実行できます。独立した一時ボリュームを使い、定期保存・終了時保存・世代数・最新世代の破損時の復元を確認します。

### Bonjour の自動検出

`docker compose up` で Samba と Bonjour が起動します。Bonjour コンテナは NAS の認証情報や Docker ソケットを使いません。Samba のヘルスチェックが更新するファイルを読み、`_smb._tcp` と `_adisk._tcp` を通知します。更新が約 30 秒止まると通知を解除します。

- **Linux の Docker Engine** では `LISTEN_IP` にホストの固定 LAN IPv4 を指定します。Bonjour コンテナは host ネットワークでそのアドレスを使います。同一 LAN で mDNS（UDP 5353）と SMB（TCP 445）を許可してください。`127.0.0.1` はループバック限定で、`0.0.0.0` は通知に使えません。
- **Mac の Docker Desktop** では Linux VM 内のネットワークと Mac の LAN は別です。VM 内のループバック通知は Mac に届かず、Mac の LAN IP を VM に割り当てられない場合もあります。自動検出を使うには LAN に直接接続した Linux ホストでの実行を推奨します。Docker Desktop では下記の Finder での接続を利用できます。
- `docker compose logs bonjour` で登録状況を、Mac の `dns-sd -B _adisk._tcp local` で受信状況を確認します（終了は Ctrl+C）。コンテナ内で登録済みでも、LAN から検出できるとは限りません。

### 起動と接続

```sh
docker compose up -d --build --wait --wait-timeout 90
docker compose ps
```

1. Mac の「システム設定」→「一般」→「Time Machine」→「バックアップディスクを追加」で `Time Machine (IPアドレス)` の共有 `TimeMachine` を選びます。
2. 表示されない場合は Finder で ⌘K を押し、`smb://127.0.0.1:1445/TimeMachine` に接続してから再度ディスクを追加します。LAN 公開時はホストの LAN アドレスと SMB_PORT を使います。NAS に直接接続した共有と混同しないよう、サーバー名も確認します。
3. 認証を求められたら、`.env` の `TM_USER` と `TM_PASSWORD` を入力します。暗号化を有効にする場合は復元用パスワードを別途保管してください。
4. 「今すぐバックアップを作成」を実行し、完了後にテストファイルを復元して内容を確認します。SMB の再共有では NAS ごとにロックや同期書き込みの挙動が異なるため、検証中は既存のバックアップを保持してください。

### 運用

- 起動できない場合は `docker compose logs --tail 50 timemachine` を確認します。マウント失敗は Docker 側のエラーも確認してください。起動時の書き込みテスト（native では拡張属性も確認）に失敗した場合は Samba を開始しません。起動後のヘルスチェックは Samba の応答のみを確認します。
- バックアップが終了し、Mac で共有を取り出してから `docker compose down` で停止します。ホストのスリープ中は利用できません。
- NAS 接続設定の変更時は `docker compose down` で停止し、既存の CIFS マウント定義（通常は `timemachinedocker_nas_noserverino`）だけを削除してから、`.env` を更新して再起動します。`metadata` は削除しないでください。

参考資料は [Docker の CIFS ボリューム](https://docs.docker.com/engine/storage/volumes/#create-cifssamba-volumes)、[Samba vfs_fruit](https://www.samba.org/samba/docs/current/man-html/vfs_fruit.8.html)、[Apple の Time Machine 対応ディスク](https://support.apple.com/ja-jp/102423) です。

### トラブルシューティング

#### NAS と Docker で日本語の名前が違う、既存のバックアップが見つからない

NAS に直接接続したときと Docker 経由で接続したときで、日本語の「の」が `?` になったり文字化けしたりすると、Time Machine が既存のイメージを見つけられずに新しいバックアップを作ることがあります。CIFS マウントに `iocharset=utf8` を指定して解消しました。既存の Docker ボリュームには設定変更が自動で反映されません。

1. `tmutil stopbackup` で停止し、`tmutil status` で `Running = 0` を確認します。使用中のイメージと共有を取り出し、`docker compose down` で停止します。
2. `docker volume inspect --format '{{.Options.type}}' timemachinedocker_nas_noserverino` で対象が `cifs` であることを確認します。プロジェクト名、SMB バージョン指定、拡張属性モードに応じてボリューム名を読み替えます。マウント定義だけを `docker volume rm timemachinedocker_nas_noserverino` で削除し、`metadata` は保持します。
3. `docker compose up -d --build --wait` で再作成します。複数のイメージがある場合は名前だけで判断せず、更新日時、MachineID、スナップショット履歴を照合します。未完了のイメージを退避する場合は、使用中でないことを確認してください。NAS 直下の `.tm-paused/` は Mac 向けの共有から除外されます。退避したデータも NAS の容量を消費します。
4. 再開後は `hdiutil info` と `tmutil status` で実際の接続先を確認します。既存のイメージが見えても、復元を確認するまでは過去のデータを削除しないでください。

#### ビルド成功後に Samba が unhealthy になり、Bonjour も起動しない

`docker compose logs --tail 50 timemachine` で最初のエラーを確認します。検証環境では NAS へのファイル作成は成功し、拡張属性の書き込みで `setfattr: Operation not supported` が発生しました。Bonjour は Samba の正常起動を待つため、両方が止まって見えます。

初回バックアップ前に `.env` で `TM_XATTR=tdb` を指定し、`docker compose up -d --build --wait` を実行しました。コンテナを再作成してもファイルと拡張属性を読み戻せることを確認しました。[拡張属性の保存先](#拡張属性の保存先)も参照してください。

#### 利用可能な Time Machine バックアップ先がない

1. `docker compose ps` で Samba が `healthy` か確認します。Docker Desktop ではコンテナ内の Bonjour 登録が成功しても Mac の一覧に表示されない場合があります。
2. 検証環境では同じ Mac の `127.0.0.1:445` に TCP 接続できても SMB マウントが失敗しました。`.env` の `SMB_PORT=1445` を反映し、Finder の ⌘K で `smb://127.0.0.1:1445/TimeMachine` に接続するとマウントできました。
3. `mount | grep smbfs` で接続先に `127.0.0.1:1445` があるか確認します。NAS に直接接続した共有も同名に見えることがあります。「バックアップディスクを追加」で Docker 側の共有を選びます。

#### Finder では接続できるのに Time Machine で認証エラー 80 が出る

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

#### 停止時にボリュームも削除してよいか

通常は `docker compose down` を使います。`-v` を付けると NAS 上のバックアップ本体は残りますが、Docker 内の拡張属性 DB は削除されます。復元できるのは NAS に保存済みの世代までです。終了時の保存が失敗する可能性もあるため、トラブル対応で安易に `-v` を付けないでください。

### ライセンス

本リポジトリの自作コードとドキュメントは [MIT License](LICENSE) で公開しています。Debian、Ubuntu、Samba、その他の依存ソフトウェアには、それぞれのライセンスが適用されます。

---

## English

[日本語に戻る](#日本語) · [Setup](#setup) · [Start and connect](#start-and-connect) · [Troubleshooting](#troubleshooting) · [License](#license)

TimemachineDocker lets a Mac use an SMB share on an external NAS as a Time Machine destination. Docker Compose runs Samba on Debian 13 (Trixie) and a separate Ubuntu container for Bonjour discovery.

Mac → SMB → Samba in Docker (share name `TimeMachine`) → SMB → NAS

Docker's local volume driver mounts the NAS share over CIFS. Samba uses `vfs_fruit` to advertise Time Machine support. The containers run without privileged mode, and Bonjour (mDNS) requires no extra background service on the host.

> **Testing status** — On an Apple silicon Mac with Docker Desktop, we verified writes to the NAS, backup and recovery of the extended attribute database, and the start of the first Time Machine copy. We have yet to verify a complete initial backup and a file restore through Time Machine. Keep your existing backups until you have tested a restore.

### Setup

- Create a dedicated SMB share on the NAS. Give the NAS account read/write access to that share only. Set any storage quota on the NAS. Never open the same backup through multiple connections at once.
- The NAS connection defaults to SMB 3.0. If it lacks extended attribute support, use `TM_XATTR=tdb` as described below. Docker Engine needs CIFS support, and the Docker host must be able to reach TCP port 445 on the NAS.
- Check that the published host port (TCP 1445 in the example) is free. macOS File Sharing may already be using the port you choose. Limit network access to a trusted LAN.

Run this once from the project directory.

```sh
(umask 077 && cp -n .env.example .env)
```

Edit `.env` to match your network.

| Variable | Value |
| --- | --- |
| LISTEN_IP | Use 127.0.0.1 for access from the same Mac only. For other Macs, use the Docker host's LAN IPv4 address. |
| SMB_PORT | Use 1445 on the Mac running Docker Desktop. A LAN server typically uses 445. |
| NAS_IP | IPv4 address of the NAS |
| NAS_SHARE | SMB share name on the NAS, such as MacBackups |
| NAS_SMB_VERSION | Defaults to 3.0 when unset. Set to 3.1.1 if supported by the NAS. |
| NAS_USER / NAS_PASSWORD | Credentials Docker uses to mount the NAS share |
| TM_USER / TM_PASSWORD | Credentials the Mac uses to connect to Samba |

Avoid commas in NAS credentials because commas separate CIFS mount options. Enclose passwords in single quotes as shown in `.env.example`.

**Protect your credentials.** Docker administrators can read the NAS password in plain text in the volume configuration. Redact it before sharing mount errors or output from `docker compose config`. Compose passes `TM_PASSWORD` only to the Samba container as a secret. The local `.env` file contains plain text. Restrict it to its owner. Git and the Docker build context exclude it.

### Mac login

```dotenv
TM_USER=tmbackup
TM_PASSWORD='replace-with-your-own-password'
```

Start `TM_USER` with a lowercase ASCII letter or underscore. Use up to 32 characters from lowercase ASCII letters, digits, hyphens and underscores. Avoid existing system usernames. Set `TM_PASSWORD` to a nonempty, single-line password. Keep it separate from the NAS password and the Time Machine encryption password.

Before changing credentials, let the backup finish and eject the share on the Mac. Apply the changes with `docker compose up -d --build --force-recreate`. If macOS keeps using old credentials, update the saved Keychain entry too.

### NAS file identifiers (inodes)

Docker mounts the NAS before the container starts, so `compose.yaml` sets the CIFS options. With `TM_XATTR=native` (default) or `disabled`, Compose selects `noserverino` automatically and Linux assigns inode numbers. With `tdb`, it keeps NAS inode numbers to preserve extended attribute mappings. You can remove the old `NAS_NOSERVERINO` setting.

On an HDL2-AAX4, access errors (err 13) caused macOS to disconnect an existing sparsebundle. After enabling `noserverino` with `NAS_SMB_VERSION=3.1.1` and `TM_XATTR=disabled` unchanged, an incremental backup and cleanup of interrupted backups completed successfully.

### Switching the NAS SMB version

Wait until the backup has stopped and the Mac has detached the disk image. Run `docker compose down`, add `NAS_SMB_VERSION=3.1.1` to `.env`, then run `docker compose up -d`. To switch back, follow the same steps and remove that line.

Docker retains mount options, so an explicit version selects a separate mount definition. Both point to the same NAS share and use the same extended attribute database. Switching back does not undo writes to the NAS. Avoid `down -v`.

### Choosing NAS_SHARE

For the Finder URL `smb://192.168.1.20/MacBackups`, set `NAS_IP=192.168.1.20` and `NAS_SHARE=MacBackups`. Look for an SMB-enabled shared folder in the NAS administration interface. Omit the URL prefix, leading slash and any subfolder. Samba always exposes the share to the Mac as `TimeMachine`. If the NAS already offers a Time Machine destination directly, dedicate a separate share to Docker to avoid conflicts.

### Extended attributes

With the default `TM_XATTR=native`, the NAS stores extended attributes directly. If startup fails with `setfattr: ... Operation not supported`, set `TM_XATTR=tdb` before the first backup. [Samba xattr_tdb](https://www.samba.org/samba/docs/current/man-html/vfs_xattr_tdb.8.html) stores attributes in `xattr.tdb` on Docker's `metadata` volume. The backup files stay on the NAS.

#### Experimental mode for existing images

`TM_XATTR=disabled` reproduces the Raspberry Pi share settings. Startup still checks basic reads and writes. It skips the extended attribute probe and disables Samba EA support, DOS attribute storage and archive bit mapping. Named streams may still require extended attributes through `catia fruit streams_xattr`. In an isolated test we could reopen an existing sparsebundle and verify its data, but creating one directly on the share failed with error 512.

Wait for the backup to finish and the image to detach, then run `docker compose stop`. Edit `.env` and run `docker compose up -d --build --wait`. The local database and NAS copies remain in place, unused and unchanged. Switching back to `tdb` cannot recover attributes from this period. Run `sh tests/disabled.sh` to test this mode.

#### Automatic database backup and recovery (tdb only)

- The container saves database copies in `.tm-metadata/` at the root of the NAS share. Samba blocks access to this directory from the Mac. Restrict direct access separately on the NAS.
- At startup, the local database takes precedence. If it is missing, the container checks NAS copies from newest to oldest, verifies the SHA-256 checksum and checks that TDB can read the file. It restores the first valid copy before starting Samba. Startup stops if the local database is unreadable or every saved copy is corrupt. On a first run with no database or copies, Samba creates the database when needed.
- Once the database exists, the container saves it at startup, periodically and on clean shutdown. Set the interval in seconds with `TM_BACKUP_INTERVAL=3600` in `.env`. It keeps the last three copies. While Samba runs, `tdbbackup` makes a local copy. The container writes it to the NAS under a temporary name, verifies the checksum, then renames it.
- For a clean shutdown, wait for the Mac to finish backing up, then run `docker compose stop` or `docker compose down`. The container saves a final copy after Samba stops. A forced shutdown, power loss, NAS failure or a copy that exceeds the two-minute shutdown grace period can prevent this. If a scheduled copy fails, Samba keeps running and the container retries at the next interval. Look for `backed up` or `Metadata backup failed` in `docker compose logs timemachine`.
- Avoid `docker compose down -v` to preserve the local database. To recover on a rebuilt host, point to the same NAS share, set `TM_XATTR=tdb` and start with an empty `metadata` volume. If the NAS changes file IDs, attributes may become inaccessible. The database copy and the Time Machine files may reflect different points in time. Keep an independent backup in case the NAS fails.

**Avoid the CIFS option `noserverino` with `TM_XATTR=tdb`.** In an isolated test on an HDL2-AAX4 over SMB 3.1.1, remounting changed the test file's inode and the Mac could no longer read its extended attribute. This happened both when retaining the local database and when restoring it from the NAS. The data inside the test disk image still matched its original checksum. After restoring the database, verify attributes on a known file as well.

Run `docker compose build timemachine` followed by `sh tests/metadata-cycle.sh` to test scheduled copies, shutdown copies, retention and recovery from a corrupt latest copy. The test uses an isolated temporary volume.

### Bonjour discovery

`docker compose up` starts Samba and Bonjour. The Bonjour container reads a file updated by the Samba health check and advertises `_smb._tcp` and `_adisk._tcp`. It withdraws the advertisements after about 30 seconds without an update. It needs neither NAS credentials nor the Docker socket.

- **Docker Engine on Linux** — Set `LISTEN_IP` to the host's static LAN IPv4 address. The Bonjour container uses this address in host network mode. Allow mDNS (UDP 5353) and SMB (normally TCP 445) on the same LAN. `127.0.0.1` limits discovery to loopback. You cannot advertise on `0.0.0.0`.
- **Docker Desktop on Mac** — The Linux VM has its own network. Announcements on its loopback interface do not reach macOS, and the VM may be unable to bind to the Mac's LAN address. For automatic discovery, use a Linux host connected directly to the LAN. On Docker Desktop, use Finder as described below.
- Check registration with `docker compose logs bonjour`. On the Mac, run `dns-sd -B _adisk._tcp local` to check what actually arrives. Press Ctrl+C to stop. Successful registration inside the container does not guarantee LAN visibility.

### Start and connect

```sh
docker compose up -d --build --wait --wait-timeout 90
docker compose ps
```

1. On the Mac, open **System Settings → General → Time Machine → Add Backup Disk**. Select the `TimeMachine` share on `Time Machine (IP address)`.
2. If it is missing, press ⌘K in Finder, connect to `smb://127.0.0.1:1445/TimeMachine`, then reopen Add Backup Disk. For LAN access, use the Docker host's LAN address and `SMB_PORT`. Check the server name to distinguish it from a direct NAS connection.
3. When prompted, enter `TM_USER` and `TM_PASSWORD` from `.env`. If you enable backup encryption, store the recovery password separately.
4. Choose **Back Up Now**. After it finishes, restore a test file and check its contents. File locking and synchronous writes vary across NAS implementations when sharing SMB storage through Samba. Keep your existing backups during testing.

### Operations

- For startup failures, check `docker compose logs --tail 50 timemachine` and Docker's mount errors. Samba starts only if the write test passes. Native mode also tests extended attributes. Once running, the health check only tests Samba's responsiveness.
- Wait for the backup to finish, eject the share on the Mac, then run `docker compose down`. The service is unavailable while the host sleeps.
- To change the NAS connection, run `docker compose down` and remove only the CIFS mount definition (usually `timemachinedocker_nas_noserverino`). Keep `metadata`. Update `.env` and start the services again.

See [Docker CIFS volumes](https://docs.docker.com/engine/storage/volumes/#create-cifssamba-volumes), [Samba vfs_fruit](https://www.samba.org/samba/docs/current/man-html/vfs_fruit.8.html) and [Apple's supported Time Machine disks](https://support.apple.com/en-us/102423).

### Troubleshooting

#### Japanese filenames look different and Time Machine cannot find an existing backup

Compare filenames when connected directly to the NAS and through Docker. If a character such as `の` appears as `?` or garbled text, Time Machine may create a new image because it cannot find the old one. Setting `iocharset=utf8` on the CIFS mount fixed this in our tests. Existing Docker volumes retain their original mount options.

1. Run `tmutil stopbackup` and confirm `Running = 0` in `tmutil status`. Eject the mounted backup image and share, then run `docker compose down`.
2. Run `docker volume inspect --format '{{.Options.type}}' timemachinedocker_nas_noserverino` and confirm it reports `cifs`. Use the actual volume name for your project, SMB version and attribute mode. Remove only the mount definition with `docker volume rm timemachinedocker_nas_noserverino`. **Keep the `metadata` volume.**
3. Recreate the services with `docker compose up -d --build --wait`. If multiple images exist, compare modification times, MachineID and snapshot history before choosing one. Make sure an incomplete image is no longer in use before moving it aside. Samba excludes `.tm-paused/` at the root of the NAS share from the Mac's view. Files there still consume NAS space.
4. After resuming, check the actual destination with `hdiutil info` and `tmutil status`. Keep older data until you have verified a restore, even if the image is visible again.

#### The build succeeds but Samba is unhealthy and Bonjour does not start

Look for the first error in `docker compose logs --tail 50 timemachine`. In our tests, the NAS allowed file creation but rejected extended attributes with `setfattr: Operation not supported`. Bonjour waits for a healthy Samba service, so both services appeared to be down.

Before the first backup, we set `TM_XATTR=tdb` in `.env` and ran `docker compose up -d --build --wait`. We verified that files and extended attributes remained readable after recreating the container. See [Extended attributes](#extended-attributes).

#### No Time Machine destinations are available

1. Run `docker compose ps` and check that Samba is `healthy`. On Docker Desktop, Bonjour may register inside the container without appearing on the Mac.
2. In our tests, TCP connections to `127.0.0.1:445` succeeded on the host Mac but the SMB mount failed. We set `SMB_PORT=1445` in `.env`, recreated the service, pressed ⌘K in Finder and mounted `smb://127.0.0.1:1445/TimeMachine`.
3. Run `mount | grep smbfs` and look for `127.0.0.1:1445`. The direct NAS share may have the same name. In **Add Backup Disk**, choose the Docker share.

#### Finder connects but Time Machine reports authentication error 80

Compare the destination in `tmutil destinationinfo` with the port saved in the System keychain. In our tests, reselecting the destination did not resolve the error. Samba logged a failed login under another account. The macOS logs showed `Unable to find matching items -25300` and `BACKUP_FAILED_AUTHENTICATION_ERROR (29)`.

These commands inspect the entry without displaying the password. Redact usernames and hostnames before sharing the output.

```sh
tmutil destinationinfo
security find-internet-password -s 127.0.0.1 -a tmbackup -p /TimeMachine \
  /Library/Keychains/System.keychain | grep -E '"(acct|path|port|srvr)"'
```

Our destination was `smb://tmbackup@127.0.0.1:1445/TimeMachine`, but the System keychain stored `port` as `0x00000000` (unspecified). Changing only the port to `1445` (`0x000005A5`) restored authentication. The phase in `tmutil status` advanced from `MountingDiskImage` to `Copying`. Skip this change if authentication works or the ports already match.

**The [repair tool](tools/tm-port.c) is specific to this example.** Review the source before running it with administrator privileges. It changes the port to 1445 only if exactly one SMB entry in the System keychain matches server `127.0.0.1`, account `tmbackup`, path `/TimeMachine` and port 0. It leaves the password and access permissions unchanged. Do not use it with other settings.

```sh
cc -Wno-deprecated-declarations -framework Security tools/tm-port.c -o ./tm-port
./tm-port                     # Inspect the matching entry only
sudo ./tm-port --apply        # Only if the port needs correcting
tmutil startbackup
tmutil status
```

#### Should I remove volumes when stopping the services?

Normally, use `docker compose down`. Adding `-v` leaves the backup files on the NAS but removes the local extended attribute database. Recovery is limited to copies already saved on the NAS. The final copy can fail during shutdown, so avoid using `-v` as a routine troubleshooting step.

### License

The original code and documentation in this repository are available under the [MIT License](LICENSE). Debian, Ubuntu, Samba and other dependencies retain their respective licenses.
