import json, pathlib, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from lab_storage import observe


class FakeQuota:
    def __init__(self):
        self.calls = []
        self.values = {100000: 0, 200000: 4096}
        self.fail = False

    def quota(self, project):
        self.calls.append(project)
        if self.fail:
            raise RuntimeError("helper unavailable")
        return {"bytesUsed": self.values[project], "blocks": 1048576, "inodesUsed": 2}

    def state(self):
        if self.fail:
            raise RuntimeError("helper state unavailable")
        return {"accounting": True, "enforcement": True}


def registry(users):
    path = pathlib.Path(tempfile.mkdtemp()) / "registry.json"
    path.write_text(json.dumps({"version": 1, "users": users}))
    return path


def user_binding(project, volume):
    return {"project_id": project,
            "binding": {"namespace": "coder-u-x", "claim": volume, "volume": volume}}


class NFSObserverTests(unittest.TestCase):
    def test_no_agent_real_zero_and_project_isolation(self):
        a = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        b = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        reg = registry({a: user_binding(100000, "home-a"), b: user_binding(200000, "home-b")})
        backend = FakeQuota()
        observer = observe.NFSQuotaObserver(reg, backend, "/")
        first = observer.sample(a)
        second = observer.sample(b)
        self.assertEqual(first["measurement"]["used_bytes"], 0)
        self.assertEqual(first["measurement"]["status"], "fresh")
        self.assertEqual(second["measurement"]["used_bytes"], 4096)
        self.assertEqual(backend.calls, [100000, 200000])

    def test_failure_is_unknown_not_zero(self):
        owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        backend = FakeQuota(); backend.fail = True
        result = observe.NFSQuotaObserver(registry({owner: user_binding(100000, "home-a")}),
                                          backend, "/").sample(owner)
        self.assertEqual(result["measurement"]["status"], "unavailable")
        self.assertIsNone(result["measurement"]["used_bytes"])
        self.assertIsNone(result["measurement"]["hard_limit_bytes"])

    def test_old_sample_not_reused(self):
        owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        backend = FakeQuota()
        observer = observe.NFSQuotaObserver(registry({owner: user_binding(100000, "home-a")}),
                                            backend, "/")
        first = observer.sample(owner)
        backend.values[100000] = 8192
        second = observer.sample(owner)
        self.assertEqual(first["measurement"]["used_bytes"], 0)
        self.assertEqual(second["measurement"]["used_bytes"], 8192)


class FakeClient:
    def __init__(self, volume, nodes):
        self.volume = volume
        self.nodes = nodes

    def get(self, kind, name, namespace=None):
        if kind == "PersistentVolumeClaim":
            return {"metadata": {"name": name}}
        if kind == "PersistentVolume":
            return {"spec": {"csi": {"driver": "driver.longhorn.io"}}}
        if kind == "Volume":
            return self.volume
        if kind == "Node":
            return self.nodes.get(name)
        return None


class LonghornLocatorTests(unittest.TestCase):
    def test_replica_nodes_not_attach_or_share_manager(self):
        owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        volume = {"status": {"currentNodeID": "attach-node",
                             "replicas": [{"nodeID": "lab-t4-01", "diskID": "disk-a"},
                                          {"nodeID": "lab-t4-02", "diskID": "disk-b"}]}}
        nodes = {"lab-t4-01": {"status": {"diskStatus": {"disk-a": {"disk": {"path": "/data/longhorn"}}}}},
                 "lab-t4-02": {"status": {"diskStatus": {"disk-b": {"disk": {"path": "/data/longhorn"}}}}}}
        result = observe.LonghornLocator(FakeClient(volume, nodes),
                                         registry({owner: user_binding(100000, "home-a")})).locate(owner)
        self.assertEqual(result["status"], "fresh")
        self.assertEqual([n["name"] for n in result["nodes"]], ["lab-t4-01", "lab-t4-02"])
        self.assertEqual(result["attach_node"], "attach-node")
        self.assertNotIn("attach-node", [n["name"] for n in result["nodes"]])

    def test_unknown_volume_is_unavailable(self):
        owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        result = observe.LonghornLocator(FakeClient(None, {}),
                                         registry({owner: user_binding(100000, "home-a")})).locate(owner)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["nodes"], [])

    def test_missing_disk_keeps_node_but_null_path(self):
        owner = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
        volume = {"status": {"replicas": [{"nodeID": "lab-t4-01", "diskID": "missing"}]}}
        nodes = {"lab-t4-01": {"status": {"diskStatus": {}}}}
        result = observe.LonghornLocator(FakeClient(volume, nodes),
                                         registry({owner: user_binding(100000, "home-a")})).locate(owner)
        self.assertEqual(result["status"], "fresh")
        self.assertIsNone(result["nodes"][0]["disk_path"])


if __name__ == "__main__":
    unittest.main()
