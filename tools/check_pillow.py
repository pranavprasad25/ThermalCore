"""Check the simulator's graphics dependency before testing or packaging it."""
from datetime import datetime, timezone
from importlib.metadata import distribution
import json

from packaging.version import Version


def check_pillow():
    pillow = distribution("pillow")
    version = Version(pillow.version)
    if version >= Version("13.1.0"):
        print(f"Pillow {version} meets the security floor.")
        return
    if version != Version("13.1.0.dev0"):
        raise SystemExit(f"Pillow {version} is not approved for CVE-2026-137940.")

    # The nightly version string stayed the same across upstream fix f1d7ae1
    # (2026-11-27). Reject older cached wheels and builds without an SBOM.
    sbom = pillow.read_text(f"sboms/pillow-{version}.cdx.json")
    if not sbom:
        raise SystemExit("Missing Pillow wheel build metadata.")
    stamp = json.loads(sbom)["metadata"]["timestamp"]
    built = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if built < datetime(2026, 11, 28, tzinfo=timezone.utc):
        raise SystemExit("This Pillow build predates the ImageMath fix.")
    print(f"Pillow {version} built {stamp} after upstream fix f1d7ae1.")


if __name__ == "__main__":
    check_pillow()
