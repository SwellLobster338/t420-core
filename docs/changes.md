# Changes from upstream coreboot

The starting point is coreboot [8f9087f8b8](https://review.coreboot.org/plugins/gitiles/coreboot/+/8f9087f8b85cdcbbe4ccb8ef02dddb0c0bc59210/). The T420 board port already exists upstream. This fork changes the configuration, payload and parts of the ThinkPad EC/ACPI implementation.

## Boot and setup

- Added a T420 UEFI configuration using EDK2 UefiPayload. The build pins the EDK2 revision.
- Added an embedded CSMWrap boot option, **Legacy Boot (SeaBIOS)**, alongside normal UEFI boot. CSMWrap is supplied separately at build time.
- Changed EFI Setup styling to graphite and red, set the project version to T420-1.0.0 and added the project boot splash.
- Changed boot hints to a small overlay and restore the pixels underneath when leaving the boot menu.
- Added **ThinkFlash**, a UEFI application with a file browser, confirmation, progress and verification. It checks the expected T420 BIOS region layout and writes only that region. It does not bypass flash locks or authenticate unsigned images. Use only a trusted image and keep a recovery programmer available.

## ThinkPad controls

- Extended HKEY event handling and mask checks for T420 hotkeys, including sleep, display switching and brightness events.
- Added T420 ThinkLight control methods and microphone mute capability reporting. Updated microphone LED handling for on, blink and off states.
- Changed speaker mute handling to use OS-controlled mute mode. The EC mute bit is preserved on warm reboot and the UEFI handoff code selects software mute mode. Windows audio and LED synchronization still depend on the driver.
- Changed battery reporting so an absent second battery is hidden. A connected second battery can still be reported.

## Build and diagnostics

- Added helpers for staging legacy boot files, checking ACPI methods and Ivy Bridge microcode, collecting Windows PM diagnostics and assembling a BIOS region into a backup of your own SPI chip.
- The i7-3632QM uses the existing Ivy Bridge support. The added checks cover its microcode signature; they do not establish thermal or power compatibility.

The build and automated ACPI checks were run during development. Physical hotkeys, suspend, charging, legacy video and ThinkFlash writes still need testing on the target machine.
