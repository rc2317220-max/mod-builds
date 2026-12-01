#!/usr/bin/env python3
"""Run the pinned Preview 5 SDK without changing the shipped APK or ABI flags.
The two narrowly scoped generator workarounds were diagnosed in R42/R43.
Reject unexpected generated source instead of making blind substitutions.
"""
import os
import pathlib
import sys

stage, package, out, evidence = (pathlib.Path(x).resolve() for x in sys.argv[1:])
evidence.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(stage / "tools"))
import android_native_sdk as sdk

commit, release = sdk.game_build()
assert commit == "819c05ad2e1cce11b2aadedd7e29c3d68b178b86", commit
assert release == "1.99.1", release
assert os.environ.get("RUSTFLAGS") == "-C prefer-dynamic"
original_stage = sdk.stage_mixins
original_build = sdk.build_apk.build_library

def stage_mixins(mixins, folder, template, commit, release, abi, built):
    original_stage(mixins, folder, template, commit, release, abi, built)
    dispatch = stage / "crates/sunrise-mod-api-gen/src/dispatch.rs"
    original = dispatch.read_text()
    old = '"pub(in crate::game) struct {carrier}{generics} {{ {fields} }}\\n"'
    new = '"{} struct {carrier}{generics} {{ {fields} }}\\n", if matches!(carrier.as_str(), "ConnectsToCall" | "EntityChangeBlockPreCall" | "HotbarAttackIndicatorProgressCall" | "ItemAfterVerticalCollisionCall" | "PlayerPongCall" | "UpdateShapeCall") { "pub" } else { "pub(in crate::game)" }'
    assert original.count(old) == 1, "unexpected SDK carrier generator"
    dispatch.write_text(original.replace(old, new))
    patch = folder / "holdmyitems-patched-sunrise_patched_mod_render/src/lib.rs"
    text = patch.read_text()
    assert text.count("pub use wgpu;") == 1, "unexpected wgpu reexport"
    patch.write_text(text.replace("pub use wgpu;", "pub use ::mod_render::render::wgpu;"))
    (evidence / "sdk-workarounds.txt").write_text(
        "Generated carriers: six named types widened to public (no field or layout edits).\n"
        "Generated mod-render re-export: resolve wgpu through existing mod_render::render.\n"
        "No ABI profile, build identity, TLS, allocator or APK change.\n")
    assert len(built) == 1 and built[0][0] == "holdmyitems", built
    print("SDK staging complete:", built, flush=True)

def check_then_build(profile, ndk, sdkdir, abi, packages, **kwargs):
    assert profile == "quick" and abi == "arm64-v8a"
    assert set(packages) == {"sunrise-android", "smod-holdmyitems-library"}, packages
    ok, log = original_build(profile, ndk, sdkdir, abi, packages, messages=True, check=True)
    (evidence / "integrated-cargo-check.log").write_text(log)
    print("Integrated Cargo check:", "PASS" if ok else "FAIL", flush=True)
    if not ok:
        print(log[-24000:], flush=True)
        raise SystemExit("integrated check failed")
    return original_build(profile, ndk, sdkdir, abi, packages, **kwargs)

sdk.stage_mixins = stage_mixins
sdk.build_apk.build_library = check_then_build
sdk.mods(out, [package], "quick", "arm64-v8a", check=False)
assert (out / "libholdmyitems.so").is_file()
assert (out / "native-mods.json").is_file()
print("Official SDK native build completed.", flush=True)
