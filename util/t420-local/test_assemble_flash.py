#!/usr/bin/env python3
import struct
import unittest
from assemble_flash import SIZE, BIOS_START, assemble, descriptor_region


class FlashTests(unittest.TestCase):
    def setUp(self):
        self.stock = bytearray(SIZE)
        struct.pack_into("<II", self.stock, 0x10, 0x0ff0a55a, 0x03040003)
        struct.pack_into("<I", self.stock, 0x44, 0x07ff0500)
        self.built = bytearray(SIZE)
        self.built[0x590000:0x590008] = b"__FMAP__"
        self.built[0x591000:0x591008] = b"LARCHIVE"
        self.built[-1] = 0x90

    def test_only_bios_replaced(self):
        self.stock[0x1000] = 0x55
        result = assemble(self.stock, self.built)
        self.assertEqual(len(result), SIZE)
        self.assertEqual(result[:BIOS_START], self.stock[:BIOS_START])
        self.assertEqual(result[BIOS_START:], self.built[BIOS_START:])
        self.assertEqual(result, assemble(self.stock, self.built[BIOS_START:]))

    def test_reject_invalid_backup(self):
        self.stock[0x10] = 0
        with self.assertRaises(ValueError):
            assemble(self.stock, self.built)

    def test_reject_wrong_layout(self):
        struct.pack_into("<I", self.stock, 0x44, 0x07ff0400)
        with self.assertRaises(ValueError):
            assemble(self.stock, self.built)

    def test_reject_empty_image(self):
        with self.assertRaises(ValueError):
            assemble(self.stock, bytes(SIZE))


if __name__ == "__main__":
    unittest.main()