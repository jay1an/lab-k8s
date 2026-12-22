#!/usr/bin/env python3
"""Reproducible R57 template-copy renderer/checker for CPU/T4 active templates.

This applies the personal-image contract to an already-rendered CPU/T4 template copy without
removing R50 exchange, R53 student-env or R54 package-source fragments, validates the helper
ref/id/jupyter selection, and can update the R53 template-env digest expression. It never
publishes or changes the central template.
"""
import argparse, json, pathlib, re, sys
HEX = re.compile(r"@sha256:[0-9a-f]{64}$")
PARAM = '''data "coder_parameter" "personal_image_id" {
  name         = "personal_image_id"
  display_name = "个人镜像 ID"
  description  = "由受信控制面传入的个人镜像 UUID；空值保持官方环境。镜像引用、摘要和 Jupyter 只从受信 helper 读取，不能由学生填写。"
  default      = ""
  mutable      = false
}

'''
LOCAL_ADD = '''  personal_image_id          = trimspace(try(data.coder_parameter.personal_image_id.value, ""))
  personal_image_expected    = local.personal_image_id != ""
  personal_image_helper_id   = try(data.external.lab_policy_admit[0].result.personal_image_id, "")
  personal_image_ref         = try(data.external.lab_policy_admit[0].result.personal_image_ref, "")
  personal_image_jupyter_raw = try(data.external.lab_policy_admit[0].result.personal_image_jupyter, "")
  personal_image_valid = local.personal_image_expected && (
    local.gate_enabled && local.gate != null &&
    local.personal_image_helper_id == local.personal_image_id &&
    can(regex("@sha256:[0-9a-f]{64}$", local.personal_image_ref)) &&
    contains(["true", "false"], local.personal_image_jupyter_raw)
  )
  effective_image = local.personal_image_expected ? (local.personal_image_valid ? local.personal_image_ref : (local.gate_enabled ? "" : local.workspace_image)) : local.workspace_image
'''
GATE = '''resource "terraform_data" "personal_image_gate" {
  count = local.personal_image_expected && local.gate_enabled ? 1 : 0
  lifecycle {
    precondition {
      condition     = local.personal_image_valid
      error_message = "Personal image requires a trusted helper response with matching personal_image_id, digest-pinned personal_image_ref and boolean personal_image_jupyter."
    }
  }
}

'''
def patch_main(text):
    if "personal_image_id" not in text:
        text = text.replace('data "coder_parameter" "memory" {', PARAM + 'data "coder_parameter" "memory" {', 1)
    if "local.personal_image_expected" not in text:
        text = text.replace('  workspace_image  = length(var.image_catalog) > 0 ? lookup(var.image_catalog, local.environment, "") : var.workspace_image\n  gate_transitions',
                            '  workspace_image  = length(var.image_catalog) > 0 ? lookup(var.image_catalog, local.environment, "") : var.workspace_image\n' + LOCAL_ADD + '  gate_transitions', 1)
    old_j = '  jupyterlab_enabled = length(var.image_catalog) > 0 ? try(var.environment_jupyterlab[local.environment], false) : var.enable_jupyterlab'
    new_j = '''  official_jupyterlab_enabled = length(var.image_catalog) > 0 ? try(var.environment_jupyterlab[local.environment], false) : var.enable_jupyterlab
  jupyterlab_enabled = local.personal_image_expected && local.personal_image_valid ? (local.personal_image_jupyter_raw == "true") : local.official_jupyterlab_enabled'''
    if old_j in text: text = text.replace(old_j, new_j, 1)
    if 'resource "terraform_data" "personal_image_gate"' not in text:
        text = text.replace('resource "terraform_data" "gpu_binding" {', GATE + 'resource "terraform_data" "gpu_binding" {', 1)
    text = text.replace('depends_on = [terraform_data.lab_policy_gate, terraform_data.ssd_binding]',
                        'depends_on = [terraform_data.lab_policy_gate, terraform_data.personal_image_gate, terraform_data.ssd_binding]')
    text = text.replace('condition     = length(var.image_catalog) == 0 || contains(keys(var.image_catalog), local.environment)',
                        'condition     = local.personal_image_expected || length(var.image_catalog) == 0 || contains(keys(var.image_catalog), local.environment)')
    text = text.replace('condition     = length(var.image_catalog) == 0 || can(regex("@sha256:[0-9a-f]{64}$", local.workspace_image))',
                        'condition     = can(regex("@sha256:[0-9a-f]{64}$", local.effective_image))')
    text = text.replace('          image             = local.workspace_image', '          image             = local.effective_image')
    # Embedded R53 fragments already in an active template must use the effective digest.
    text = text.replace('element(split("@sha256:", local.workspace_image), 1)',
                        'element(split("@sha256:", local.effective_image), 1)')
    # The official T4 digest assertion/stack/pth block is only valid for the official catalog image.
    # Guard with an escaped HCL interpolation so Terraform emits literal shell ${...}.
    lines = text.splitlines(keepends=True)
    out_lines = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if re.match(r'^\s*test "\$LAB_ENV_IMAGE_DIGEST" = sha256:[0-9a-f]{64}\s*$', line) and i + 1 < len(lines) and 'stack=/opt/py313' in lines[i + 1]:
            out_lines.append('              if [ -z "$${LAB_ENV_PERSONAL_IMAGE_ID:-}" ]; then\n')
            while i < len(lines):
                out_lines.append(lines[i])
                if 'test "$(cat "$dest")" = "$stack"' in lines[i]:
                    out_lines.append('              fi\n')
                    i += 1
                    break
                i += 1
            continue
        if re.match(r'^\s*test "\$LAB_ENV_IMAGE_DIGEST" = sha256:[0-9a-f]{64}\s*$', line):
            m = re.match(r'^(\s*)test "\$LAB_ENV_IMAGE_DIGEST" = (sha256:[0-9a-f]{64})\s*$', line)
            out_lines.append(m.group(1) + 'if [ -z "$${LAB_ENV_PERSONAL_IMAGE_ID:-}" ]; then test "$LAB_ENV_IMAGE_DIGEST" = ' + m.group(2) + '; fi\n')
            i += 1
            continue
        out_lines.append(line); i += 1
    text = ''.join(out_lines)
    if 'name  = "LAB_ENV_PERSONAL_IMAGE_ID"' not in text:
        needle = '''          env {
            name  = "CODER_WORKSPACE_ID"
            value = data.coder_workspace.current.id
          }'''
        add = needle + '''
          env {
            name  = "LAB_ENV_PERSONAL_IMAGE_ID"
            value = local.personal_image_id
          }
          env {
            name  = "LAB_ENV_IMAGE_JUPYTER"
            value = tostring(local.jupyterlab_enabled)
          }'''
        text = text.replace(needle, add, 1)
    return text

def patch_template_env(text):
    return text.replace("element(split(\"@sha256:\", local.workspace_image), 1)",
                        "element(split(\"@sha256:\", local.effective_image), 1)")

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--template", required=True)
    p.add_argument("--template-env")
    p.add_argument("--selected-image", required=True)
    p.add_argument("--personal-id", default="")
    p.add_argument("--helper-personal-id", default="")
    p.add_argument("--helper-personal-ref", default="")
    p.add_argument("--helper-personal-jupyter", default="")
    p.add_argument("--template-name", choices=["cpu", "gpu"], required=True)
    p.add_argument("--output")
    p.add_argument("--output-env")
    a = p.parse_args(argv)
    try:
        if not HEX.search(a.selected_image): raise ValueError("selected image must be digest-pinned")
        text = pathlib.Path(a.template).read_text()
        rendered = patch_main(text)
        required = ["data.coder_parameter.personal_image_id", "local.effective_image",
                    "local.personal_image_expected", "data.coder_workspace.current.id",
                    "local.home_path", "local.personal_image_valid", "LAB_ENV_PERSONAL_IMAGE_ID", "LAB_ENV_IMAGE_JUPYTER"]
        if any(x not in rendered for x in required):
            raise ValueError("rendered template lacks R57 personal-image contract")
        expected = bool(a.personal_id)
        if expected:
            if a.helper_personal_id != a.personal_id or not HEX.search(a.helper_personal_ref) or a.helper_personal_jupyter not in ("true", "false"):
                raise ValueError("personal image lacks matching trusted helper id/ref/jupyter; refusing fallback")
            effective, jupyter = a.helper_personal_ref, a.helper_personal_jupyter == "true"
        else:
            effective, jupyter = a.selected_image, None
        digest = "sha256:" + effective.split("@sha256:", 1)[1]
        out = {"template": a.template_name, "effective_image": effective, "image_digest": digest,
               "personal_id": a.personal_id, "jupyter": jupyter, "rendered": str(a.output) if a.output else None}
        if a.output:
            pathlib.Path(a.output).write_text(rendered)
        if a.template_env:
            env_text = patch_template_env(pathlib.Path(a.template_env).read_text())
            if "local.effective_image" not in env_text: raise ValueError("template-env digest did not use effective_image")
            if a.output_env: pathlib.Path(a.output_env).write_text(env_text)
            out["template_env_effective_digest"] = True
        print(json.dumps(out, ensure_ascii=False)); return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "reason": str(exc)[:300]}, ensure_ascii=False)); return 2
if __name__ == "__main__": sys.exit(main())
