#!/usr/bin/env python3
"""Apply the T420 graphite/red palette to the pinned MrChromebox EDK2 tree.

Run before the EDK2 build: python3 thinkpad-uefi-theme.py /path/to/edk2
The operation is idempotent and checks all expected source values before writing.
"""
import argparse
from pathlib import Path
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("edk2", type=Path)
args = parser.parse_args()

header = args.edk2 / "LvglPkg/Include/LvglTheme.h"
dsc = args.edk2 / "UefiPayloadPkg/UefiPayloadPkg.dsc"
renderer = args.edk2 / "LvglPkg/LvglDisplayEngineDxe/LvglFormRenderer.c"
colors = {
    "THEME_COLOR_BG_SCREEN": ("0x0F141A", "0x141414"),
    "THEME_COLOR_BG_PANEL": ("0x182328", "0x202020"),
    "THEME_COLOR_BG_PANEL_ELEV": ("0x23304A", "0x303030"),
    "THEME_COLOR_BG_DIALOG": ("0x1B2A3A", "0x252525"),
    "THEME_COLOR_BG_SEPARATOR": ("0x2A3A52", "0x414141"),
    "THEME_COLOR_TEXT_PRIMARY": ("0xEAF2FF", "0xEAEAEA"),
    "THEME_COLOR_TEXT_SECONDARY": ("0x9FB0C8", "0xB5B5B5"),
    "THEME_COLOR_TEXT_DISABLED": ("0x6A7B92", "0x777777"),
    "THEME_COLOR_ROW_BG_HOVER": ("0x1E2A3C", "0x292929"),
    "THEME_COLOR_ACCENT": ("0x1A6FD8", "0xE53935"),
    "THEME_COLOR_ACCENT_HOVER": ("0x2A85F0", "0xFF665F"),
    "THEME_ACCENT_PALETTE": ("LV_PALETTE_BLUE", "LV_PALETTE_RED"),
    "THEME_COLOR_HEADER_BG_TOP": ("0x0B1218", "0x141414"),
    "THEME_COLOR_HEADER_BG_BOTTOM": ("0x16263F", "0x202020"),
    "THEME_COLOR_HEADER_DIM": ("0x9FB0C8", "0xB5B5B5"),
    "THEME_COLOR_SUBTITLE_BG": ("0x182328", "0x202020"),
    "THEME_COLOR_SUBTITLE_TEXT": ("0xEAF2FF", "0xEAEAEA"),
    "THEME_COLOR_FOOTER_BG": ("0x0B1218", "0x141414"),
    "THEME_COLOR_FOOTER_TEXT": ("0xEAF2FF", "0xEAEAEA"),
    "THEME_COLOR_FOOTER_DIM": ("0x6A7B92", "0x777777"),
    "THEME_COLOR_BACKDROP": ("0x05080B", "0x0B0B0B"),
}

original = header.read_bytes().decode("utf-8")
for name, (old, new) in colors.items():
    pattern = rf"(?m)^(#define[ \t]+{name}[ \t]+)({old}|{new})(?=[ \t]*\r?$)"
    original, count = re.subn(pattern, lambda m: m[1] + new, original)
    if count != 1:
        raise SystemExit(f"Unexpected definition: {name} ({count} matches)")
original = original.replace(
    "// NovaCore palette: near-black canvas, blue-tinted panels, accent blue.",
    "// ThinkPad palette: graphite surfaces and red selection accents.")

dsc_text = dsc.read_bytes().decode("utf-8")
old_title = 'PcdLvglAptioHeaderTitle|"Firmware Setup"'
new_title = 'PcdLvglAptioHeaderTitle|"EFI Setup"'
previous_title = 'PcdLvglAptioHeaderTitle|"ThinkPad T420 Setup"'
if dsc_text.count(old_title) + dsc_text.count(new_title) + dsc_text.count(previous_title) != 1:
    raise SystemExit("Unexpected LVGL header title definition")
dsc_text = dsc_text.replace(old_title, new_title).replace(previous_title, new_title)

# Use the exact accent color for subsection labels, matching focused rows.
renderer_text = renderer.read_bytes().decode("utf-8")
old_label = "lv_color_hex (THEME_COLOR_ACCENT_HOVER)"  # already used for headings
old_palette = "lv_palette_main (THEME_ACCENT_PALETTE)"
new_palette = "lv_color_hex (THEME_COLOR_ACCENT_HOVER)"
if renderer_text.count(old_palette) == 1:
    renderer_text = renderer_text.replace(old_palette, new_palette)
elif renderer_text.count(new_palette) < 1:
    raise SystemExit("Unexpected LVGL subsection color expression")

for path, text in ((header, original), (dsc, dsc_text), (renderer, renderer_text)):
    data = text.encode("utf-8")
    if path.read_bytes() != data:
        path.write_bytes(data)
print("ThinkPad graphite/red theme applied")
