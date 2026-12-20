# R50 W4 examples

`options.disabled.json` is the default-off shape. `options.active.json` shows the
strict boolean switches with the synthetic **test-only** image digest
`lab.local/lab-exchange-dav@sha256:bbbb…` and `"image_test_only": true`; the
generated fixture carries `lab.example/image-test-only: "true"`. This digest is
for isolated tests only. A controlled publisher must supply the actual
non-privileged image digest and remove the test-only marker.

`fixture-nc-1/` contains the plan and generated
Deployment/Service/NetworkPolicy candidate for the first synthetic fixture. The
Deployment has `nodeSelector: {lab.example/role: compute}` and the cloud policy
has the independent DNS 53 item in addition to the per-user DAV 8443 item. It
deliberately omits `auth.json` and `nextcloud-credential.json`; the controlled
publisher must generate those with `tools/exchange_ctl.py render` into a
mode-0700 state directory and create the referenced Secrets. Never apply the
test image or copy a credential into a manifest, user workspace, log, or Git.

`options.production.json` is the reviewed single-account production shape. It
uses the fixed non-test image digest
`lab.local/lab-exchange-dav@sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed`
and has no test marker. `single-record.json` and `single-expected.json` are the
paired ready record and independent expected identity/namespace/volume examples.
They are inputs to the explicit `render-single` / `verify-single` path; the
default `render` path still requires the two-user fixture. Do not add passwords
or other credential material to these examples or to generated manifests.

The real apply target writes a mode-0600 `nextcloud-mount.json` in the state
directory after OCC readback. Removal never guesses from the visible mount name;
keep this binding with the state, and use `nextcloud_external.py adopt` only
after manually reconciling a pre-upgrade state that lacks it.

Both the double-user example and newly rendered single-account manifests use the
formal pilot DAV envelope: requests `cpu=100m`, `memory=128Mi`,
`ephemeral-storage=64Mi`; limits `cpu=250m`, `memory=256Mi`,
`ephemeral-storage=128Mi`. The requests satisfy the actual LimitRange minimum
of cpu 100m/memory 128Mi. Do not lower the limit or use the old 50m/64Mi
requests.
