"""Read-only SSH inventory for storage prerequisites. No sudo, installs, mounts or cluster writes."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CODE = r'''
import json,pathlib,platform,shutil,subprocess,sys
mount,context=sys.argv[1:]
def call(argv):
 r=subprocess.run(argv,capture_output=True,text=True)
 return r.returncode,r.stdout
rc,raw=call(["findmnt","-J","-T",mount,"-o","TARGET,SOURCE,FSTYPE,OPTIONS,UUID"])
if rc: raise RuntimeError("findmnt failed")
fs=json.loads(raw)["filesystems"][0]
rc,info=call(["tune2fs","-l",fs["source"]])
features=next((line.split(":",1)[1].split() for line in info.splitlines() if line.startswith("Filesystem features:")),None) if not rc else None
kernel=pathlib.Path("/boot/config-"+platform.release())
flags=[line for line in kernel.read_text().splitlines() if line.startswith(("CONFIG_QUOTA=","CONFIG_EXT4_FS=","CONFIG_QUOTACTL="))] if kernel.exists() else []
packages={}
for name in ("e2fsprogs","nfs-kernel-server","quota"):
 code,value=call(["dpkg-query","-W","-f=${db:Status-Status} ${Version}",name])
 packages[name]=value.strip() if not code else "not installed"
rc,_=call(["systemctl","is-active","--quiet","nfs-server"])
result={"kernel":platform.release(),"architecture":platform.machine(),"filesystem":fs,"filesystemFeatures":features,
 "featureInspection":"read" if features is not None else "unverified: administrator read permission required",
 "kernelConfig":flags,"packages":packages,"nfsServiceActive":rc==0,"readOnly":True}
if context:
 rc,value=call(["kubectl","--context",context,"get","csidriver","nfs.csi.k8s.io","-o","json"])
 result["csiFsGroupPolicy"]=json.loads(value)["spec"].get("fsGroupPolicy") if not rc else "unverified"
 rc,value=call(["kubectl","--context",context,"-n","kube-system","get","pods","-l","app=csi-nfs-node","-o","json"])
 if not rc:
  result["existingCsiRuntimeImageIDs"]=sorted({c["imageID"] for p in json.loads(value)["items"] for c in p["status"].get("containerStatuses",[])})
print(json.dumps(result))
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ssh-host", required=True)
    p.add_argument("--mountpoint", required=True)
    p.add_argument("--kube-context", default="")
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    if a.ssh_host.startswith("-") or not a.mountpoint.startswith("/"):
        raise ValueError("explicit SSH alias and absolute filesystem mount required")
    report = a.report.resolve()
    if not report.is_relative_to(ROOT / "target"):
        raise ValueError("environment inventory must stay under ignored target")
    result = subprocess.run(["ssh", "-o", "BatchMode=yes", a.ssh_host,
        shlex.join(["python3", "-c", CODE, a.mountpoint, a.kube_context])], capture_output=True)
    if result.returncode:
        raise RuntimeError("read-only probe failed; diagnostics suppressed")
    value = json.loads(result.stdout)
    report.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with report.open("xb") as stream:
        report.chmod(0o600)
        stream.write((json.dumps(value, indent=2) + "\n").encode())
    print("Read-only inventory saved; quota enforcement and deployment acceptance are not implied.")


if __name__ == "__main__":
    main()
