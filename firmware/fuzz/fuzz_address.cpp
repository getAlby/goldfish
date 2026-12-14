// Address / BIP-21 parsing for Verify address.
#include <stdint.h>
#include <string.h>
#include "../src/app/address_verify.h"
#include "fuzz_check.h"

extern "C" int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    AddressCheck c;
    AddressParse r = address_parse(data, size, &c);
    FUZZ_CHECK(memchr(c.address, 0, sizeof(c.address)));
    if (r == ADDR_OK) {
        // Native segwit single-sig (42 characters, bc1q/tb1q) or taproot (62, bc1p/tb1p):
        // a 62-character bc1q is P2WSH, which needs a descriptor the fuzzer never loads.
        const bool tr = c.taproot;
        FUZZ_CHECK(strlen(c.address) == (tr ? 62u : 42u));
        FUZZ_CHECK(!strncmp(c.address, c.testnet ? (tr ? "tb1p" : "tb1q") : (tr ? "bc1p" : "bc1q"), 4));
        FUZZ_CHECK(c.status == VERIFY_SEARCHING && c.total > 0);
    }
    return 0;
}
