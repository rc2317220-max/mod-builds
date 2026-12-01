#!/usr/bin/env python3
"""Validate source identity, ELF machine, imported symbols and DT_NEEDED closure
against the unmodified official APK and the pinned Android API 26 sysroot.
Static ABI evidence only; it does not claim game execution or visual parity.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

apk, out, report, game = (Path(x).resolve() for x in sys.argv[1:])
ndk = Path(os.environ["ANDROID_NDK_HOME"])
binpath = ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin"
sysroot = ndk / "toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android/26"
readelf = binpath / "llvm-readelf"
def run(*args):
    return subprocess.check_output([str(readelf), *map(str,args)], text=True)
def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
def needed(p):
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", run("-d", p))
def symbol_table(p):
    defined, strong, weak = set(), set(), set()
    for line in run("--dyn-syms","--wide",p).splitlines():
        m = re.match(r"\s*\d+:\s+[0-9a-fA-F]+\s+\d+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)",line)
        if not m:
            continue
        bind, vis, ndx, name = m.groups()
        name = name.split("@")[0]
        if ndx == "UND":
            (weak if bind == "WEAK" else strong).add(name)
        elif bind in ("GLOBAL","WEAK","GNU_UNIQUE","UNIQUE") and vis in ("DEFAULT","PROTECTED"):
            defined.add(name)
    return defined,strong,weak

record = json.loads((out/"native-mods.json").read_text())["libraries"]
assert len(record)==1 and record[0]["mod"]=="holdmyitems"
r=record[0]; library=out/r["file"]
assert r["file"]=="libholdmyitems.so"
assert sha(library)==r["sha256"]
identity=r["identity"].split()
assert len(identity)==7 and identity[:4]==["819c05ad2e1cce11b2aadedd7e29c3d68b178b86","holdmyitems","5.0.0-port.43","1.99.1"] and identity[5:]==["none","unwind"],identity
# Match package_digest in the pinned official SDK: sort by archive entry NAME,
# not by pathlib.Path (which compares path components). Verify the extracted
# package against the original archive as well, including all names and bytes.
source_package = Path(__file__).resolve().with_name("HMI-R43.smod")
root = out/"sunrise-native-mods/holdmyitems"
digest = hashlib.sha256()
with zipfile.ZipFile(source_package) as z:
    entries = sorted((i.filename, z.read(i)) for i in z.infolist() if not i.is_dir())
    names = [name for name, _ in entries]
    assert len(names) == len(set(names)), "duplicate archive paths"
    actual = sorted(f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file())
    assert actual == names, "extracted package paths differ from input"
    for name, data in entries:
        assert (root/name).read_bytes() == data, f"source bytes differ: {name}"
        digest.update(name.encode("utf8"))
        digest.update(len(data).to_bytes(8,"little"))
        digest.update(data)
assert digest.hexdigest() == identity[4], (digest.hexdigest(), identity[4])
assert digest.hexdigest() == "97f59cf064f784583a46b6abc57a332a2e7dbb8a4bd722ca8e9083687db7432f", "unexpected R43 source digest"
print("Source package identity and all extracted files verified.", flush=True)
assert "AArch64" in run("-h",library)
data={"apk_sha256":sha(apk),"library_sha256":sha(library),"identity":identity,"machine":"AArch64","needed":needed(library),"unresolved":[],"unavailable_libraries":[],"static_only":True}
with tempfile.TemporaryDirectory() as td:
    libs={}
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            if n.startswith("lib/arm64-v8a/") and n.endswith(".so"):
                p=Path(td)/Path(n).name
                p.write_bytes(z.read(n))
                libs[p.name]=p
    assert {"libsunrise_android.so","libsunrise_mod_host.so","libmod_api.so","libmod_vocab.so","libemutls.so"} <= set(libs)
    visited=set(); pending=list(needed(library)); providers={}
    while pending:
        name=pending.pop()
        if name in visited:
            continue
        visited.add(name)
        candidate=libs.get(name)
        if candidate is None and (sysroot/name).is_file():
            candidate=sysroot/name
        if candidate is None:
            data["unavailable_libraries"].append(name)
            continue
        defs,_,_=symbol_table(candidate)
        providers[name]=defs
        pending.extend(needed(candidate))
    _,strong,weak=symbol_table(library)
    available=set().union(*providers.values()) if providers else set()
    data["dependency_closure"]=sorted(providers)
    data["strong_import_count"]=len(strong)
    data["unresolved"]=sorted(strong-available)
    data["unresolved_weak_optional"]=sorted(weak-available)
    data["game_dependencies"]=sorted(set(providers)&set(libs))
    data["static_link_closure_ok"]=not data["unavailable_libraries"] and not data["unresolved"] and bool(data["game_dependencies"])
report.write_text(json.dumps(data,indent=2)+"\n")
if not data["static_link_closure_ok"]:
    raise SystemExit("official APK static import closure did not pass; see ABI report")
print("Static ABI import closure passed. Runtime and render parity still require in-game tests.")
