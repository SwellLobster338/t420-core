#!/usr/bin/env python3
"""Apply T420 focus styling to the pinned EDK2 tree."""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def replace(path, old, new):
    p = root / path
    data = p.read_bytes()
    old, new = old.encode(), new.encode()
    if data.count(new) == 1:
        return
    if data.count(old) == 1:
        p.write_bytes(data.replace(old, new))
    elif data.count(new) != 1:
        raise SystemExit(f"Unexpected source: {p}")

replace(
    "LvglPkg/Library/LvglLib/lvgl/src/display/lv_display.c",
    "lv_theme_default_init(disp, lv_palette_main(LV_PALETTE_BLUE), lv_palette_main(LV_PALETTE_RED),",
    "lv_theme_default_init(disp, lv_palette_main(LV_PALETTE_RED), lv_palette_main(LV_PALETTE_TEAL),",
)
replace(
    "LvglPkg/LvglDisplayEngineDxe/LvglFormRenderer.c",
    "lv_obj_set_style_border_width (Row, THEME_BORDER_FOCUS, LV_STATE_FOCUSED);",
    """lv_obj_set_style_border_width (Row, THEME_BORDER_FOCUS, LV_STATE_FOCUSED);
  lv_obj_set_style_border_color (Row, lv_color_hex (THEME_COLOR_ACCENT), LV_STATE_FOCUSED);
  lv_obj_set_style_outline_width (Row, 0, LV_STATE_FOCUS_KEY);""",
)
print("T420 focus styling applied")
