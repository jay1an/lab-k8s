#!/usr/bin/env python3
"""Run one read-only observation (or a periodic loop) and optionally send W2-shaped docs."""
import argparse, importlib.util, json, pathlib, signal, sys, time, urllib.error, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lab_storage import observe


class KubectlClient:
    def __init__(self, kubectl="kubectl", timeout=20):
        self.kubectl, self.timeout = kubectl, timeout

    def _run(self, args):
        import subprocess
        result = subprocess.run([self.kubectl, *args, "-o", "json"], capture_output=True,
                                text=True, timeout=self.timeout, check=False)
        if result.returncode != 0:
            raise RuntimeError("kubectl read failed: " + result.stderr.strip()[:160])
        return json.loads(result.stdout)

    def get(self, kind, name, namespace=None):
        args = ["get", kind, name]
        if namespace:
            args += ["-n", namespace]
        return self._run(args)

    def list(self, kind, namespace=None):
        args = ["get", kind]
        if namespace:
            args += ["-n", namespace]
        return self._run(args)


def load_quota(helper, device):
    spec = importlib.util.spec_from_file_location(
        "lab_storage_storage", HERE.parents[1] / "scripts/storage/storage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.LinuxQuota(helper, device)


def owners(registry_path):
    document = json.loads(pathlib.Path(registry_path).read_text())
    return sorted(document.get("users", {}))


def build(args):
    if args.backend == "nfs":
        quota = load_quota(args.helper, args.device)
        observer = observe.NFSQuotaObserver(args.registry, quota, args.mount)
        locator = observe.NFSLocator(args.registry, args.nfs_node, args.nfs_root)
        documents = []
        for owner in owners(args.registry):
            sample = observer.sample(owner)
            documents.append(observe.producer_document(
                owner, sample.get("volume"), measurement=sample["measurement"],
                location=locator.locate(owner)))
        return documents
    client = KubectlClient(args.kubectl, args.timeout)
    locator = observe.LonghornLocator(client, args.registry)
    docs = []
    for owner in owners(args.registry):
        location = locator.locate(owner)
        docs.append(observe.producer_document(owner, location.get("volume"), measurement={},
                                              location=location, backend_kind="longhorn"))
    return docs


def send(url, token_file, document, origin, timeout, retries):
    token = pathlib.Path(token_file).read_text().strip() if token_file else None
    body = json.dumps(document).encode()
    headers = {"Content-Type": "application/json", "Origin": origin}
    if token:
        headers["Authorization"] = "Bearer " + token
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == retries:
                raise SystemExit("send failed after retries: " + str(error)[:160])
            time.sleep(min(2 ** attempt, 8))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--backend", choices=("nfs", "longhorn"), required=True)
    parser.add_argument("--helper", help="quota-helper path (nfs)")
    parser.add_argument("--device", help="quota device, e.g. /dev/sda1 (nfs)")
    parser.add_argument("--mount", default="/data", help="trusted NFS mountpoint")
    parser.add_argument("--nfs-node", default="lab-control-01")
    parser.add_argument("--nfs-root", default="/data/lab-storage-platform/users")
    parser.add_argument("--kubectl", default="kubectl")
    parser.add_argument("--send-url")
    parser.add_argument("--token-file")
    parser.add_argument("--origin", default="lab-storage-observer")
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--interval", type=int, default=0, help="0 = once; otherwise seconds")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.backend == "nfs" and not (args.helper and args.device):
        raise SystemExit("--helper and --device are required for nfs")
    stop = False

    def handler(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)
    while True:
        for document in build(args):
            if args.send_url:
                status = send(args.send_url, args.token_file, document, args.origin,
                              args.timeout, args.retries)
                print(json.dumps({"owner_id": document["owner_id"], "send_status": status}))
            else:
                print(json.dumps(document, sort_keys=True))
        if args.once or args.interval <= 0 or stop:
            break
        deadline = time.monotonic() + args.interval
        while time.monotonic() < deadline and not stop:
            time.sleep(min(1, deadline - time.monotonic()))
        if stop:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
