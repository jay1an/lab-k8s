"""Read-only OCI/Docker archive inspection; streamed via temp files, never extract/execute."""
from __future__ import annotations
import hashlib, io, json, pathlib, tarfile, tempfile

class ImageError(ValueError): pass
def require(ok, msg):
    if not ok: raise ImageError(msg)
def _safe_name(name):
    require(isinstance(name, str) and name and not name.startswith("/") and "\\" not in name and "\x00" not in name, "unsafe archive path")
    require(all(p not in ("", ".", "..") for p in name.split("/")), "unsafe archive path")
    return name
def _hash_file(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""): h.update(block)
    return "sha256:"+h.hexdigest()
def _digest_bytes(data): return "sha256:"+hashlib.sha256(data).hexdigest()
def _spool_archive(path, work):
    members={}
    with tarfile.open(path, mode="r|*") as tf:
        for m in tf:
            name=_safe_name(m.name)
            require(m.isreg() or m.isdir(), "archive contains symlink/special member")
            if m.isdir(): continue
            require(not (m.issym() or m.islnk()), "archive symlink/link member")
            out=work/pathlib.Path(name).name
            # unique destination independent of archive path
            while out.exists(): out=work/(out.name+"_")
            h=hashlib.sha256(); size=0
            with tf.extractfile(m) as src, open(out,"wb") as dst:
                while True:
                    block=src.read(1024*1024)
                    if not block: break
                    dst.write(block); h.update(block); size+=len(block)
            members[name]=(out,size,"sha256:"+h.hexdigest())
    return members
def _layer_diff(path, media_type):
    raw=open(path,"rb").read(0) if False else None
    # stream-decompress if gzip, otherwise stream the tar; compute uncompressed diff_id and validate members
    with open(path,"rb") as probe: magic=probe.read(2)
    if "gzip" in (media_type or "") or magic==b"\x1f\x8b":
        import gzip
        un=path.with_name(path.name+".raw")
        h=hashlib.sha256()
        with gzip.open(path,"rb") as src, open(un,"wb") as dst:
            while True:
                block=src.read(1024*1024)
                if not block: break
                dst.write(block); h.update(block)
        diff="sha256:"+h.hexdigest(); target=un
    else:
        diff=_hash_file(path); target=path
    try:
        with tarfile.open(target, mode="r:") as tf:
            for m in tf:
                _safe_name(m.name)
                require(not m.issym() and not m.islnk() and not m.isdev(), "unsafe layer member")
    except ImageError: raise
    except Exception: raise ImageError("unsafe/invalid layer tar")
    finally:
        if target!=path:
            try: target.unlink()
            except OSError: pass
    return diff

def verify_archive(path, expected_digest):
    require(isinstance(expected_digest,str) and expected_digest.startswith("sha256:") and len(expected_digest)==71 and all(c in "0123456789abcdef" for c in expected_digest[7:]), "digest must be sha256:<64 lowercase hex>")
    path=pathlib.Path(path)
    with tempfile.TemporaryDirectory(prefix="r57-oci-") as td:
        work=pathlib.Path(td)
        try: members=_spool_archive(path,work)
        except ImageError: raise
        except Exception as exc: raise ImageError("invalid archive: "+str(exc)[:200])
        if "index.json" in members or "oci-layout" in members:
            require("index.json" in members,"OCI index.json missing")
            try: index=json.loads(members["index.json"][0].read_text())
            except Exception: raise ImageError("index.json invalid")
            require(index.get("schemaVersion")==2,"OCI index schema invalid")
            chosen=[d for d in index.get("manifests",[]) if d.get("platform",{}).get("os")=="linux" and d.get("platform",{}).get("architecture")=="amd64" and d.get("digest")==expected_digest]
            require(len(chosen)==1,"no unique linux/amd64 manifest matching approved digest")
            mname="blobs/sha256/"+expected_digest[7:]
            require(mname in members,"manifest blob missing")
            mfile,msize,mdig=members[mname]; require(mdig==expected_digest and msize==chosen[0].get("size"),"manifest digest/size mismatch")
            manifest=json.loads(mfile.read_text())
            def blob_members(name,digest,size):
                require(name in members,"blob missing: "+name)
                p,s,d=members[name]; require(d==digest and s==size,"blob digest/size mismatch"); return p
            config=blob_members("blobs/sha256/"+manifest["config"]["digest"][7:],manifest["config"]["digest"],manifest["config"]["size"])
            cfg=json.loads(config.read_text()); require(cfg.get("architecture")=="amd64" and cfg.get("os")=="linux","image must be linux/amd64")
            diff_ids=cfg.get("rootfs",{}).get("diff_ids",[]); require(len(diff_ids)==len(manifest.get("layers",[])),"layer/rootfs count mismatch")
            for desc,expected_diff in zip(manifest["layers"],diff_ids):
                require(desc.get("digest","").startswith("sha256:"),"layer digest invalid")
                p=blob_members("blobs/sha256/"+desc["digest"][7:],desc["digest"],desc["size"])
                actual=_layer_diff(p,desc.get("mediaType"))
                require(actual==expected_diff,"layer diff_id mismatch")
            return {"digest":expected_digest,"config_digest":manifest["config"]["digest"],"media_type":manifest.get("mediaType","application/vnd.oci.image.manifest.v1+json"),"architecture":"amd64","os":"linux","layers":len(manifest.get("layers",[])),"diff_ids_verified":True}
        if "manifest.json" in members:
            try: entries=json.loads(members["manifest.json"][0].read_text())
            except Exception: raise ImageError("Docker manifest invalid")
            require(isinstance(entries,list) and len(entries)==1,"one Docker image required")
            ent=entries[0]; cfgpath=ent.get("Config"); layers=ent.get("Layer",[])
            require(isinstance(cfgpath,str) and cfgpath in members and isinstance(layers,list) and layers,"Docker config/layers missing")
            cfg=json.loads(members[cfgpath][0].read_text()); require(cfg.get("architecture")=="amd64" and cfg.get("os")=="linux","image must be linux/amd64")
            diff_ids=cfg.get("rootfs",{}).get("diff_ids",[]); require(len(diff_ids)==len(layers),"layer/rootfs count mismatch")
            descs=[]
            for layer,expected_diff in zip(layers,diff_ids):
                require(layer in members,"Docker layer missing")
                p,s,d=members[layer]; require(_layer_diff(p,"")==expected_diff,"layer diff_id mismatch")
                descs.append({"mediaType":"application/vnd.oci.image.layer.v1.tar","digest":d,"size":s})
            cfg_data=members[cfgpath][0].read_bytes()
            manifest={"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json",
                      "config":{"mediaType":"application/vnd.oci.image.config.v1+json","digest":_digest_bytes(cfg_data),"size":len(cfg_data)},"layers":descs}
            raw=json.dumps(manifest,separators=(",",":"),sort_keys=True).encode()
            require(_digest_bytes(raw)==expected_digest,"Docker archive normalized manifest digest mismatch")
            return {"digest":expected_digest,"config_digest":_digest_bytes(cfg_data),"media_type":"application/vnd.oci.image.manifest.v1+json","architecture":"amd64","os":"linux","layers":len(layers),"diff_ids_verified":True}
        raise ImageError("not OCI archive or Docker save tar")
