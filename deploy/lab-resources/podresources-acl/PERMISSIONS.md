# PodResources one-shot ACL pilot (R36I)

Directory `/var/lib/kubelet/pod-resources` is `750 root:root`; socket
`/var/lib/kubelet/pod-resources/kubelet.sock` is `755 root:root`. Collector runs as
65532:65532 and joins dedicated **GID 63001** (`lab-gpu-collector`).
`supplementalGroups` is `[63001]`, not 0.

The package is one-shot: **no systemd path/service listener**. After kubelet recreates the
socket, the socket ACL is lost; rerun `podresources-acl apply --gid 63001` in the joint window.

## Numeric ACL / effective permission

`getfacl -n -p` is used. The effective named-group permission is the group entry AND the ACL
mask (e.g. entry `rwx` with mask `r-x` is effectively `r-x`). `check` requires effective
`r-x` on the directory and effective `rwx` on the socket.

## Commands

```sh
sudo deploy/lab-resources/podresources-acl/podresources-acl.py check --gid 63001
sudo deploy/lab-resources/podresources-acl/podresources-acl.py apply --gid 63001
sudo deploy/lab-resources/podresources-acl/podresources-acl.py revoke --gid 63001
```

`check`: missing socket, non-socket/regular file, wrong ownership/type, or missing effective
ACL → exit 2. `apply` requires a real directory and a real Unix socket. It records both
numeric ACLs first; if the second (socket) change fails, the first path's original ACL is
restored and it exits nonzero. `revoke` removes only `g:63001` entries.

Real connect check (operator/root, joint window); only the dedicated group is added:

```sh
sudo setpriv --reuid=65532 --regid=65532 --groups=63001 \
  python3 -c 'import socket;s=socket.socket(socket.AF_UNIX);s.connect("/var/lib/kubelet/pod-resources/kubelet.sock");print("connected")'
```

Without apply: Permission denied; after apply: connected; after revoke: Permission denied.

## Install / revoke

```sh
sudo deploy/lab-resources/podresources-acl/install-once.sh
sudo deploy/lab-resources/podresources-acl/revoke-once.sh
```

Install only creates the group, copies the script, and applies once; it does not enable any
unit. If the socket is recreated, rerun apply manually. Do not chmod/chown or add group 0.

## Revoke details (R36J)

Grant writes `/run/lab-gpu-podresources-acl.json` (0600) with the original numeric ACL,
inode/dev, original mask, and the post-grant socket identity (inode/dev/ctime). Revoke:

1. Always restores the directory ACL when the directory inode is unchanged; this happens
   even if the old socket is missing.
2. Restores the original socket ACL only when the current socket matches the post-grant
   inode/dev/ctime.
3. If kubelet replaced the socket (new inode/ctime), it never applies the old ACL to the new
   socket; it only removes `g:63001` and leaves other ACLs untouched.
4. Verifies the directory mask equals the original mask after restore and that `g:63001`
   is absent before deleting the state file.

Only the exact group `lab-gpu-collector:63001` is accepted; another group name/GID is refused.

## R36K ordering / duplicate / new-socket rules

- The original ACL state is written **before** the first `setfacl`; if the state write fails,
  neither directory nor socket ACL is changed.
- A second `apply` is refused while the saved state exists; the first backup and ACLs are
  preserved.
- If kubelet replaced the socket, revoke restores the original directory ACL and leaves the
  **entire new socket ACL untouched** (including any g:63001 entry); it only restores the old
  socket ACL when the post-grant inode/dev/ctime still match.
- If the socket is gone, the directory ACL is still restored.

## R36L post-grant state failure

If the **second** state write (after ACL changes, recording socket identity) raises `OSError`,
both original ACLs are restored immediately and only after successful restoration is the
backup state file removed. If restoration itself fails, the backup is kept and the command
reports its path. This is covered by `test_post_grant_state_oserror_restores_both_and_cleans_backup`.
