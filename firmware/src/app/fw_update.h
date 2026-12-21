#pragma once
// Firmware updates from a microSD card, so the board never has to show up as
// a USB drive. The card holds FW_FILE: the board's firmware.bin, renamed. No
// signature check, as with the USB drive: whoever holds the board can install
// other firmware either way.
#define FW_FILE "goldfish.bin"

enum FwResult {
    FW_OK,            // checked and staged; the board restarts into it
    FW_NO_CARD,       // no card, or it can't be read
    FW_NO_FILE,       // no FW_FILE on the card
    FW_BAD_FILE,      // empty or too big to be firmware
    FW_WRITE_FAILED,  // the board couldn't store it
};

// One per target. Reads FW_FILE off the card, stores it, then hands it to the
// bootloader and restarts.
// Returns only when it didn't (never FW_OK on the board). progress: 0..100.
FwResult platform_update_from_card(void (*progress)(int percent));
