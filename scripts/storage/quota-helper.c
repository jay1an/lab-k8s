#define _GNU_SOURCE
/* Linux UAPI bridge: no mounts, exports, services, shell, or filesystem feature changes.
 * ABI definitions come from the target system's Linux headers. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/dqblk_xfs.h>
#include <linux/fs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/quota.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef PRJQUOTA
#define PRJQUOTA 2 /* Linux UAPI; omitted by some musl sys/quota.h versions. */
#endif

static unsigned long long number(const char *s, unsigned long long maximum) {
    if (!*s || (*s == '0' && s[1])) { fputs("invalid numeric input\n", stderr); exit(2); }
    for (const char *p = s; *p; p++) if (*p < '0' || *p > '9') { fputs("invalid numeric input\n", stderr); exit(2); }
    errno = 0; char *end; unsigned long long value = strtoull(s, &end, 10);
    if (errno || *end || value > maximum) { fputs("numeric input out of range\n", stderr); exit(2); }
    return value;
}
static void failed(const char *what) { perror(what); exit(1); }
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    if (!strcmp(argv[1], "state") && argc == 3) {
        struct fs_quota_statv state = { .qs_version = FS_QSTATV_VERSION1 };
        if (quotactl(QCMD(Q_XGETQSTATV, PRJQUOTA), argv[2], 0, (void *)&state)) failed("quota state");
        printf("{\"accounting\":%s,\"enforcement\":%s}\n",
               state.qs_flags & FS_QUOTA_PDQ_ACCT ? "true" : "false",
               state.qs_flags & FS_QUOTA_PDQ_ENFD ? "true" : "false");
        return 0;
    }
    if ((!strcmp(argv[1], "get") && argc == 4) || (!strcmp(argv[1], "limit") && argc == 6)) {
        unsigned int id = (unsigned int)number(argv[3], 2147483647);
        if (!id) return 2;
        struct dqblk quota = {0};
        if (!strcmp(argv[1], "limit")) {
            if (geteuid()) return 2;
            quota.dqb_bhardlimit = quota.dqb_bsoftlimit = number(argv[4], 1ULL << 40);
            quota.dqb_ihardlimit = quota.dqb_isoftlimit = number(argv[5], 2147483647);
            if (!quota.dqb_bhardlimit || !quota.dqb_ihardlimit) return 2;
            quota.dqb_valid = QIF_BLIMITS | QIF_ILIMITS;
            if (quotactl(QCMD(Q_SETQUOTA, PRJQUOTA), argv[2], (int)id, (void *)&quota)) failed("quota limit");
        }
        if (quotactl(QCMD(Q_GETQUOTA, PRJQUOTA), argv[2], (int)id, (void *)&quota)) failed("quota get");
        printf("{\"blocks\":%llu,\"softBlocks\":%llu,\"inodes\":%llu,\"softInodes\":%llu,\"bytesUsed\":%llu,\"inodesUsed\":%llu}\n",
               (unsigned long long)quota.dqb_bhardlimit, (unsigned long long)quota.dqb_bsoftlimit,
               (unsigned long long)quota.dqb_ihardlimit, (unsigned long long)quota.dqb_isoftlimit,
               (unsigned long long)quota.dqb_curspace, (unsigned long long)quota.dqb_curinodes);
        return 0;
    }
    if ((!strcmp(argv[1], "inspect-fd") && argc == 3) || (!strcmp(argv[1], "assign-fd") && argc == 4)) {
        int fd = (int)number(argv[2], 2147483647); struct stat st; struct fsxattr attr;
        if (fstat(fd, &st) || !S_ISDIR(st.st_mode)) return 2;
        if (ioctl(fd, FS_IOC_FSGETXATTR, &attr)) failed("project inspect");
        if (!strcmp(argv[1], "assign-fd")) {
            if (geteuid()) return 2;
            unsigned int id = (unsigned int)number(argv[3], 2147483647);
            if (!id || attr.fsx_projid) return 2;
            attr.fsx_projid = id; attr.fsx_xflags |= FS_XFLAG_PROJINHERIT;
            if (ioctl(fd, FS_IOC_FSSETXATTR, &attr)) failed("project assign");
            if (ioctl(fd, FS_IOC_FSGETXATTR, &attr)) failed("project verify");
        }
        printf("{\"projectID\":%u,\"inherit\":%s}\n", attr.fsx_projid,
               attr.fsx_xflags & FS_XFLAG_PROJINHERIT ? "true" : "false");
        return 0;
    }
    return 2;
}
