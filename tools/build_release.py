"""Refresh the tracked manifest before tagging a stable release."""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1] / "skills/synrise-tfus"
sys.path.insert(0, str(ROOT / "scripts"))
from update_skill import FILES, MANIFEST, digest, validated

cli = (ROOT / FILES[0]).read_text(encoding="utf-8")
version = re.search(r"^__version__ = '([0-9.]+)'$", cli, re.M).group(1)
files = {name: digest((ROOT / name).read_bytes()) for name in FILES}
data = json.dumps({"version": version, "files": files}, indent=2).encode() + b"\n"
(ROOT / MANIFEST).write_bytes(data)
validated(ROOT)
print("skill-manifest-sha256:", digest(data))
