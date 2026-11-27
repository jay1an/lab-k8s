#!/bin/sh
# R26 workspace startup: normalize the trusted personal Home/dev as the
# registered non-root user. Preserve all data; never chown/chmod recursively.
set -eu
home="$LAB_HOME"
dev="$home/dev"
if [ -L "$dev" ]; then
  echo "R26: refusing symlink Home/dev" >&2
  exit 1
fi
if [ -e "$dev" ]; then
  [ -d "$dev" ] || { echo "R26: Home/dev is not a directory" >&2; exit 1; }
  if [ -w "$dev" ]; then
    # Already usable, including a user-repaired or intentionally read-only-mode
    # directory whose parent grants no write? -w is the actual access check.
    :
  else
    [ -z "$(find "$dev" -mindepth 1 -maxdepth 1 -print -quit)" ] || {
      echo "R26: Home/dev is not writable and not empty; administrator repair required" >&2
      exit 1
    }
    # Only a confirmed root-owned legacy dir may be renamed. A user's own 0555
    # empty directory is intentional and must be rejected, not replaced.
    [ "$(stat -c %u "$dev")" = 0 ] || {
      echo "R26: Home/dev is not writable and is not a root-owned legacy dir" >&2
      exit 1
    }
    backup="$(mktemp -d "$home/.dev-before-r26-XXXXXXXX")"
    rmdir "$backup"
    if mv -T "$dev" "$backup"; then
      mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
    else
      # Another initializer may have installed a usable dev first, or the
      # unique backup name was taken; never overwrite an existing backup.
      [ -d "$dev" ] && [ -w "$dev" ] || { echo "R26: cannot replace legacy Home/dev" >&2; exit 1; }
      [ -e "$backup" ] && { echo "R26: backup path collision" >&2; exit 1; }
    fi
  fi
else
  mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
fi
# Verify access with a registered-identity directory probe, then remove it.
probe="$dev/.lab-home-init-$$"
mkdir "$probe"
owner="$(stat -c %u "$probe")"
group="$(stat -c %g "$probe")"
rmdir "$probe"
[ "$owner" = "$(id -u)" ] && [ "$group" = "$(id -g)" ] || {
  echo "R26: Home/dev probe ownership is not the registered identity" >&2
  exit 1
}
