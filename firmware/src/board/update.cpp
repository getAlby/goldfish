// Firmware update from the microSD card (fw_update.h): copy FW_FILE into
// LittleFS, then hand that copy to the core's OTA bootloader, which writes it
// over this firmware on restart. The copy is read back against the card first,
// so a bad flash write or card read never gets flashed.
#include <Arduino.h>
#include <SdFat.h>
#include <LittleFS.h>
#include <PicoOTA.h>
#include <new>
#include "board_pins.h"
#include "../app/fw_update.h"

static const char *STAGED = "fw.bin";

// SdFat's SPI card and FAT volume, not the SD library: its card factory also
// links SdFat's SDIO driver, which needs the USB Serial this build doesn't have.
// All on the heap, only while updating (the camera is off then): static data
// would come out of the heap budget (heap_budget.h).
struct CardUpdate {
    SdSpiCard card;
    FatVolume vol;
    uint8_t chunk[1024];
    uint8_t back[1024];   // the staged copy, read back
};

static FwResult update(CardUpdate &u, void (*progress)(int percent));

FwResult platform_update_from_card(void (*progress)(int percent)) {
    CardUpdate *u = new (std::nothrow) CardUpdate;
    if (!u) return FW_WRITE_FAILED;
    FwResult r = update(*u, progress);
    u->card.end();
    delete u;
    return r;
}

static FwResult update(CardUpdate &u, void (*progress)(int percent)) {
    SdSpiCard &card = u.card;
    FatVolume &vol = u.vol;
    uint8_t *chunk = u.chunk;
    SPI1.setRX(PIN_SD_MISO);
    SPI1.setSCK(PIN_SD_SCK);
    SPI1.setTX(PIN_SD_MOSI);
    if (!card.begin(SdSpiConfig(PIN_SD_CS, DEDICATED_SPI, SD_SCK_MHZ(12), &SPI1)) || !vol.begin(&card)) {
        return FW_NO_CARD;
    }
    FatFile in;
    if (!in.open(&vol, FW_FILE, O_RDONLY)) return FW_NO_FILE;
    uint32_t n = in.fileSize();
    if (!LittleFS.begin()) { in.close(); return FW_WRITE_FAILED; }
    FSInfo fs;
    LittleFS.info(fs);
    if (n == 0 || n > fs.totalBytes - 8 * fs.blockSize) {
        in.close(); LittleFS.end();
        return FW_BAD_FILE;
    }
    File out = LittleFS.open(STAGED, "w");
    bool wrote = (bool)out;
    for (uint32_t done = 0; wrote && done < n;) {
        int k = in.read(chunk, sizeof(u.chunk));
        if (k <= 0) { wrote = false; break; }
        wrote = out.write(chunk, k) == (size_t)k;
        done += k;
        if (progress) progress((int)((uint64_t)done * 50 / n));
    }
    if (out) out.close();
    // Read back: the card again and the staged copy, byte for byte.
    if (wrote) {
        File back = LittleFS.open(STAGED, "r");
        wrote = back && back.size() == n && in.seekSet(0);
        for (uint32_t done = 0; wrote && done < n;) {
            int k = in.read(chunk, sizeof(u.chunk));
            wrote = k > 0 && back.read(u.back, k) == (size_t)k && memcmp(chunk, u.back, k) == 0;
            done += k > 0 ? k : 0;
            if (progress) progress(50 + (int)((uint64_t)done * 50 / n));
        }
        if (back) back.close();
    }
    in.close();
    if (!wrote) {
        LittleFS.remove(STAGED);
        LittleFS.end();
        return FW_WRITE_FAILED;
    }
    picoOTA.begin();
    bool staged = picoOTA.addFile(STAGED) && picoOTA.commit();
    LittleFS.end();
    if (!staged) return FW_WRITE_FAILED;
    rp2040.reboot();   // the OTA bootloader copies fw.bin in, then starts it
    return FW_WRITE_FAILED;
}
