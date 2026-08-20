"""Answering 'lockhunter.local' on the local network.

The phone has to reach the desktop, and asking a person to read an IP address
off one screen and type it into another is where most of them give up. So the
app answers multicast DNS for one name itself rather than depending on Bonjour
or Avahi being installed.

This is a deliberately minimal responder: it decodes a query, and if the name
is ours it builds one A record. It advertises nothing, browses nothing, and
falls silent the moment anything is wrong - the app is perfectly usable by IP,
so a failure here is a convenience lost, never a feature broken.

socket/struct/threading are imported inside the functions that use them, which
is how this code was written in the monolith and how the estate slices it.
"""


def _dns_encode_name(name):
    out = b""
    for part in str(name).rstrip(".").split("."):
        b = part.encode("utf-8")[:63]
        out += bytes([len(b)]) + b
    return out + b"\x00"

def _dns_decode_name(data, offset):
    labels = []
    while offset < len(data):
        ln = data[offset]
        if ln == 0:
            offset += 1
            break
        if ln & 0xC0 == 0xC0:          # compression pointer — stop (we don't follow)
            offset += 2
            break
        offset += 1
        labels.append(data[offset:offset + ln].decode("utf-8", "replace"))
        offset += ln
    return ".".join(labels), offset

def _mdns_build_response(name, ip, ttl=120):
    import struct
    header = struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0)   # QR=1, AA=1, ancount=1
    ans = _dns_encode_name(name)
    ans += struct.pack(">HHIH", 1, 0x8001, ttl, 4)           # A, IN|cache-flush, ttl, rdlen=4
    ans += bytes(int(x) & 0xFF for x in str(ip).split("."))
    return header + ans

def _mdns_query_names(data):
    """List of (qname_lower, qtype) asked in a packet — [] if it's a response
    or malformed."""
    import struct
    if len(data) < 12:
        return []
    tid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", data[:12])
    if flags & 0x8000:                 # QR=1 -> a response, ignore
        return []
    out, off = [], 12
    for _ in range(qd):
        nm, off = _dns_decode_name(data, off)
        if off + 4 > len(data):
            break
        qtype, qclass = struct.unpack(">HH", data[off:off + 4])
        off += 4
        out.append((nm.lower(), qtype))
    return out

class _MDNSResponder:
    GROUP = "224.0.0.251"
    PORT = 5353

    def __init__(self, name, ip):
        n = str(name).lower().rstrip(".")
        self.name = n if n.endswith(".local") else n + ".local"
        self.ip = ip
        self._sock = None
        self._stop = False

    def start(self):
        import socket
        import struct
        import threading
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            for opt in ("SO_REUSEADDR", "SO_REUSEPORT"):
                try:
                    s.setsockopt(socket.SOL_SOCKET, getattr(socket, opt), 1)
                except Exception:
                    pass
            s.bind(("", self.PORT))
            mreq = struct.pack("4s4s", socket.inet_aton(self.GROUP),
                               socket.inet_aton("0.0.0.0"))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            self._sock = s
        except Exception:
            self._sock = None
            return False
        threading.Thread(target=self._loop, daemon=True).start()
        return True

    def _loop(self):
        resp = _mdns_build_response(self.name, self.ip)
        while not self._stop and self._sock is not None:
            try:
                data, addr = self._sock.recvfrom(9000)
            except Exception:
                break
            try:
                for qname, qtype in _mdns_query_names(data):
                    if qname == self.name and qtype in (1, 255):   # A or ANY
                        self._sock.sendto(resp, (self.GROUP, self.PORT))
                        break
            except Exception:
                pass

    def stop(self):
        self._stop = True
        s = self._sock
        self._sock = None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
