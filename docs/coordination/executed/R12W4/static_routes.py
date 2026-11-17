"""Add only candidate GET/HEAD asset routes; retain all upstream routes."""
import copy
import json
from pathlib import Path

HOST = "coder-candidate.lab.internal"


def add_static_routes(original, asset_map, static_root):
    config = copy.deepcopy(original)
    routes = config["apps"]["http"]["servers"]["private"]["routes"]
    matches = [(i, r) for i, r in enumerate(routes)
               if len(r.get("match", [])) == 1
               and r["match"][0].get("host") == [HOST]
               and "path" not in r["match"][0]
               and r.get("handle", [{}])[0].get("handler") == "reverse_proxy"]
    if len(matches) != 1:
        raise ValueError("candidate Coder fallback route is not uniquely identified")
    index, fallback = matches[0]
    if any(r.get("@id", "").startswith("lab-coder-nav-") for r in routes):
        raise ValueError("candidate static overlay is already present")
    additions = []
    for number, (old_path, new_file) in enumerate(asset_map.items()):
        if not old_path.startswith("/assets/") or "/" in new_file or Path(new_file).suffix not in (".js", ".css"):
            raise ValueError("invalid entry asset mapping")
        match = copy.deepcopy(fallback["match"][0])
        match.update({"method": ["GET", "HEAD"], "path": [old_path]})
        additions.append({"@id": f"lab-coder-nav-entry-{number}", "match": [match], "handle": [
            {"handler": "rewrite", "uri": "/assets/" + new_file},
            {"handler": "headers", "response": {"set": {"Cache-Control": ["no-store"], "X-Content-Type-Options": ["nosniff"]}}},
            {"handler": "file_server", "root": str(static_root)}
        ], "terminal": True})
    match = copy.deepcopy(fallback["match"][0])
    match.update({"method": ["GET", "HEAD"], "path": ["/assets/*"],
                  "file": {"root": str(static_root), "try_files": ["{http.request.uri.path}"]}})
    additions.append({"@id": "lab-coder-nav-chunks", "match": [match], "handle": [
        {"handler": "headers", "response": {"set": {"Cache-Control": ["public, max-age=31536000, immutable"], "X-Content-Type-Options": ["nosniff"]}}},
        {"handler": "file_server", "root": str(static_root)}
    ], "terminal": True})
    routes[index:index] = additions
    stripped = [r for r in routes if not r.get("@id", "").startswith("lab-coder-nav-")]
    assert stripped == original["apps"]["http"]["servers"]["private"]["routes"]
    without_http = copy.deepcopy(config)
    without_http["apps"]["http"]["servers"]["private"]["routes"] = stripped
    assert without_http == original
    return config
