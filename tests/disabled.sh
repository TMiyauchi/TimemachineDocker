#!/bin/sh
# No host mounts, production volumes, or network access.
set -eu
docker run --rm --network none --tmpfs /backups --tmpfs /run/secrets \
    --tmpfs /var/lib/tm-metadata -e TM_USER=tmbackup -e TM_XATTR=disabled \
    --entrypoint sh local/timemachine:trixie -ec '
    chown 10001:10001 /backups
    head -c 32 /dev/urandom | base64 > /run/secrets/tm_password
    echo preserved > /var/lib/tm-metadata/xattr.tdb
    # A native xattr probe would fail in this container.
    mv /usr/bin/setfattr /usr/bin/setfattr.unavailable
    entrypoint.sh &
    pid=$!
    for i in 1 2 3 4 5; do
        smbcontrol smbd ping >/dev/null 2>&1 && break
        sleep 1
    done
    smbcontrol smbd ping
    param() { testparm -s --section-name=TimeMachine --parameter-name="$1" 2>/dev/null; }
    test "$(param "vfs objects")" = "catia fruit streams_xattr"
    for key in "ea support" "store dos attributes" "map archive"; do
        test "$(param "$key")" = No
    done
    test "$(param "fruit:posix_rename")" = yes
    kill -TERM "$pid"
    wait "$pid" || test "$?" = 143
    test "$(cat /var/lib/tm-metadata/xattr.tdb)" = preserved
    test ! -e /backups/.tm-metadata
'
