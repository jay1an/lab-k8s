"""Run the private-image protocol on loopback with PostgreSQL and disposable node inventories."""

from pathlib import Path
import secrets
import subprocess
import sys
import threading

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
IMAGES = ROOT / "deploy/workspace-images"
POLICY = ROOT / "services/lab-policy"
sys.path[:0] = [str(HERE.parent), str(IMAGES / "personal-ingest")]

from local.isolated import postgres, review_environment
from local.scratch import temporary
import sample_image
import service


def image_store(root, write, read):
    settings = service.Settings(
        root=root, write_token=write, read_token=read, limits=service.Limits(),
        max_object_bytes=64 << 20, max_owner_bytes=128 << 20, max_total_bytes=256 << 20,
        upload_ttl=3600, failed_ttl=3600, rate_limit=0, rate_burst=10,
        registry_allowlist=[], registry_ca_file=None, allow_loopback_registry=False, registry_timeout=2,
    )
    settings.validate()
    return service.ArtifactService(settings)


def main():
    if sys.argv[1:] not in ([], ["--race"]):
        raise SystemExit("usage: pipeline.py [--race]")
    race = ["-race"] if sys.argv[1:] else []
    with temporary("private-images-") as folder:
        work = Path(folder)
        env = review_environment(work)
        job = work / "job"
        subprocess.run(["go", "build", *race, "-o", job, "./cmd/lab-policy-personal-job"],
                       cwd=POLICY, env=env, check=True, timeout=120)
        sample = work / "image.tar"
        expected = sample_image.write_oci(sample, padding=service.CHUNK_BYTES + 1)
        read, write, lease = (secrets.token_hex(24) for _ in range(3))
        (work / "read").write_text(read)
        (work / "lease").write_text(lease)
        store = image_store(work / "store", write, read)
        try:
            with postgres() as pg, service.IngestServer(("127.0.0.1", 0), store) as server:
                url = f"http://127.0.0.1:{server.server_port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    env.update(
                        LAB_POLICY_TEST_DSN=pg["LAB_POLICY_TEST_DSN"],
                        LAB_TEST_IMAGE_WORK=str(work), LAB_TEST_IMAGE_RUNTIME=str(IMAGES / "personal-runtime"),
                        LAB_TEST_IMAGE_NODE=str(HERE / "node.py"), LAB_TEST_IMAGE_DIGEST=expected,
                        LAB_POLICY_PERSONAL_IMAGES_W3_URL=url, LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN=write,
                    )
                    result = subprocess.run(
                        ["go", "test", *race, "-tags", "imageintegration", "-count=1", "-v",
                         "-run", "^TestPersonalImagePipeline$", "./internal/httpapi"],
                        cwd=POLICY, env=env, check=True, timeout=210, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True,
                    )
                    print(result.stdout)
                    if "--- PASS: TestPersonalImagePipeline " not in result.stdout or "--- SKIP:" in result.stdout:
                        raise RuntimeError("personal image test did not execute")
                except subprocess.CalledProcessError as exc:
                    print(exc.stdout)
                    raise
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            store.executor.shutdown(wait=True)


if __name__ == "__main__":
    main()
