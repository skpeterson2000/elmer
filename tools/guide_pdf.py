#!/usr/bin/env python3
"""The User's Guide as a PDF, built outside a unit: for the release page.

    python3 tools/guide_pdf.py OUT.pdf [--build "v1.1 (3e067d3)"]

A unit builds the same book from USER-GUIDE.md onto its Library shelf when
it starts (elmer/manual.py). This builds it with the same code, so the PDF
attached to a release is the one a unit shelves, page for page, with the
build in its footer. It needs reportlab and Pillow, and nothing of the
operator's: the state is pointed at a throwaway folder, so nothing is
written into data/. .github/workflows/release.yml runs it for every v* tag.
"""
import argparse
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Before anything from elmer: the state somewhere that is thrown away, and
# thrown away when this is done.
if not os.environ.get("ELMER_STATE"):
    os.environ["ELMER_STATE"] = tempfile.mkdtemp(prefix="elmer-guide-")
    atexit.register(shutil.rmtree, os.environ["ELMER_STATE"], True)

from elmer import manual  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the User's Guide PDF.")
    ap.add_argument("out", help="where to write the PDF")
    ap.add_argument("--build", default=None,
                    help="the build named in the footer (the checkout's own commit if left out)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pages = manual.build(manual.SOURCE, out, build_id=args.build)
    print(f"{out}: {pages} pages, {out.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
