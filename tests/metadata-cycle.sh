#!/bin/sh
# Run after docker compose build timemachine. No NAS or production volumes.
set -eu
name=tm-db-test-$(openssl rand -hex 8)
img=local/timemachine:ubuntu24.04
pass=$(mktemp)
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$name"; rm -f "$pass"' EXIT
openssl rand -hex 16 > "$pass"
docker volume create "$name"
start(){
 docker run -d --network none --name "$name" --tmpfs /var/lib/tm-metadata -v "$name:/backups" -v "$pass:/run/secrets/tm_password:ro" -e TM_XATTR=tdb -e TM_USER=tmbackup -e TM_BACKUP_INTERVAL=2 --entrypoint sh "$img" -c 'chown 10001:10001 /backups; exec entrypoint.sh'
 sleep 2
 docker logs "$name"
 docker exec "$name" smbcontrol smbd ping
}
start
docker exec "$name" python3 -c 'import os,tdb;t=tdb.open("/var/lib/tm-metadata/xattr.tdb",0,0,os.O_CREAT|os.O_RDWR);t[b"test"]=b"hello";t.close()'
for attempt in $(seq 1 20); do
    count=$(docker logs "$name" | grep -c 'periodic: backed' || true)
    [ "$count" -ge 3 ] && break
    sleep 1
done
docker stop -t 10 "$name"
docker logs "$name"
docker logs "$name" | grep 'periodic: backed'
docker logs "$name" | grep 'shutdown: backed'
docker rm "$name"
docker run --rm -v "$name:/backups" --entrypoint sh "$img" -ec 'cd /backups/.tm-metadata; test "$(ls *.tdb | wc -l)" = 3; echo corrupt > "$(ls *.tdb | tail -1)"'
start
docker exec "$name" python3 -c 'import tdb;assert tdb.open("/var/lib/tm-metadata/xattr.tdb")[b"test"]==b"hello"'
docker logs "$name" | grep 'Checksum mismatch'
docker stop -t 10 "$name"
