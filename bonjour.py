"""Advertise only the address on which Compose publishes SMB."""
import os
import signal
import socket
import time
from ipaddress import IPv4Address
from pathlib import Path
from threading import Event

from zeroconf import IPVersion, ServiceInfo, Zeroconf

ip = IPv4Address(os.environ["LISTEN_IP"])
if ip.is_unspecified or ip.is_multicast:
    raise SystemExit("Set LISTEN_IP to a specific host IPv4 address")

stop = Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())


def ready():
    try:
        return time.time() - Path("/status/healthy").stat().st_mtime < 30
    except FileNotFoundError:
        return False


def service(kind, port, properties):
    protocol = f"_{kind}._tcp.local."
    return ServiceInfo(protocol, f"Time Machine ({ip}).{protocol}", port=port,
                       addresses=[ip.packed], properties=properties,
                       server=f"tm-{str(ip).replace('.', '-')}.local.")


def publish():
    # Never fall back to broadcasting loopback or private data on all interfaces.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind((str(ip), 0))
    mdns = Zeroconf(interfaces=[str(ip)], ip_version=IPVersion.V4Only)
    try:
        mdns.register_service(service("smb", int(os.environ.get("SMB_PORT", "445")), {}))
        mdns.register_service(service("adisk", 9, {
            "sys": "adVF=0x100", "dk0": "adVN=TimeMachine,adVF=0x82"
        }))
        print(f"Bonjour registered on {ip}")
        while ready() and not stop.wait(3):
            pass
    finally:
        mdns.unregister_all_services()
        mdns.close()
        print("Bonjour stopped")


while not stop.is_set():
    if ready():
        try:
            publish()
        except OSError as exc:
            print(f"Cannot advertise on {ip}: {exc}. Check host networking and LISTEN_IP.")
            stop.wait(30)
    else:
        stop.wait(3)
