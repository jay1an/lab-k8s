#!/usr/bin/env python3
"""Install an idempotent login-shell PATH block in the user's own profile."""
import fcntl, os, pathlib, shlex, sys

def install(home, bin_dir):
    home = pathlib.Path(home)
    if not home.is_dir():
        raise ValueError("HOME is not a directory")
    bin_dir = str(bin_dir)
    candidates = [home / ".bash_profile", home / ".bash_login", home / ".profile"]
    target = next((p for p in candidates if p.exists()), home / ".profile")
    if target.is_symlink():
        raise ValueError("refusing symlink profile")
    marker = "# >>> lab workspace tools >>>"
    block = (marker + "\n"
             + "case \":$PATH:\" in\n"
             + "  *:" + shlex.quote(bin_dir) + ":*) ;;\n"
             + "  *) PATH=" + shlex.quote(bin_dir) + ":\"$PATH\" ;;\n"
             + "esac\n"
             + "export PATH\n"
             + "# <<< lab workspace tools <<<\n")
    lock_path = home / ".lab-workspace-cli.lock"
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        data = target.read_text() if target.exists() else ""
        if marker not in data:
            with target.open("a") as out:
                if data and not data.endswith("\n"):
                    out.write("\n")
                out.write(block)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return target

def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: ensure-cli-path.py <home> <tool-dir>")
    try:
        target = install(sys.argv[1], sys.argv[2])
    except Exception as exc:
        print("workspace path setup skipped: " + str(exc), file=sys.stderr)
        return 1
    print("workspace CLI PATH profile: " + str(target))
    return 0
if __name__ == "__main__": sys.exit(main())
