"""Anunță senzorul în rețeaua locală prin Bonjour, ca aplicația de iPhone să-l găsească singură.

Serviciul `_festflow-senzor._tcp`, cu adresa și id-ul senzorului în TXT:
    addr=192.168.83.246  port=8080  id=senzor-poarta-arena  host=bytem3pro.local  v=1
Aplicația citește adresa din TXT, deci nu depinde de numele .local al Pi-ului.
Dacă Pi-ul își schimbă adresa (altă rețea, hotspot), anunțul se refă singur.
"""
from __future__ import annotations

import socket
import threading

from drivers import log

SERVICE = "_festflow-senzor._tcp.local."
RECHECK_S = 20         # cât de des verificăm dacă s-a schimbat adresa Pi-ului


def txt(addr: str, port: int, sensor_id: str, host: str) -> dict:
    return {"addr": addr, "port": str(port), "id": sensor_id, "host": f"{host}.local", "v": "1"}


class Advertiser:
    """Un fir care ține anunțul: îl face, îl reface la o adresă nouă și îl retrage la oprire."""

    def __init__(self, port: int, sensor_id: str, address):
        self.port = port
        self.sensor_id = sensor_id
        self.address = address           # funcție: adresa IPv4 la care răspunde Pi-ul acum
        self.host = socket.gethostname().split(".")[0]
        self.stopped = threading.Event()
        self.thread: threading.Thread | None = None

    def _info(self, addr: str):
        from zeroconf import ServiceInfo
        name = f"FestFlow {self.sensor_id} ({self.host})"
        return ServiceInfo(
            SERVICE, f"{name}.{SERVICE}", addresses=[socket.inet_aton(addr)], port=self.port,
            properties=txt(addr, self.port, self.sensor_id, self.host),
            # Alt nume decât al Pi-ului: avahi îl anunță deja pe <host>.local.
            server=f"{self.host}-festflow.local.")

    def start(self) -> None:
        """Înregistrarea durează 1–2 s, deci se face în fundal; serverul pornește imediat."""
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Retrage anunțul, chiar dacă înregistrarea abia începuse."""
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=5)

    def _run(self) -> None:
        try:
            from zeroconf import IPVersion, Zeroconf
        except ImportError:
            log("No zeroconf package: the app will not find this unit by itself (pip install zeroconf).")
            return
        try:
            zc = Zeroconf(ip_version=IPVersion.V4Only)
        except Exception as e:                   # anunțul ajută, dar senzorul merge și fără el
            log(f"Could not announce the unit on the network: {e}")
            return
        info, addr = None, None
        try:
            while not self.stopped.is_set():
                now = self.address()
                if info is None or now != addr:
                    try:
                        if info is not None:
                            zc.unregister_service(info)
                            info = None
                        fresh = self._info(now)
                        zc.register_service(fresh, allow_name_change=True)
                        info, addr = fresh, now
                        log(f"Announced on the network as {info.name} ({addr}:{self.port})")
                    except Exception as e:
                        log(f"Could not announce the unit on the network: {e}")
                self.stopped.wait(RECHECK_S)
        finally:
            try:
                if info is not None:
                    zc.unregister_service(info)
                zc.close()
            except Exception:
                pass
