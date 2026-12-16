# Reference hardware

## Verified existing stack

| Item | Confirmed value |
| --- | --- |
| Board | Waveshare e-Paper ESP32 Driver Board Rev 3 |
| MCU | ESP32-WROOM-32E |
| Arduino target | esp32:esp32:esp32 |
| Driver | GxEPD2_750_GDEY075T7 |
| Screen/frame | 800×480, 48,000 bytes, 100 bytes/row |
| Wiring | CLK 13, MOSI 14, CS 15, DC 27, RST 26, BUSY 25 |
| Refresh | Full waveform, then panel hibernate |
| Transport | HTTP manifest, length + SHA-256 verification; 1 white / 0 black |
| Failure | Preserve the previous image |

## Lares compatibility

The default profile is confirmed=true, resolution=[800,480],
driver=GxEPD2_750_GDEY075T7. Lares outputs native 800×480 PNGs and 48,000-byte packed
frames using the existing mono-msb-1white-v1 format. Manifest dimensions, byte count,
SHA-based version/file name and body size match the firmware's validation rules.

`--display eink` enables the compatible HTTP delivery profile. It does not perform
direct PC GPIO writes or claim that the device downloaded a frame. Pointing the
already installed firmware at a valid Lares service does not require new firmware.

The optional 960×640 preview requires an explicit unconfirmed software profile.
It cannot be marked confirmed using the old driver, nor sent to this screen.

This package supplies the server and preview. Bring a compatible display client. No firmware or private provisioning files are included.
