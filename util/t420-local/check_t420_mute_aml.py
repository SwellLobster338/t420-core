#!/usr/bin/env python3
"""Verify T420's HKEY mute status contract against the stock SMM interface."""
import re
import subprocess
import sys

path = r"\_SB.PCI0.LPCB.EC.HKEY"
ops = ["SSMS 0", "GSMS 0", "SSMS 1", "GSMS 0", "SSMS 0", "GSMS 0"]
commands = ";".join("execute " + path + "." + op for op in ops)
result = subprocess.run(["acpiexec", "-b", commands, sys.argv[1]],
                        capture_output=True, text=True, check=True)
values = [int(x, 16) for x in re.findall(
    r"Evaluation of [^\n]*\.(?:SSMS|GSMS) returned object[^\n]*\n\s*\[Integer\] = ([0-9A-Fa-f]+)",
    result.stdout)]
if values != [0, 0x100, 0, 0x101, 0, 0x100]:
    raise SystemExit(f"Unexpected mute results {values}\n{result.stdout}\n{result.stderr}")
print("T420 SSMS/GSMS contract passed")
