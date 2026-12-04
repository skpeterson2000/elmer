#!/usr/bin/env python3
"""The User's Guide is built as a PDF for the release page, the same book a
unit puts on its Library shelf.

    python3 tests/test_guide_pdf_tool.py

Scott, 2026-12-03: attach the guide's PDF to each release. The release
workflow runs tools/guide_pdf.py on a runner that has reportlab and Pillow
and nothing else of ELMER's. What is held here:

  - the tool builds a whole PDF from USER-GUIDE.md, with the guide's title,
    its chapters as bookmarks, and the build it was given in the footer;
  - it is the book a unit shelves: as many pages as manual.build makes;
  - left without a state folder, it writes nothing into data/;
  - the release workflow builds it, waits for it, and attaches it beside the
    Windows zip in one step.

Needs poppler-utils, as the Library's tests do.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def main():
    print("\n-- the tool --")
    out = Path(tempfile.mkdtemp(prefix="elmer-guide-test-")) / "ELMER-Users-Guide.pdf"
    data = ROOT / "data"
    before = sorted(p.name for p in data.iterdir()) if data.is_dir() else []
    # As the runner has it: no state folder named.
    env = {k: v for k, v in os.environ.items() if k != "ELMER_STATE"}
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "guide_pdf.py"), str(out), "--build", "v9.9 (abc1234)"],
                         env=env, capture_output=True, text=True, timeout=300)
    print("  " + (run.stdout.strip() or run.stderr.strip()[-400:]))
    check("it builds", (run.returncode, out.is_file()), (0, True))
    if not out.is_file():
        return
    check("a PDF", out.read_bytes()[:5], b"%PDF-")
    after = sorted(p.name for p in data.iterdir()) if data.is_dir() else []
    check("nothing written into data/", [n for n in after if n not in before], [])
    pages = int(re.search(r"(\d+) pages", run.stdout).group(1))
    check("a whole book, not a few pages", pages > 50, True)
    check("  bookmarks for its chapters", b"/Outlines" in out.read_bytes(), True)

    pdfinfo, pdftotext = shutil.which("pdfinfo"), shutil.which("pdftotext")
    check("poppler is on this machine", bool(pdfinfo and pdftotext), True)
    if pdfinfo and pdftotext:
        info = subprocess.run([pdfinfo, str(out)], capture_output=True, text=True).stdout
        check("  titled as the guide", re.search(r"Title:\s+(.+)", info).group(1).strip(), "ELMER User's Guide")
        check("  as many pages as it said", int(re.search(r"Pages:\s+(\d+)", info).group(1)), pages)
        page = subprocess.run([pdftotext, "-f", "5", "-l", "5", "-enc", "UTF-8", str(out), "-"],
                              capture_output=True).stdout.decode("utf-8", "ignore")
        check("  the build it was given in the footer", "build v9.9 (abc1234)" in page, True)

    print("\n-- the release workflow --")
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    check("builds it with this tool", "python tools/guide_pdf.py dist/ELMER-Users-Guide.pdf" in wf, True)
    check("  the Windows job waits for it", "needs: guide" in wf, True)
    attach = wf.split("Attach them to the release", 1)[-1]
    check("  and attaches it beside the zip, in one step",
          ("dist/*.zip" in attach, "dist/ELMER-Users-Guide.pdf" in attach, wf.count("softprops/action-gh-release")),
          (True, True, 1))
    shutil.rmtree(out.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    sys.exit(1 if FAILS else 0)
