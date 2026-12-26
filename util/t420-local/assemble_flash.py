#!/usr/bin/env python3
"""Replace only the 3 MiB BIOS region in an 8 MiB T420 flash backup."""
import argparse
import hashlib
from pathlib import Path
import struct

SIZE = 0x800000
BIOS_START = 0x500000
BIOS_END = 0x800000


def descriptor_region(image, index):
    if len(image) != SIZE or struct.unpack_from("<I", image, 0x10)[0] != 0x0ff0a55a:
        raise ValueError("Expected an 8 MiB Intel flash descriptor image")
    fmap0 = struct.unpack_from("<I", image, 0x14)[0]
    table = ((fmap0 >> 16) & 0xff) * 16
    if table + 20 > 0x1000 or index not in range(5):
        raise ValueError("Invalid descriptor region table")
    reg = struct.unpack_from("<I", image, table + index * 4)[0]
    return (reg & 0x7fff) << 12, (((reg >> 16) & 0x7fff) + 1) << 12


def assemble(stock, built):
    if descriptor_region(stock, 1) != (BIOS_START, BIOS_END):
        raise ValueError("Backup BIOS region does not match the T420 layout")
    if len(built) == SIZE:
        bios = built[BIOS_START:BIOS_END]
    elif len(built) == BIOS_END - BIOS_START:
        bios = built
    else:
        raise ValueError("Expected an 8 MiB coreboot image or 3 MiB BIOS region")
    if bios[0x90000:0x90008] != b"__FMAP__" or b"LARCHIVE" not in bios:
        raise ValueError("Expected T420 FMAP and CBFS in the new BIOS region")
    if bios[-16:] == b"\xff" * 16:
        raise ValueError("Missing reset vector")
    return stock[:BIOS_START] + bios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--built", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = assemble(args.backup.read_bytes(), args.built.read_bytes())
        with args.output.open("xb") as f:
            f.write(result)
        print("SHA256", hashlib.sha256(result).hexdigest())
    except (ValueError, OSError, struct.error) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()