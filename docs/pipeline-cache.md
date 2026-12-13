# Pipeline cache, warmup and catalog

How HWDER keeps compiled graphics pipelines between runs. For what a player sees (hitches in the first
minutes on a fresh install) see [Playing HWDER](playing.md#the-first-minutes-on-a-fresh-install-can-hitch).

## Pipeline warmup (`pipeline_warmup.bin`)

Successful graphics pipelines are recorded with their shader code and binding metadata in
`pipeline_warmup.bin`. A compatible file prebuilds those recipes on the single pipeline
worker before the startup screen and guest boot. Warmed results are reused only after
fresh live translation exactly matches the saved shader and metadata. Absent or incompatible
files leave startup lazy. `HWDER_PIPELINE_PREWARM=0` disables early prebuilding for comparison
while continuing to record successful live pipelines. The file is disposable; delete it to
start fresh. Logs report startup costs, completion before the first live draw, adoption,
mismatches, failures and recording. Performance and visual acceptance require matched runs.

## Metadata pipeline catalog prototype

`pipeline_catalog.bin` is a separate metadata-only format for collecting the pipelines observed on a named stage/route. Set `HWDER_PIPELINE_CATALOG_RECORD=sealed-grounds` for a collection run. Successful requested graphics pipelines periodically export their shader resource locators, SHA256 identities, translation settings and complete static pipeline state. The scope name describes the run; it does not promise complete stage or game coverage. No game shader code, SPIR-V, native pipeline cache or key material is exported. Keep `pipeline_warmup.bin` private: it contains compiled shader code and is **not** this catalog.

With a compatible catalog beside the executable, startup first lets you select your game, then resolves the original programs from **your selected local NSP or extracted RomFS**, verifies their contents and translates/compiles locally. The graphics preparation screen reports progress and waits for known jobs before guest boot. Every warmed result still requires the existing fresh full live-program/static-state verification before use. Missing, incompatible, changed or unsupported sources retain normal private-cache/lazy compilation. `HWDER_PIPELINE_CATALOG=0` disables catalog import; `HWDER_PIPELINE_PREWARM=0` disables startup prebuilding while recording remains available.

A scan of the whole base-game RomFS (2026-10-23) found raw NVN programs in 28 files, and all are indexed (`catalog_game_sources.cpp`): the shared archives `data/action/shader/Normal.bin.gz`, `data/deferred/DeferredShader.bin.gz`, `data/shadow/ShadowShader.bin.gz`, `data/stage/common/StageShader.bin.gz`, `data/stage/common/StageNature.bin.gz` and `data/effect/g1s.bin`, one terrain archive per stage (`data/stage/terrain/<stage>-Terrain.bin.gz`) and the post effects (`data/posteffect/*.kps`). Their shader chunks are directly readable despite the `.gz` filenames. A recording run indexes all of them; an import indexes only the archives the catalog names, which keeps startup fast. A recording run continues an existing compatible catalog, so runs through different stages add up to one file and the scope becomes the `+`-joined run names. Other compressed/relocated resource variants, VertexA merging and translator callbacks requiring uncaptured constant-buffer/texture context are deliberately unresolved. Collection logs report these gaps; no previously generated shader cache substitutes for source resolution. Catalog compatibility is the catalog ABI epoch (`catalog_build()` in `vk_pipelines.cpp`, bumped together with the warmup ABI), the title and the game version. It is not the build commit: each program is translated again and kept only when its fingerprint equals the recorded one, so a translator change leaves programs unresolved instead of using stale results. Catalogs from the international title (`0100AE00096EA000`) and the Japanese title (`01002AB007FD2000`) are accepted for either game; a Japanese source whose bytes differ fails its SHA256 check and compiles normally.

### The shipped catalog

`runtime/catalog/pipeline_catalog.bin` is tracked and ships in the source, setup and Linux kits; it is the only `.bin` the packagers accept, and `tools/catalog_file.py` parses every field of it before it is packaged (a file that passes holds only resource names, offsets, sizes, SHA256 identities, translation settings and pipeline state words). Setup copies it beside the game in its play folder (`tools/first_run.py`); a build run in place gets it beside `hwder.exe` from CMake. That copy replaces a catalog recorded in the build folder, so move a fresh recording out before rebuilding. To record a new one, run a build with `HWDER_PIPELINE_CATALOG_RECORD=<scope>` over the title, menus and first stages, check it with `python tools/catalog_file.py <exe dir>/pipeline_catalog.bin`, and copy it to `runtime/catalog/`.

Offline checks and a read-only source proof tool use the same required build lock:

```
python tools/build.py --target pipeline_catalog_test
build\release\pipeline_catalog_test.exe
python tools/build.py --target pipeline_catalog_tool
build\release\pipeline_catalog_tool.exe "your-game.nsp" "your-prod.keys" "build\release"
```

The tool reads the user's game and prints metadata counts without writing shader or game bytes. Its optional trailing arguments `catalog.bin build-tag game-version` verify every catalog program by fresh local resolution/translation without persisting compiled output. The synthetic tests generate their own tiny programs in memory and cover format integrity, compatibility, bounds, deterministic identity/roundtrip and safe unresolved cases. Runtime evidence and exact one-stage coverage are recorded separately in `../docs/graphics-coordination/catalog-agent.md` (relative to the repository root, outside this repository).
