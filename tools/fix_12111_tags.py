"""Add the block tags 26.3's engine reads that 1.21.11 leaves to code.

A 1.21.11 data pack hard-codes several rules that 26.3 turned into block tags:
which blocks a fluid washes away (`washed_away_by_fluids`), what a plant may be
planted on (`supports_vegetation`), which blocks a shear breaks faster, and so
on.  The engine reads the 26.3 names, so a prepared 1.21.11 folder without them
has blocks that cannot be washed away or planted on.

For every tag 26.3 has and 1.21.11 lacks, this writes 26.3's members filtered to
what 1.21.11 has: a block only when the prepared block registry has it, a
`#tag` only when 1.21.11 ships that tag or this script adds it.  Tags whose
members all disappear become empty, as vanilla code simply never asks.

Usage:
    python3 tools/fix_12111_tags.py [--root PATH] [--reference PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

DEFAULT_ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".local", "horizon-client", "1.21.11",
)
DEFAULT_REFERENCE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".local", "horizon-client", "26.3",
)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def values(text):
    return json.loads(text).get("values", [])


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=DEFAULT_ROOT)
    parser.add_argument("--reference", default=DEFAULT_REFERENCE)
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    reference = os.path.abspath(args.reference)
    facts = load(os.path.join(root, "facts.json"))
    blocks = {row[0] for row in facts["states"]}

    for relative in (os.path.join("block-tags.json"),
                     os.path.join("worldgen", "block_tags.json")):
        path = os.path.join(root, relative)
        if not os.path.exists(path):
            continue
        tags = load(path)
        vanilla = load(os.path.join(reference, "block-tags.json"))
        missing = sorted(set(vanilla) - set(tags))
        added = []
        skipped = {}
        for name in missing:
            kept = []
            for value in values(vanilla[name]):
                if value.startswith("#"):
                    if value[1:] in vanilla:
                        kept.append(value)
                    else:
                        skipped[name] = skipped.get(name, 0) + 1
                elif value in blocks:
                    kept.append(value)
                else:
                    skipped[name] = skipped.get(name, 0) + 1
            tags[name] = json.dumps({"values": kept}, separators=(",", ":"), sort_keys=True)
            added.append(name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(tags, f, separators=(",", ":"), sort_keys=True)
            f.write("\n")
        print(f"{relative}: {len(tags)} tags, added {len(added)}")
        for name in added:
            if name in ("minecraft:washed_away_by_fluids", "minecraft:supports_vegetation"):
                print(f"  {name}: {len(values(tags[name]))} members")
        if skipped:
            print(f"  dropped members from {len(skipped)} tags")

    # Fluid tags: 26.3 reads `supports_lily_pad`, `supports_frogspawn` and
    # `supports_sugar_cane_adjacently` from tags, where 1.21.11 hard-codes the
    # fluid in code. The engine's names are 26.3's, so the tags must exist.
    relative = os.path.join("worldgen", "fluid_tags.json")
    path = os.path.join(root, relative)
    if os.path.exists(path):
        tags = load(path)
        vanilla = load(os.path.join(reference, "worldgen", "fluid_tags.json"))
        known = {"minecraft:empty"}
        for text in tags.values():
            known.update(value for value in values(text) if not value.startswith("#"))
        added = []
        for name in sorted(set(vanilla) - set(tags)):
            kept = []
            for value in values(vanilla[name]):
                if value.startswith("#"):
                    if value[1:] in tags or value[1:] in vanilla:
                        kept.append(value)
                elif value in known:
                    kept.append(value)
            tags[name] = json.dumps({"values": kept}, separators=(",", ":"), sort_keys=True)
            added.append(name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(tags, f, separators=(",", ":"), sort_keys=True)
            f.write("\n")
        print(f"{relative}: {len(tags)} tags, added {len(added)}")

    # The engine builds `FluidTags` from the per-tag files under
    # `data/minecraft/tags/fluid`, not from `worldgen/fluid_tags.json`; 1.21.11
    # ships only water and lava there. Copy 26.3's extra files with the values
    # 1.21.11 knows.
    fluid_dir = os.path.join(reference, "data", "minecraft", "tags", "fluid")
    target_dir = os.path.join(root, "data", "minecraft", "tags", "fluid")
    if os.path.isdir(fluid_dir) and os.path.isdir(target_dir):
        reference_names = {
            "minecraft:" + os.path.splitext(name)[0]
            for name in os.listdir(fluid_dir)
            if name.endswith(".json")
        }
        known = {"minecraft:empty"}
        shipped = set()
        for name in os.listdir(target_dir):
            if not name.endswith(".json"):
                continue
            shipped.add("minecraft:" + os.path.splitext(name)[0])
            known.update(
                value
                for value in load(os.path.join(target_dir, name)).get("values", [])
                if not value.startswith("#")
            )
        added = []
        for name in sorted(os.listdir(fluid_dir)):
            if not name.endswith(".json"):
                continue
            target = os.path.join(target_dir, name)
            if os.path.exists(target):
                continue
            kept = []
            for value in load(os.path.join(fluid_dir, name)).get("values", []):
                if value.startswith("#"):
                    if value[1:] in reference_names or value[1:] in shipped:
                        kept.append(value)
                elif value in known:
                    kept.append(value)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"values": kept}, f, separators=(",", ":"), sort_keys=True)
                f.write("\n")
            added.append("minecraft:" + os.path.splitext(name)[0])
        print(f"data/minecraft/tags/fluid: added {len(added)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
