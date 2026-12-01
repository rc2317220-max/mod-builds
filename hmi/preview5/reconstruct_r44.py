#!/usr/bin/env python3
"""Rebuild the exact R44 source contents from the verified R43 package and patch."""
import hashlib, pathlib, subprocess, tempfile, zipfile
root=pathlib.Path(__file__).resolve().parent
patch=root/"R43-R44.patch.gz"
assert hashlib.sha256(patch.read_bytes()).hexdigest()=="a308456dc8c201bb8ec6264e1ab47ce032aff85e6370634c7ed51dc533fc0766"
with tempfile.TemporaryDirectory() as d:
    folder=pathlib.Path(d)
    with zipfile.ZipFile(root/"HMI-R43.smod") as z:
        assert z.testzip() is None
        z.extractall(folder)
    import gzip
    data=gzip.decompress(patch.read_bytes())
    assert hashlib.sha256(data).hexdigest()=="b49b0e4f8a25e0c60b53c921236818992390b4fe1478f7c0793fe875d3f6122e"
    subprocess.run(["patch","--batch","--forward","-p1"],cwd=folder,input=data,check=True)
    h=hashlib.sha256()
    with zipfile.ZipFile(root/"HMI-R44.smod","w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        files=sorted((p.relative_to(folder).as_posix(),p) for p in folder.rglob("*") if p.is_file())
        assert len(files)==189
        for name,p in files:
            data=p.read_bytes()
            h.update(name.encode());h.update(len(data).to_bytes(8,"little"));h.update(data)
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,data)
    assert h.hexdigest()=="b4e593bc26db428b06308e1e517db2a4409d7ba02299c45bc01724f6688bed18",h.hexdigest()
    print("R44 exact source content identity:",h.hexdigest(),flush=True)
