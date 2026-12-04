"""Build the distributable skill.zip in memory from the embedded skill package.

The Worker packages skill/ itself: the skill source is embedded in the
deployment by scripts/generate_skill_package.py (src/wiki/skill_package.py),
and GET /download/skill.zip zips it on first request. There is no R2
object to publish or overwrite, and no CI step involved — a skill change
ships by regenerating the embedded module and committing it with the
change, which deploys like any other source file.

The manifest carries the live contract values and the deployed commit
from BUILD_INFO, so the served zip always describes the code that serves
it. The build is deterministic (sorted entries, fixed 1980-01-01
timestamps, normalized modes), matching scripts/build_skill_zip.py.
"""

from __future__ import annotations

import io
import json
import zipfile

from .build_info import BUILD_INFO
from .contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION
from .skill_package import SKILL_FILES

ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
ZIP_MODES = 0o644 << 16
MANIFEST_NAME = "memit/skill.json"


def skill_manifest() -> dict[str, object]:
    """Manifest for the served zip: live contract + deployed commit."""
    return {
        "name": "memit",
        "version": BUILD_INFO.get("commit_sha", "local-dev"),
        "built_at": BUILD_INFO.get("commit_time") or BUILD_INFO.get("deployed_at", ""),
        "source": "https://github.com/anonsaber/memit",
        "api_version": API_VERSION,
        "schema_version": SCHEMA_VERSION,
        "field_count": FIELD_COUNT,
    }


def build_skill_zip_bytes() -> bytes:
    """Zip the embedded skill files plus the generated manifest."""
    manifest = json.dumps(skill_manifest(), indent=2, sort_keys=True).encode("utf-8") + b"\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(SKILL_FILES):
            info = zipfile.ZipInfo(name, date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = ZIP_MODES
            zf.writestr(info, SKILL_FILES[name].encode("utf-8"))
        info = zipfile.ZipInfo(MANIFEST_NAME, date_time=ZIP_EPOCH)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = ZIP_MODES
        zf.writestr(info, manifest)
    return buf.getvalue()
