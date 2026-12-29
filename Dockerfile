FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        samba samba-vfs-modules attr tdb-tools python3-tdb \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin tmbackup
COPY smb.conf /etc/samba/smb.conf
COPY --chmod=755 entrypoint.sh /usr/local/bin/
COPY metadata.py /usr/local/bin/
RUN command -v tdbbackup && testparm -s >/dev/null
EXPOSE 445/tcp
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
