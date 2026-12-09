#pragma once
#include <stddef.h>
#include <stdint.h>

// BIP177: the base unit is the bitcoin, shown as a whole number with the ₿
// symbol. BTC keeps meaning 100,000,000 of them.
void fmt_btc(uint64_t v, char *out, size_t cap);          // "₿150,000,000"
void fmt_btc_legacy(uint64_t v, char *out, size_t cap);   // "1.5 BTC"
void fmt_sats(uint64_t v, char *out, size_t cap);         // "150,000,000 sats", "1 sat"

// How amounts are shown: the ₿ symbol (the default) or "sats", the same whole
// number either way. Set from the brightness panel; RAM only, like everything
// else, so it's ₿ again after unplugging.
enum AmountUnit { UNIT_BITCOIN, UNIT_SATS };
void amount_set_unit(AmountUnit u);
AmountUnit amount_unit();
void fmt_amount(uint64_t v, char *out, size_t cap);       // fmt_btc or fmt_sats, as set
void fmt_fee_rate(uint64_t v, char *out, size_t cap);     // "₿12/vB" or "12 sat/vB"
