# Shipped with ELMER

Code by other people that ELMER carries in its own tree, unmodified, with
each one's license beside it. Nothing here is imported directly: a module
of ELMER's own says when the copy here is used and why.

## sounddevice 0.5.6

`sounddevice.py` and `_sounddevice.py`, byte for byte as they are in
`sounddevice-0.5.6-py3-none-any.whl` from PyPI (wheel sha256
de099612311ad81e55d31ccbd83f43ea6bf4d87b48f9b6ea55a1fbcde0eee4e0).
Copyright (c) 2015-2025 Matthias Geier, MIT license: `LICENSE.sounddevice`.

    sounddevice.py   sha256 d77bf40ba945491538dd6a93b5fb8f45d051c10689f0e10c0b928ef89f172891
    _sounddevice.py  sha256 d9b58ccf74bdb1c2487eed3cdd47a367f252929cc5079090ebd343b779483531

**Why it is here.** Raspberry Pi OS and Debian stable have no
python3-sounddevice package (only Debian testing and Ubuntu carry one), and
they refuse pip (PEP 668). So a Pi could not get sounddevice at all, and
install.sh, asking apt for a package apt does not have, stopped. The copy
here needs only what apt does carry: python3-cffi, and the PortAudio
library, libportaudio2.

**When it is used.** `elmer/audio_in.py` imports an installed sounddevice
first - a Windows install, a virtual environment, Ubuntu's apt - and only
where there is none does it use this one. tests/test_audio_in.py holds the
files to the hashes above, so an edit here is a test failure rather than a
quiet fork.

**To move to a new version,** take the two files from the new
py3-none-any wheel, unchanged, and update the version and hashes above and
in the test.
