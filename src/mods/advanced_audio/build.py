import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZIP_STORED, ZipFile

import bank_build
from flash_build import integrate


SOURCE = Path(__file__).resolve().parent
ENTRY = "res/scripts/client/gui/mods/mod_advanced_audio.pyc"
EXPECTED_VERSION = "2.4.2.1"


def game_version(game_root):
    manifest = ElementTree.parse(game_root / "version.xml").getroot()
    version = re.search(r"\bv\.(\d+(?:\.\d+){3})\b", manifest.findtext("version", ""))
    if not version or version[1] != EXPECTED_VERSION or manifest.findtext("meta/realm", "").strip() != "EU":
        raise ValueError(f"Expected WoT EU {EXPECTED_VERSION}")
    return version[1]


def compile_flash(work, compiler, player_global):
    config = work / "royale-config.xml"
    config.write_text("<royale-config/>", encoding="utf-8")
    target = work / "AudioMixerMount.swf"
    subprocess.run(
        ["java", "-jar", str(compiler), f"-load-config={config}", "-compiler.compress=false",
         f"-external-library-path={player_global}", f"-output={target}", str(SOURCE / "AudioMixerMount.as")],
        check=True,
    )
    return target.read_bytes()


def compile_mod(game_root, work):
    target = work / "mod_advanced_audio.pyc"
    subprocess.run(
        [str(game_root / "py27_dist/python.exe"), "-B", "-c",
         "import py_compile, sys; py_compile.compile(sys.argv[1], sys.argv[2], doraise=True)",
         str(SOURCE / "mod_advanced_audio.py"), str(target)],
        check=True,
    )
    return target


def write_package(target, entry, swf, catalog, banks):
    encoded_catalog = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with ZipFile(target, "w", compression=ZIP_STORED) as package:
        package.write(SOURCE / "meta.xml", "meta.xml")
        package.write(entry, ENTRY)
        package.writestr("res/gui/flash/settingsWindow.swf", swf)
        package.writestr("res/gui/advanced_audio/catalog.json", encoded_catalog)
        for bank in banks:
            package.write(bank, f"res/audioww/{bank.name}")
    with ZipFile(target) as package:
        error = package.testzip()
        if error:
            raise IOError(f"Invalid packaged file: {error}")


def build(game_root, compiler, player_global, wwiser):
    version = game_version(game_root)
    sys.path.insert(0, str(wwiser))
    from wwiser.parser.wparser import Parser

    metadata = ElementTree.parse(SOURCE / "meta.xml").getroot()
    name = f"{metadata.findtext('id')}_{metadata.findtext('version')}.wotmod"
    directory = game_root / "build/mods" / version
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="advanced-audio-", dir=directory) as temporary:
        work = Path(temporary)
        library = compile_flash(work, compiler, player_global)
        with ZipFile(game_root / "res/packages/gui-part4.pkg") as source:
            swf = integrate(source.read("gui/flash/settingsWindow.swf"), library)
        entry = compile_mod(game_root, work)
        catalog, banks = bank_build.build(game_root, work / "banks", Parser)
        pending = work / name
        write_package(pending, entry, swf, catalog, banks)
        target = directory / name
        pending.replace(target)
    print("Controls:", ", ".join(f"{group['id']}={len(group['rows'])}" for group in catalog))
    print(target)
    return target


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--game-root", default=Path.cwd(), type=Path)
    args.add_argument("--compiler", required=True, type=Path)
    args.add_argument("--player-global", required=True, type=Path)
    args.add_argument("--wwiser", required=True, type=Path)
    selected = args.parse_args()
    build(selected.game_root.resolve(), selected.compiler.resolve(strict=True),
          selected.player_global.resolve(strict=True), selected.wwiser.resolve(strict=True))


if __name__ == "__main__":
    main()
