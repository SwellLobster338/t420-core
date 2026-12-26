#!/usr/bin/env python3
"""Install the T420 EZ-Flash UEFI application and its Boot Manager entry."""
import argparse
from pathlib import Path
import shutil

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("edk2", type=Path)
parser.add_argument("source", type=Path)
args = parser.parse_args()
pkg = args.edk2 / "UefiPayloadPkg"
dsc = pkg / "UefiPayloadPkg.dsc"
fdf = pkg / "UefiPayloadPkg.fdf"
manager = pkg / "Library/PlatformBootManagerLib/PlatformBootManager.c"
inf = "UefiPayloadPkg/T420EzFlash/T420EzFlash.inf"
guid = "5BC7EC81-657A-4C6E-A03F-420000000001"
decl = "\nSTATIC EFI_GUID mT420EzFlashGuid = { 0x5bc7ec81, 0x657a, 0x4c6e, { 0xa0, 0x3f, 0x42, 0x00, 0x00, 0x00, 0x00, 0x01 } };\n"
call = '  PlatformRegisterFvBootOption (&mT420EzFlashGuid, L"ThinkFlash", LOAD_OPTION_ACTIVE);'
dt, ft, ct = dsc.read_text(), fdf.read_text(), manager.read_text()
if inf not in dt:
    anchor = "  MdeModulePkg/Application/UiApp/UiApp.inf {"
    if dt.count(anchor) != 1:
        raise SystemExit("Unexpected DSC layout")
    dt = dt.replace(anchor, "  " + inf + "\n" + anchor)
if inf not in ft:
    anchor = "INF UefiPayloadPkg/CfrSetupMenuDxe/CfrSetupMenuDxe.inf"
    if ft.count(anchor) != 1:
        raise SystemExit("Unexpected FDF layout")
    ft = ft.replace(anchor, "INF " + inf + "\n" + anchor)
if decl not in ct:
    inc = '#include "PlatformBootManager.h"'
    anchor = '  PlatformRegisterFvBootOption (&mT420LegacyFileGuid, L"Legacy Boot (SeaBIOS)", LOAD_OPTION_ACTIVE);'
    if ct.count(inc) != 1 or ct.count(anchor) != 1:
        raise SystemExit("Unexpected boot manager layout")
    ct = ct.replace(inc, inc + decl)
    ct = ct.replace(anchor, anchor + "\n" + call)
else:
    old_call = '  PlatformRegisterFvBootOption (&mT420EzFlashGuid, L"EZ-Flash", LOAD_OPTION_ACTIVE);'
    if old_call in ct:
        ct = ct.replace(old_call, call)
    elif call not in ct:
        raise SystemExit("Missing ThinkFlash boot option")
for name in ("T420EzFlash.inf", "T420EzFlash.c"):
    if not (args.source / name).is_file():
        raise SystemExit("Missing " + name)
dest = pkg / "T420EzFlash"
dest.mkdir(exist_ok=True)
for name in ("T420EzFlash.inf", "T420EzFlash.c"):
    shutil.copyfile(args.source / name, dest / name)
dsc.write_text(dt)
fdf.write_text(ft)
manager.write_text(ct)
print("Registered ThinkFlash")
