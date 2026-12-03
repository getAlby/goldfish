// Firmware update from the microSD card (fw_update.h): copy the firmware part
// of FW_FILE into LittleFS while checking its signature, then hand that copy
// to the core's OTA bootloader, which writes it over this firmware on restart.
// Only the copy that was checked is ever flashed, not the card's file.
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
        card.end();
        return FW_NO_CARD;
    }
    FatFile in;
    if (!in.open(&vol, FW_FILE, O_RDONLY)) { card.end(); return FW_NO_FILE; }
    uint32_t n = in.fileSize();
    if (!LittleFS.begin()) { in.close(); card.end(); return FW_WRITE_FAILED; }
    FSInfo fs;
    LittleFS.info(fs);
    if (n <= FW_SIG_LEN || n - FW_SIG_LEN > fs.totalBytes - 8 * fs.blockSize) {
        in.close(); card.end(); LittleFS.end();
        return FW_BAD_FILE;
    }
    uint32_t body = n - FW_SIG_LEN;
    File out = LittleFS.open(STAGED, "w");
    bool wrote = (bool)out;
    fw_verify_begin(n);
    for (uint32_t done = 0; wrote && done < n;) {
        int k = in.read(chunk, sizeof(u.chunk));
        if (k <= 0) { wrote = false; break; }
        fw_verify_add(chunk, k);
        if (done < body) {
            uint32_t w = body - done < (uint32_t)k ? body - done : (uint32_t)k;
            wrote = out.write(chunk, w) == w;
        }
        done += k;
        if (progress) progress((int)((uint64_t)done * 100 / n));
    }
    if (out) out.close();
    in.close();
    card.end();
    bool signed_ok = fw_verify_end(FW_SIGNING_KEY);
    if (!wrote || !signed_ok) {
        LittleFS.remove(STAGED);
        LittleFS.end();
        return wrote ? FW_BAD_SIG : FW_WRITE_FAILED;
    }
    picoOTA.begin();
    bool staged = picoOTA.addFile(STAGED) && picoOTA.commit();
    LittleFS.end();
    if (!staged) return FW_WRITE_FAILED;
    rp2040.reboot();   // the OTA bootloader copies fw.bin in, then starts it
    return FW_WRITE_FAILED;
}
