# T420 Core

**Custom coreboot firmware for the Lenovo ThinkPad T420**

[English](README.md) · [Русский](README.ru.md)

![Project boot splash](docs/assets/boot-splash.png)

T420 Core brings a graphical UEFI setup and ThinkPad-oriented firmware changes to the T420. It is an independent coreboot-based project and is not affiliated with Lenovo.

## What is included

- EDK2 graphical **EFI Setup** with a graphite and red theme.
- **Legacy Boot (SeaBIOS)** through embedded CSMWrap, alongside normal UEFI boot.
- **ThinkFlash** firmware update interface in setup.
- T420-specific ACPI/HKEY changes for hotkeys, mute and microphone controls, and battery reporting.
- Ivy Bridge microcode checks for the i7-3632QM.
- A custom boot splash with space reserved for the Windows boot indicator.

![UEFI and legacy boot paths](docs/assets/boot-flow.svg)

[Changes from upstream coreboot](docs/changes.md)

## Project status

The firmware builds successfully and the ACPI methods pass the ACPICA checks. ThinkFlash remains an experimental updater.

## Build on Linux

Install the [coreboot build dependencies](https://doc.coreboot.org/tutorial/part1.html), including a coreboot cross-toolchain for x86, IASL, NASM, Python 3, Git, and the dependencies required by EDK2. Initialize the coreboot submodules at their pinned revisions.

```sh
git submodule update --init --recursive
cp configs/config.lenovo_t420_uefi .config
```

Provide the following files from sources you are authorized to use before building.

| File | Purpose |
| --- | --- |
| `site-local/t420/vgabios.bin` | Sandy Bridge VBIOS for legacy video |
| `payloads/external/edk2/CSMWrapX64.efi` | x64 CSMWrap EFI application embedded in EDK2 |

These binaries are not distributed with the project. Obtain a compatible VBIOS from your own device and build or obtain CSMWrap from its upstream project under its license.

```sh
make olddefconfig
make -j"$(nproc)"
```

The build produces `build/coreboot.rom`. The EDK2 build fetches its pinned dependencies; a working network connection and the required upstream toolchains are needed.

## Verification

```sh
python3 -m unittest discover -s util/t420-local -v
python3 util/t420-local/check_hkey_aml.py build/dsdt.aml
python3 util/t420-local/check_intel_ucode.py build/coreboot.rom --signature 0x306a9
```

The HKEY check requires ACPICA `acpiexec`.

## Flashing and recovery

**Do not write `build/coreboot.rom` directly to the whole SPI chip.** The build does not include the Intel flash descriptor. Save and verify multiple reads of your own SPI chip and have a working external programmer before attempting an update. Preserve the descriptor, ME and GbE regions from your own machine. Confirm the flash layout before writing any BIOS region.

`util/t420-local/assemble_flash.py` can construct a full image from your own verified backup and the build. Review its options and resulting layout before use. Never use another laptop's full SPI dump.

## Licensing

This project retains coreboot's upstream license notices. Consult `COPYING` and individual file headers for component licenses. Third-party firmware and trademarks remain the property of their respective owners.
