#!/usr/bin/env python3
"""Rebuild dist/media-ops-qa.zip, the file people upload to Claude. Run after any change to the skill."""
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["SKILL.md", "LICENSE", "scripts/qa_check.py", "references/formulas.md"]

os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
with zipfile.ZipFile(os.path.join(ROOT, "dist", "media-ops-qa.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for name in FILES:
        info = zipfile.ZipInfo("media-ops-qa/" + name, (2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        with open(os.path.join(ROOT, name), "rb") as f:
            z.writestr(info, f.read())
print("Wrote dist/media-ops-qa.zip")
