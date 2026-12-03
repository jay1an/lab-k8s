#!/bin/sh
# R26 workspace startup: normalize the trusted personal Home/dev as the
# registered non-root user. Preserve all data; never chown/chmod recursively.
set -eu
(
home="$LAB_HOME"
dev="$home/dev"

lock_acquire() {
  lock="$home/.r26-dev-repair.lock"
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$lock"
    flock -w 10 9 || { echo "R26: dev repair lock timeout" >&2; exit 1; }
  else
    lock_dir="$home/.r26-dev-repair.lock.d"
    n=0
    while ! mkdir "$lock_dir" 2>/dev/null; do
      n=$((n + 1))
      if [ "$n" -ge 10 ]; then
        now="$(date +%s)"
        mtime="$(stat -c %Y "$lock_dir" 2>/dev/null || echo "$now")"
        if [ $((now - mtime)) -ge 60 ]; then
          rmdir "$lock_dir" 2>/dev/null || true
          continue
        fi
        echo "R26: dev repair lock timeout" >&2
        exit 1
      fi
      sleep 1
    done
    trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT INT TERM HUP
  fi
}

if [ -L "$dev" ]; then
  echo "R26: refusing symlink Home/dev" >&2
  exit 1
fi
if [ -e "$dev" ]; then
  [ -d "$dev" ] || { echo "R26: Home/dev is not a directory" >&2; exit 1; }
  if [ ! -w "$dev" ]; then
    # Only the legacy repair takes the lock; usable dirs never block startup.
    lock_acquire
    # Re-check under the lock so a second initializer cannot move the writable
    # dev that the first one just installed.
    if [ -e "$dev" ] && [ ! -w "$dev" ]; then
      [ -d "$dev" ] || { echo "R26: Home/dev is not a directory" >&2; exit 1; }
      entries="$(find "$dev" -mindepth 1 -maxdepth 1 -print -quit)" || {
        echo "R26: cannot enumerate Home/dev; preserving it" >&2
        exit 1
      }
      [ -z "$entries" ] || {
        echo "R26: Home/dev is not writable and not empty; administrator repair required" >&2
        exit 1
      }
      # A user's intentional 0555 empty dir is not a legacy root dir.
      [ "$(stat -c %u "$dev")" = 0 ] || {
        echo "R26: Home/dev is not writable and is not a root-owned legacy dir" >&2
        exit 1
      }
      backup="$(mktemp -d "$home/.dev-before-r26-XXXXXXXX")"
      rmdir "$backup"
      if mv -T "$dev" "$backup"; then
        mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
      else
        [ -d "$dev" ] && [ -w "$dev" ] || { echo "R26: cannot replace legacy Home/dev" >&2; exit 1; }
        [ -e "$backup" ] && { echo "R26: backup path collision" >&2; exit 1; }
      fi
    fi
  fi
else
  mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
fi

# Unique probe name: PIDs are not unique across containers sharing this Home.
probe="$(mktemp -d "$dev/.lab-home-init-XXXXXXXX")"
owner="$(stat -c %u "$probe")"
group="$(stat -c %g "$probe")"
rmdir "$probe"
[ "$owner" = "$(id -u)" ] && [ "$group" = "$(id -g)" ] || {
  echo "R26: Home/dev probe ownership is not the registered identity" >&2
  exit 1
}
)
