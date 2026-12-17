#!/usr/bin/env python3
"""Fix the browser-side PDF export timeout in the packaged web payload.

`injectExportCaptureBridge()` in apps/web/src/runtime/srcdoc.ts waits for two
`requestAnimationFrame` ticks via `raf()` before capturing each slide. The
export iframe is created off-screen (`left:-100000px`) with
`sandbox="allow-scripts"` (opaque origin); Chromium suspends rAF in that
combination, so the capture bridge never starts and the exporter waits 45s
before falling back to a print popup that browsers block because the user
gesture has expired. The user-visible symptom is "Popup blocked! ... retry
Export PDF".

Replace the bare rAF wait with rAF plus a 50ms setTimeout fallback so capture
proceeds even when rAF is throttled/suspended. Idempotent; fails loudly if the
upstream anchor changes.
"""
from __future__ import annotations

import pathlib
import sys

OLD = "  function raf(){ return new Promise(function(r){ requestAnimationFrame(function(){ r(); }); }); }"
NEW = "  function raf(){ return new Promise(function(r){ var done=false,t=setTimeout(function(){ fin(); },50); function fin(){ if(done) return; done=true; clearTimeout(t); r(); } try { requestAnimationFrame(fin); } catch(_) { fin(); } }); }"


def main() -> None:
    target = pathlib.Path("apps/web/src/runtime/srcdoc.ts")
    if not target.is_file():
        raise SystemExit(f"{target} not found; run from the upstream checkout")

    text = target.read_text(encoding="utf-8")
    if NEW in text:
        print("export raf fallback patch already present (no-op)")
        return
    if text.count(OLD) != 1:
        raise SystemExit(
            f"unexpected export-raf anchor count: {text.count(OLD)} in {target}"
        )
    text = text.replace(OLD, NEW, 1)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"patched export capture raf fallback: {target}")


if __name__ == "__main__":
    main()
