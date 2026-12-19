"""Watari discovery v1. Only the opt-in internal Linux bridge is eligible."""
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import struct
import threading
import time
from contextlib import contextmanager

PORT = 45871
INTERFACE = "wtmedia0"
MAX_PACKET = 512
ROLES = {"ringo", "misa", "eyes"}
SERVICE_ID = re.compile(r"[a-zA-Z][a-zA-Z0-9-]{0,62}")
NONCE = re.compile(r"[0-9a-f]{32}")
PROTO = "watari.discovery/1"
log = logging.getLogger(__name__)
_scan_lock = threading.Lock()


def enabled():
    return os.getenv("WATARI_DISCOVERY") == "1"


def local_network(interface=INTERFACE):
    # Linux ioctl avoids relying on eth0, default routes or DNS.
    import fcntl

    name = struct.pack("256s", interface.encode("ascii"))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        def field(code):
            return socket.inet_ntoa(fcntl.ioctl(udp, code, name)[20:24])
        address = ipaddress.IPv4Interface(f"{field(0x8915)}/{field(0x891b)}")
    if not any(address.network.subnet_of(ipaddress.IPv4Network(cidr))
               for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("discovery requires a private Docker subnet")
    if address.network.prefixlen > 30:
        raise ValueError("no broadcast domain")
    return address


def _socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, INTERFACE.encode() + b"\0")
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
        return sock
    except Exception:
        sock.close()
        raise


def _peer(ip, local):
    addr = ipaddress.IPv4Address(ip)
    return addr in local.network and addr not in (
        local.ip, local.network.network_address, local.network.broadcast_address)


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def _parse(data, kind, keys):
    if len(data) > MAX_PACKET:
        return None
    try:
        msg = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(msg, dict) or set(msg) != {"protocol", "kind", "nonce", *keys}:
        return None
    if not all(isinstance(v, str) for v in msg.values()):
        return None
    if msg["protocol"] != PROTO or msg["kind"] != kind or not NONCE.fullmatch(msg["nonce"]):
        return None
    return msg


def _valid(item):
    return (item["role"] in ROLES and SERVICE_ID.fullmatch(item["id"])
            and 0 < len(item["name"]) <= 48 and item["name"].isprintable()
            and re.fullmatch(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", item["version"])
            and re.fullmatch(r"[1-9][0-9]{0,3}", item["contract"])
            and item["status"] == "running")


def _reply(data, item):
    req = _parse(data, "query", {"target"})
    if req and req["target"] in ("all", item["role"]):
        return _encode({"protocol": PROTO, "kind": "offer", "nonce": req["nonce"], **item})


def _serve(sock, local, item, stop):
    # A single rate limit per process also bounds replies to spoofed source addresses.
    next_send = 0
    while not stop.is_set():
        try:
            data, (ip, port) = sock.recvfrom(MAX_PACKET + 1)
            if time.monotonic() < next_send or port < 1024 or not _peer(ip, local):
                continue
            payload = _reply(data, item)
            if payload:
                next_send = time.monotonic() + 0.1
                sock.sendto(payload, (ip, port))
        except socket.timeout:
            continue
        except OSError:
            stop.wait(0.25)


@contextmanager
def advertise(role, version, contract):
    if not enabled():
        yield
        return
    sid = os.getenv("DISCOVERY_ID", "")
    item = dict(role=role, id=sid, name=os.getenv("DISCOVERY_NAME") or sid,
                version=version, contract=contract, status="running")
    if not _valid(item):
        raise ValueError("invalid discovery identity")
    local = local_network()
    with _socket() as sock:
        sock.bind(("", PORT))
        sock.settimeout(0.2)
        stop = threading.Event()
        thread = threading.Thread(target=_serve, args=(sock, local, item, stop), daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=1)


def _offer(data, addr, local, nonce, target):
    ip, port = addr
    if port != PORT or not _peer(ip, local):
        return None
    msg = _parse(data, "offer", {"id", "role", "name", "version", "contract", "status"})
    if not msg or msg["nonce"] != nonce or not _valid(msg) or target not in ("all", msg["role"]):
        return None
    return {**{k: msg[k] for k in ("id", "role", "name", "version", "contract", "status")},
            "address": ip, "compatible": msg["contract"] == "1", "conflict": False}


def _collect(sock, local, target):
    nonce = secrets.token_hex(16)
    query = _encode(dict(protocol=PROTO, kind="query", target=target, nonce=nonce))
    found = {}
    for _ in range(2):
        sock.sendto(query, (str(local.network.broadcast_address), PORT))
        end = time.monotonic() + 0.45
        for _ in range(128):
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(MAX_PACKET + 1)
            except socket.timeout:
                break
            row = _offer(data, addr, local, nonce, target)
            if row:
                old = found.setdefault(row["id"].lower(), row)
                if old != row:
                    old.update(conflict=True, compatible=False)
    return sorted(found.values(), key=lambda r: (r["role"], r["id"]))


def discover(target):
    if target not in ("all", *ROLES):
        raise ValueError("unsupported role")
    if not enabled():
        return {"state": "disabled", "items": []}
    if not _scan_lock.acquire(blocking=False):
        return {"state": "busy", "items": []}
    try:
        local = local_network()
        with _socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind((str(local.ip), 0))
            return {"state": "ok", "items": _collect(sock, local, target)}
    except (OSError, ValueError, ImportError, AttributeError):
        log.warning("Discovery interface unavailable")
        return {"state": "unavailable", "items": []}
    finally:
        _scan_lock.release()
