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
