# R50 W4 examples

`options.disabled.json` is the default-off shape. `options.active.json` shows the
strict boolean switches and requires a real image digest at publish time.
`fixture-nc-1/` contains the plan and generated Deployment/Service/NetworkPolicy
candidate for the first synthetic fixture. It deliberately omits `auth.json` and
`nextcloud-credential.json`; the controlled publisher must generate those with
`tools/exchange_ctl.py render` into a mode-0700 state directory and create the
referenced Secrets. Never apply the placeholder image or copy a credential into a
manifest, user workspace, log, or Git.
