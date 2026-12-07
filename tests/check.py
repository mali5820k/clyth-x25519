#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Muhammad H. Ali
# SPDX-License-Identifier: MIT
"""Compile this checkout and run its example using an installed Clyth SDK."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = []
EXAMPLE = 'examples/rfc7748.clyth'
COMMAND_PACKAGE = False
TITLE = 'RFC 7748 Alice and Bob public key agreement'


def checked(*argv, cwd, **kwargs):
    return subprocess.run(list(argv), cwd=cwd, timeout=90, check=True, **kwargs)


def example(args):
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    compiler = str(Path(shutil.which(args.compiler) or args.compiler).absolute())
    manifest = json.loads((ROOT / "package.json").read_bytes())
    name = manifest["name"]
    if DEPENDENCIES:
        if args.sources:
            # Manual source packages work without a package manager or network.
            base = args.sources.resolve()
            packages = {}
            for metadata in base.glob("*/package.json"):
                pkg = json.loads(metadata.read_bytes())
                packages[pkg["name"] + "@" + pkg["version"]] = metadata.parent
        else:
            if args.registry is None:
                raise SystemExit("Supply --registry OFFLINE_MIRROR or --sources SIBLING_CHECKOUTS")
            pm = shutil.which("clythp")
            if pm is None:
                raise SystemExit("Install clythp or supply --sources")
            installed = out / "deps"
            # A registry ZIP cannot carry a lock containing its own content digest.
            # Independent repository checkouts ship release.lock alongside the ZIP.
            lock = ROOT / "release.lock"
            if not lock.is_file():
                lock = out / "release.lock"
                identity = name + "@" + manifest["version"]
                checked(pm, "--registry", args.registry.resolve(), "lock", identity, "-o", lock, cwd=out)
            checked(pm, "--offline", "--registry", args.registry.resolve(), "sync", lock, "--dest", installed, cwd=out)
            packages = {p.name:p for p in (installed / "current").iterdir() if p.is_dir()}
    else:
        packages = {}
    modules = {}
    def bindings(names):
        return [arg for dep in names for arg in ("--module", f"{dep}={modules[dep]}")]
    for full, dependencies in DEPENDENCIES:
        unit = full.split("@")[0]
        if full not in packages:
            raise SystemExit("Missing pinned source dependency " + full)
        modules[unit] = out / (unit + ".cmod")
        checked(compiler, "build-module", packages[full], "--no-packages", "--name", unit, *bindings(dependencies), "-o", modules[unit], cwd=out)
    all_deps = list(modules)
    if not COMMAND_PACKAGE:
        modules[name] = out / (name + ".cmod")
        checked(compiler, "build-module", ROOT, "--no-packages", "--name", name, *bindings(all_deps), "-o", modules[name], cwd=out)
    source = ROOT if COMMAND_PACKAGE else ROOT / EXAMPLE
    exe = out / "application"
    checked(compiler, "build", source, "--no-packages", *bindings(modules), "-o", exe, cwd=out)
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        work = Path(scratch)
        test(exe, work, args)
    if not Path(str(exe) + ".licenses.json").is_file():
        raise SystemExit("Expected application license metadata")
    print(TITLE + " passed")
    print(exe)




def test(exe, work, args):
    # RFC 7748 §6.1 public test material. Never use these scalars as real keys.
    (work / "key.bin").write_bytes(bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"))
    (work / "peer.bin").write_bytes(bytes.fromhex("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f"))
    checked(exe, cwd=work)
    assert (work / "public.bin").read_bytes().hex() == "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"
    assert (work / "result.bin").read_bytes().hex() == "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default="clythc")
    parser.add_argument("--registry", type=Path, help="extracted official offline source registry")
    parser.add_argument("--sources", type=Path, help="directory of independently checked-out dependency sources")
    parser.add_argument("--out", type=Path, default=ROOT / ".build/check")

    example(parser.parse_args())
