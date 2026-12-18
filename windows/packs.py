"""Prepare cumulative Windows packs and grouped versions for the Pages checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "docs" / "packs"
CATALOG = PACKS / "catalog.json"


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(catalog):
    latest = catalog["packs"][-1]
    number = latest["number"]
    archive = "\n".join(
        f'<li><a href="packs/{v["file"]}">ThermalCore {v["version"]} · Windows x64 ZIP</a></li>'
        for v in catalog["versions"][:3]
    )
    release = catalog["versions"][0]
    label = f"Windows pack {number}"
    release_link = ""
    if release["through_pack"] == number:
        version = release["version"]
        label = f"ThermalCore {version}"
        release_link = (
            f' · <a href="https://github.com/pranavprasad25/ThermalCore/releases/tag/v{version}">'
            f'Version {version} release notes</a>'
        )
    sections = {
        "current-pack": (
            f'<a class="primary" href="packs/{latest["file"]}">Download {label}</a>\n'
            f'<p class="filemeta">Windows x64 · Pack {number} · <a href="packs/catalog.json">SHA-256 checksums</a>'
            f'{release_link}</p>'
        ),
        "version-archive": f"<ul>\n{archive}\n</ul>",
    }
    page = ROOT / "docs" / "index.html"
    html = page.read_text(encoding="utf-8")
    for name, content in sections.items():
        start, end = f"<!-- {name} -->", f"<!-- /{name} -->"
        if html.count(start) != 1 or html.count(end) != 1:
            raise ValueError(f"Missing or duplicate {name} section in index.html")
        before, after = html.split(start)
        _, after = after.split(end)
        html = f"{before}{start}\n{content}\n{end}{after}"
    page.write_text(html, encoding="utf-8")
    (PACKS / "latest.txt").write_text(f"{number}\n", encoding="ascii")
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


def add_pack(catalog, source, number):
    last = catalog["packs"][-1]["number"] if catalog["packs"] else 0
    digest = checksum(source)
    if number <= last:
        existing = next((p for p in catalog["packs"] if p["number"] == number), None)
        if existing and existing["sha256"] == digest and checksum(PACKS / existing["file"]) == digest:
            return
        raise ValueError(f"Pack {number} does not match the published catalog")
    if number != last + 1 or number > 65535:
        raise ValueError(f"Set pack.h to the next pack number ({last + 1}) before building")
    with ZipFile(source) as zip_file:
        if zip_file.read("Pack.txt").decode("ascii").strip() != str(number):
            raise ValueError("Pack.txt does not match the expected pack sequence")
        if not {"ThermalCore.msi", "Setup.cmd", "Read me.txt"}.issubset(zip_file.namelist()):
            raise ValueError("Use the setup ZIP with its installer files at the root")
        if zip_file.testzip():
            raise ValueError("The pack ZIP failed its integrity check")
    dest = PACKS / f"thermalcore-pack-{number}.zip"
    if dest.exists() and checksum(dest) != digest:
        raise ValueError(f"{dest.name} already exists with different contents")
    if not dest.exists():
        shutil.copyfile(source, dest)
    catalog["packs"].append({"number": number, "file": dest.name, "sha256": digest})


def group_version(catalog, version):
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        raise ValueError("Use a three-part numeric version")
    previous = catalog["versions"][0]
    if tuple(map(int, version.split("."))) <= tuple(map(int, previous["version"].split("."))):
        raise ValueError("Choose a version newer than the latest published version")
    pending = [p for p in catalog["packs"] if p["number"] > previous["through_pack"]]
    if len(pending) < 3:
        raise ValueError("A named version requires at least three new packs")
    latest = pending[-1]
    if checksum(PACKS / latest["file"]) != latest["sha256"]:
        raise ValueError("Pack checksum mismatch")
    with ZipFile(PACKS / latest["file"]) as installer:
        if latest["number"] >= 4 and installer.read("Version.txt").decode("ascii").strip() != version:
            raise ValueError("The grouped release must match the final installer version")
    catalog["versions"].insert(0, {
        "version": version, "file": latest["file"], "sha256": latest["sha256"],
        "from_pack": pending[0]["number"], "through_pack": latest["number"],
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pack").add_argument("zip", nargs="+", type=Path)
    commands.add_parser("version").add_argument("number")
    args = parser.parse_args()
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    if args.command == "pack":
        header = (ROOT / "windows" / "pack.h").read_text(encoding="ascii")
        latest = int(re.search(r"^#define THERMALCORE_PACK (\d+)$", header, re.MULTILINE).group(1))
        first = latest - len(args.zip) + 1
        for number, path in enumerate(args.zip, first):
            add_pack(catalog, path, number)
    else:
        group_version(catalog, args.number)
    render(catalog)
