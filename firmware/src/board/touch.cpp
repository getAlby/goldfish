#include "touch.h"
#include <Arduino.h>
#include <Wire.h>
#include "board_pins.h"

#ifdef GOLDFISH_BOARD_RP2350_TOUCH_LCD_3_5

// FT6336U register map from Waveshare's RP2350-Touch-LCD-3.5 demo.
static bool ft_read(uint8_t reg, uint8_t *out, size_t n) {
    Wire1.beginTransmission(TOUCH_ADDR);
    Wire1.write(reg);
    if (Wire1.endTransmission(false) != 0) return false;
    if (Wire1.requestFrom((int)TOUCH_ADDR, (int)n) != (int)n) return false;
    for (size_t i = 0; i < n; ++i) out[i] = Wire1.read();
    return true;
}

static bool ft_write(uint8_t reg, uint8_t value) {
    Wire1.beginTransmission(TOUCH_ADDR);
    Wire1.write(reg);
    Wire1.write(value);
    return Wire1.endTransmission() == 0;
}

static bool down;
static uint32_t seen;
static int32_t last_x, last_y;
constexpr uint32_t UP_MS = 40;

static void read_cb(lv_indev_t *, lv_indev_data_t *data) {
    uint8_t r[5] = {};
    if (ft_read(0x02, r, sizeof(r)) && (r[0] & 0x0F) != 0) {
        // FT6336U: XH, XL, YH, YL at registers 0x03..0x06.
        int32_t x = ((r[1] & 0x0F) << 8) | r[2];
        int32_t y = ((r[3] & 0x0F) << 8) | r[4];
        last_x = LV_CLAMP(0, x, LCD_W - 1);
        last_y = LV_CLAMP(0, y, LCD_H - 1);
        down = true;
        seen = millis();
    } else if (down && millis() - seen >= UP_MS) {
        down = false;
    }
    data->point.x = last_x;
    data->point.y = last_y;
    data->state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

lv_indev_t *touch_init() {
    gpio_init(PIN_TOUCH_RST);
    gpio_set_dir(PIN_TOUCH_RST, GPIO_OUT);
    gpio_put(PIN_TOUCH_RST, 1); delay(10);
    gpio_put(PIN_TOUCH_RST, 0); delay(10);
    gpio_put(PIN_TOUCH_RST, 1); delay(300);

    Wire1.setSDA(PIN_TOUCH_SDA);
    Wire1.setSCL(PIN_TOUCH_SCL);
    Wire1.setClock(400000);
    Wire1.begin();
    ft_write(0xD0, 0x00); // gesture output disabled; point polling mode

    lv_indev_t *t = lv_indev_create();
    lv_indev_set_type(t, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(t, read_cb);
    return t;
}

#else

// CST816D touch controller used by the original 2-inch target.
enum : uint8_t {
    REG_FINGERS = 0x02,
    REG_IRQ_PULSE = 0xED,
    REG_SCAN_PERIOD = 0xEE,
    REG_IRQ_CTL = 0xFA,
    REG_DIS_AUTOSLEEP = 0xFE,
};

static void wr(uint8_t reg, uint8_t v) {
    Wire.beginTransmission(TOUCH_ADDR);
    Wire.write(reg);
    Wire.write(v);
    Wire.endTransmission();
}

static bool rd(uint8_t reg, uint8_t *out, size_t n) {
    Wire.beginTransmission(TOUCH_ADDR);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom((int)TOUCH_ADDR, (int)n) != (int)n) return false;
    for (size_t i = 0; i < n; i++) out[i] = Wire.read();
    return true;
}

constexpr uint32_t UP_MS = 40;
static bool down;
static uint32_t seen;
static int32_t last_x, last_y;

static void read_cb(lv_indev_t *, lv_indev_data_t *data) {
    uint8_t r[5];
    if (rd(REG_FINGERS, r, sizeof(r)) && r[0] > 0) {
        int32_t x = ((r[1] & 0x0F) << 8) | r[2];
        int32_t y = ((r[3] & 0x0F) << 8) | r[4];
        last_x = LV_CLAMP(0, x, LCD_W - 1);
        last_y = LV_CLAMP(0, y, LCD_H - 1);
        down = true;
        seen = millis();
    } else if (down && millis() - seen >= UP_MS) {
        down = false;
    }
    data->point.x = last_x;
    data->point.y = last_y;
    data->state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

lv_indev_t *touch_init() {
    Wire.setSDA(PIN_I2C0_SDA);
    Wire.setSCL(PIN_I2C0_SCL);
    Wire.setClock(400000);
    Wire.begin();
    wr(REG_DIS_AUTOSLEEP, 0x01);
    wr(REG_IRQ_CTL, 0x41);
    wr(REG_IRQ_PULSE, 0x01);
    wr(REG_SCAN_PERIOD, 0x01);
    lv_indev_t *t = lv_indev_create();
    lv_indev_set_type(t, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(t, read_cb);
    return t;
}
#endif
