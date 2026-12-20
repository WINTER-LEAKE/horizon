//! 1.21.11's world generation registries in 26.3's shape.
//!
//! 1.21.11 stores configured carvers and features under `worldgen/configured_carver`
//! and `worldgen/configured_feature` with the wrapper `{type, config}`; 26.3
//! flattened them into `worldgen/carver` and `worldgen/feature` and reads block
//! states as `{id, properties}`. These are the conversions of
//! `horizon-port-pack`'s `upgrade` module, the same ones vanilla's data pack went
//! through, applied when a prepared folder only has 1.21.11's registries.
//!
//! Feature types 26.3 dropped for compositions of other features (`seagrass`,
//! `kelp`, `basalt_columns`...) have no conversion here: their replacements are
//! taken from a 26.3 prepared folder when one is beside this one, and reported
//! otherwise. `twisting_vines_bonemeal` reuses 26.3's `twisting_vines`.

use crate::pyjson::{self, Value};
use std::collections::BTreeMap;

/// 1.21.11's patch features place exactly like 26.3's `random_patch`.
const PATCHES: [&str; 3] = ["random_patch", "flower", "no_bonemeal_flower"];

/// Block state provider names in 1.21.11 and 26.3.
const PROVIDERS: [(&str, &str); 8] = [
    ("simple_state_provider", "simple_state_provider"),
    ("weighted_state_provider", "weighted"),
    ("rotated_block_provider", "rotated"),
    ("randomized_int_state_provider", "randomized_int"),
    ("rule_based_state_provider", "rule_based"),
    ("noise_provider", "noise"),
    ("dual_noise_provider", "dual_noise"),
    ("noise_threshold_provider", "noise_threshold"),
];

/// Feature types 26.3 writes as compositions of other features.
const REPLACED: [&str; 12] = [
    "basalt_columns",
    "basalt_pillar",
    "desert_well",
    "dripstone_cluster",
    "forest_rock",
    "glowstone_blob",
    "ice_spike",
    "kelp",
    "sea_pickle",
    "seagrass",
    "twisting_vines",
    "weeping_vines",
];

/// The 1.21.11 feature whose 26.3 file is a composition, if the names differ.
fn replacement(name: &str) -> &str {
    if name == "twisting_vines_bonemeal" {
        "twisting_vines"
    } else {
        name
    }
}

fn kind(value: &Value) -> Option<&str> {
    let t = value.get("type")?.as_str()?;
    Some(t.strip_prefix("minecraft:").unwrap_or(t))
}

fn string(name: &str) -> Value {
    Value::Str(format!("minecraft:{name}"))
}

fn object(entries: Vec<(&str, Value)>) -> Value {
    Value::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.to_owned(), value))
            .collect(),
    )
}

fn trap(n: i64) -> Value {
    object(vec![
        ("type", string("trapezoid")),
        ("min", Value::Int((-n).to_string())),
        ("max", Value::Int(n.to_string())),
        ("plateau", Value::Int("0".into())),
    ])
}

fn integer(value: Option<&Value>, default: i64) -> i64 {
    value.and_then(Value::as_i64).unwrap_or(default)
}

fn remove(value: &mut Value, key: &str) -> Option<Value> {
    let Value::Object(fields) = value else {
        return None;
    };
    let at = fields.iter().position(|(k, _)| k == key)?;
    Some(fields.remove(at).1)
}

/// `{Name, Properties}` to 26.3's `{id, properties}` (or the bare id).
pub(crate) fn states(value: &Value) -> Value {
    match value {
        Value::Object(fields) => {
            let named = fields.len() <= 2
                && fields.iter().all(|(k, _)| k == "Name" || k == "Properties")
                && value.get("Name").and_then(Value::as_str).is_some();
            if named {
                let name = value.get("Name").cloned().unwrap_or(Value::Null);
                match value.get("Properties") {
                    Some(Value::Object(properties)) if !properties.is_empty() => object(vec![
                        ("id", name),
                        ("properties", Value::Object(properties.clone())),
                    ]),
                    _ => name,
                }
            } else {
                Value::Object(fields.iter().map(|(k, v)| (k.clone(), states(v))).collect())
            }
        }
        Value::Array(values) => Value::Array(values.iter().map(states).collect()),
        other => other.clone(),
    }
}

/// Inside a feature: providers, inline placed features and nested features.
fn nested(value: &mut Value) {
    let provider = kind(value).and_then(|t| PROVIDERS.iter().find(|(from, _)| *from == t).copied());
    if let Some((from, to)) = provider {
        if from == "simple_state_provider" {
            // A direct provider is a state object: a bare string would name a
            // provider in its registry instead.
            let state = remove(value, "state").unwrap_or(Value::Null);
            *value = match state {
                Value::Str(_) => object(vec![("id", state)]),
                other => other,
            };
            return;
        }
        value.insert("type", string(to));
    }
    if value.get("placement").is_some() && value.get("feature").is_some() {
        *value = placed(value);
        return;
    }
    match value {
        Value::Object(fields) => {
            for (_, item) in fields.iter_mut() {
                if item.get("config").is_some() && item.get("type").is_some() {
                    let converted = feature(item);
                    *item = converted;
                } else {
                    nested(item);
                }
            }
        }
        Value::Array(values) => values.iter_mut().for_each(nested),
        _ => {}
    }
}

/// 1.21.11's patch feature as 26.3's vanilla data spells it.
fn patch(config: &Value) -> Value {
    let tries = integer(config.get("tries"), 128);
    let xz = integer(config.get("xz_spread"), 7);
    let y = integer(config.get("y_spread"), 3);
    let mut placement = vec![
        object(vec![
            ("type", string("count")),
            ("count", Value::Int(tries.to_string())),
        ]),
        object(vec![
            ("type", string("offset")),
            ("x", trap(xz)),
            ("y", trap(y)),
            ("z", trap(xz)),
        ]),
    ];
    let inner = config.get("feature").cloned().unwrap_or(Value::Null);
    let (feature, inner_placement) = if matches!(&inner, Value::Object(_)) {
        let placed = placed(&inner);
        (
            placed.get("feature").cloned().unwrap_or(Value::Null),
            placed.get("placement").cloned(),
        )
    } else {
        (
            object(vec![
                ("type", string("simple_random_selector")),
                ("features", Value::Array(vec![inner])),
            ]),
            None,
        )
    };
    if let Some(Value::Array(modifiers)) = inner_placement {
        placement.extend(modifiers);
    }
    object(vec![
        ("type", string("simple_random_selector")),
        (
            "features",
            Value::Array(vec![object(vec![
                ("feature", feature),
                ("placement", Value::Array(placement)),
            ])]),
        ),
    ])
}

/// 1.21.11's nether vegetation as 26.3's crimson/warped forest data.
fn nether_forest_vegetation(config: &Value) -> Value {
    let spread = |key: &str| integer(config.get(key), 1).max(1);
    let (width, height) = (spread("spread_width"), spread("spread_height"));
    let on = |tag: &str| {
        object(vec![
            ("type", string("block_predicate_filter")),
            (
                "predicate",
                object(vec![
                    ("type", string("matching_block_tag")),
                    ("tag", string(tag)),
                ]),
            ),
        ])
    };
    let mut nylium = on("nylium");
    if let Value::Object(fields) = &mut nylium {
        if let Some((_, Value::Object(predicate))) =
            fields.iter_mut().find(|(k, _)| k == "predicate")
        {
            predicate.push((
                "offset".into(),
                Value::Array(vec![
                    Value::Int("0".into()),
                    Value::Int("-1".into()),
                    Value::Int("0".into()),
                ]),
            ));
        }
    }
    let block = feature(&object(vec![
        ("type", string("simple_block")),
        (
            "config",
            object(vec![(
                "to_place",
                config.get("state_provider").cloned().unwrap_or(Value::Null),
            )]),
        ),
    ]));
    object(vec![
        ("type", string("simple_random_selector")),
        (
            "features",
            Value::Array(vec![object(vec![
                ("feature", block),
                (
                    "placement",
                    Value::Array(vec![
                        nylium,
                        object(vec![
                            ("type", string("count")),
                            ("count", Value::Int((width * width).to_string())),
                        ]),
                        object(vec![
                            ("type", string("offset")),
                            ("x", trap(width - 1)),
                            ("y", trap(height - 1)),
                            ("z", trap(width - 1)),
                        ]),
                        on("air"),
                    ]),
                ),
            ])]),
        ),
    ])
}

/// `placeBelowTrunkBlock`: 26.3 takes the soil as a provider, not a hard-coded block.
fn tree_soil(value: &mut Value) {
    let Some(dirt_provider) = remove(value, "dirt_provider") else {
        return;
    };
    let force_dirt = matches!(remove(value, "force_dirt"), Some(Value::Bool(true)));
    if value.get("below_trunk_provider").is_some() {
        return;
    }
    let dirt = object(vec![("id", string("dirt"))]);
    let dirt_empty = object(vec![
        ("id", string("dirt")),
        ("properties", Value::Object(Vec::new())),
    ]);
    let provider = if force_dirt {
        dirt_provider
    } else if dirt_provider == dirt
        || dirt_provider == dirt_empty
        || dirt_provider == Value::Str("minecraft:dirt".into())
    {
        Value::Str("minecraft:soil_beneath_tree".into())
    } else {
        object(vec![
            ("type", string("rule_based")),
            (
                "rules",
                Value::Array(vec![object(vec![
                    (
                        "if_true",
                        object(vec![
                            ("type", string("not")),
                            (
                                "predicate",
                                object(vec![
                                    ("type", string("matching_block_tag")),
                                    ("tag", string("cannot_replace_below_tree_trunk")),
                                ]),
                            ),
                        ]),
                    ),
                    ("then", dirt_provider),
                ])]),
            ),
        ])
    };
    value.insert("below_trunk_provider", provider);
}

/// A configured feature in 26.3's shape: `config` unwrapped, providers renamed,
/// nested features and placements upgraded, the tree's soil a provider.
pub(crate) fn feature(value: &Value) -> Value {
    let Some(t) = kind(value) else {
        return value.clone();
    };
    if PATCHES.contains(&t) {
        return patch(value.get("config").unwrap_or(&Value::Null));
    }
    if t == "nether_forest_vegetation" {
        return nether_forest_vegetation(value.get("config").unwrap_or(&Value::Null));
    }
    let mut converted = object(vec![(
        "type",
        value.get("type").cloned().unwrap_or(Value::Null),
    )]);
    if let Some(Value::Object(config)) = value.get("config") {
        for (k, v) in config {
            converted.insert(k, v.clone());
        }
    }
    converted = states(&converted);
    nested(&mut converted);
    if t == "tree" {
        tree_soil(&mut converted);
    }
    if matches!(t, "huge_red_mushroom" | "huge_brown_mushroom")
        && converted.get("can_place_on").is_none()
    {
        let colour = if t == "huge_red_mushroom" {
            "red"
        } else {
            "brown"
        };
        converted.insert(
            "can_place_on",
            object(vec![
                ("type", string("matching_block_tag")),
                (
                    "tag",
                    string(&format!("huge_{colour}_mushroom_can_place_on")),
                ),
            ]),
        );
    }
    converted
}

/// `random_offset` became `offset` with one provider per axis.
fn modifier(value: &mut Value) {
    if kind(value) != Some("random_offset") {
        return;
    }
    let xz = value
        .get("xz_spread")
        .cloned()
        .unwrap_or(Value::Int("0".into()));
    let y = value
        .get("y_spread")
        .cloned()
        .unwrap_or(Value::Int("0".into()));
    *value = object(vec![
        ("type", string("offset")),
        ("x", xz.clone()),
        ("y", y),
        ("z", xz),
    ]);
}

/// A placed feature in 26.3's shape: its inline feature converted, its modifiers renamed.
pub(crate) fn placed(value: &Value) -> Value {
    let mut converted = states(value);
    if matches!(converted.get("feature"), Some(Value::Object(_))) {
        let feature = feature(converted.get("feature").unwrap_or(&Value::Null));
        converted.insert("feature", feature);
    }
    if let Value::Object(fields) = &mut converted {
        if let Some((_, Value::Array(modifiers))) =
            fields.iter_mut().find(|(k, _)| k == "placement")
        {
            for m in modifiers {
                modifier(m);
            }
        }
    }
    converted
}

/// A configured carver in 26.3's shape: cave carvers hard-coded their count,
/// thickness and room depth, and 26.3's canyon keeps `y_scale` in its shape.
pub(crate) fn carver(value: &Value) -> Value {
    let Some(t) = kind(value) else {
        return value.clone();
    };
    let Some(Value::Object(config)) = value.get("config") else {
        return value.clone();
    };
    let mut config = config.clone();
    let mut keep = |key: &str| {
        let at = config.iter().position(|(k, _)| k == key)?;
        Some(config.remove(at))
    };
    keep("debug_settings");
    keep("lava_level");
    keep("replaceable");
    let y_scale = keep("yScale").map(|(_, v)| v);
    let mut converted = Vec::new();
    match t {
        "cave" | "nether_cave" => {
            let nether = t == "nether_cave";
            let max_inclusive = if nether { "9" } else { "14" };
            converted.push(("type".into(), string("cave")));
            converted.push((
                "count".into(),
                object(vec![
                    ("type", string("very_biased_to_bottom")),
                    ("min_inclusive", Value::Int("0".into())),
                    ("max_inclusive", Value::Int(max_inclusive.into())),
                ]),
            ));
            converted.push((
                "thickness".into(),
                if nether {
                    object(vec![
                        ("type", string("trapezoid")),
                        ("min", Value::Float(0.0)),
                        ("max", Value::Float(6.0)),
                        ("plateau", Value::Float(2.0)),
                    ])
                } else {
                    object(vec![
                        ("type", string("trapezoid")),
                        ("min", Value::Float(0.0)),
                        ("max", Value::Float(3.0)),
                        ("plateau", Value::Float(1.0)),
                    ])
                },
            ));
            if nether {
                converted.push(("start_vertical_radius_multiplier".into(), Value::Float(5.0)));
            } else {
                converted.push(("weird_thickness_bias".into(), Value::Bool(true)));
            }
            if let Some(scale) = y_scale {
                converted.push(("room_vertical_radius_multiplier".into(), scale));
            }
        }
        "canyon" => {
            converted.push(("type".into(), string("canyon")));
            if let Some(scale) = y_scale {
                if let Some((_, Value::Object(shape))) =
                    config.iter_mut().find(|(k, _)| k == "shape")
                {
                    shape.push(("y_scale".into(), scale));
                }
            }
        }
        _ => converted.push((
            "type".into(),
            value.get("type").cloned().unwrap_or(Value::Null),
        )),
    }
    converted.extend(config);
    states(&Value::Object(converted))
}

/// `minecraft:<path>` names of a registry bundle of 1.21.11 JSON texts.
fn names(resources: &Value) -> Vec<String> {
    resources
        .as_object()
        .map(|entries| entries.iter().map(|(k, _)| k.clone()).collect())
        .unwrap_or_default()
}

/// The 26.3 bundle for `resources` (a 1.21.11 registry), keeping 26.3's own
/// files for the feature types it replaced.
pub(crate) fn upgrade_features(
    resources: &Value,
    reference: Option<&BTreeMap<String, String>>,
    replaced: &mut Vec<String>,
) -> Result<BTreeMap<String, String>, String> {
    let mut out = BTreeMap::new();
    for name in names(resources) {
        let Value::Str(text) = resources.get(&name).unwrap_or(&Value::Null) else {
            return Err(format!("{name} is not a JSON text"));
        };
        let value = pyjson::loads(text)?;
        let path = name.strip_prefix("minecraft:").unwrap_or(&name).to_owned();
        let t = kind(&value).unwrap_or("");
        let from_reference = (REPLACED.contains(&t) || path == "twisting_vines_bonemeal")
            .then(|| reference.and_then(|r| r.get(&format!("minecraft:{}", replacement(&path)))));
        if let Some(Some(text)) = from_reference {
            replaced.push(path.clone());
            out.insert(name.clone(), text.clone());
            continue;
        }
        out.insert(
            name.clone(),
            pyjson::dumps(&feature(&value), &pyjson::COMPACT),
        );
    }
    Ok(out)
}

/// The placed feature bundle: 26.3's own placement for a replaced feature,
/// otherwise 1.21.11's converted.
pub(crate) fn upgrade_placed(
    resources: &Value,
    reference: Option<&BTreeMap<String, String>>,
    replaced: &[String],
) -> Result<BTreeMap<String, String>, String> {
    let mut out = BTreeMap::new();
    for name in names(resources) {
        let Value::Str(text) = resources.get(&name).unwrap_or(&Value::Null) else {
            return Err(format!("{name} is not a JSON text"));
        };
        let path = name.strip_prefix("minecraft:").unwrap_or(&name);
        if replaced.iter().any(|r| r.as_str() == path) {
            if let Some(text) = reference.and_then(|r| r.get(&name)) {
                out.insert(name.clone(), text.clone());
                continue;
            }
        }
        out.insert(
            name.clone(),
            pyjson::dumps(&placed(&pyjson::loads(text)?), &pyjson::COMPACT),
        );
    }
    Ok(out)
}

/// The carver bundle from 1.21.11's configured carvers.
pub(crate) fn upgrade_carvers(resources: &Value) -> Result<BTreeMap<String, String>, String> {
    let mut out = BTreeMap::new();
    for name in names(resources) {
        let Value::Str(text) = resources.get(&name).unwrap_or(&Value::Null) else {
            return Err(format!("{name} is not a JSON text"));
        };
        out.insert(
            name,
            pyjson::dumps(&carver(&pyjson::loads(text)?), &pyjson::COMPACT),
        );
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Noise settings
// ---------------------------------------------------------------------------

/// A density reference or inline function from a 1.21.11 setting's router.
fn density(router: &Value, key: &str) -> Value {
    router.get(key).cloned().unwrap_or(Value::Float(0.0))
}

fn constant(value: f64) -> Value {
    Value::Float(value)
}

fn y() -> Value {
    string("y")
}

fn binary(kind: &str, left: Value, right: Value) -> Value {
    object(vec![
        ("type", string(kind)),
        ("left", left),
        ("right", right),
    ])
}

fn unary(kind: &str, input: Value) -> Value {
    object(vec![("type", string(kind)), ("input", input)])
}

fn clamped(input: Value, min: f64, max: f64) -> Value {
    object(vec![
        ("type", string("clamp")),
        ("input", input),
        ("min", constant(min)),
        ("max", constant(max)),
    ])
}

fn range_choice(input: Value, min: f64, max: f64, inside: Value, outside: Value) -> Value {
    object(vec![
        ("type", string("range_choice")),
        ("input", input),
        ("min_inclusive", constant(min)),
        ("max_exclusive", constant(max)),
        ("when_in_range", inside),
        ("when_out_of_range", outside),
    ])
}

/// 1.21.11's `OreVeinifier` as the 26.3 material rules that replace it: a
/// copper vein above y=0 and an iron vein below, both from the router's vein
/// toggle, ridged and gap densities, followed by the setting's surface rule.
fn ore_vein_rules(router: &Value, surface: Value) -> Value {
    let toggle = density(router, "vein_toggle");
    let ridged = density(router, "vein_ridged");
    let gap = density(router, "vein_gap");
    let types = [
        (
            "copper_ore",
            "raw_copper_block",
            "granite",
            0.0,
            50.0,
            false,
        ),
        (
            "deepslate_iron_ore",
            "raw_iron_block",
            "tuff",
            -60.0,
            -8.0,
            true,
        ),
    ];
    let mut sequence = Vec::with_capacity(types.len() + 1);
    for (ore, raw, filler, min_y, max_y, negate) in types {
        let veininess = if negate {
            unary("negate", toggle.clone())
        } else {
            toggle.clone()
        };
        // clampedMap(min(max_y - y, y - min_y), 0, 20, -0.2, 0)
        let edge = binary(
            "add",
            binary(
                "mul",
                clamped(
                    binary(
                        "min",
                        binary("sub", constant(max_y), y()),
                        binary("sub", y(), constant(min_y)),
                    ),
                    0.0,
                    20.0,
                ),
                constant(0.01),
            ),
            constant(-0.2),
        );
        let vein_density = range_choice(
            y(),
            min_y,
            max_y + 1.0,
            range_choice(
                ridged.clone(),
                -1_000_000.0,
                0.0,
                range_choice(
                    binary("add", binary("sub", veininess, constant(0.4)), edge),
                    0.0,
                    1_000_000.0,
                    constant(0.7),
                    constant(-1.0),
                ),
                constant(-1.0),
            ),
            constant(-1.0),
        );
        // clampedMap(|toggle|, 0.4, 0.6, 0.1, 0.3)
        let richness = binary(
            "add",
            clamped(unary("abs", toggle.clone()), 0.4, 0.6),
            constant(-0.3),
        );
        sequence.push(object(vec![
            ("type", string("ore_vein")),
            ("ore_block", string(ore)),
            ("raw_ore_block", string(raw)),
            ("filler_block", string(filler)),
            ("raw_ore_chance", constant(0.02)),
            ("density", vein_density),
            ("richness", richness),
            ("filler_gap", binary("sub", constant(-0.3), gap.clone())),
        ]));
    }
    sequence.push(surface);
    object(vec![
        ("type", string("sequence")),
        ("sequence", Value::Array(sequence)),
    ])
}

/// 1.21.11's noise setting in 26.3's shape: the aquifer roots move out of the
/// router into `aquifers`, the preliminary surface root becomes the chunk
/// surface root, the final density gains the beardifier vanilla adds in code,
/// and the ore vein switch becomes material rules. Returns whether anything
/// changed.
pub(crate) fn noise_setting(setting: &mut Value) -> bool {
    let Some(mut router) = setting.get("noise_router").cloned() else {
        return false;
    };
    let mut changed = false;
    let aquifers = match setting.get("aquifers_enabled") {
        Some(Value::Bool(enabled)) => *enabled,
        Some(_) => false,
        None => true,
    };
    if aquifers && setting.get("aquifers").is_none() {
        // 26.3's deep dark test: no aquifer where erosion < -0.225 and
        // depth > 0.9 (positive excludes).
        let exclusion = binary(
            "min",
            binary("sub", constant(-0.225), density(&router, "erosion")),
            binary(
                "max",
                binary("sub", density(&router, "depth"), constant(0.9)),
                constant(0.0),
            ),
        );
        setting.insert(
            "aquifers",
            object(vec![
                ("barrier", density(&router, "barrier")),
                ("exclusion", exclusion),
                (
                    "fluid_level_floodedness",
                    density(&router, "fluid_level_floodedness"),
                ),
                ("fluid_level_spread", density(&router, "fluid_level_spread")),
                ("lava", density(&router, "lava")),
                (
                    "surface_level",
                    density(&router, "preliminary_surface_level"),
                ),
            ]),
        );
        changed = true;
    }
    if router.get("chunk_surface_level").is_none() {
        router.insert(
            "chunk_surface_level",
            object(vec![
                ("type", string("interpolated")),
                ("cell_size_xz", Value::Int("16".into())),
                ("cell_size_y", Value::Int("1".into())),
                ("input", density(&router, "preliminary_surface_level")),
            ]),
        );
        changed = true;
    }
    if let Some(final_density) = router.get("final_density").cloned() {
        let text = pyjson::dumps(&final_density, &pyjson::COMPACT);
        if !text.contains("beardifier") {
            router.insert(
                "final_density",
                binary(
                    "add",
                    final_density,
                    object(vec![("type", string("beardifier"))]),
                ),
            );
            changed = true;
        }
    }
    if changed {
        setting.insert("noise_router", router);
    }
    changed
}

/// A setting's surface rule, with 1.21.11's ore veins in front when
/// `ore_veins_enabled` is on.
pub(crate) fn material_rule(setting: &Value, surface: Value) -> Value {
    if !matches!(setting.get("ore_veins_enabled"), Some(Value::Bool(true))) {
        return surface;
    }
    let router = setting.get("noise_router").cloned().unwrap_or(Value::Null);
    ore_vein_rules(&router, surface)
}
