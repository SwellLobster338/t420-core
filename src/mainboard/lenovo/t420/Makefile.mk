## SPDX-License-Identifier: GPL-2.0-only

bootblock-y += gpio.c
romstage-y += gpio.c

ramstage-$(CONFIG_MAINBOARD_USE_LIBGFXINIT) += gma-mainboard.ads
bootblock-y += early_init.c
romstage-y += early_init.c

# Identify this board to the boot-time firmware updater.
cbfs-files-y += t420-update-id
t420-update-id-file := $(top)/src/mainboard/lenovo/t420/t420-update-id.txt
t420-update-id-type := raw
t420-update-id-compression := none
