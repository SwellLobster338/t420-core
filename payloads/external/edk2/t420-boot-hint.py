#!/usr/bin/env python3
"""Use a small, reversible graphics overlay for T420 boot hints."""
from pathlib import Path
import re
import sys

path = Path(sys.argv[1]) / "UefiPayloadPkg/Library/PlatformBootManagerLib/PlatformBootManager.c"
source = path.read_text()
if "T420DrawHint (" in source:
    sys.exit(0)

anchor = '#include <Protocol/FirmwareVolume2.h>'
assert source.count(anchor) == 1
source = source.replace(anchor, anchor + '\n#include <Protocol/GraphicsOutput.h>\n#include <Uefi/UefiInternalFormRepresentation.h>')
helper = """

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  *T420HintPixels;
STATIC EFI_GRAPHICS_OUTPUT_PROTOCOL   *T420HintGop;
STATIC UINTN                          T420HintX, T420HintY, T420HintWidth, T420HintHeight;

STATIC VOID
T420RestoreHint (
  VOID
  )
{
  if (T420HintPixels == NULL) {
    return;
  }

  T420HintGop->Blt (T420HintGop, T420HintPixels, EfiBltBufferToVideo,
                  0, 0, T420HintX, T420HintY, T420HintWidth, T420HintHeight,
                  T420HintWidth * sizeof (*T420HintPixels));
  FreePool (T420HintPixels);
  T420HintPixels = NULL;
}

STATIC VOID
T420DrawHint (
  IN CONST CHAR16  *Title
  )
{
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  White, Black;
  EFI_GRAPHICS_OUTPUT_PROTOCOL   *Gop;
  EFI_STATUS                     Status;
  UINTN                          Width, Height;

  T420RestoreHint ();
  Status = gBS->HandleProtocol (gST->ConsoleOutHandle,
                                &gEfiGraphicsOutputProtocolGuid, (VOID **)&Gop);
  if (EFI_ERROR (Status) || Gop->Mode == NULL || Gop->Mode->Info == NULL) {
    return;
  }

  Width = Gop->Mode->Info->HorizontalResolution;
  Height = Gop->Mode->Info->VerticalResolution;
  T420HintWidth = StrLen (Title) * EFI_GLYPH_WIDTH;
  T420HintHeight = EFI_GLYPH_HEIGHT;
  if (Width < T420HintWidth || Height * 48 / 50 <= T420HintHeight + 1) {
    return;
  }

  T420HintX = (Width - T420HintWidth) / 2;
  T420HintY = Height * 48 / 50 - T420HintHeight - 1;
  T420HintGop = Gop;
  T420HintPixels = AllocatePool (T420HintWidth * T420HintHeight * sizeof (*T420HintPixels));
  if (T420HintPixels == NULL) {
    return;
  }

  Status = Gop->Blt (Gop, T420HintPixels, EfiBltVideoToBltBuffer,
                     T420HintX, T420HintY, 0, 0, T420HintWidth, T420HintHeight,
                     T420HintWidth * sizeof (*T420HintPixels));
  if (EFI_ERROR (Status)) {
    FreePool (T420HintPixels);
    T420HintPixels = NULL;
    return;
  }

  SetMem (&Black, sizeof (Black), 0);
  SetMem (&White, sizeof (White), 0xFF);
  PrintXY (T420HintX, T420HintY, &White, &Black, L"%s", Title);
}
"""
source = source.replace(anchor + '\n#include <Protocol/GraphicsOutput.h>\n#include <Uefi/UefiInternalFormRepresentation.h>', anchor + '\n#include <Protocol/GraphicsOutput.h>\n#include <Uefi/UefiInternalFormRepresentation.h>' + helper)
pattern = r'BootLogoUpdateProgress\s*\(\s*White,\s*Black,\s*(L"[^"]+"),\s*White,\s*0,\s*0\s*\)'
source, count = re.subn(pattern, r'T420DrawHint (\1)', source)
assert count == 3, count
source = source.replace('BootLogoClearProgress ();', 'T420RestoreHint ();')
for line in (
    '  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Black;\n',
    '  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  White;\n',
    '  Black.Blue = Black.Green = Black.Red = Black.Reserved = 0;\n',
    '  White.Blue = White.Green = White.Red = White.Reserved = 0xFF;\n',
):
    source = source.replace(line, '')
path.write_text(source)
