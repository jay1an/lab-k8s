"""Replace only our previous candidate asset overlay, keeping all other routes."""
import copy
from static_routes import add_static_routes


def upgrade_routes(original, mapping, site):
    routes = original["apps"]["http"]["servers"]["private"]["routes"]
    expected = {"lab-coder-nav-entry-0", "lab-coder-nav-entry-1", "lab-coder-nav-chunks"}
    old = {r.get("@id") for r in routes if r.get("@id", "").startswith("lab-coder-nav-")}
    if old != expected:
        raise ValueError("the previous candidate asset overlay changed; inspect before updating")
    base = copy.deepcopy(original)
    base["apps"]["http"]["servers"]["private"]["routes"] = [
        r for r in routes if r.get("@id") not in expected]
    result = add_static_routes(base, mapping, site)
    stripped = copy.deepcopy(result)
    stripped["apps"]["http"]["servers"]["private"]["routes"] = [
        r for r in stripped["apps"]["http"]["servers"]["private"]["routes"]
        if not r.get("@id", "").startswith("lab-coder-nav-")]
    if stripped != base:
        raise ValueError("a non-asset route changed")
    return result
