import struct
import unittest
from check_intel_ucode import records


def sample(sig=0x306a9, flags=0x12):
    header = [1, 0x20, 0, sig, 0, 1, flags, 0, 0, 0, 0, 0]
    header[4] = (-sum(header)) & 0xffffffff
    return struct.pack("<12I", *header) + bytes(2000)


class MicrocodeTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(list(records(b"xxxx" + sample(), 0x306a9)), [(4, 0x20, 0x12)])

    def test_corrupt(self):
        data = bytearray(sample())
        data[100] = 1
        self.assertEqual(list(records(data, 0x306a9)), [])

    def test_signature_and_platform(self):
        self.assertEqual(list(records(sample(), 0x206a7)), [])
        self.assertEqual(list(records(sample(), 0x306a9, 0x04)), [])
        self.assertEqual(len(list(records(sample(), 0x306a9, 0x02))), 1)

    def test_truncated(self):
        self.assertEqual(list(records(sample()[:-1], 0x306a9)), [])


if __name__ == "__main__":
    unittest.main()
