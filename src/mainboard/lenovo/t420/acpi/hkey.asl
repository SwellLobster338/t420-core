/* SPDX-License-Identifier: GPL-2.0-only */

Scope (\_SB.PCI0.LPCB.EC)
{
	Method (_Q18, 0, NotSerialized)
	{
		^HKEY.RHK (0x09)
	}

	Field (ERAM, ByteAcc, NoLock, Preserve)
	{
		Offset (0xcc),
		PWMH, 8,
		PWML, 8
	}
}

Scope (\_SB.PCI0.LPCB.EC.HKEY)
{
	/* Vendor microphone mute capability, without codec-controlled LED. */
	Method (MMTG, 0, NotSerialized)
	{
		Return (0x0101)
	}

	/* T420 has the display-mounted ThinkLight. Match the vendor HKEY
	 * interface so hotkey software can read and set its state. */
	Method (KLCG, 1, NotSerialized)
	{
		Return (\_SB.PCI0.LPCB.EC.KBLT)
	}

	Method (KLCS, 1, NotSerialized)
	{
		If (MHKK (0x00020000))
		{
			MHKQ (0x1012)
		}

		If ((Arg0 & 0xFF) == Zero)
		{
			\UCMS (0x0D)
		}
		Else
		{
			\UCMS (0x0C)
		}
		Return (Zero)
	}
	/* Match the stock AUDC(0) result: bit 8 marks a valid state. */
	Method (GSMS, 1, NotSerialized)
	{
		Return (0x0100 | ALMT)
	}

	Name (DHKB, One)

	Method (MHKN, 0, NotSerialized)
	{
		Return (DHKN)
	}

	Method (MHKK, 1, NotSerialized)
	{
		/* Match the vendor HKEY mask query while hotkeys are enabled. */
		If (DHKC) {
			Return (DHKN & Arg0)
		}
		Return (Zero)
	}

	Method (MHKE, 1, Serialized)
	{
		DHKB = Arg0
		BTN = Zero
		BTAB = Zero
	}

	Method (MHKS, 0, NotSerialized)
	{
		Notify (\_SB.PCI0.LPCB.EC.SLPB, 0x80)
	}

	/*
	 * The stock BIOS obtains these capability masks from its private NVS.
	 * No Lenovo SMI power profiles or thermal overrides exist in coreboot.
	 * Report empty masks as the stock interface does when unavailable.
	 */
	Method (MHQC, 1, NotSerialized)
	{
		Return (Zero)
	}

	Method (MHQE, 0, NotSerialized)
	{
		Return (Zero)
	}

	Method (MHQI, 0, NotSerialized)
	{
		Return (Zero)
	}

	Method (MHQT, 1, NotSerialized)
	{
		Return (Zero)
	}

	Method (PWMC, 0, NotSerialized)
	{
		Return (One)
	}

	Method (PWMG, 0, Serialized)
	{
		Return ((PWMH << 8) | PWML)
	}
}
