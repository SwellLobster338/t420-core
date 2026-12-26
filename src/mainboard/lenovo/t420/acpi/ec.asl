/* SPDX-License-Identifier: GPL-2.0-only */

#define EC_LENOVO_H8_EXTENDED_HKEY
#define H8_HIDE_ABSENT_SECOND_BATTERY
#define T420_VENDOR_MIC_HKEY
#define T420_SOFTWARE_MUTE
#include <ec/lenovo/h8/acpi/ec.asl>
#include "hkey.asl"
#include <ec/lenovo/h8/acpi/thinkpad_bat_thresholds_b0.asl>

/*
 * Let the OS choose software mute mode.  The vendor EC stores the mode
 * in register 0x03 bits 6:5.  Preserve the neighboring EC flags.
 */
Scope (\_SB.PCI0.LPCB.EC)
{
	Field (ERAM, ByteAcc, NoLock, Preserve)
	{
		Offset (0x03),
			, 5,
		HAUM, 2
	}

	Method (SAUM, 1, Serialized)
	{
		If (Arg0 <= 0x03)
		{
			HAUM = Arg0
		}
		Return (HAUM)
	}
}