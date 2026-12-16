# Third-party and legacy notices

The new lares_display Python implementation and its tests are licensed under MIT.
Pillow, PyYAML, websockets, python-dotenv and tzdata remain separate dependencies
with their own upstream licenses. Pillow's bundled default font is provided by
Pillow, not copied into this repository.

MiSans files already present in the local installation are optional runtime font
inputs. Public source/wheel/export artifacts do not include these files. Consult
the original font license for any redistribution or modification.

The inherited local Arduino project uses external ESP32, GxEPD2 and graphics
libraries with their own licenses. The new MIT license does not relicense them.
No unverified 960×640 driver or inherited private firmware build is distributed in
the public Lares export.

The old newspaper deployment documentation has been retained locally. It can
contain private network configuration and is excluded from the public export.
