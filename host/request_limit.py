"""Bounded, in-memory request limits for the browser entry points."""
import ipaddress
import math
import time


class RequestLimit:
    def __init__(self, seconds, per_network, total):
        self.seconds = seconds
        self.per_network = per_network
        self.total = total
        self.end = 0
        self.count = 0
        self.networks = {}

    def retry_after(self, address):
        now = time.monotonic()
        if now >= self.end:
            self.end = now + self.seconds
            self.count = 0
            self.networks.clear()

        if self.count >= self.total:
            return max(1, math.ceil(self.end - now))

        try:
            ip = ipaddress.ip_address(address)
            if ip.version == 6 and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            key = ipaddress.ip_network((ip, 64), strict=False) if ip.version == 6 else ip
        except ValueError:
            key = None

        used = self.networks.get(key, 0)
        if used >= self.per_network:
            return max(1, math.ceil(self.end - now))

        self.networks[key] = used + 1
        self.count += 1
        return 0
