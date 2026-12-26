import struct
import tempfile
import unittest
from pathlib import Path

from boot_assets import cbfs_entries, check_efi, stage, verify


def efi_image():
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 0x40)
    data[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<H", data, 0x44, 0x8664)
    struct.pack_into("<H", data, 0x54, 0xf0)
    struct.pack_into("<H", data, 0x58, 0x20b)
    struct.pack_into("<H", data, 0x58 + 68, 10)
    return bytes(data)


def rom_image(vbios):
    data = bytearray(b"\xff" * 4096)
    header = 128
    struct.pack_into(">8I", data, header, 0x4f524243, 0, len(data), 0, 64, 256, 0, 0)
    struct.pack_into("<I", data, len(data) - 4, 0x100000000 - len(data) + header)
    pos = 256
    for name, kind, payload in (
        ("vgabios.bin", 0x50, vbios), ("fallback/payload", 0x20, b"payload")
    ):
        start = 24 + len(name) + 1
        data[pos:pos + 8] = b"LARCHIVE"
        struct.pack_into(">4I", data, pos + 8, len(payload), kind, 0, start)
        data[pos + 24:pos + start] = name.encode() + b"\0"
        data[pos + start:pos + start + len(payload)] = payload
        pos = (pos + start + len(payload) + 63) & ~63
    return bytes(data)


class BootAssetsTests(unittest.TestCase):
    def test_efi_validation(self):
        check_efi(efi_image())
        with self.assertRaises(ValueError):
            check_efi(b"bad")
        wrong_machine = bytearray(efi_image())
        struct.pack_into("<H", wrong_machine, 0x44, 0x14c)
        with self.assertRaises(ValueError):
            check_efi(wrong_machine)

    def test_staging_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            efi = root / "input.efi"
            efi.write_bytes(efi_image())
            output = root / "staged"
            relative = stage(efi, output, "removable")
            self.assertEqual(relative, Path("EFI/BOOT/BOOTX64.EFI"))
            self.assertEqual((output / relative).read_bytes(), efi_image())
            self.assertNotIn(b"vgabios", (output / relative.parent / "csmwrap.ini").read_bytes())
            cbfs = root / "cbfs"
            named = stage(efi, cbfs, "named", "cbfs")
            self.assertIn(b"cbfs:vgabios.bin", (cbfs / named.parent / "csmwrap.ini").read_bytes())
            with self.assertRaises(ValueError):
                stage(efi, output, "named")

    def test_rom_verification(self):
        vbios = b"\x55\xaa" + b"test"
        data = rom_image(vbios)
        self.assertIn("fallback/payload", cbfs_entries(data))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image, expected = root / "rom", root / "vga"
            image.write_bytes(data)
            expected.write_bytes(vbios)
            self.assertEqual(verify(image, expected)[0], 2)
            expected.write_bytes(b"\x55\xaawrong")
            with self.assertRaises(ValueError):
                verify(image, expected)
        with self.assertRaises(ValueError):
            cbfs_entries(b"bad")


if __name__ == "__main__":
    unittest.main()
