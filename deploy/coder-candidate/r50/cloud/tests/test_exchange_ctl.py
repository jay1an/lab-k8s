import json
import os
import pathlib
import tempfile
import unittest

import yaml

import support

ctl = support.ctl
FIXTURES = support.ROOT / "tests" / "fixtures.json"
ONE = "11111111111111111111111111111111"


class ExchangePlanTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-config.")
        self.addCleanup(support.cleanup, self.work)
        self.options = json.loads((support.ROOT / "examples" / "options.active.json").read_text())

    def write_options(self, mutate):
        data = json.loads(json.dumps(self.options))
        mutate(data)
        path = self.work / "options.json"
        path.write_text(json.dumps(data))
        return path

    def active_state(self):
        out = self.work / "state"
        return ctl.render_state(str(FIXTURES), ONE, str(support.ROOT / "examples" / "options.active.json"), out), out

    def test_default_off_has_no_credentials_or_manifests(self):
        self.assertFalse(ctl.load_options(None)["enabled"])
        out = self.work / "disabled"
        plan = ctl.render_state(str(FIXTURES), ONE, str(support.ROOT / "examples" / "options.disabled.json"), out)
        self.assertEqual(plan["mode"], "disabled")
        self.assertFalse(plan["enabled"])
        self.assertFalse((out / "auth.json").exists())
        self.assertFalse((out / "manifests").exists())
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertTrue(result["ok"], result["errors"])

    def test_strict_boolean_and_option_validation(self):
        bad = [
            lambda d: d.update(enabled="true"),
            lambda d: d.update(tls_verify="true"),
            lambda d: d.update(tls_verify=False),
            lambda d: d.update(enable_sharing=True),
            lambda d: d.update(readonly=True),
            lambda d: d.update(filesystem_check_changes=True),
            lambda d: d.update(cloud_pod_labels=[]),
            lambda d: d.update(cloud_pod_labels={"app": "other"}),
            lambda d: d.update(image="lab.local/lab-exchange-dav@sha256:REPLACE_WITH_BUILT_IMAGE_DIGEST"),
            lambda d: d.update(image="lab.local/lab-exchange-dav:latest"),
            lambda d: d.update(image="lab.local/lab-exchange-dav@sha256:" + "B" * 64),
            lambda d: d.update(image_test_only=False),
            lambda d: d.update(image="lab.local/lab-exchange-dav@sha256:" + "a" * 64, image_test_only=True),
            lambda d: d.update(unknown_option=True),
        ]
        for mutate in bad:
            with self.subTest(mutate=mutate):
                path = self.write_options(mutate)
                with self.assertRaises(ctl.ConfigError):
                    ctl.load_options(path)

    def test_active_plan_credentials_and_security_shape(self):
        plan, out = self.active_state()
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(plan["mode"], "active")
        self.assertTrue(plan["enabled"])
        sid = ONE
        ns = "coder-u-00000000-0000-4000-8000-000000000001"
        self.assertEqual(plan["service"]["port"], 8443)
        self.assertEqual(plan["service"]["prefix"], "/nc-1/" + sid)
        self.assertEqual(plan["service"]["dav_url"],
                         "https://exchange-dav-%s.%s.svc:8443/nc-1/%s/" % (sid, ns, sid))
        nc = plan["nextcloud"]
        self.assertEqual(nc["name"], "我的实验文件")
        self.assertEqual(nc["host"], "https://exchange-dav-%s.%s.svc:8443/nc-1" % (sid, ns))
        self.assertEqual(nc["root"], "/" + sid)
        self.assertIs(nc["secure"], True)
        self.assertIs(nc["tls_verify"], True)
        self.assertIs(nc["enable_sharing"], False)
        self.assertIs(nc["readonly"], False)
        self.assertIs(nc["client_credentials"], False)
        self.assertIn("credential_ref", nc)
        self.assertNotIn("password", json.dumps(nc))
        auth = json.loads((out / "auth.json").read_text())
        credential = json.loads((out / "nextcloud-credential.json").read_text())
        self.assertEqual(set(auth), {"enabled", "nc_uid", "storage_id", "generation", "username", "password_sha256"})
        self.assertNotEqual(auth["password_sha256"], credential["password"])
        self.assertTrue(auth["password_sha256"])
        self.assertEqual(os.stat(out / "nextcloud-credential.json").st_mode & 0o777, 0o600)
        self.assertEqual(plan["exchange"]["claim"], "exchange-" + sid)
        self.assertEqual(plan["exchange"]["pvc_uid"], "00000000-0000-0000-0000-000000000065")

    def test_manifests_are_least_privilege_and_only_the_own_claim(self):
        plan, out = self.active_state()
        dep = yaml.safe_load((out / "manifests/deployment.yaml").read_text())
        svc = yaml.safe_load((out / "manifests/service.yaml").read_text())
        dav = yaml.safe_load((out / "manifests/networkpolicy-dav.yaml").read_text())
        cloud = yaml.safe_load((out / "manifests/networkpolicy-cloud.yaml").read_text())
        pod = dep["spec"]["template"]["spec"]
        pod_meta = dep["spec"]["template"]["metadata"]
        self.assertEqual(pod_meta["labels"]["lab.example/exchange-generation"], "1")
        self.assertEqual(pod_meta["annotations"]["lab.example/exchange-generation"], "1")
        self.assertEqual(dep["metadata"]["annotations"]["lab.example/exchange-generation"], "1")
        self.assertEqual(dep["metadata"]["annotations"]["lab.example/image-test-only"], "true")
        self.assertEqual(pod_meta["annotations"]["lab.example/image-test-only"], "true")
        self.assertEqual(dep["spec"]["selector"]["matchLabels"],
                         {"app": "lab-exchange-dav", "lab.example/storage-id": ONE})
        self.assertNotIn("lab.example/exchange-generation", dep["spec"]["selector"]["matchLabels"])
        self.assertEqual(svc["spec"]["selector"], {"app": "lab-exchange-dav", "lab.example/storage-id": ONE})
        self.assertEqual(dav["spec"]["podSelector"]["matchLabels"],
                         {"app": "lab-exchange-dav", "lab.example/storage-id": ONE})
        self.assertIs(pod["automountServiceAccountToken"], False)
        self.assertEqual(pod["nodeSelector"], {"lab.example/role": "compute"})
        self.assertNotIn("nodeName", pod)
        self.assertEqual(pod["securityContext"]["runAsUser"], 31011)
        self.assertEqual(pod["securityContext"]["runAsGroup"], 31011)
        c = pod["containers"][0]
        self.assertEqual(c["image"], plan["service"]["image"])
        self.assertTrue(c["image"].startswith("lab.local/lab-exchange-dav@sha256:"))
        exchange_mount = next(v for v in c["volumeMounts"] if v["name"] == "exchange")
        self.assertEqual(exchange_mount, {"name": "exchange", "mountPath": "/data", "subPath": "files"})
        for required_arg in (
            "--expected-fstype=nfs4",
            "--expected-source=" + plan["exchange"]["volume_handle"],
            "--expected-uid=31011",
        ):
            self.assertIn(required_arg, c["args"])
        self.assertIs(c["securityContext"]["privileged"], False)
        self.assertIs(c["securityContext"]["readOnlyRootFilesystem"], True)
        self.assertIs(c["securityContext"]["allowPrivilegeEscalation"], False)
        self.assertEqual(c["securityContext"]["capabilities"]["drop"], ["ALL"])
        self.assertEqual(c["resources"]["requests"], {"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"})
        self.assertEqual(c["resources"]["limits"], {"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"})
        self.assertEqual(c["readinessProbe"]["httpGet"], {"scheme": "HTTPS", "path": "/readyz", "port": 8443})
        self.assertEqual(c["livenessProbe"]["httpGet"], {"scheme": "HTTPS", "path": "/livez", "port": 8443})
        volumes = pod["volumes"]
        self.assertEqual([v["name"] for v in volumes], ["exchange", "auth", "tls"])
        self.assertEqual(volumes[0]["persistentVolumeClaim"]["claimName"], "exchange-" + ONE)
        self.assertNotIn("hostPath", json.dumps(plan))
        self.assertNotIn("hostPath", json.dumps(dep))
        self.assertNotIn("hostPath", json.dumps(svc))
        self.assertNotIn("datasets", json.dumps(dep))
        self.assertNotIn("models", json.dumps(dep))
        self.assertNotIn("emptyDir", json.dumps(dep))
        self.assertEqual(svc["spec"]["type"], "ClusterIP")
        self.assertEqual(svc["spec"]["ports"], [{"name": "https", "protocol": "TCP", "port": 8443, "targetPort": 8443}])
        self.assertEqual(svc["spec"]["selector"], {"app": "lab-exchange-dav", "lab.example/storage-id": ONE})
        dspec = dav["spec"]
        self.assertEqual(dspec["egress"], [])
        self.assertEqual(dspec["ingress"][0]["from"][0]["namespaceSelector"], {"matchLabels": {"kubernetes.io/metadata.name": "lab-cloud"}})
        self.assertEqual(dspec["ingress"][0]["from"][0]["podSelector"], {"matchLabels": {"app": "nextcloud"}})
        self.assertEqual(dspec["ingress"][0]["ports"], [{"protocol": "TCP", "port": 8443}])
        cspec = cloud["spec"]
        self.assertEqual(cspec["policyTypes"], ["Egress"])
        self.assertEqual(len(cspec["egress"]), 2)
        self.assertEqual(cspec["egress"][0]["ports"], [{"protocol": "TCP", "port": 8443}])
        self.assertEqual(cspec["egress"][0]["to"][0]["podSelector"], {"matchLabels": {"app": "lab-exchange-dav", "lab.example/storage-id": ONE}})
        self.assertEqual(cspec["egress"][1], {
            "to": [{
                "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
            }],
            "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}],
        })

    def test_rotation_updates_pod_label_but_not_selectors(self):
        plan, out = self.active_state()
        ctl.rotate_state(out)
        dep = yaml.safe_load((out / "manifests/deployment.yaml").read_text())
        svc = yaml.safe_load((out / "manifests/service.yaml").read_text())
        dav = yaml.safe_load((out / "manifests/networkpolicy-dav.yaml").read_text())
        self.assertEqual(dep["spec"]["template"]["metadata"]["labels"]["lab.example/exchange-generation"], "2")
        self.assertEqual(dep["spec"]["template"]["metadata"]["annotations"]["lab.example/exchange-generation"], "2")
        self.assertEqual(dep["spec"]["selector"]["matchLabels"],
                         {"app": "lab-exchange-dav", "lab.example/storage-id": ONE})
        self.assertEqual(svc["spec"]["selector"], dep["spec"]["selector"]["matchLabels"])
        self.assertEqual(dav["spec"]["podSelector"]["matchLabels"], dep["spec"]["selector"]["matchLabels"])
        rotated = json.loads((out / "plan.json").read_text())
        self.assertEqual(rotated["binding"]["generation"], 2)
        self.assertEqual(rotated["exchange"]["generation"], 2)
        self.assertTrue(ctl.verify_state(out)["ok"])

    def test_manifest_verifier_rejects_wrong_generation_label(self):
        plan, out = self.active_state()
        path = out / "manifests/deployment.yaml"
        dep = yaml.safe_load(path.read_text())
        dep["spec"]["template"]["metadata"]["labels"]["lab.example/exchange-generation"] = "9"
        path.write_text(yaml.safe_dump(dep, sort_keys=False))
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertFalse(result["ok"])
        self.assertTrue(any("generation label" in error for error in result["errors"]))

    def test_manifest_resources_match_pilot_limitrange_and_reject_bounds(self):
        plan, out = self.active_state()
        limitrange_min = {"cpu": "100m", "memory": "128Mi"}
        for path in (
            out / "manifests" / "deployment.yaml",
            support.ROOT / "examples" / "fixture-nc-1" / "manifests" / "deployment.yaml",
        ):
            dep = yaml.safe_load(path.read_text())
            resources = dep["spec"]["template"]["spec"]["containers"][0]["resources"]
            self.assertEqual(resources["requests"], {**limitrange_min, "ephemeral-storage": "64Mi"})
            self.assertEqual(resources["limits"], {
                "cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi",
            })
        path = out / "manifests" / "deployment.yaml"
        original = path.read_text()
        cases = (
            ({"cpu": "50m", "memory": "64Mi", "ephemeral-storage": "64Mi"}, None,
             "request resources mismatch"),
            ({"cpu": "99m", "memory": "128Mi", "ephemeral-storage": "64Mi"}, None,
             "request resources mismatch"),
            ({"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "63Mi"}, None,
             "request resources mismatch"),
            (None, {"cpu": "500m", "memory": "512Mi", "ephemeral-storage": "256Mi"},
             "limit resources mismatch"),
        )
        for requests, limits, needle in cases:
            dep = yaml.safe_load(original)
            resources = dep["spec"]["template"]["spec"]["containers"][0]["resources"]
            if requests is not None:
                resources["requests"] = requests
            if limits is not None:
                resources["limits"] = limits
            path.write_text(yaml.safe_dump(dep, sort_keys=False))
            result = ctl.verify_state(out, str(FIXTURES))
            self.assertFalse(result["ok"])
            self.assertTrue(any(needle in error for error in result["errors"]), result["errors"])

    def test_manifest_verifier_rejects_missing_subpath(self):
        plan, out = self.active_state()
        path = out / "manifests/deployment.yaml"
        dep = yaml.safe_load(path.read_text())
        mount = dep["spec"]["template"]["spec"]["containers"][0]["volumeMounts"][0]
        mount.pop("subPath", None)
        path.write_text(yaml.safe_dump(dep, sort_keys=False))
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertFalse(result["ok"])
        self.assertTrue(any("subPath=files" in error for error in result["errors"]))

    def test_manifest_verifier_rejects_missing_node_selector_and_floating_image(self):
        plan, out = self.active_state()
        path = out / "manifests/deployment.yaml"
        original = path.read_text()
        dep = yaml.safe_load(original)
        dep["spec"]["template"]["spec"].pop("nodeSelector")
        path.write_text(yaml.safe_dump(dep, sort_keys=False))
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertFalse(result["ok"])
        self.assertTrue(any("nodeSelector" in error for error in result["errors"]))
        dep = yaml.safe_load(original)
        dep["spec"]["template"]["spec"]["containers"][0]["image"] = "lab.local/lab-exchange-dav:latest"
        path.write_text(yaml.safe_dump(dep, sort_keys=False))
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertFalse(result["ok"])
        self.assertTrue(any("image" in error for error in result["errors"]))

    def test_manifest_verifier_rejects_removal_health_probe(self):
        plan, out = self.active_state()
        path = out / "manifests/deployment.yaml"
        dep = yaml.safe_load(path.read_text())
        dep["spec"]["template"]["spec"]["containers"][0]["readinessProbe"]["httpGet"]["path"] = "/healthz"
        path.write_text(yaml.safe_dump(dep, sort_keys=False))
        result = ctl.verify_state(out, str(FIXTURES))
        self.assertFalse(result["ok"])
        self.assertTrue(any("readiness probe" in error for error in result["errors"]))

    def test_manifest_verifier_rejects_broad_or_missing_dns_rule(self):
        plan, out = self.active_state()
        path = out / "manifests/networkpolicy-cloud.yaml"
        original = path.read_text()

        def reject(mutate, needle):
            cloud = yaml.safe_load(original)
            mutate(cloud)
            path.write_text(yaml.safe_dump(cloud, sort_keys=False))
            result = ctl.verify_state(out, str(FIXTURES))
            self.assertFalse(result["ok"])
            self.assertTrue(any(needle in error for error in result["errors"]), result["errors"])

        reject(lambda cloud: cloud["spec"]["egress"].pop(1), "DNS 53")
        reject(lambda cloud: cloud["spec"]["egress"][1]["to"][0].pop("podSelector"), "k8s-app=kube-dns")
        reject(lambda cloud: cloud["spec"]["egress"][1]["to"][0]["namespaceSelector"].update(
            matchLabels={"kubernetes.io/metadata.name": "kube-system", "extra": "broad"}), "kube-system")
        reject(lambda cloud: cloud["spec"]["egress"][1].update(
            ports=[{"protocol": "UDP", "port": 54}, {"protocol": "TCP", "port": 54}]), "UDP/TCP 53")
        reject(lambda cloud: cloud["spec"]["egress"][1].update(
            ports=[{"protocol": "UDP", "port": 53}]), "UDP/TCP 53")

    def test_volume_and_cloud_pod_verification(self):
        plan, out = self.active_state()
        exchange = plan["exchange"]
        claim = exchange["claim"]
        ns = plan["namespace"]
        pvc = {
            "metadata": {"name": claim, "namespace": ns, "uid": exchange["pvc_uid"]},
            "spec": {"storageClassName": "lab-exchange-longhorn", "accessModes": ["ReadWriteMany"],
                     "resources": {"requests": {"storage": "10Gi"}},
                     "volumeName": claim},
            "status": {"phase": "Bound"},
        }
        pv = {
            "metadata": {"name": claim},
            "spec": {"claimRef": {"namespace": ns, "name": claim, "uid": exchange["pvc_uid"]},
                     "csi": {"driver": "driver.longhorn.io", "volumeHandle": exchange["volume_handle"]},
                     "storageClassName": "lab-exchange-longhorn", "persistentVolumeReclaimPolicy": "Retain",
                     "accessModes": ["ReadWriteMany"]},
        }
        pod = {"metadata": {"namespace": "lab-cloud", "labels": {"app": "nextcloud"}}}
        pvc_path = self.work / "pvc.json"
        pv_path = self.work / "pv.json"
        pod_path = self.work / "pod.json"
        pvc_path.write_text(json.dumps(pvc))
        pv_path.write_text(json.dumps(pv))
        pod_path.write_text(json.dumps(pod))
        result = ctl.verify_state(out, str(FIXTURES), str(pvc_path), str(pv_path), str(pod_path))
        self.assertTrue(result["ok"], result["errors"])
        pvc["metadata"]["uid"] = "wrong"
        pvc_path.write_text(json.dumps(pvc))
        self.assertFalse(ctl.verify_state(out, str(FIXTURES), str(pvc_path), str(pv_path), str(pod_path))["ok"])
        pvc["metadata"]["uid"] = exchange["pvc_uid"]
        pvc_path.write_text(json.dumps(pvc))
        pv["spec"]["csi"]["driver"] = "other"
        pv_path.write_text(json.dumps(pv))
        self.assertFalse(ctl.verify_state(out, str(FIXTURES), str(pvc_path), str(pv_path), str(pod_path))["ok"])
        pv["spec"]["csi"]["driver"] = "driver.longhorn.io"
        pv_path.write_text(json.dumps(pv))
        pod["metadata"]["labels"]["app"] = "malicious"
        pod_path.write_text(json.dumps(pod))
        self.assertFalse(ctl.verify_state(out, str(FIXTURES), str(pvc_path), str(pv_path), str(pod_path))["ok"])

    def test_rotate_revoke_rollback_never_deletes_volume(self):
        plan, out = self.active_state()
        old_token = json.loads((out / "nextcloud-credential.json").read_text())["password"]
        old_hash = json.loads((out / "auth.json").read_text())["password_sha256"]
        rotated = ctl.rotate_state(out)
        self.assertEqual(rotated["generation"], 2)
        self.assertEqual(json.loads((out / "auth.json").read_text())["generation"], 2)
        self.assertNotEqual(json.loads((out / "auth.json").read_text())["password_sha256"], old_hash)
        self.assertEqual(os.stat(out / "nextcloud-credential.json").st_mode & 0o777, 0o600)
        self.assertTrue((out / "snapshots" / "generation-1" / "nextcloud-credential.json").exists())
        revoked = ctl.revoke_state(out)
        self.assertEqual(revoked["mode"], "revoked")
        self.assertFalse(revoked["enabled"])
        self.assertTrue(revoked["revocation"]["retain_volume"])
        self.assertEqual(revoked["revocation"]["retain_claim"], "exchange-" + ONE)
        self.assertFalse(json.loads((out / "auth.json").read_text())["enabled"])
        self.assertFalse((out / "nextcloud-credential.json").exists())
        self.assertEqual(revoked["generation"], 3)
        self.assertTrue(ctl.verify_state(out)["ok"])
        restored = ctl.rollback_state(out, 1)
        self.assertEqual(restored["mode"], "active")
        self.assertEqual(restored["generation"], 1)
        self.assertTrue((out / "nextcloud-credential.json").exists())
        self.assertEqual(json.loads((out / "nextcloud-credential.json").read_text())["password"], old_token)
        self.assertTrue(ctl.verify_state(out, str(FIXTURES))["ok"])

    def test_nextcloud_mount_lookup_is_per_bound_user(self):
        mounts = [
            {"mount_id": 1, "mount_point": "/我的实验文件", "applicable_users": ["nc-1"]},
            {"mount_id": 2, "mount_point": "/我的实验文件", "applicable_users": ["nc-2"]},
        ]
        self.assertEqual(support.nc._find_for_user(mounts, "我的实验文件", "nc-2")["mount_id"], 2)
        self.assertIsNone(support.nc._find_for_user(mounts, "我的实验文件", "nc-3"))


if __name__ == "__main__":
    unittest.main()
