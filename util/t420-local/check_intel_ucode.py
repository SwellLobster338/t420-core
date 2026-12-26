#!/usr/bin/env python3
"""Check uncompressed Intel microcode records in a firmware image.

This checks the primary signature and checksum. It does not prove that the
firmware will load the record or that the platform ID matches unless supplied.
"""
import argparse
import struct
from pathlib import Path

HEADER = struct.Struct("<12I")


def records(image, signature, platform_mask=None):
    """Yield (offset, revision, flags) for valid primary-signature records."""
    pos = 0
    while True:
        pos = image.find(b"\x01\x00\x00\x00", pos)
        if pos < 0:
            return
        offset = pos
        pos += 4 - (pos % 4) if pos % 4 else 4
        if offset % 4 or offset + HEADER.size > len(image):
            continue
        version, revision, date, sig, checksum, loader, flags, data_size, total_size, *_ = HEADER.unpack_from(image, offset)
        if version != 1 or loader != 1 or sig != signature:
            continue
        data_size = data_size or 2000
        total_size = total_size or 2048
        length = HEADER.size + data_size
        if length > total_size or length % 4 or total_size % 4 or offset + total_size > len(image):
            continue
        if sum(struct.unpack_from(f"<{length // 4}I", image, offset)) & 0xffffffff:
            continue
        if platform_mask is not None and not flags & platform_mask:
            continue
        yield offset, revision, flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--signature", type=lambda x: int(x, 0), default=0x306a9)
    parser.add_argument("--platform-mask", type=lambda x: int(x, 0),
                        help="CPU platform bit mask, e.g. 1 << platform_id")
    args = parser.parse_args()
    matches = list(records(args.rom.read_bytes(), args.signature, args.platform_mask))
    for offset, revision, flags in matches:
        print(f"offset={offset:#x} signature={args.signature:#x} revision={revision:#x} flags={flags:#x}")
    if not matches:
        print("No matching checksum-valid primary microcode record found.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
