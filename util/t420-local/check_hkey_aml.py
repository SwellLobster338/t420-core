#!/usr/bin/env python3
"""Exercise the compiled T420 HKEY methods using ACPICA acpiexec."""
import argparse
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("dsdt")
args = parser.parse_args()
path = r"\_SB.PCI0.LPCB.EC.HKEY"
operations = [
    "MHKC 1", "RHK 4", "MHKP", "MHKE 0", "RHK 4", "MHKP",
    "MHKE 1", "MHKM 7 0", "RHK 7", "MHKP",
    "MHKM 7 1", "MHKK 0x40", "MHKQ 0x1301", "MHKP",
    "MHKC 0", "MHKK 0x40", "MHKQ 0x1301", "MHKP",
]
commands = []
for operation in operations:
    method, *arguments = operation.split()
    commands.append(f"execute {path}.{method} {' '.join(arguments)}")
result = subprocess.run(["acpiexec", "-b", ";".join(commands), args.dsdt],
                        capture_output=True, text=True, check=True)
values = [int(x, 16) for x in re.findall(
    r"Evaluation of [^\n]*\.(?:MHKP|MHKK) returned object[^\n]*\n\s*\[Integer\] = ([0-9A-Fa-f]+)",
    result.stdout)]
if values != [0x1004, 0, 0, 0x40, 0x1301, 0, 0]:
    raise SystemExit(f"Unexpected HKEY results: {values}\n{result.stdout}\n{result.stderr}")
print("HKEY event, mask and vendor gate checks passed")