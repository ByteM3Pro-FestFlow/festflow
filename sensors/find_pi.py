#!/usr/bin/env python3
"""Găsește Pi-ul senzorului din rețeaua laptopului:  python3 sensors/find_pi.py

1. Întreabă rețeaua (mDNS) ce Raspberry Pi-uri se anunță, după adresa lor hardware.
2. După nume: bytem3pro.local (Pi-ul echipei), raspberrypi.local.
3. Pe o rețea mică, cum e hotspotul unui telefon, încearcă fiecare adresă pe portul
   aplicației (8080) și pe SSH (22). Pe o rețea mare, cum e Wi-Fi-ul unui hackathon,
   nu încearcă dispozitivele altora.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import socket
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

NAMES = ("bytem3pro.local", "raspberrypi.local")
SMALLEST_PREFIX = 26          # cel mult 64 de adrese: hotspot sau rețea de acasă mică
# Începutul adreselor hardware ale plăcilor Raspberry Pi.
PI_MACS = ("b8:27:eb", "dc:a6:32", "e4:5f:01", "d8:3a:dd", "28:cd:c1", "2c:cf:67")


def browse_pis(seconds: float = 4) -> list[str]:
    """Numele .local ale Raspberry Pi-urilor care se anunță prin mDNS (_workstation._tcp)."""
    names = set()
    for cmd in (["avahi-browse", "-tp", "_workstation._tcp"], ["dns-sd", "-B", "_workstation._tcp", "local."]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=seconds).stdout
        except subprocess.TimeoutExpired as e:          # dns-sd nu se oprește singur
            out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        except OSError:
            continue
        for m in re.finditer(r"([A-Za-z0-9-]+) \[([0-9a-f:]{17})\]", out):
            if m.group(2).startswith(PI_MACS):
                names.add(m.group(1) + ".local")
        if names:
            break
    return sorted(names)


def resolve(name: str) -> str | None:
    try:
        return socket.getaddrinfo(name, None, socket.AF_INET)[0][4][0]
    except OSError:
        return None


def open_port(ip: str, port: int, timeout=0.4) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def sensor_at(ip: str, port: int) -> dict | None:
    """Răspunde ca senzorul FestFlow? Întoarce /data sau None."""
    try:
        with urllib.request.urlopen(f"http://{ip}:{port}/data", timeout=1.5) as r:
            data = json.loads(r.read())
        return data if "cfg" in data and "radar" in data else None
    except (OSError, ValueError):
        return None


def local_network() -> ipaddress.IPv4Network | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))          # nu pleacă niciun pachet
            ip = s.getsockname()[0]
    except OSError:
        return None
    for cmd in (["ip", "-o", "-f", "inet", "addr", "show"], ["ifconfig"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        m = re.search(rf"inet {re.escape(ip)}/(\d+)", out)                    # Linux
        if m:
            return ipaddress.ip_network(f"{ip}/{m.group(1)}", strict=False)
        m = re.search(rf"inet {re.escape(ip)} netmask (0x[0-9a-f]+)", out)    # macOS
        if m:
            return ipaddress.ip_network(f"{ip}/{bin(int(m.group(1), 16)).count('1')}", strict=False)
    return None


def describe(ip: str, port: int, how: str) -> str:
    data = sensor_at(ip, port)
    ssh = open_port(ip, 22, timeout=2)       # Wi-Fi-ul aglomerat răspunde greu
    parts = [f"{ip}  ({how})"]
    if data:
        parts.append(f"senzorul FestFlow, mod {data['cfg']['mode']}, radar {'da' if data['radar']['ok'] else 'NU'}, "
                     f"laser {'da' if data['laser']['ok'] else 'NU'}")
    else:
        parts.append("aplicația nu răspunde pe portul %d" % port)
    parts.append(f"SSH: ssh <utilizator>@{ip}" if ssh else "SSH închis")
    return "  ·  ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="Find the FestFlow sensor Pi on this network")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--network", help="try every address of this network (at most /24), e.g. 172.20.10.0/28")
    args = ap.parse_args()

    found = {}
    for name in [*browse_pis(), *NAMES]:
        ip = resolve(name)
        if ip:
            found.setdefault(ip, name)

    net = local_network()
    if args.network:
        net = ipaddress.ip_network(args.network, strict=False)
        if net.prefixlen < 24:
            print("--network: at most a /24 (256 addresses)."); return 2
    if net is None:
        print("Laptopul nu e în nicio rețea.")
    elif net.prefixlen >= SMALLEST_PREFIX or args.network:
        hosts = [str(h) for h in net.hosts()] or [str(net.network_address)]
        with ThreadPoolExecutor(max_workers=32) as pool:
            hits = pool.map(lambda h: (h, open_port(h, args.port) or open_port(h, 22)), hosts)
            for host, hit in hits:
                if hit:
                    found.setdefault(host, f"găsit în rețeaua {net}")
    else:
        print(f"Rețea mare ({net}): nu încerc dispozitivele altora, caut doar după nume.")

    if not found:
        print("Nu am găsit Pi-ul. Verifică:")
        print(f"  - laptopul și Pi-ul sunt în aceeași rețea (laptopul: {net or 'nicio rețea'});")
        print("  - Wi-Fi-ul sălii poate izola dispozitivele: mută-le pe hotspotul telefonului (network.sh);")
        print("  - Pi-ul a pornit de cel puțin un minut.")
        return 1
    for ip, how in found.items():
        print(describe(ip, args.port, how))
    return 0


if __name__ == "__main__":
    sys.exit(main())
