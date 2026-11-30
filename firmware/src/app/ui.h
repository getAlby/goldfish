#pragma once
#include <stdint.h>
// Shared UI and app logic. Runs on the board and in the desktop simulator;
// nothing in src/app may touch hardware directly.
//
// Flow (one seed in RAM):
//   Home -> Scan seed: written words (below; a SeedQR is read when seen) -> Wallet: the fingerprint, Scan QR, Wallet options
//   Wallet -> Scan QR: one scanner for a transaction or an address
//        transaction -> Review -> each output -> Swipe to sign -> Signed QR -> Wallet
//        address -> searching -> verified / not from this seed
//   Wallet -> Wallet options -> Connect wallet | Back up as QR | Passphrase | Child seed | Wipe
//   Passphrase (optional, BIP-39) -> keyboard -> Wallet with the passphrase's fingerprint
//   Connect wallet: the key's QR; tap it for fingerprint, path and the whole
//        key; "For a multisig wallet" switches to the BIP-48 key, RAM only
//   Wallet options -> Network (Mainnet / Testnet) for that key, RAM only
//   Multisig: show the wallet's descriptor QR to the scanner
//        -> Multisig wallet (M of N, key fingerprints, first address) -> Use wallet
//        -> back to the scanner, which now takes the wallet's transactions / addresses
//   Home -> Enter words (12, or 24 from the first word) -> one screen per word -> Wallet
//   Scan seed -> held still on written words (a photo of the backup, experimental)
//        -> (hold still: a second, sharper picture) -> Words found (the photo, each
//        word boxed) -> Read (or Retake: back to Scan seed) -> Reading words -> Check words (12 or 24, from how many were found): the
//        words in order, "?" where unread; tap one -> its picture -> Change /
//        Remove / Add a word before (keyboard, then back to the list) -> "Matches
//        my backup" once there are 12/24 words with a valid checksum -> Wallet
//   Home -> New seed (12 words) -> dice rolls | coin flips | draw words + coins for the last
//        -> (rolls or flips look made up? start over, or "I really rolled these")
//        -> offline warning -> write down the words -> Seed ready (not loaded) -> Home
//   Wallet options -> Back up as QR -> a QR card: whole SeedQR, each block,
//        optional card check
//   Home -> New seed -> Shamir shares (SLIP-39): needed and total (2 of 3 to start)
//        -> dice rolls | coin flips -> (made up?) -> keep them apart -> each share's
//        20 words, one share per screen -> Shares ready (fingerprint, not loaded) -> Home
//   Enter words -> "Shamir share" (20 words, or 33) -> one screen per word -> Share added
//        (k of t in) -> Type next share | Scan next share ... -> the t-th share combines them -> Wallet
//   Home -> Scan -> a share written by hand (its words read as SLIP-39's) -> Words found ->
//        Check words -> Matches my backup -> Share added -> Scan next share -> ...
//        (no Back up as QR: the shares are the backup)
//   Home -> tap the version -> Update firmware? -> Restart: the board's ROM
//        bootloader, a USB drive for firmware.uf2 (only with no seed loaded)
//   Wallet options -> Child seed (BIP-85): child number -> the New seed
//        flow from the warning on (words, Seed ready)

enum UiScreen {
    UI_HOME,
    UI_SCAN_SEED,        // written words once held still (a SeedQR works too)
    UI_WALLET,           // home once a seed is loaded: fingerprint, Scan QR, Wallet options
    UI_PASSPHRASE,       // BIP-39 passphrase keyboard, from Wallet options
    UI_WALLET_OPTIONS,
    UI_SCAN,             // a transaction to sign or an address to verify (or a descriptor)
    UI_EXPORT_XPUB,
    UI_NETWORK,          // network for Connect wallet's key, from Wallet options
    UI_WIPE_CONFIRM,
    UI_PSBT_ERROR,
    UI_PSBT_OVERVIEW,
    UI_PSBT_OUTPUT,      // one screen per output, see ui_output_index()
    UI_PSBT_SIGN,
    UI_PSBT_SIGNED,
    UI_VERIFY_RESULT,    // shows progress while searching, then the result
    UI_NEW_SEED,         // how to make a 12-word seed
    UI_ENTROPY_DICE,
    UI_ENTROPY_COINS,
    UI_ENTROPY_SUSPECT,  // all rolls/flips in and they look made up: start over, or use them anyway
    UI_ENTER_WORDS,      // one screen per word
    UI_BACKUP_WARNING,
    UI_BACKUP_WORDS,     // all the words on one scrolling list
    UI_BACKUP_QR,        // the whole SeedQR
    UI_BACKUP_BLOCK,     // one 5x5 block per screen
    UI_BACKUP_SCAN,      // scan the hand-made card; must hold the same seed
    UI_SEED_READY,       // end of New seed: fingerprint, nothing loaded
    UI_CHILD_INDEX,      // BIP-85 child seed: child number keypad, 12 words
    UI_MULTISIG,         // a scanned multisig descriptor, to check before it is used
    UI_PAGE_FOUND,       // the page's photo with the words found boxed: Read or Retake
    UI_PAGE_READING,     // progress while the page's words are read
    UI_PAGE_REVIEW,      // the words found, as one list to check against the backup
    UI_PAGE_WORD,        // one of them: its picture; change, remove, or add one before it
    UI_UPDATE,           // restart into the USB bootloader, from the version on Home
    UI_SHAMIR_SETUP,     // New seed -> Shamir shares: how many needed, how many in total
    UI_SHARE_ADDED,      // Enter words -> Shamir share: one share in, or why it wasn't taken
};

void ui_build();               // shows the home screen
// Restarts into the RP2350's USB bootloader; never returns. One per target.
void platform_reboot_to_bootloader();
// Backlight in percent (100 = full). One per target.
void platform_backlight(int percent);
void ui_goto(UiScreen s);
// Brightness panel (drag down from the top edge on any screen): open or close it.
void ui_brightness_panel(bool open);
UiScreen ui_current();
// Screensaver (a minute untouched on Home or Wallet): the goldfish swims about, now and then a thought. Any tap closes it.
void ui_screensaver(bool open);

// For the simulator's scripted run: the same actions as the on-screen controls.
void ui_next_output();         // "Next" on an output screen
bool ui_swipe_sign();          // completes the swipe; false if signing failed
void ui_qr_full_screen();      // tap the signed QR: full screen, or back
bool verify_done();            // the address check has a result
void ui_multisig_use();        // "Use wallet" on the Multisig wallet screen
void ui_key_details();         // tap the Connect wallet card: QR <-> its text
// Start UI_ENTROPY_DICE, _COINS or UI_ENTER_WORDS; draw: the words are a new seed (last word from coins).
void ui_seed_entry(UiScreen method, int words, bool draw = false);
void ui_backup_loaded();       // "Back up as QR" in the seed menu
void ui_entropy_input(char c); // a dice key ('1'..'6') or coin key ('1' heads, '0' tails)
void ui_entropy_accept();      // "I really rolled these" on the made-up warning
void ui_entropy_restart();     // "Start over" there
bool ui_enter_word(const char *word);           // tap the suggestion for this word
void ui_backup_next();         // "Next part"
void ui_backup_words_done();   // "Written down" on the words list (or "Next share"), scrolled or not
// Shamir shares (slip39.h)
void ui_shamir_set(int threshold, int count);   // the steppers on Shamir shares: needed, total
void ui_shamir_create(bool dice);   // "Dice" / "Coins" there
void ui_shamir_entry(int words);    // Enter words -> "Shamir share": 20 or 33 words a share
void ui_share_next();               // "Type next share" (or "Start over") on Share added
void ui_share_scan();               // "Scan next share" there: Scan seed, reading a share's written words
// The backup QR as drawn on screen (qrcodegen buffer), nullptr if none. For
// the simulator, which scans exactly this as the hand-made card.
const uint8_t *ui_backup_qr();
// "Continue" on the child number screen: derive the BIP-85 child, start its card flow.
void ui_child_seed(uint32_t index);
bool ui_page_read();           // read the words on Scan seed now (it also starts by itself): false if there's no picture
bool ui_page_found_read();     // "Read" on Words found: false if nothing was found
int ui_page_count();           // words on the Check words list
int ui_page_slot(int i);       // its word i (BIP-39 index), -1 if unread
void ui_page_open(int i);      // tap row i: its own screen
void ui_page_type();           // there: "Change" / "Type it" (keyboard, then back to the list)
void ui_page_insert();         // there: "Add a word before this"
void ui_page_remove();         // there: remove it from the list
void ui_page_add();            // on the list: "add a word" at the end
bool ui_page_confirm();        // "Matches my backup": loads the seed; false if not ready
int ui_page_suggestion();      // on the last word's screen: the word that fits the checksum, or -1
void ui_page_use_suggestion(); // tap it
int ui_page_guess();           // on an unread word's screen: its best guess (not sure enough to fill in), or -1
void ui_page_use_guess();      // tap it
void ui_child_digit(int k);           // a keypad digit 0-9, or -1 for Del
const char *ui_child_number();        // the child number as typed
// A key of the passphrase keyboard, by its label: one character, or "space",
// "Del", "abc", "ABC", "123", "#+=", "OK" (derive the key, back to Wallet).
void ui_passphrase_key(const char *key);
