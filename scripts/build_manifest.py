#!/usr/bin/env python3
"""Scan a Godot 4 SaaSGame repo and emit a phased, dependency-ordered migration manifest."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

EXTENDS_RE = re.compile(r'^\s*extends\s+(?:"([^"]+)"|([A-Za-z_][A-Za-z0-9_]*))', re.MULTILINE)
CLASS_NAME_RE = re.compile(r'^\s*class_name\s+([A-Za-z_][A-Za-z0-9_]*)', re.MULTILINE)
RES_REF_RE = re.compile(r'res://(scripts/[^"\']+\.gd|tests/[^"\']+\.gd)')
GODOT_SCENE_API_RE = re.compile(
    r'\b(Node3D|Node2D|Control|MeshInstance3D|StandardMaterial3D|Camera3D|Light3D|'
    r'DirectionalLight3D|OmniLight3D|Area3D|CollisionShape3D|StaticBody3D|CharacterBody3D|'
    r'CanvasLayer|StyleBox|Theme|Button|Label|Panel|VBoxContainer|HBoxContainer|'
    r'ResourceLoader|PackedScene|ShaderMaterial|AudioStreamPlayer)\b'
)

PHASE_ORDER = {
    "sim": 2,
    "core_office": 2,
    "office": 5,
    "ui": 6,
    "qa": 6,
    "tests": 7,  # Run xUnit/NUnit tests after Core is complete (can be filtered earlier for sim tests)
}

TARGET_DIR = {
    "sim": "UnityProject/Assets/Scripts/Core/Sim",
    "core_office": "UnityProject/Assets/Scripts/Core/Office",
    "office": "UnityProject/Assets/Scripts/Office",
    "ui": "UnityProject/Assets/Scripts/UI",
    "qa": "UnityProject/Assets/Scripts/QA",
    "tests": "dotnet/Tests",
}


def snake_to_pascal(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_") if part)


def classify_layer(rel_path: str, extends: str | None, uses_scene_api: bool) -> str:
    if rel_path.startswith("scripts/sim/"):
        return "sim"
    if rel_path.startswith("scripts/office/"):
        if (extends in (None, "RefCounted")) and not uses_scene_api:
            return "core_office"
        return "office"
    if rel_path.startswith("scripts/ui/"):
        return "ui"
    if rel_path.startswith("scripts/qa/"):
        return "qa"
    if rel_path.startswith("tests/"):
        return "tests"
    return "other"


def extract_metadata(path: Path, rel_path: str) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)

    ext_match = EXTENDS_RE.search(text)
    extends = (ext_match.group(1) or ext_match.group(2)) if ext_match else None

    cls_match = CLASS_NAME_RE.search(text)
    class_name = cls_match.group(1) if cls_match else None

    scene_apis = sorted(set(GODOT_SCENE_API_RE.findall(text)))
    uses_scene_api = len(scene_apis) > 0

    refs = sorted(set(RES_REF_RE.findall(text)))
    refs = [r for r in refs if r != rel_path]

    layer = classify_layer(rel_path, extends, uses_scene_api)
    stem = Path(rel_path).stem
    cs_name = f"{snake_to_pascal(stem)}.cs"

    parts = Path(rel_path).parts
    if layer == "tests":
        sub = Path(*parts[1:]) if len(parts) > 2 else Path(cs_name)
        target = str(Path(TARGET_DIR[layer]) / sub.with_name(cs_name))
    elif layer in TARGET_DIR:
        sub = Path(*parts[2:]) if len(parts) > 3 else Path(cs_name)
        target = str(Path(TARGET_DIR[layer]) / sub.with_name(cs_name))
    else:
        target = str(Path("UnityProject/Assets/Scripts/Other") / cs_name)

    return {
        "source": rel_path,
        "layer": layer,
        "phase": PHASE_ORDER.get(layer, 6),
        "target": target.replace("\\", "/"),
        "extends": extends,
        "class_name": class_name,
        "uses_scene_api": uses_scene_api,
        "scene_apis": scene_apis,
        "line_count": lines,
        "depends_on": refs,
        "cross_phase_deps": [],
        "status": "pending",
        "retries": 0,
        "last_error": None,
    }


def phased_topo_sort(items: list[dict]) -> list[dict]:
    by_src = {item["source"]: item for item in items}

    # Record cross-phase dependencies (dependencies pointing to a LATER phase)
    for item in items:
        later = []
        for dep in item["depends_on"]:
            dep_item = by_src.get(dep)
            if dep_item and dep_item["phase"] > item["phase"]:
                later.append(dep)
        item["cross_phase_deps"] = later

    ordered: list[dict] = []
    phases = sorted({it["phase"] for it in items})

    for phase in phases:
        phase_items = [it for it in items if it["phase"] == phase]
        phase_srcs = {it["source"] for it in phase_items}
        indegree: dict[str, int] = {it["source"]: 0 for it in phase_items}
        dependents: dict[str, list[str]] = defaultdict(list)

        for it in phase_items:
            for dep in it["depends_on"]:
                if dep in phase_srcs:
                    indegree[it["source"]] += 1
                    dependents[dep].append(it["source"])

        def sort_key(src: str) -> tuple:
            it = by_src[src]
            # Put base classes / non-menu files first, menu_071..080 in ascending order
            return (it["layer"], it["line_count"] > 1000, src)

        ready = sorted([s for s, deg in indegree.items() if deg == 0], key=sort_key)
        seen: set[str] = set()

        while ready:
            cur = ready.pop(0)
            seen.add(cur)
            ordered.append(by_src[cur])
            for nxt in dependents[cur]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    ready.append(nxt)
            ready.sort(key=sort_key)

        leftovers = sorted([s for s in phase_srcs if s not in seen], key=sort_key)
        for src in leftovers:
            by_src[src]["cycle_warning"] = True
            ordered.append(by_src[src])

    for idx, item in enumerate(ordered, start=1):
        item["order"] = idx

    return ordered


def main() -> None:
    parser = argparse.ArgumentParser(description="Build phased migration/manifest.json from SaaSGame.")
    parser.add_argument("source_repo", help="Path to the read-only SaaSGame Godot repository")
    parser.add_argument(
        "--output",
        default="migration/manifest.json",
        help="Output manifest JSON path (default: migration/manifest.json)",
    )
    args = parser.parse_args()

    repo = Path(args.source_repo).resolve()
    if not repo.is_dir():
        raise SystemExit(f"Source repo directory not found: {repo}")

    gd_files: list[Path] = []
    for sub in ("scripts", "tests"):
        root = repo / sub
        if root.is_dir():
            gd_files.extend(sorted(root.rglob("*.gd")))

    items = [extract_metadata(p, p.relative_to(repo).as_posix()) for p in gd_files]
    ordered = phased_topo_sort(items)

    summary_layer = defaultdict(int)
    summary_phase = defaultdict(int)
    for it in ordered:
        summary_layer[it["layer"]] += 1
        summary_phase[str(it["phase"])] += 1

    cycles = [it["source"] for it in ordered if it.get("cycle_warning")]
    cross_phase = [it["source"] for it in ordered if it["cross_phase_deps"]]

    manifest = {
        "schema_version": 2,
        "source_repo_name": repo.name,
        "total_files": len(ordered),
        "total_lines": sum(it["line_count"] for it in ordered),
        "counts_by_layer": dict(sorted(summary_layer.items())),
        "counts_by_phase": dict(sorted(summary_phase.items())),
        "cycle_count": len(cycles),
        "cross_phase_dep_count": len(cross_phase),
        "files": ordered,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Wrote {out_path} ({manifest['total_files']} files, {manifest['total_lines']} lines, "
        f"cycles={len(cycles)}, cross_phase={len(cross_phase)})"
    )
    print("Layers:", manifest["counts_by_layer"])
    print("Phases:", manifest["counts_by_phase"])


if __name__ == "__main__":
    main()
