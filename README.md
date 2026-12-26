# T420 Core

**Custom coreboot firmware for the Lenovo ThinkPad T420**

[English](README.md) · [Русский](README.ru.md)

![Project boot splash](docs/assets/boot-splash.png)

![T420 Core project overview](docs/assets/overview.svg)

T420 Core brings a graphical UEFI setup and ThinkPad-oriented firmware changes to the T420. It is an independent coreboot-based project and is not affiliated with Lenovo.

## What is included

- EDK2 graphical **EFI Setup** with a graphite and red theme.
- **Legacy Boot (SeaBIOS)** through embedded CSMWrap, alongside normal UEFI boot.
- **ThinkFlash** firmware update interface in setup.
- T420-specific ACPI/HKEY changes for hotkeys, mute and microphone controls, and battery reporting.
- Ivy Bridge microcode checks for the i7-3632QM.
- A custom boot splash with space reserved for the Windows boot indicator.

![UEFI and legacy boot paths](docs/assets/boot-flow.svg)

## Project status

The firmware has been built and the ACPI methods were tested with ACPICA. Physical hotkeys, audio state, suspend, charging, legacy video and Windows driver behavior still depend on the machine and require hardware testing. The i7-3632QM needs particular attention to cooling and power limits. ThinkFlash and firmware recovery should be treated as experimental.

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

These binaries are not distributed with the project. Obtain a compatible VBIOS from your own device and build or obtain CSMWrap from its upstream project under its license. Legacy graphics compatibility on Ivy Bridge is unverified.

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

The HKEY check requires ACPICA `acpiexec`. Automated checks do not replace testing on a real laptop.

## Flashing and recovery

**Do not write `build/coreboot.rom` directly to the whole SPI chip.** The build does not include the Intel flash descriptor. Save and verify multiple reads of your own SPI chip and have a working external programmer before attempting an update. Preserve the descriptor, ME and GbE regions from your own machine. Confirm the flash layout before writing any BIOS region.

`util/t420-local/assemble_flash.py` can construct a full image from your own verified backup and the build. Review its options and resulting layout before use. Never use another laptop's full SPI dump.

## Licensing

This project retains coreboot's upstream license notices. Consult `COPYING` and individual file headers for component licenses. Third-party firmware and trademarks remain the property of their respective owners.
