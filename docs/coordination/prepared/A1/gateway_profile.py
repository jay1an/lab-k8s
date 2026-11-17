"""Add the A1 routes while preserving every byte-equivalent old route object."""
import copy
import hashlib
import json

CODER = "coder-candidate.lab.internal"
IDP = "idp-candidate.lab.internal"


def routes(addresses, allowed):
    def match(host, paths=None, method=None):
        m = {"host": [host], "remote_ip": {"ranges": allowed}}
        if paths:
            m["path"] = paths
        if method:
            m["method"] = [method]
        return m

    def deny(m):
        return {"match": [m], "handle": [{"handler": "static_response", "status_code": 403}], "terminal": True}

    def proxy(m, address):
        return {"match": [m], "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": address}],
                "headers": {"request": {"delete": ["Forwarded"], "set": {"X-Forwarded-Proto": ["https"]}}}}], "terminal": True}

    return [
        deny(match(CODER, ["/api/v2/users/first", "/api/v2/users/login"], "POST")),
        deny(match(CODER, ["/internal", "/internal/*"])),
        proxy(match(CODER, ["/lab", "/lab/*"]), addresses["portal"] + ":8080"),
        proxy(match(CODER, ["/api/v2/lab/platform", "/api/v2/lab/platform/*"]), addresses["policy"] + ":8099"),
        proxy(match(CODER), addresses["coder"] + ":3000"),
        proxy(match("*.apps." + CODER), addresses["coder"] + ":3000"),
        proxy(match(IDP, ["/realms/lab-candidate/.well-known/openid-configuration",
                         "/realms/lab-candidate/protocol/openid-connect/*",
                         "/realms/lab-candidate/login-actions/*", "/resources/*"]), addresses["keycloak"] + ":8080"),
        deny(match(IDP)),
    ]


def render(raw, plan, certificate, key):
    if hashlib.sha256(raw).hexdigest() != plan["gateway_base_sha256"]:
        raise ValueError("gateway base checksum changed; review again before switching")
    config = json.loads(raw)
    server = config["apps"]["http"]["servers"]["private"]
    old = copy.deepcopy(server["routes"])
    if len(old) != 4 or old[-1] != {"handle": [{"handler": "static_response", "status_code": 403}]}:
        raise ValueError("unexpected gateway route layout")
    names = {h for r in old for m in r.get("match", []) for h in m.get("host", [])}
    if names & {CODER, IDP, "*.apps." + CODER}:
        raise ValueError("candidate hostname already routed")
    allowed = old[0]["match"][0]["remote_ip"]["ranges"]
    if set(allowed) != {"10.0.0.0/24", "10.0.0.179/32"}:
        raise ValueError("gateway source ACL changed")
    newroutes = routes(plan["addresses"], allowed)
    server["routes"] = old[:-1] + newroutes + old[-1:]
    config["apps"]["tls"]["certificates"]["load_files"].append({"certificate": str(certificate), "key": str(key)})
    assert server["routes"][:3] == old[:3] and server["routes"][-1] == old[-1]
    return config
