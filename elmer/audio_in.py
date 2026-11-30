"""Where ELMER's ears come from: the receiver's audio, for the CW decoder.

Two ways in, and the decoder uses the first that is there:

- **arecord**, on Linux. ALSA's own recorder, from alsa-utils, which every
  Raspberry Pi has. It runs as a process of its own and hands the samples
  over a pipe, so capturing the audio costs ELMER's server nothing: the
  sound stays on the hardware's side, and the program keeps its room for
  the page somebody is using (Scott, 2026-11-29).
- **sounddevice**, on Windows and wherever arecord is not. It sits on the
  PortAudio library. An installed sounddevice is used where there is one;
  where there is none - Raspberry Pi OS and Debian stable have no package
  for it, and refuse pip - ELMER uses the copy it ships in elmer/vendor,
  which needs only python3-cffi and libportaudio2 from apt.

Imported inside the function that listens, never at the top of a module,
so a unit with neither still starts and the self-check says which is
missing.
"""
import shutil
import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent / "vendor"


def arecord():
    """The path to arecord, or None where there is none (Windows, a Linux
    without alsa-utils)."""
    return shutil.which("arecord")


def shipped(module=None):
    """Whether `module` (sounddevice) is the copy ELMER ships."""
    path = getattr(module, "__file__", None)
    return bool(path) and Path(path).resolve().parent == VENDOR


def sounddevice():
    """The sounddevice module: the installed one where there is one, else
    the copy in elmer/vendor. Raises ImportError when neither will load for
    want of cffi, and whatever sounddevice raises when the PortAudio library
    under it is missing (OSError) or finds nothing to listen through (its
    own PortAudioError) - the self-check tells those apart."""
    try:
        import sounddevice as module
        return module
    except ImportError:
        pass
    if str(VENDOR) not in sys.path:
        sys.path.append(str(VENDOR))           # last, so an installed one always wins
    import sounddevice as module
    return module
