/* The Haller weights, kept in flash and read in place (16-byte aligned, as the engine needs): the engine's blob
   (HALLER_MODEL_FILE, haller-2.bin of the haller-2 release) and its 8-bit networks for this build (HW8_WEIGHTS_FILE),
   both made and checked by haller/weights.py at build time (haller/pio_weights.py). */
    .section .rodata.haller_weights, "a"
    .balign 16
    .global haller_model_blob, haller_model_blob_end, haller_int8_blob, haller_int8_blob_end
haller_model_blob:
    .incbin HALLER_MODEL_FILE
haller_model_blob_end:
    .balign 16
haller_int8_blob:
    .incbin HW8_WEIGHTS_FILE
haller_int8_blob_end:
