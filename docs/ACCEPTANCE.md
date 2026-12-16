# Offline verification

Install the development dependencies as described in the README and run

```sh
python -m pytest
python -m lares_display --demo --preview
python -m lares_display --demo --preview --scenario offline --output-dir output/offline
```

Check for an 800×480 monochrome preview, a 48,000-byte raw frame and a matching digest in the manifest. The offline scenario should clearly mark stale data. Tests use synthetic inputs and local peers.

A server preview alone cannot verify a physical refresh. On hardware, compare the received digest, confirm the update on screen and check that failed downloads preserve the previous image. Keep device logs and real frames private.
