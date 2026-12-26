#!/usr/bin/env python3
"""Set T420 software mute mode after EDK2 console initialization."""
import argparse
from pathlib import Path

CODE = r"""
// T420 UEFI software mute mode.
#include <Library/IoLib.h>
#include <Library/TimerLib.h>
#include <Guid/EventGroup.h>

STATIC EFI_EVENT mT420MuteEvent;
STATIC EFI_EVENT mT420LegacyEvent;
STATIC EFI_EVENT mT420ExitEvent;


STATIC
BOOLEAN
T420WaitEc (IN UINT8 Mask, IN UINT8 Value)
{
  UINTN Index;
  for (Index = 0; Index < 2000; Index++) {
    if ((IoRead8 (0x66) & Mask) == Value) {
      return TRUE;
    }
    MicroSecondDelay (10);
  }
  return FALSE;
}

STATIC
BOOLEAN
T420ReadEc (IN UINT8 Address, OUT UINT8 *Data)
{
  if (!T420WaitEc (0x02, 0) || ((IoRead8 (0x66) & 0x01) != 0)) {
    return FALSE;
  }
  IoWrite8 (0x66, 0x80);
  if (!T420WaitEc (0x02, 0)) {
    return FALSE;
  }
  IoWrite8 (0x62, Address);
  if (!T420WaitEc (0x01, 0x01)) {
    return FALSE;
  }
  *Data = IoRead8 (0x62);
  return TRUE;
}

STATIC
BOOLEAN
T420WriteEc (IN UINT8 Address, IN UINT8 Data)
{
  if (!T420WaitEc (0x02, 0) || ((IoRead8 (0x66) & 0x01) != 0)) {
    return FALSE;
  }
  IoWrite8 (0x66, 0x81);
  if (!T420WaitEc (0x02, 0)) {
    return FALSE;
  }
  IoWrite8 (0x62, Address);
  if (!T420WaitEc (0x02, 0)) {
    return FALSE;
  }
  IoWrite8 (0x62, Data);
  return T420WaitEc (0x02, 0);
}

// EC updates preserve unrelated bits and verify the resulting field.
STATIC
BOOLEAN
T420UpdateField (IN UINT8 Address, IN UINT8 Mask, IN UINT8 Value)
{
  UINT8 Data;
  UINT8 Check;
  if (!T420ReadEc (Address, &Data)) {
    return FALSE;
  }
  if ((Data & Mask) == Value) {
    return TRUE;
  }
  if (!T420WriteEc (Address, (Data & (UINT8)~Mask) | Value) ||
      !T420ReadEc (Address, &Check))
  {
    return FALSE;
  }
  return (Check & Mask) == Value;
}

// Keep hardware mute disabled through OS handoff. The OS may subsequently
// manage the codec and the EC mode through its ACPI driver.
STATIC
BOOLEAN
T420EnsureSoftwareMute (VOID)
{
  if (!T420UpdateField (0x03, 0x60, 0x40)) {
    return FALSE;
  }
  return T420UpdateField (0x30, 0x40, 0);
}

STATIC
VOID
EFIAPI
T420ExitMute (IN EFI_EVENT Event, IN VOID *Context)
{
  // ExitBootServices notification must not call boot services.
  T420EnsureSoftwareMute ();
}

STATIC
VOID
EFIAPI
T420BootMute (IN EFI_EVENT Event, IN VOID *Context)
{
  EFI_TPL OldTpl;
  OldTpl = gBS->RaiseTPL (TPL_NOTIFY);
  T420EnsureSoftwareMute ();
  gBS->RestoreTPL (OldTpl);
}

STATIC
VOID
T420StartMute (VOID)
{
  EFI_STATUS Status;
  EFI_TPL OldTpl;
  BOOLEAN Ok;
  Status = EfiCreateEventReadyToBootEx (TPL_CALLBACK, T420BootMute, NULL, &mT420MuteEvent);
  if (EFI_ERROR (Status)) {
    Print (L"T420 mute: ReadyToBoot registration failed\n");
    return;
  }
  Status = EfiCreateEventLegacyBootEx (TPL_CALLBACK, T420BootMute, NULL, &mT420LegacyEvent);
  if (EFI_ERROR (Status)) {
    gBS->CloseEvent (mT420MuteEvent);
    Print (L"T420 mute: legacy event registration failed\n");
    return;
  }
  Status = gBS->CreateEventEx (
                  EVT_NOTIFY_SIGNAL, TPL_NOTIFY, T420ExitMute, NULL,
                  &gEfiEventExitBootServicesGuid, &mT420ExitEvent
                  );
  if (EFI_ERROR (Status)) {
    gBS->CloseEvent (mT420MuteEvent);
    gBS->CloseEvent (mT420LegacyEvent);
    Print (L"T420 mute: exit event registration failed\n");
    return;
  }
  OldTpl = gBS->RaiseTPL (TPL_NOTIFY);
  Ok = T420EnsureSoftwareMute ();
  gBS->RestoreTPL (OldTpl);
  Print (Ok ? L"T420 mute: software mode and hardware switch verified\n"
            : L"T420 mute: EC update failed\n");
}

"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edk2", type=Path)
    parser.add_argument("config", type=Path, help="coreboot .config")
    args = parser.parse_args()
    config = args.config.read_text()
    base = args.edk2 / "UefiPayloadPkg/Library/PlatformBootManagerLib"
    c, inf = base / "PlatformBootManager.c", base / "PlatformBootManagerLib.inf"
    source, metadata = c.read_text(), inf.read_text()
    markers = ("// T420 UEFI software mute mode.", "// T420 UEFI-only mute button mode.",
               "// T420 UEFI mute state preservation.")
    if "CONFIG_BOARD_LENOVO_T420=y" not in config.splitlines():
        old = next((m for m in markers if m in source), None)
        if old:
            start = source.index(old)
            function = source.index("T420StartMute (VOID)", start)
            end = source.index("\n}\n", function) + len("\n}\n")
            source = source[:start] + source[end:]
            source = source.replace("  T420StartMute ();\n\n", "")
            c.write_text(source)
        print("T420 mute omitted for non-T420 configuration")
        return
    marker = "// T420 UEFI software mute mode."
    if marker in source:
        print("T420 UEFI mute already installed")
        return
    old_marker = next((m for m in ("// T420 UEFI-only mute button mode.", "// T420 UEFI mute state preservation.") if m in source), None)
    if old_marker:
        start = source.index(old_marker)
        function = source.index("T420StartMute (VOID)", start)
        end = source.index("\n}\n", function) + len("\n}\n")
        source = source[:start] + CODE.strip() + "\n" + source[end:]
        c.write_text(source)
        print("Replaced previous T420 UEFI mute implementation")
        return
    include = '#include "PlatformBootManager.h"'
    anchor = "PlatformBootManagerAfterConsole ("
    if source.count(include) != 1 or source.count(anchor) != 1:
        raise SystemExit("Unexpected PlatformBootManager.c layout")
    start = source.index(anchor)
    body = source.index("{", start)
    # Insert after local declarations, before the first existing statement.
    statement = "  // Custom splash needs filesystems connected first."
    if source.count(statement) != 1 or source.index(statement) < body:
        raise SystemExit("Unexpected AfterConsole layout")
    source = source.replace(include, include + "\n" + CODE)
    source = source.replace(statement, "  T420StartMute ();\n\n" + statement)
    if "  IoLib\n" not in metadata:
        metadata = metadata.replace("[LibraryClasses]", "[LibraryClasses]\n  IoLib")
    if "  TimerLib\n" not in metadata:
        metadata = metadata.replace("[LibraryClasses]", "[LibraryClasses]\n  TimerLib")
    if "gEfiEventExitBootServicesGuid" not in metadata:
        metadata = metadata.replace("[Guids]", "[Guids]\n  gEfiEventExitBootServicesGuid")
    c.write_text(source)
    inf.write_text(metadata)
    print("T420 UEFI software mute installed")

if __name__ == "__main__":
    main()
