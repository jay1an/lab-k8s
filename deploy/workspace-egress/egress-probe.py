#!/usr/bin/env python3
"""Minimal workspace egress probe: DNS, TCP/TLS, HTTP, git, dependency source and Agent entrypoints.

Direct mode (default) removes proxy variables and curl --noproxy, so results describe the
workspace's own egress, not a personal proxy. Credentials are never read or printed.
"""
import argparse, json, os, pathlib, re, shutil, socket, ssl, subprocess, sys, tempfile, time
import http.client as http_client

PROXY_KEYS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
HOSTS = [("github.com", 443), ("registry.npmjs.org", 443)]
AGENT_ENDPOINTS = [
    ("deepseek-anonymous", "api.deepseek.com", 443, "/"),
    ("openai-anonymous", "api.openai.com", 443, "/v1/models"),
    ("anthropic-anonymous", "api.anthropic.com", 443, "/v1/messages"),
]


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def proxy_state():
    present = {key: bool(os.environ.get(key)) for key in PROXY_KEYS}
    return {"present": any(present.values()), "keys": [k for k, v in present.items() if v]}


def clean_env():
    return {"PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8",
            "NO_PROXY": "*", "no_proxy": "*"}


def isolated_env(root):
    env = clean_env()
    env.update({
        "HOME": str(root / "home"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(root / "gitconfig"),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "/bin/false",
        "PIP_CONFIG_FILE": "/dev/null",
        "PIP_CACHE_DIR": str(root / "pip-cache"),
        "PIP_NO_INPUT": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PYTHONNOUSERSITE": "1",
    })
    return env


def sanitize(value):
    if not value:
        return value
    value = re.sub(r"(https?://)([^/@\s]+)@", r"\1***@", value)
    value = re.sub(r"(?i)(token|password|secret|authorization)[=:]\s*\S+", r"\1=***", value)
    return value


def command(name, args, env, timeout):
    executable = shutil.which(name, path=env["PATH"])
    if not executable:
        return {"status": "missing"}
    started = time.monotonic()
    try:
        result = subprocess.run([executable, *args], capture_output=True, text=True,
                                env=env, cwd=env["HOME"], timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "timeout" if isinstance(error, subprocess.TimeoutExpired) else "error",
                "error": type(error).__name__, "ms": round((time.monotonic() - started) * 1000)}
    return {"status": "ok" if result.returncode == 0 else "error",
            "returncode": result.returncode, "stdout": sanitize(result.stdout.strip())[:500],
            "stderr": sanitize(result.stderr.strip())[:300], "ms": round((time.monotonic() - started) * 1000)}


def dns(host):
    started = time.monotonic()
    try:
        infos = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
        addresses = sorted({info[4][0] for info in infos})
        return {"status": "ok", "addresses": addresses, "ms": round((time.monotonic() - started) * 1000)}
    except socket.gaierror as error:
        return {"status": "dns_error", "error": str(error)[:100], "ms": round((time.monotonic() - started) * 1000)}


def tls(host, port, timeout):
    result = {"status": "unknown"}
    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            result["tcp_ms"] = round((time.monotonic() - started) * 1000)
            context = ssl.create_default_context()
            with context.wrap_socket(raw, server_hostname=host) as secure:
                result.update(status="ok", tls_ms=round((time.monotonic() - started) * 1000),
                              protocol=secure.version(), cipher=secure.cipher()[0] if secure.cipher() else None,
                              cert_subject=dict(x[0] for x in secure.getpeercert().get("subject", [])))
    except socket.gaierror as error:
        result.update(status="dns_error", error=str(error)[:100])
    except (socket.timeout, TimeoutError):
        result.update(status="connect_timeout", error="tcp/tls timeout")
    except ssl.SSLError as error:
        result.update(status="tls_error", error=str(error)[:120])
    except OSError as error:
        result.update(status="connect_error", error=str(error)[:120])
    result["ms"] = round((time.monotonic() - started) * 1000)
    return result


def http(host, port, path, timeout):
    result = {"status": "unknown", "endpoint": host + path}
    started = time.monotonic()
    try:
        context = ssl.create_default_context()
        conn = http_client.HTTPSConnection(host, port, timeout=timeout, context=context)
        conn.request("GET", path, headers={"User-Agent": "lab-egress-probe/1", "Accept": "*/*"})
        response = conn.getresponse()
        body = response.read(512)
        result.update(status="http", code=response.status, reason=response.reason,
                      bytes=len(body), content_type=response.getheader("content-type"))
        conn.close()
    except socket.gaierror as error:
        result.update(status="dns_error", error=str(error)[:100])
    except (socket.timeout, TimeoutError):
        result.update(status="connect_timeout", error="http timeout")
    except ssl.SSLError as error:
        result.update(status="tls_error", error=str(error)[:120])
    except OSError as error:
        result.update(status="connect_error", error=str(error)[:120])
    result["ms"] = round((time.monotonic() - started) * 1000)
    return result


def classify_http(result):
    if result.get("status") == "http":
        code = result.get("code")
        if 200 <= code < 400:
            return "http_reached_ok"
        if code == 401:
            return "http_reached_auth_required"
        if code == 403:
            return "http_reached_forbidden"
        if 400 <= code < 500:
            return "http_reached_4xx"
        return "http_reached_5xx"
    return result.get("status", "unknown")


def tools(env, timeout):
    result = {}
    for name, args in (("python3", ["--version"]), ("curl", ["--version"]), ("git", ["--version"]),
                       ("node", ["--version"]), ("npm", ["--version"]), ("pip", ["--version"]),
                       ("codex", ["--version"]), ("claude", ["--version"]), ("dsh", ["--version"])):
        result[name] = command(name, args, env, timeout)
    return result


def required_ok(document):
    return all([
        document.get("http", {}).get("download", {}).get("status") == "ok",
        document.get("git", {}).get("shallow_clone", {}).get("status") == "ok",
        document.get("dependency", {}).get("pypi", {}).get("status") == "ok",
    ])


def probe(args):
    with tempfile.TemporaryDirectory(prefix="lab-egress-") as directory:
        return collect(args, pathlib.Path(directory))


def collect(args, tmp):
    env = isolated_env(tmp)
    (tmp / "home").mkdir()
    (tmp / "config").mkdir()
    (tmp / "gitconfig").write_text("")
    document = {"schema_version": 1, "collected_at": now(), "mode": "direct",
                "proxy_env": proxy_state(), "network": not args.no_network,
                "tools": tools(env, args.timeout), "dns": {}, "tls": {}, "http": {},
                "git": {}, "dependency": {}, "agents": {}}
    if args.no_network:
        document["skipped"] = "network checks disabled"
        return document
    for host, port in HOSTS:
        document["dns"][host] = dns(host)
        document["tls"][host] = tls(host, port, args.timeout)
    for label, host, path in (("github", "github.com", "/"),
                              ("npm", "registry.npmjs.org", "/-/ping")):
        result = http(host, 443, path, args.timeout)
        result["classification"] = classify_http(result)
        document["http"][label] = result
    repo = tmp / "hello"
    clone = command("git", ["-c", "http.proxy=", "-c", "https.proxy=", "-c", "credential.helper=",
                            "-c", "core.hooksPath=/dev/null", "clone", "--depth", "1",
                            "https://github.com/octocat/Hello-World.git", str(repo)], env, args.timeout * 6)
    document["git"]["shallow_clone"] = clone
    document["git"]["ls_remote"] = command("git", ["-c", "http.proxy=", "-c", "credential.helper=",
                                                   "-c", "core.hooksPath=/dev/null", "ls-remote",
                                                   "--heads", "https://github.com/octocat/Hello-World.git"],
                                           env, args.timeout * 3)
    download = tmp / "example.html"
    document["http"]["download"] = command("curl", ["-q", "--noproxy", "*", "-fsSL", "--max-time", str(args.timeout),
                                                    "-o", str(download), "https://example.com/"], env, args.timeout + 2)
    document["http"]["download"]["bytes"] = download.stat().st_size if download.exists() else 0
    dependency = tmp / "wheels"
    pip_args = ["download", "--no-deps", "--no-cache-dir", "--retries", "0",
                "--timeout", str(args.timeout), "--index-url", "https://pypi.org/simple",
                "--dest", str(dependency), "six==1.16.0"]
    pip_check = command("pip", pip_args, env, args.timeout * 3)
    launcher = "pip"
    if pip_check["status"] == "missing":
        pip_check = command("python3", ["-m", "pip", *pip_args], env, args.timeout * 3)
        launcher = "python3 -m pip"
    document["dependency"]["pypi"] = {**pip_check, "launcher": launcher}
    document["dependency"]["bytes"] = sum(p.stat().st_size for p in dependency.glob("*") if p.is_file())
    document["http"]["download"]["path"] = "https://example.com/"
    document["dependency"]["path"] = "pypi:six==1.16.0"
    for label, host, port, path in AGENT_ENDPOINTS:
        result = http(host, port, path, args.timeout)
        result["classification"] = classify_http(result)
        document["agents"][label] = result
    document["summary"] = {
        "download": document["http"]["download"].get("status"),
        "git_clone": document["git"]["shallow_clone"].get("status"),
        "dependency": document["dependency"]["pypi"].get("status"),
        "required_ok": required_ok(document),
        "dns_ok": all(value.get("status") == "ok" for value in document["dns"].values()),
        "tls_ok": all(value.get("status") == "ok" for value in document["tls"].values()),
        "agent_http": {label: value.get("classification") for label, value in document["agents"].items()},
    }
    document["agent_entries"] = {
        "codex": "codex --version; codex exec \"<task>\"  # requires authorized test account",
        "claude": "claude --version; claude -p \"<task>\"  # requires authorized test account",
        "dsh": "dsh --version; use the configured test account entry",
        "note": "anonymous endpoints only test reachability; actual task completion is separate",
    }
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=8)
    parser.add_argument("--no-network", action="store_true")
    parser.add_argument("--json", action="store_true", help="JSON output (default and only stable format)")
    parser.add_argument("--output")
    args = parser.parse_args()
    document = probe(args)
    text = json.dumps(document, indent=1, sort_keys=True) + "\n"
    if args.output:
        pathlib.Path(args.output).write_text(text)
    print(text)
    if args.no_network:
        return 0
    return 0 if document["summary"]["required_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
