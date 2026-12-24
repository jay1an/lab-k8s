package exchange

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

type MountEntry struct {
	Root       string
	MountPoint string
	FSType     string
	Source     string
}

func unescapeMountField(s string) string {
	var b strings.Builder
	for i := 0; i < len(s); i++ {
		if s[i] == '\\' && i+3 < len(s) {
			n, err := strconv.ParseUint(s[i+1:i+4], 8, 8)
			if err == nil {
				b.WriteByte(byte(n))
				i += 3
				continue
			}
		}
		b.WriteByte(s[i])
	}
	return b.String()
}

func ParseMountInfo(raw string) ([]MountEntry, error) {
	var out []MountEntry
	sc := bufio.NewScanner(strings.NewReader(raw))
	sc.Buffer(make([]byte, 1024), 1024*1024)
	for sc.Scan() {
		fields := strings.Fields(sc.Text())
		sep := -1
		for i, f := range fields {
			if f == "-" {
				sep = i
				break
			}
		}
		if sep < 6 || sep+3 >= len(fields) {
			// Lines are expected to be well-formed. Rejecting a malformed line is
			// safer than silently accepting a mount table with a lost separator.
			return nil, fmt.Errorf("malformed mountinfo line")
		}
		out = append(out, MountEntry{
			Root:       unescapeMountField(fields[3]),
			MountPoint: unescapeMountField(fields[4]),
			FSType:     unescapeMountField(fields[sep+1]),
			Source:     unescapeMountField(fields[sep+2]),
		})
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	return out, nil
}

func nfsSourcePath(source string) (string, error) {
	idx := strings.Index(source, ":/")
	if idx <= 0 {
		return "", errors.New("NFS source must be host:/path")
	}
	host := source[:idx]
	if strings.TrimSpace(host) == "" || strings.ContainsAny(host, " \t\r\n") {
		return "", errors.New("NFS source host is invalid")
	}
	exportPath := source[idx+1:]
	if !strings.HasPrefix(exportPath, "/") {
		return "", errors.New("NFS source path must be absolute")
	}
	return exportPath, nil
}

// VerifyMount is deliberately a startup gate. A data directory that is merely
// a subdirectory of the container root filesystem is not an acceptable PVC
// mount, even if it is writable. The expected fstype and volume handle are
// supplied by the controlled publisher.
//
// Longhorn RWX NFSv4 has two observed subPath=files shapes:
//   - kernel root "/" with export source host:/<handle>/files
//   - kernel root "/files" with export source host:/<handle>
//
// Only the two exact shapes are accepted; a volume-root mount at "/" with
// source host:/<handle> is rejected even if its directory happens to be 0700.
func VerifyMount(dataDir, mountInfoPath, expectedFSType, expectedSource string) error {
	if expectedFSType == "" || expectedSource == "" {
		return errors.New("expected mount type and source handle are required")
	}
	abs, err := filepath.Abs(dataDir)
	if err != nil {
		return err
	}
	abs = filepath.Clean(abs)
	if abs == "/" {
		return errors.New("data directory may not be the root filesystem")
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return fmt.Errorf("data directory unavailable: %w", err)
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.IsDir() {
		return errors.New("data directory must be a real directory, not a symlink")
	}
	raw, err := os.ReadFile(mountInfoPath)
	if err != nil {
		return fmt.Errorf("mount table unavailable: %w", err)
	}
	entries, err := ParseMountInfo(string(raw))
	if err != nil {
		return err
	}
	var matches []MountEntry
	for _, entry := range entries {
		if filepath.Clean(entry.MountPoint) != abs {
			continue
		}
		matches = append(matches, entry)
	}
	if len(matches) == 0 {
		return fmt.Errorf("data directory %q is not a mount point", abs)
	}
	if len(matches) > 1 {
		return fmt.Errorf("data directory has %d mount records; cannot uniquely identify subPath=files", len(matches))
	}
	entry := matches[0]
	if entry.FSType != expectedFSType {
		return fmt.Errorf("data mount fstype %q does not match %q", entry.FSType, expectedFSType)
	}
	exportPath, err := nfsSourcePath(entry.Source)
	if err != nil {
		return err
	}
	switch entry.Root {
	case "/":
		expectedPath := "/" + expectedSource + "/files"
		if exportPath == "/"+expectedSource {
			return fmt.Errorf("data mount is the volume root; expected NFS source path %q", expectedPath)
		}
		if exportPath != expectedPath {
			return fmt.Errorf("data mount root / requires NFS source path %q, got %q", expectedPath, exportPath)
		}
	case "/files":
		expectedPath := "/" + expectedSource
		if exportPath != expectedPath {
			return fmt.Errorf("data mount root /files requires NFS source path %q, got %q", expectedPath, exportPath)
		}
	default:
		return fmt.Errorf("data mount root %q is neither / nor /files", entry.Root)
	}
	return nil
}

// VerifyDataDirectory enforces the W1 initialization contract for the mounted
// files subdirectory. The directory must be the bound owner's 0700 directory;
// in particular it must not be the shared volume root.
func VerifyDataDirectory(dataDir string, expectedUID int) error {
	if expectedUID <= 0 {
		return errors.New("expected UID is required")
	}
	abs, err := filepath.Abs(dataDir)
	if err != nil {
		return err
	}
	info, err := os.Lstat(filepath.Clean(abs))
	if err != nil {
		return fmt.Errorf("data directory unavailable: %w", err)
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.IsDir() {
		return errors.New("data directory must be a real directory, not a symlink")
	}
	sys, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return errors.New("data directory owner is unavailable")
	}
	if int(sys.Uid) != expectedUID {
		return fmt.Errorf("data directory owner UID %d does not match required UID %d", sys.Uid, expectedUID)
	}
	if info.Mode()&(os.ModePerm|os.ModeSetuid|os.ModeSetgid|os.ModeSticky) != 0o700 {
		return fmt.Errorf("data directory mode %04o is not the required 0700", info.Mode().Perm())
	}
	return nil
}

// VerifyWritable verifies the mounted filesystem itself is writable. It uses a
// reserved temporary name and removes it immediately.
func VerifyWritable(dataDir string) error {
	f, err := os.CreateTemp(dataDir, tempPrefix+"*"+tempSuffix)
	if err != nil {
		return fmt.Errorf("data mount is not writable: %w", err)
	}
	name := f.Name()
	defer os.Remove(name)
	if _, err := f.Write([]byte("exchange-mount-check\n")); err != nil {
		f.Close()
		return fmt.Errorf("data mount write check failed: %w", err)
	}
	if err := f.Close(); err != nil {
		return fmt.Errorf("data mount close check failed: %w", err)
	}
	return nil
}

// The Longhorn NFS server owns the root of each export. Only this exact
// provisioned root is special. The personal directories, every descendant
// and every file still have to belong to the bound non-root user.
func homeExportOwner(owner, group uint32, mode os.FileMode, uid int) bool {
	return uid > 0 && (int(owner) == uid || (owner == 0 && group == 0 && mode.Perm() == 0777))
}

// VerifyHomeMount checks the independent RWX volume. The exchange mount
// uses its files subdirectory, while this private process receives the
// existing Home claim at the root of the owner's separate NFS export.
func VerifyHomeMount(dir, mountInfoPath, handle string, uid int) error {
	if uid <= 0 || !strings.HasPrefix(handle, "pvc-") || !runID.MatchString(strings.TrimPrefix(handle, "pvc-")) {
		return errors.New("missing Home volume identity")
	}
	info, err := os.Lstat(dir)
	if err != nil || !info.IsDir() || os.Geteuid() != uid {
		return errors.New("unexpected Home root or runtime UID")
	}
	stat, ok := info.Sys().(*syscall.Stat_t)
	if !ok || !homeExportOwner(stat.Uid, stat.Gid, info.Mode(), uid) {
		return errors.New("unexpected Home root or owner")
	}
	raw, err := os.ReadFile(mountInfoPath)
	if err != nil {
		return err
	}
	entries, err := ParseMountInfo(string(raw))
	if err != nil {
		return err
	}
	found := false
	for _, entry := range entries {
		if entry.MountPoint != dir {
			continue
		}
		source, err := nfsSourcePath(entry.Source)
		if found || entry.Root != "/" || entry.FSType != "nfs4" || err != nil || source != "/"+handle {
			return errors.New("unexpected Home export")
		}
		found = true
	}
	if !found {
		return errors.New("Home not mounted")
	}
	return nil
}
