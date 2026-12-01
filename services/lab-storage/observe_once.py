#!/usr/bin/env python3
"""Run one read-only observation (or a periodic loop) and optionally send W2-shaped docs."""
import argparse, importlib.util, json, pathlib, signal, sys, time, urllib.error, urllib.parse, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lab_storage import observe


KIND_MAP = {"Node": "nodes.longhorn.io", "Volume": "volumes.longhorn.io",
            "Replica": "replicas.longhorn.io"}


class KubectlClient:
    def __init__(self, kubectl="kubectl", timeout=20):
        self.kubectl, self.timeout = kubectl, timeout

    def _run(self, args):
        kind = args[1] if len(args) > 1 else ""
        if kind in KIND_MAP:
            args = [args[0], KIND_MAP[kind]] + args[2:]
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
            try:
                sample = observer.sample(owner)
                location = locator.locate(owner)
                document = observe.producer_document(
                    owner, sample.get("volume"), measurement=sample["measurement"], location=location)
            except Exception as error:  # noqa: BLE001
                print(json.dumps({"owner_id": owner, "unknown": str(error)[:120]}), file=sys.stderr)
                continue
            if document is None:
                print(json.dumps({"owner_id": owner, "unknown": "no valid usage/location"}),
                      file=sys.stderr)
                continue
            documents.append(document)
        return documents
    client = KubectlClient(args.kubectl, args.timeout)
    locator = observe.LonghornLocator(client, args.registry)
    docs = []
    for owner in owners(args.registry):
        try:
            location = locator.locate(owner)
            document = observe.producer_document(owner, location.get("volume"), measurement=None,
                                                 location=location, backend_kind="longhorn")
        except Exception as error:  # noqa: BLE001
            print(json.dumps({"owner_id": owner, "unknown": str(error)[:120]}), file=sys.stderr)
            continue
        if document is None:
            print(json.dumps({"owner_id": owner, "unknown": "no valid location"}),
                  file=sys.stderr)
            continue
        docs.append(document)
    return docs


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_target(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("target must be http(s) with a host")
    if parsed.username or parsed.password:
        raise ValueError("target must not contain userinfo")
    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        raise ValueError("target port out of range")
    return parsed


def send(url, token_file, document, origin, timeout, retries, should_stop=None):
    validate_target(url)
    token = pathlib.Path(token_file).read_text().strip() if token_file else None
    body = json.dumps(document).encode()
    headers = {"Content-Type": "application/json", "Origin": origin}
    if token:
        headers["Authorization"] = "Bearer " + token
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    for attempt in range(retries + 1):
        if should_stop and should_stop():
            raise SystemExit("stopping before send")
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.status
        except urllib.error.HTTPError as error:
            if 300 <= error.code < 400:
                raise SystemExit("refusing redirect from configured target")
            if attempt == retries:
                raise SystemExit("send failed after retries: HTTP " + str(error.code))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if attempt == retries:
                raise SystemExit("send failed after retries: " + str(error)[:160])
        time.sleep(min(2 ** attempt, 8))
    return None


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
                              args.timeout, args.retries, should_stop=lambda: stop)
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
