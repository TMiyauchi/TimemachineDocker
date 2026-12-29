#!/bin/sh
set -eu
mountpoint -q /backups || { echo 'Missing backup mount' >&2; exit 1; }
# Keep UID 10001 and the tmbackup group fixed for NAS permissions.
case "$TM_USER" in
    ''|[0-9-]*|*[!a-z0-9_-]*) echo 'Invalid TM_USER' >&2; exit 1 ;;
esac
[ "${#TM_USER}" -le 32 ] || { echo 'TM_USER too long' >&2; exit 1; }
current=$(id -nu 10001)
if [ "$current" != "$TM_USER" ]; then
    usermod -l "$TM_USER" "$current"
fi
case "${TM_XATTR:-native}" in
    native) : > /etc/samba/tm-metadata.conf ;;
    disabled)
        cat > /etc/samba/tm-metadata.conf <<'EOF'
    vfs objects = catia fruit streams_xattr
    fruit:posix_rename = yes
    ea support = no
    store dos attributes = no
    map archive = no
EOF
        ;;
    tdb)
        mountpoint -q /var/lib/tm-metadata || { echo 'Missing metadata volume' >&2; exit 1; }
        # Keep file IDs independent of the CIFS device number after remounts.
        cat > /etc/samba/tm-metadata.conf <<'EOF'
    vfs objects = fruit streams_xattr xattr_tdb fileid
    fileid:algorithm = fsname
    fileid:mntdir allow = /backups
    xattr_tdb:file = /var/lib/tm-metadata/xattr.tdb
EOF
        ;;
    *) echo 'TM_XATTR must be native, tdb or disabled' >&2; exit 1 ;;
esac
runuser -u "$TM_USER" -- sh -eu -c '
    probe=$(mktemp /backups/.tm-check.XXXXXXXX)
    trap '\''rm -f "$probe"'\'' EXIT
    printf ok > "$probe"
    test "$(cat "$probe")" = ok
    [ "${TM_XATTR:-native}" = native ] || exit 0
    setfattr -n user.tmcheck -v ok "$probe"
    test "$(getfattr --only-values -n user.tmcheck "$probe" 2>/dev/null)" = ok
' || { echo 'NAS probe failed. Check write access and TM_XATTR.' >&2; exit 1; }
password=$(cat /run/secrets/tm_password)
[ -n "$password" ] || { echo 'Empty Time Machine password' >&2; exit 1; }
printf '%s\n%s\n' "$password" "$password" | smbpasswd -s -a "$TM_USER"
unset password
if [ "${TM_XATTR:-native}" = tdb ]; then
    exec python3 -u /usr/local/bin/metadata.py
fi
exec smbd --foreground --no-process-group --debug-stdout
