#!/usr/bin/env python3
"""Stage CSMWrap on an ordinary directory and inspect a coreboot image."""

import argparse
import hashlib
import lzma
import os
from pathlib import Path
import shutil
import struct
import tempfile


def check_efi(data):
    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("Missing DOS header")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if pe < 64 or pe + 94 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("Invalid PE header")
    machine = struct.unpack_from("<H", data, pe + 4)[0]
    optional_size = struct.unpack_from("<H", data, pe + 20)[0]
    magic = struct.unpack_from("<H", data, pe + 24)[0]
    subsystem = struct.unpack_from("<H", data, pe + 24 + 68)[0]
    if (machine != 0x8664 or magic != 0x20b or optional_size < 70
            or pe + 24 + optional_size > len(data) or subsystem != 10):
        raise ValueError("Expected an x86-64 PE32+ EFI application")


def cbfs_entries(data):
    if len(data) < 64:
        raise ValueError("Image too small")
    ptr = struct.unpack_from("<I", data, len(data) - 4)[0]
    header = len(data) - (0x100000000 - ptr)
    if header < 0 or header + 32 > len(data) or data[header:header + 4] != b"ORBC":
        raise ValueError("No x86 CBFS master header at reset vector pointer")
    _, _, rom_size, _, align, offset, _, _ = struct.unpack_from(">8I", data, header)
    if not align or align & (align - 1) or rom_size < len(data):
        raise ValueError("Invalid CBFS geometry")
    pos = len(data) - rom_size + offset
    entries = {}
    while 0 <= pos <= len(data) - 24 and data[pos:pos + 8] == b"LARCHIVE":
        size, kind, attrs, start = struct.unpack_from(">4I", data, pos + 8)
        if start < 25 or pos + start + size > len(data):
            raise ValueError("Invalid CBFS file bounds")
        name_bytes = data[pos + 24:pos + start]
        if b"\0" not in name_bytes:
            raise ValueError("Unterminated CBFS filename")
        name = name_bytes.split(b"\0", 1)[0].decode("ascii")
        if name in entries:
            raise ValueError("Duplicate CBFS filename: " + name)
        entries[name] = (kind, attrs, data[pos + start:pos + start + size])
        pos = (pos + start + size + align - 1) & ~(align - 1)
    if not entries:
        raise ValueError("CBFS is empty or outside supplied image")
    return entries


def stage(efi, output, layout, video="auto"):
    if video not in ("auto", "cbfs"):
        raise ValueError("Unknown video mode")
    data = efi.read_bytes()
    check_efi(data)
    if output.exists():
        raise ValueError("Output already exists; choose a new directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".csmwrap-", dir=output.parent))
    try:
        relative = Path("EFI/BOOT/BOOTX64.EFI") if layout == "removable" else Path("EFI/CSMWrap/CSMWrapX64.efi")
        app = tmp / relative
        app.parent.mkdir(parents=True, exist_ok=True)
        app.write_bytes(data)
        config = b"serial = false\nverbose = false\niommu_disable = true\n"
        if video == "cbfs":
            config = b"vgabios = cbfs:vgabios.bin\n" + config
        (app.parent / "csmwrap.ini").write_bytes(config)
        os.rename(tmp, output)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return relative


def verify(image, vgabios):
    entries = cbfs_entries(image.read_bytes())
    if "fallback/payload" not in entries:
        raise ValueError("Missing fallback/payload")
    if "vgabios.bin" not in entries:
        raise ValueError("Missing vgabios.bin")
    kind, attrs, actual = entries["vgabios.bin"]
    if kind != 0x50 or attrs != 0:
        raise ValueError("vgabios.bin must be raw and uncompressed for CSMWrap")
    expected = vgabios.read_bytes()
    if not expected.startswith(b"\x55\xaa") or actual != expected:
        raise ValueError("VBIOS does not match the supplied ROM")
    return len(entries), hashlib.sha256(actual).hexdigest()


def verify_edk2(image, fd):
    """Compare a single-segment coreboot SELF payload with the EDK2 FD."""
    entries = cbfs_entries(image.read_bytes())
    if "fallback/payload" not in entries:
        raise ValueError("Missing fallback/payload")
    kind, _, payload = entries["fallback/payload"]
    if kind != 0x20 or len(payload) < 56:
        raise ValueError("Expected a coreboot SELF payload")
    code, compression, offset, _, size, mem_size = struct.unpack_from(">4sIIQII", payload)
    if (code != b"CODE" or payload[28:32] != b"ENTR" or offset < 56
            or offset + size > len(payload)):
        raise ValueError("Expected a single CODE segment and ENTR")
    expected = fd.read_bytes()
    if mem_size != len(expected):
        raise ValueError("EDK2 FD size differs from payload memory size")
    encoded = payload[offset:offset + size]
    if compression == 0:
        actual = encoded
    elif compression == 1:
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=128 * 1024 * 1024)
        actual = decoder.decompress(encoded, max_length=mem_size + 1)
        if not decoder.eof:
            raise ValueError("Incomplete or oversized LZMA payload")
    else:
        raise ValueError("Unsupported SELF compression")
    if actual != expected or actual[0x28:0x2c] != b"_FVH":
        raise ValueError("Payload does not match the supplied EDK2 firmware volume")
    return hashlib.sha256(actual).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("stage")
    s.add_argument("--efi", type=Path, required=True)
    s.add_argument("--output", type=Path, required=True)
    s.add_argument("--layout", choices=("named", "removable"), default="named")
    s.add_argument("--video", choices=("auto", "cbfs"), default="auto",
                   help="Use cbfs only with a compatible VBIOS")
    v = sub.add_parser("verify")
    v.add_argument("--image", type=Path, required=True)
    v.add_argument("--vgabios", type=Path, required=True)
    v.add_argument("--edk2-fd", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "stage":
            relative = stage(args.efi, args.output, args.layout, args.video)
            print("Staged:", args.output / relative)
        else:
            count, digest = verify(args.image, args.vgabios)
            print(f"CBFS entries: {count}; raw VBIOS SHA-256: {digest}")
            if args.edk2_fd:
                print("EDK2 FD SHA-256:", verify_edk2(args.image, args.edk2_fd))
    except (OSError, ValueError, UnicodeError, struct.error, lzma.LZMAError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
