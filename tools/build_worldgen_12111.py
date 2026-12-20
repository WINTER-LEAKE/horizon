"""Write a prepared 1.21.11 folder's worldgen bundles in 26.3's shape.

The game's chunk generator reads `worldgen/carvers.json`, `features.json` and
`placed_features.json`, which a 26.3 prepare writes from `worldgen/carver`,
`worldgen/feature` and `worldgen/placed_feature`. 1.21.11 stores the same data
as `worldgen/configured_carver` and `worldgen/configured_feature` with the
codec wrapper `{type, config}`; this script applies the conversions of
`horizon-port-pack`'s `upgrade` module (the 26.3 data pack upgrade) and writes
the three bundles beside the prepared resources.

Feature types 26.3 dropped for compositions of other features are taken from
the 26.3 prepared folder, which is the reference for what vanilla's own data
became. Pass `--reference` to point at it; without it those 16 features are
left as 1.21.11 types and the generator will not load them.

Usage:
    python3 tools/build_worldgen_12111.py [--root PATH] [--reference PATH]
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

# 26.2's patch features place like 26.3's `random_patch`.
PATCHES = ("random_patch", "flower", "no_bonemeal_flower")

# Block state provider names in 1.21.11 and 26.3.
PROVIDERS = {
    "simple_state_provider": "simple_state_provider",
    "weighted_state_provider": "weighted",
    "rotated_block_provider": "rotated",
    "randomized_int_state_provider": "randomized_int",
    "rule_based_state_provider": "rule_based",
    "noise_provider": "noise",
    "dual_noise_provider": "dual_noise",
    "noise_threshold_provider": "noise_threshold",
}

# Feature types 26.3 writes as compositions; their vanilla files are the
# conversion. `twisting_vines_bonemeal` has no 26.3 file and reuses the vine
# composition (one worldgen feature, not a placed one).
REPLACED = (
    "basalt_columns", "basalt_pillar", "desert_well", "dripstone_cluster",
    "forest_rock", "glowstone_blob", "ice_spike", "kelp", "sea_pickle",
    "seagrass", "twisting_vines", "weeping_vines",
)

REPLACED_FALLBACK = {"twisting_vines_bonemeal": "twisting_vines"}


def kind(value):
    """A type name without its `minecraft:` prefix."""
    t = value.get("type") if isinstance(value, dict) else None
    return t[len("minecraft:"):] if isinstance(t, str) and t.startswith("minecraft:") else t


def vanilla(name):
    return "minecraft:" + name


def states(value):
    """`{Name, Properties}` to 26.3's `{id, properties}` (or the bare id)."""
    if isinstance(value, dict):
        if isinstance(value.get("Name"), str) and set(value) <= {"Name", "Properties"}:
            properties = value.get("Properties")
            if isinstance(properties, dict) and properties:
                return {"id": value["Name"], "properties": properties}
            return value["Name"]
        return {k: states(v) for k, v in value.items()}
    if isinstance(value, list):
        return [states(v) for v in value]
    return value


def patch(config):
    """1.21.11's patch feature as 26.3's vanilla data spells it."""
    def integer(key, default):
        v = config.get(key, default)
        return v if isinstance(v, int) else default

    tries = integer("tries", 128)
    xz = integer("xz_spread", 7)
    y = integer("y_spread", 3)

    def trap(n):
        return {"type": "minecraft:trapezoid", "min": -n, "max": n, "plateau": 0}

    placement = [
        {"type": "minecraft:count", "count": tries},
        {"type": "minecraft:offset", "x": trap(xz), "y": trap(y), "z": trap(xz)},
    ]
    inner = config.get("feature")
    if isinstance(inner, dict):
        placed_feature = placed(inner)
        placement.extend(placed_feature.get("placement", []))
        feature = placed_feature.get("feature")
    else:
        feature = {"type": "minecraft:simple_random_selector", "features": [inner]}
    return {
        "type": "minecraft:simple_random_selector",
        "features": [{"feature": feature, "placement": placement}],
    }


def nether_forest_vegetation(config):
    """1.21.11's nether vegetation as 26.3's crimson/warped forest data."""
    def spread(key):
        v = config.get(key, 1)
        return max(1, v) if isinstance(v, int) else 1

    width = spread("spread_width")
    height = spread("spread_height")

    def trap(n):
        return {"type": "minecraft:trapezoid", "min": -n, "max": n, "plateau": 0}

    def on(tag):
        return {
            "type": "minecraft:block_predicate_filter",
            "predicate": {"type": "minecraft:matching_block_tag", "tag": tag},
        }

    nylium = on("minecraft:nylium")
    nylium["predicate"]["offset"] = [0, -1, 0]
    block = feature({
        "type": "minecraft:simple_block",
        "config": {"to_place": config.get("state_provider", {})},
    })
    return {
        "type": "minecraft:simple_random_selector",
        "features": [{
            "feature": block,
            "placement": [
                nylium,
                {"type": "minecraft:count", "count": width * width},
                {"type": "minecraft:offset", "x": trap(width - 1), "y": trap(height - 1),
                 "z": trap(width - 1)},
                on("minecraft:air"),
            ],
        }],
    }


def nested(value):
    if isinstance(value, dict):
        t = kind(value)
        if t in PROVIDERS:
            if t == "simple_state_provider":
                state = value.get("state", {})
                replacement = {"id": state} if isinstance(state, str) else state
                value.clear()
                value.update(replacement)
                return
            value["type"] = vanilla(PROVIDERS[t])
        if "placement" in value and "feature" in value:
            replacement = placed(value)
            value.clear()
            value.update(replacement)
            return
        for item in value.values():
            if isinstance(item, dict) and "config" in item and "type" in item:
                replacement = feature(item)
                item.clear()
                item.update(replacement)
            else:
                nested(item)
    elif isinstance(value, list):
        for item in value:
            nested(item)


def tree_soil(value):
    if not isinstance(value, dict):
        return
    if "dirt_provider" not in value:
        return
    dirt_provider = value.pop("dirt_provider")
    force_dirt = value.pop("force_dirt", False) is True
    if "below_trunk_provider" in value:
        return
    if force_dirt:
        value["below_trunk_provider"] = dirt_provider
    elif dirt_provider in ({"id": "minecraft:dirt"}, {"id": "minecraft:dirt", "properties": {}}):
        value["below_trunk_provider"] = "minecraft:soil_beneath_tree"
    else:
        value["below_trunk_provider"] = {
            "type": "minecraft:rule_based",
            "rules": [{
                "if_true": {"type": "minecraft:not", "predicate": {
                    "type": "minecraft:matching_block_tag",
                    "tag": "minecraft:cannot_replace_below_tree_trunk",
                }},
                "then": dirt_provider,
            }],
        }


def feature(value):
    """A configured feature in 26.3's shape."""
    if not isinstance(value, dict):
        return value
    t = kind(value)
    if t is None:
        return value
    if t in PATCHES:
        return patch(value.get("config", {}))
    if t == "nether_forest_vegetation":
        return nether_forest_vegetation(value.get("config", {}))
    converted = {"type": value["type"]}
    config = value.get("config")
    if isinstance(config, dict):
        converted.update(config)
    converted = states(converted)
    nested(converted)
    if t == "tree":
        tree_soil(converted)
    if t in ("huge_red_mushroom", "huge_brown_mushroom") and "can_place_on" not in converted:
        colour = "red" if t == "huge_red_mushroom" else "brown"
        converted["can_place_on"] = {
            "type": "minecraft:matching_block_tag",
            "tag": f"minecraft:huge_{colour}_mushroom_can_place_on",
        }
    return converted


def placement(modifier):
    if kind(modifier) != "random_offset":
        return
    xz = modifier.get("xz_spread", 0)
    y = modifier.get("y_spread", 0)
    modifier.clear()
    modifier.update({"type": "minecraft:offset", "x": xz, "y": y, "z": xz})


def placed(value):
    """A placed feature in 26.3's shape."""
    converted = states(value)
    if isinstance(converted.get("feature"), dict):
        converted["feature"] = feature(converted["feature"])
    for modifier in converted.get("placement", []):
        placement(modifier)
    return converted


def carver(value):
    """A configured carver in 26.3's shape (as `upgrade::registries::carver`)."""
    t = kind(value)
    if t is None or not isinstance(value.get("config"), dict):
        return value
    config = dict(value["config"])
    config.pop("debug_settings", None)
    config.pop("lava_level", None)
    config.pop("replaceable", None)
    y_scale = config.pop("yScale", None)
    converted = {}
    if t in ("cave", "nether_cave"):
        nether = t == "nether_cave"
        converted["type"] = "minecraft:cave"
        converted["count"] = {
            "type": "minecraft:very_biased_to_bottom", "min_inclusive": 0,
            "max_inclusive": 9 if nether else 14,
        }
        converted["thickness"] = (
            {"type": "minecraft:trapezoid", "min": 0.0, "max": 6.0, "plateau": 2.0}
            if nether else
            {"type": "minecraft:trapezoid", "min": 0.0, "max": 3.0, "plateau": 1.0}
        )
        if nether:
            converted["start_vertical_radius_multiplier"] = 5.0
        else:
            converted["weird_thickness_bias"] = True
        if y_scale is not None:
            converted["room_vertical_radius_multiplier"] = y_scale
    elif t == "canyon":
        converted["type"] = "minecraft:canyon"
        if y_scale is not None and isinstance(config.get("shape"), dict):
            config["shape"]["y_scale"] = y_scale
    else:
        converted["type"] = value["type"]
    converted.update(config)
    return states(converted)


def load_object(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_bundle(path, entries):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({k: json.dumps(v, separators=(",", ":"), sort_keys=True)
                   for k, v in sorted(entries.items())}, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")


def read_folder(folder):
    if not os.path.isdir(folder):
        return {}
    out = {}
    for name in sorted(os.listdir(folder)):
        if name.endswith(".json") and not name.startswith("."):
            out[os.path.splitext(name)[0]] = load_object(os.path.join(folder, name))
    return out


def add_tag(tags, name, values):
    if name in tags:
        return False
    tags[name] = json.dumps({"values": values}, separators=(",", ":"), sort_keys=True)
    return True


def fix_tags(root, report):
    """Add the 26.3 tags the replacement features name (their members all exist in 1.21.11)."""
    values = {
        "minecraft:mud": ["minecraft:mud", "minecraft:muddy_mangrove_roots"],
        "minecraft:moss_blocks": ["minecraft:moss_block", "minecraft:pale_moss_block"],
        "minecraft:grass_blocks": ["minecraft:grass_block", "minecraft:podzol", "minecraft:mycelium"],
        "minecraft:substrate_overworld": [
            "#minecraft:dirt", "#minecraft:mud", "#minecraft:moss_blocks", "#minecraft:grass_blocks",
        ],
        "minecraft:forest_rock_can_place_on": [
            "#minecraft:substrate_overworld", "#minecraft:base_stone_overworld",
        ],
        "minecraft:ice_spike_replaceable": [
            "#minecraft:substrate_overworld", "minecraft:snow_block", "minecraft:ice",
        ],
    }
    for path in (os.path.join(root, "block-tags.json"),
                 os.path.join(root, "worldgen", "block_tags.json")):
        if not os.path.exists(path):
            continue
        tags = load_object(path)
        added = [name for name, members in values.items() if add_tag(tags, name, members)]
        if added:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(tags, f, separators=(",", ":"), sort_keys=True)
                f.write("\n")
        report.append(f"{os.path.relpath(path, root)}: added {', '.join(added) or 'nothing'}")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=DEFAULT_ROOT, help="prepared 1.21.11 folder")
    parser.add_argument("--reference", default=DEFAULT_REFERENCE,
                        help="prepared 26.3 folder, for features 26.3 rewrote")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    reference = os.path.abspath(args.reference)
    data = os.path.join(root, "data", "minecraft", "worldgen")
    out = os.path.join(root, "worldgen")
    if not os.path.isdir(data):
        parser.error(f"no 1.21.11 worldgen data at {data}")
    os.makedirs(out, exist_ok=True)

    # Carvers.
    carvers = {f"minecraft:{name}": carver(v)
               for name, v in read_folder(os.path.join(data, "configured_carver")).items()}
    write_bundle(os.path.join(out, "carvers.json"), carvers)

    # Configured features.
    features_in = read_folder(os.path.join(data, "configured_feature"))
    reference_features = read_folder(os.path.join(reference, "data", "minecraft", "worldgen", "feature"))
    features = {}
    replaced = []
    for name, value in features_in.items():
        t = kind(value)
        if t in REPLACED or name in REPLACED_FALLBACK:
            source = name if name in reference_features else REPLACED_FALLBACK.get(name)
            if source in reference_features:
                features[f"minecraft:{name}"] = reference_features[source]
                replaced.append(name)
                continue
            print(f"warning: no 26.3 file for replaced feature {name}", file=sys.stderr)
        features[f"minecraft:{name}"] = feature(value)
    write_bundle(os.path.join(out, "features.json"), features)

    # Placed features: 26.3's own placement for a replaced feature, else 1.21.11's converted.
    placed_in = read_folder(os.path.join(data, "placed_feature"))
    reference_placed = read_folder(os.path.join(reference, "data", "minecraft", "worldgen", "placed_feature"))
    placed_features = {}
    for name, value in placed_in.items():
        if name in replaced and name in reference_placed:
            placed_features[f"minecraft:{name}"] = reference_placed[name]
        else:
            placed_features[f"minecraft:{name}"] = placed(value)
    for name in replaced:
        if name not in placed_features and name in reference_placed:
            placed_features[f"minecraft:{name}"] = reference_placed[name]
    write_bundle(os.path.join(out, "placed_features.json"), placed_features)

    # 26.3 tree and flower features name these providers by id; 1.21.11 keeps the
    # same compositions inline and has no provider registry to convert.
    providers_path = os.path.join(reference, "worldgen", "state_providers.json")
    providers = load_object(providers_path) if os.path.exists(providers_path) else {}
    if providers:
        with open(os.path.join(out, "state_providers.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(providers, f, separators=(",", ":"), sort_keys=True)
            f.write("\n")

    report = [f"carvers: {len(carvers)}", f"features: {len(features)} of {len(features_in)}",
              f"placed features: {len(placed_features)} of {len(placed_in)}",
              f"state providers: {len(providers)}",
              f"replaced from 26.3: {', '.join(sorted(replaced)) or 'none'}"]
    fix_tags(root, report)
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
