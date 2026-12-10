#!/usr/bin/env python3
"""Render the isolated expiry pilot. All three scopes are mandatory."""
import argparse, pathlib, re, sys
from uuid import UUID
HERE = pathlib.Path(__file__).resolve().parent
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
def uuid_arg(value, label):
    if not UUID_RE.match(value or ""):
        raise argparse.ArgumentTypeError(f"{label} must be a canonical UUID")
    if UUID(value).int == 0:
        raise argparse.ArgumentTypeError(f"{label} must be nonzero")
    return value
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--build", required=True, help="current start build UUID")
    ap.add_argument("--namespace", default="")
    ap.add_argument("--image", required=True)
    ap.add_argument("--policy-url", required=True)
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--credential-owner", required=True, help="Coder account that owns the write credential")
    ap.add_argument("--policy-secret", default="lab-runtime-expiry-policy-token")
    ap.add_argument("--coder-secret", default="lab-runtime-expiry-coder-token")
    a=ap.parse_args()
    owner=a.owner; workspace=a.workspace; build=a.build
    try:
        uuid_arg(owner,"owner"); uuid_arg(workspace,"workspace"); uuid_arg(build,"build"); uuid_arg(a.credential_owner,"credential-owner")
    except argparse.ArgumentTypeError as e:
        ap.error(str(e))
    expected="coder-u-"+owner
    if a.namespace and a.namespace != expected:
        ap.error("namespace must equal coder-u-<owner>")
    ns=a.namespace or expected
    if a.credential_owner != owner:
        ap.error("credential-owner must equal the test owner")
    if not all([owner,workspace,build,ns,a.image,a.policy_url,a.coder_url,a.policy_secret,a.coder_secret]):
        ap.error("owner, workspace, build, image, URLs and secret references are required")
    replacements={"__OWNER__":owner,"__WORKSPACE__":workspace,"__BUILD__":build,
                  "__NAMESPACE__":ns,"__IMAGE__":a.image,"__POLICY_URL__":a.policy_url,"__CODER_URL__":a.coder_url,
                  "__POLICY_SECRET__":a.policy_secret,"__CODER_SECRET__":a.coder_secret}
    out=pathlib.Path(a.out); out.mkdir(parents=True,exist_ok=True)
    parts=[]
    for name in ("namespace.yaml.tmpl","rbac.yaml.tmpl","deployment.yaml.tmpl"):
        text=(HERE/name).read_text()
        for k,v in replacements.items(): text=text.replace(k,v)
        assert "__" not in text, f"unreplaced placeholder in {name}"
        parts.append(text)
    (out/"pilot.yaml").write_text("---\n".join(parts))
    (out/"pilot-metadata.json").write_text(__import__("json").dumps({
        "owner_id": owner, "workspace_id": workspace, "current_build_id": build,
        "namespace": ns, "credential_owner": a.credential_owner,
        "policy_secret": a.policy_secret, "coder_secret": a.coder_secret,
        "authorization": "dedicated pilot Coder token + pilot Policy runtime token",
        "revocation": "scale deployment to 0, delete pilot objects and both secrets; workspace/Home retained"
    }, indent=2)+"\n")
    print(out/"pilot.yaml")
if __name__=="__main__": main()
