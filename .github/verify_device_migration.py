#!/usr/bin/env python3
"""Compare device outputs built from the original and standalone layouts."""

import argparse
from dataclasses import Field
import hashlib
from importlib.metadata import version
from itertools import groupby
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile


def run(command, cwd, log):
    print("+", " ".join(map(str, command)), flush=True)
    with log.open("a", encoding="utf-8") as report:
        result = subprocess.run(command, cwd=cwd, env=dict(os.environ, SOURCE_DATE_EPOCH="1731283200"),
                                stdout=report, stderr=subprocess.STDOUT, check=False)
    if result.returncode:
        print(log.read_text(encoding="utf-8", errors="replace")[-12000:], flush=True)
        result.check_returncode()


def verify_uf2(path):
    data = path.read_bytes()
    if not data or len(data) % 512:
        raise ValueError(f"invalid UF2 size: {path}")
    count = len(data) // 512
    for index in range(count):
        offset = index * 512
        start, magic, _, _, payload, block, total, _ = struct.unpack_from("<8I", data, offset)
        (end,) = struct.unpack_from("<I", data, offset + 508)
        if (start, magic, end) != (0x0A324655, 0x9E5D5157, 0x0AB16F30):
            raise ValueError(f"invalid UF2 magic at block {index}")
        if block != index or total != count or not 0 < payload <= 476:
            raise ValueError(f"invalid UF2 block sequence or payload at block {index}")


def normalized_stl(data):
    # OpenSCAD can emit the same oriented triangles in a different order.
    # Preserve all coordinates, normals, winding and duplicate facets.
    lines = data.decode("ascii").splitlines()
    if not lines[0].startswith("solid ") or not lines[-1].startswith("endsolid "):
        raise ValueError("expected an ASCII STL solid")
    facets = lines[1:-1]
    if not facets or len(facets) % 7:
        raise ValueError("incomplete STL facets")

    def vector(line, prefix):
        tokens = line.strip().split()
        if tokens[:-3] != prefix.split():
            raise ValueError(f"invalid STL vector: {line}")
        return tuple(float(value) or 0.0 for value in tokens[-3:])

    triangles = []
    for index in range(0, len(facets), 7):
        normal, loop, a, b, c, endloop, endfacet = facets[index:index + 7]
        if (loop.strip(), endloop.strip(), endfacet.strip()) != ("outer loop", "endloop", "endfacet"):
            raise ValueError("invalid STL facet structure")
        points = [vector(line, "vertex") for line in (a, b, c)]
        ordered = min(tuple(points[i:] + points[:i]) for i in range(3))
        triangles.append((vector(normal, "facet normal"), ordered))
    return json.dumps(sorted(triangles), allow_nan=False, separators=(",", ":")).encode()


def normalized_cad(path):
    # Retain reference identity, replacing nondeterministic KiCad object IDs
    # in first-use order. All non-ID content must match.
    ids = {}
    return re.sub(
        r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b",
        lambda match: ids.setdefault(match[0], f"object-{len(ids)}"),
        path.read_text(encoding="utf-8"),
        flags=re.IGNORECASE,
    ).encode()


def normalized_board(path):
    # KiCad can serialize independent top-level board objects in random order.
    # Canonicalize only if the UUIDs are unique declarations with no references.
    text = path.read_text(encoding="utf-8")
    uuid = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    ids = re.findall(uuid, text)
    clean = re.sub(rf'(?m)^[\t ]*\(uuid "{uuid}"\)\n', "", text)
    if len(set(ids)) != len(ids) or re.search(uuid, clean):
        raise ValueError("cannot normalize a board with shared object IDs")
    header, *blocks = re.split(r"(?m)(?=^\t\([a-z_]+\b)", clean.rstrip().removesuffix(")"))
    if header != "(kicad_pcb\n" or not blocks:
        raise ValueError("unexpected KiCad board format")
    return (header + "".join(sorted(blocks)) + ")\n").encode()


def normalized_gerber(data):
    from gerbonara import GerberFile, MM

    gerber = GerberFile.from_string(data.decode("ascii"))
    attributes = sorted(gerber.file_attrs.items())
    runs = []
    # Equal-polarity artwork composes by union. Preserve every polarity
    # transition and the primitive order within each aperture flash.
    for polarity, objects in groupby(gerber.objects, key=lambda obj: obj.polarity_dark):
        signatures = []
        for obj in objects:
            attrs = getattr(obj, "attrs", None)
            if isinstance(attrs, Field):  # Gerbonara's lines can expose the default field.
                attrs = None
            aperture_attrs = getattr(getattr(obj, "aperture", None), "attrs", ())
            primitives = list(obj.to_primitives(MM))
            signatures.append(repr((primitives, sorted((attrs or {}).items()), sorted(aperture_attrs or ()))))
        runs.append((polarity, sorted(signatures)))
    return json.dumps((attributes, gerber.comments, runs), separators=(",", ":")).encode()


def fab_files(path):
    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        if len(set(members)) != len(members):
            raise ValueError(f"duplicate manufacturing filenames: {path}")
        result = {}
        copper = drill = False
        for name in members:
            data = archive.read(name)
            if not data:
                raise ValueError(f"empty manufacturing file: {name}")
            # KiCad's original export uses Protel layer suffixes (for example
            # .gtl and .gbl). Identify copper and Excellon by their contents.
            copper |= b"%TF.FileFunction,Copper," in data and data.rstrip().endswith(b"M02*")
            drill |= data.startswith((b"M48\n", b"M48\r\n")) and data.rstrip().endswith(b"M30")
            # Same timestamp exclusions as the monorepo's CAD checker.
            for pattern, replacement in (
                (rb"(%TF\.CreationDate,)[^%]+\*%", rb"\1NORMALIZED*%"),
                (rb"(G04 Created by KiCad \(PCBNEW [^)]+\) date )[^\r\n]*", rb"\1NORMALIZED*"),
                (rb'("CreationDate": ")[^"]+', rb'\1NORMALIZED'),
                (rb"(; DRILL file \{KiCad [^}]+\} date )[^\r\n]*", rb"\1NORMALIZED"),
                (rb"(; #@! TF\.CreationDate,)[^,\r\n]*", rb"\1NORMALIZED"),
            ):
                data = re.sub(pattern, replacement, data)
            if b"%TF.FileFunction," in data and data.rstrip().endswith(b"M02*"):
                data = normalized_gerber(data)
            result[name] = data
        if not copper or not drill:
            raise ValueError(f"missing Gerber copper or Excellon drill output: {path}")
        return result


def stage_tree(source, workdir, device, original):
    """Copy a buildable tree. Baseline stays nested; standalone is flat."""
    generator = f"scripts/build_{device.replace('-', '_')}.py"
    if original:
        for relative in (device, "common/kicad", "scripts/ism_hw"):
            shutil.copytree(source / relative, workdir / relative)
        shutil.copy2(source / generator, workdir / generator)
        return workdir / device
    for relative in ("kicad", "fab", "firmware", "shell", "common/kicad", "scripts/ism_hw"):
        shutil.copytree(source / relative, workdir / relative, symlinks=False)
    shutil.copy2(source / generator, workdir / generator)
    return workdir


def build(source, workdir, evidence, device, shell_outputs, phase, original=False):
    evidence.mkdir()
    log = evidence / "build.log"
    target = f"ism_{device}"
    generator = f"scripts/build_{device.replace('-', '_')}.py"
    dev = stage_tree(source, workdir, device, original)
    if phase == "firmware-shell":
        for relative in shell_outputs:
            (dev / relative).unlink()
        run(["bash", str(dev / "shell/export.sh")], workdir, log)
        run(["cmake", "-S", str(dev / "firmware"), "-B", str(workdir / "firmware-build"),
             "-G", "Ninja", "-DPICO_BOARD=pico"], workdir, log)
        run(["cmake", "--build", str(workdir / "firmware-build"), "--target", target], workdir, log)
        uf2 = workdir / "firmware-build" / f"{target}.uf2"
        verify_uf2(uf2)
        shutil.copy2(uf2, evidence / uf2.name)
        comparable = {uf2.name: uf2.read_bytes()}
        for relative in shell_outputs:
            output = dev / relative
            if not output.is_file() or output.stat().st_size == 0:
                raise ValueError(f"missing or empty shell export: {relative}")
            exported = evidence / relative
            exported.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(output, exported)
            data = output.read_bytes()
            comparable[relative] = normalized_stl(data) if output.suffix == ".stl" else data
        return comparable

    if original:
        # The original generators assume the pin header and position are on
        # a single line. KiCad 8.0.9 ships them on separate lines. Apply only
        # this parsing compatibility fix to the temporary reference copy.
        # This changes no coordinates, pin numbers, names or electrical types.
        original_script = workdir / generator
        before = r"\(pin \w+ \w+ \(at ([-\d.]+) ([-\d.]+) [-\d.]+\)"
        after = r"\(pin\s+\w+\s+\w+\s+\(at\s+([-\d.]+)\s+([-\d.]+)\s+[-\d.]+\)"
        code = original_script.read_text(encoding="utf-8")
        if code.count(before) != 1:
            raise ValueError("unexpected baseline pin parser")
        if code.count("Connector_HDMI") != 4:
            raise ValueError("unexpected baseline HDMI footprint references")
        code = code.replace(before, after).replace("Connector_HDMI", "Connector_Video")
        original_script.write_text(code, encoding="utf-8")
        log.write_text("Applied pin-header whitespace and the KiCad 8 HDMI library rename "
                       "to the scratch baseline.\n", encoding="utf-8")

    schematic = f"kicad/ism-{device}.kicad_sch"
    pcb = f"kicad/ism-{device}.kicad_pcb"
    fab = f"fab/ism-{device}-gerbers.zip"
    inputs = [schematic, pcb, fab, "fab/BOM.csv", f"fab/ism-{device}-cpl.csv"]
    # Require fresh output, even where the source tracks prior exports.
    for relative in (*inputs, "kicad/erc.rpt", "kicad/drc.rpt"):
        (dev / relative).unlink(missing_ok=True)
    # A generated board and schematic must pass new direct checks. The original
    # generator's own report files are preserved alongside these checks.
    run(["python3", generator], workdir, log)
    run(["kicad-cli", "sch", "erc", "--severity-error", "--exit-code-violations",
         "-o", str(evidence / "erc.rpt"), str(dev / schematic)], workdir, log)
    run(["kicad-cli", "pcb", "drc", "--severity-error", "--exit-code-violations",
         "-o", str(evidence / "drc.rpt"), str(dev / pcb)], workdir, log)
    comparable = {}
    for relative in inputs:
        output = dev / relative
        if not output.is_file() or output.stat().st_size == 0:
            raise ValueError(f"missing or empty output: {relative}")
        exported = evidence / relative
        exported.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(output, exported)
        if relative == fab:
            comparable.update({f"{fab}:{name}": data for name, data in fab_files(output).items()})
        elif relative == pcb:
            comparable[relative] = normalized_board(output)
        elif relative == schematic:
            comparable[relative] = normalized_cad(output)
        else:
            comparable[relative] = output.read_bytes()
    return comparable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=("camera", "monitor"))
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--phase", required=True, choices=("firmware-shell", "cad"))
    args = parser.parse_args()
    baseline = args.baseline.resolve()
    candidate = args.candidate.resolve()
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    with (evidence / "tool-versions.txt").open("w", encoding="utf-8") as version_file:
        commands = [["python3", "--version"]]
        if args.phase == "cad":
            commands.append(["kicad-cli", "version"])
            version_file.write(f"Gerbonara {version('gerbonara')}\n")
        else:
            commands.extend((["openscad", "--version"], ["cmake", "--version"], ["arm-none-eabi-gcc", "--version"]))
        version_file.flush()
        for command in commands:
            subprocess.run(command, stdout=version_file, stderr=subprocess.STDOUT, check=True)
    shell_outputs = sorted(
        f"shell/{path.name}"
        for path in (baseline / args.device / "shell").iterdir()
        if path.suffix in {".stl", ".step"}
    )
    if not any(path.endswith(".stl") for path in shell_outputs):
        raise ValueError("the baseline does not identify any STL shell exports")
    with tempfile.TemporaryDirectory(prefix="ism-migration-") as scratch:
        workdir = Path(scratch) / "same-build-path"
        old = build(baseline, workdir, evidence / "original", args.device, shell_outputs,
                    args.phase, original=True)
        shutil.rmtree(workdir)
        new = build(candidate, workdir, evidence / "standalone", args.device, shell_outputs,
                    args.phase)
    manifest = {}
    for label, outputs in (("original", old), ("standalone", new)):
        manifest[label] = {name: hashlib.sha256(data).hexdigest() for name, data in outputs.items()}
    (evidence / "compared-sha256.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                                   encoding="utf-8")
    differences = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
    if differences:
        raise SystemExit("Device output differences: " + ", ".join(differences))
    print(f"Verified {len(old)} equivalent device outputs for {args.device}")


if __name__ == "__main__":
    main()
