#!/usr/bin/env python3
"""Read-only audit of a T420 coreboot checkout and optional .config."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    checks = [
        ("CPU family registration", "src/cpu/intel/model_206ax/model_206ax_init.c", ["0x306a0", "CPUID_ALL_STEPPINGS_MASK"]),
        ("Native Ivy RAM initialization", "src/northbridge/intel/sandybridge/raminit_native.c", ["IS_IVY_CPU"]),
        ("Ivy microcode inclusion", "src/cpu/intel/model_206ax/Makefile.mk", ["06-3a-*"]),
        ("Ivy graphics identification", "src/northbridge/intel/sandybridge/early_init.c", ["0x0166"]),
        ("T420 power policy", "src/mainboard/lenovo/t420/devicetree.cb", ['"pl1_mw" = "35000"', '"pl2_mw" = "43750"', '"pp0_current_limit" = "97"']),
        ("ACPI dynamic CPU tables", "src/cpu/intel/model_206ax/acpi.c", ["MSR_CORE_THREAD_COUNT", "MSR_PLATFORM_INFO", "MSR_PKG_POWER_SKU", "cpu_get_c_substate_support"]),
        ("Power limits applied", "src/northbridge/intel/sandybridge/northbridge.c", ["set_power_limits("]),
    ]
    failed = False
    for label, file, needles in checks:
        path = args.tree / file
        content = path.read_text(encoding="utf-8") if path.exists() else ""
        missing = [needle for needle in needles if needle not in content]
        print(f"{'REVIEW' if missing else 'OK'} {label}" + (f": missing {missing}" if missing else ""))
        failed |= bool(missing)
    if args.config:
        lines = set(args.config.read_text(encoding="utf-8-sig").splitlines())
        for option in ("CONFIG_BOARD_LENOVO_T420=y", "CONFIG_USE_NATIVE_RAMINIT=y",
                       "CONFIG_MAINBOARD_USE_LIBGFXINIT=y", "CONFIG_MAX_CPUS=8",
                       "CONFIG_USE_CPU_MICROCODE_CBFS_BINS=y"):
            good = option in lines
            print(f"{'OK' if good else 'REVIEW'} {option}")
            failed |= not good
    print("Source checks only. A changed upstream implementation may require manual review.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
