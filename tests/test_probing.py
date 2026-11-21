import random
import socket
import struct
import unittest

from tests.helpers import ROOT  # noqa: F401
from tracelab import probing


class Checksum(unittest.TestCase):
    def test_requested_checksum_is_the_valid_checksum(self):
        rng = random.Random(1)
        for _ in range(2000):
            src = socket.inet_ntoa(rng.randbytes(4))
            dst = socket.inet_ntoa(rng.randbytes(4))
            sport, dport = rng.randrange(1, 65536), rng.randrange(1, 65536)
            tag = rng.randrange(1, 0xFFFF)
            seg = probing.udp_segment(src, dst, sport, dport, tag)
            self.assertEqual(struct.unpack("!HHHH", seg[:8]), (sport, dport, len(seg), tag))
            zeroed = seg[:6] + b"\0\0" + seg[8:]
            self.assertEqual(probing.udp_checksum(src, dst, zeroed), tag)

    def test_tag_range(self):
        for bad in (0, 0xFFFF):
            with self.assertRaises(ValueError):
                probing.udp_segment("1.1.1.1", "2.2.2.2", 1, 2, bad)


class IcmpParsing(unittest.TestCase):
    def reply(self, icmp_type, code, proto=17):
        seg = probing.udp_segment("10.0.1.1", "10.0.7.2", 33456, 33460, 77)
        inner = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 28, 0, 0, 1, proto, 0,
                            socket.inet_aton("10.0.1.1"), socket.inet_aton("10.0.7.2")) + seg[:8]
        outer = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 56, 0, 0, 64, 1, 0,
                            socket.inet_aton("10.0.2.2"), socket.inet_aton("10.0.1.1"))
        return outer + struct.pack("!BBHI", icmp_type, code, 0, 0) + inner

    def test_time_exceeded(self):
        self.assertEqual(probing.parse_icmp_reply(self.reply(11, 0)),
                         ("10.0.2.2", "time-exceeded", "10.0.7.2", 33456, 33460, 77))

    def test_port_unreachable(self):
        self.assertEqual(probing.parse_icmp_reply(self.reply(3, 3))[1], "dest-unreach")

    def test_ignores_other_traffic(self):
        self.assertIsNone(probing.parse_icmp_reply(self.reply(0, 0)))  # echo reply
        self.assertIsNone(probing.parse_icmp_reply(self.reply(11, 0, proto=6)))
        self.assertIsNone(probing.parse_icmp_reply(b"\x45" + bytes(10)))


class StoppingRule(unittest.TestCase):
    def test_matches_published_values_for_small_k(self):
        self.assertEqual([probing.stopping_point(k) for k in range(1, 7)], [6, 11, 16, 21, 27, 33])

    def test_stricter_bound_needs_more_probes(self):
        self.assertGreater(probing.stopping_point(2, 0.01), probing.stopping_point(2, 0.05))


if __name__ == "__main__":
    unittest.main()
