"""Check both SeaweedFS container IPv4 addresses from a single-zone smoke client."""
import errno
import ipaddress
import socket
import sys


PORTS = {"S3": 8333, "master": 9333, "volume": 8080, "filer": 8888}


def check_ports(zone, own_ip, peer_ip):
    own = ipaddress.IPv4Address(own_ip)
    peer = ipaddress.IPv4Address(peer_ip)
    if own == peer:
        raise ValueError("expected distinct container IPs")
    for service, port in PORTS.items():
        with socket.create_connection((str(own), port), timeout=3):
            print(f"ok   {zone} -> {own}:{port} {service} connected", flush=True)
        try:
            with socket.create_connection((str(peer), port), timeout=3):
                raise RuntimeError(f"{zone} reached opposite {service} at {peer}:{port}")
        except socket.timeout:
            reason = "timeout"
        except OSError as exc:
            if exc.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH):
                raise
            reason = exc.strerror
        print(f"ok   {zone} -> {peer}:{port} {service} blocked ({reason})", flush=True)


if __name__ == "__main__":
    check_ports(*sys.argv[1:])
