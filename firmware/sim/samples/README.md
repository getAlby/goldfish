Test SeedQR images from SeedSigner's docs/seed_qr (MIT license, Copyright (c) 2021 SeedSigner).
They encode the public test vectors from that spec. Never real funds.
demoseed_happy_gold_fish_12word.png is the SeedQR of the project's demo seed, "happy gold fish swim
round glass tank sign forget hello again satoshi" (fingerprint 963ee9d9), which the screenshots and the
website show. It is public: never real funds.
mainpsbt_happy_gold_fish_base64.png is made by sim/make_mainnet_psbt.py: a mainnet transaction of the
demo seed, spending a made-up coin. Never real funds.
multisig_happy_gold_fish_descriptor.png is made by sim/make_demo_multisig.py: a 2-of-2 descriptor of
the demo seed and the public "abandon ... about" test seed, for Load multisig in the browser demo.
handwritten_page.png is synthetic (handwriting/make_page.py, from EMNIST letters and OFL
handwriting fonts): a made-up 24-word test seed, never real funds.
handwritten_page_demo.png is a synthetic photo of the project's word card (cards/), filled in with the
12 words of the demo seed and its fingerprint (handwriting/make_card.py, the command in
its docstring), which the firmware reads 12 of 12; the landing page offers it with that seed's
mainnet transaction, and the screenshots' scan clip shows it. Never real funds.
board_grainy_card.png is a photo from the board's own camera (480x360) of a made-up 12-word test seed
in pale pencil capitals on a ruled sheet, a little out of focus and grainy; test_page_reader reads it.
Never real funds.
