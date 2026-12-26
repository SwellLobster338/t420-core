#!/usr/bin/env python3
"""Embed a CSMWrap EFI application in the EDK2 DXE FV and register it.

Usage: edk2-embed-legacy.py EDK2_ROOT CSMWrapX64.efi
The embedded app uses its built-in defaults. An external csmwrap.ini is
not guaranteed to be found when loading from a firmware volume.
"""
import argparse
from pathlib import Path
import re
import shutil
import struct

GUID = "4A1328BB-9CE2-4F08-B1CA-4D2B0D85E7C3"
GUID_C = "{ 0x4a1328bb, 0x9ce2, 0x4f08, { 0xb1, 0xca, 0x4d, 0x2b, 0x0d, 0x85, 0xe7, 0xc3 } }"
DECL = f"\nSTATIC EFI_GUID mT420LegacyFileGuid = {GUID_C};\n"
CALL = '  PlatformRegisterFvBootOption (&mT420LegacyFileGuid, L"Legacy Boot (SeaBIOS)", LOAD_OPTION_ACTIVE);\n'
FDF = f"""FILE APPLICATION = {GUID} {{
  SECTION PE32 = UefiPayloadPkg/T420Legacy/CSMWrapX64.efi
  SECTION UI = "Legacy Boot (SeaBIOS)"
}}
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edk2", type=Path)
    parser.add_argument("efi", type=Path)
    args = parser.parse_args()
    data = args.efi.read_bytes()
    if len(data) < 64 or data[:2] != b"MZ":
        raise SystemExit("Expected a PE EFI application")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if (pe + 94 > len(data) or data[pe:pe+4] != b"PE\0\0"
            or struct.unpack_from("<H", data, pe+4)[0] != 0x8664
            or struct.unpack_from("<H", data, pe+24)[0] != 0x20b
            or struct.unpack_from("<H", data, pe+24+68)[0] != 10):
        raise SystemExit("Expected an x64 PE32+ EFI application")
    fdf = args.edk2 / "UefiPayloadPkg/UefiPayloadPkg.fdf"
    c = args.edk2 / "UefiPayloadPkg/Library/PlatformBootManagerLib/PlatformBootManager.c"
    ft, ct = fdf.read_text(), c.read_text()
    # Remove the previous optional ESP-based registration, if present.
    ct = re.sub(r"\n// Register CSMWrap on each connected filesystem where it was installed\.[\s\S]*?\n}\n", "\n", ct)
    ct = ct.replace("  T420RegisterCsmWrap ();\n", "")
    f_anchor = "INF UefiPayloadPkg/CfrSetupMenuDxe/CfrSetupMenuDxe.inf"
    c_anchor = '  PlatformRegisterFvBootOption (&gUefiShellFileGuid, L"UEFI Shell", LOAD_OPTION_ACTIVE);'
    include = "#include \"PlatformBootManager.h\""
    if ft.count(FDF) == 0:
        if GUID in ft or ft.count(f_anchor) != 1:
            raise SystemExit("Unexpected FDF layout or GUID collision")
        ft = ft.replace(f_anchor, FDF + "\n" + f_anchor)
    if DECL not in ct:
        if ct.count(include) != 1 or ct.count(c_anchor) != 1:
            raise SystemExit("Unexpected boot manager layout")
        ct = ct.replace(include, include + DECL)
        ct = ct.replace(c_anchor, c_anchor + "\n" + CALL.rstrip())
    dest = args.edk2 / "UefiPayloadPkg/T420Legacy/CSMWrapX64.efi"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    fdf.write_text(ft)
    c.write_text(ct)
    print("Embedded CSMWrap and registered Legacy Boot (SeaBIOS)")

if __name__ == "__main__":
    main()
