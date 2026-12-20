# Horizon — WINTER Edition (Minecraft 1.21.11)

This repository contains the source code for **Horizon 1.21.11 Winter Edition**,
the Windows x64 build distributed on the WINTER site. It is a modified fork of
[Cha0sCollective/Horizon](https://github.com/Cha0sCollective/Horizon) based on
upstream commit `ae632edf48f6cae3ba52a5c81523ec712488c9cc` (Horizon 26.3), retargeted
from Minecraft 26.3 to Minecraft 1.21.11.

## License and attribution

Horizon is licensed under the **GNU Lesser General Public License v3.0**; see
`LICENSE` and `LICENSES/`. Upstream copyright notices and `THIRD_PARTY_NOTICES.md`
are retained. WINTER's modifications to Horizon are released under the same
LGPL-3.0 license.

This repository contains source code only. It does **not** include Minecraft game
files, assets, jars, native libraries, compiled binaries, launcher installers or
build output. You need your own legally purchased copy of Minecraft: Java Edition
(version 1.21.11 assets/data) to build and run the client. Build steps are in
`docs/native-client.md` (upstream guide) and require a Rust toolchain.

## What the WINTER Edition changes

- **Version pins:** Minecraft `1.21.11`, protocol `774`, data version `4671`,
  resource pack `75.0` and data pack `94.1` in `crates/horizon-core/src/version.rs`.
- **Protocol and client-session adaptations:** updates across
  `crates/horizon-protocol` for 1.21.11 packets, registry data, translation and
  client-session handling.
- **World, items and registry compatibility:** 1.21.11 block/item/entity data,
  worldgen state providers, trade tables, compatibility tags and fixes across
  `crates/horizon-world`, `crates/horizon-items`, `crates/horizon-client` and
  `crates/horizon-server`.
- **Prepare/staging pipeline:** new 1.21.11 inputs under `crates/horizon-prepare`
  (`compat_tags_12111.rs`, `state_providers_12111.rs`, `trades.rs`,
  `worldgen_12111.rs` and the `synthesize` example) plus utility scripts under
  `tools/` used to generate and remap compatibility data.
- **Client/runtime fixes:** rendering, movement, entity, menu, LAN, save-format
  and administration updates plus their tests for the 1.21.11 target.
- **Local test helpers:** `tools/hz-login.ps1` starts the client from a session
  file without storing tokens in the repository; it is not required to build.

## Source layout

The tree follows upstream Horizon: `crates/` (Rust workspace), `mods/` (Java
parity oracles and mod API), `tools/`, `docs/`, `packaging/`, `launcher/`,
`tests/`, `third_party/`, `LICENSES/` and CI configuration under `.github/`.

## Building

Follow `docs/native-client.md` and the workspace `Cargo.toml`. A typical release
build is produced with Cargo from the repository root, but no prebuilt binary is
included here. The playable Windows package is published on the WINTER site.

## Notes

- `*.jar`, decompiled game content, local resource packs, caches, saves, logs
  and `target/` are ignored by `.gitignore` and are not part of the source.
- Upstream community links (Discord, docs, download) refer to upstream Horizon;
  this fork is maintained by WINTER-LEAKE.
- `.github/workflows/` is omitted from this mirror because the publishing token
  does not have GitHub's `workflow` scope; the CI workflow definitions remain
  available in the upstream repository. All source and license files are present.
