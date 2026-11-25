# Limited NAS UID/GID mapping check (compute node, operator)

Use only a new dedicated test directory; do not chown the five existing NAS directories and do
not treat root-created 99:99 files as proof of user mapping.

```sh
sudo mkdir -p /mnt/nas-r22-uidtest
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2 192.168.1.201:/nas /mnt/nas-r22-uidtest
sudo mkdir -p /mnt/nas-r22-uidtest/r22-uidtest-$(date +%s)
# as ordinary UID 10000
sudo -u '#10000' sh -c 'cd <new-test-dir> && echo userA > a.txt && sync'
sudo -u '#10001' sh -c 'cd <new-test-dir> && echo userB > b.txt && sync'
stat -c '%u:%g %a %n' <new-test-dir>/*
# B must not read/write A's file; A must own its own file.
sudo -u '#10001' sh -c 'cat <new-test-dir>/a.txt'   # must fail
sudo -u '#10000' sh -c 'cat <new-test-dir>/a.txt'   # must succeed
```

Expected: files owned by 10000/10001, not all 99:99; B cannot read A. If files collapse to
99:99 or cross-user access succeeds, mapping/isolation is not proven and archive/public data
sharing must remain closed. Unmount afterwards; do not modify NAS web settings or the existing
directories. The temporary `*(rw)` policy remains the user's decision.
