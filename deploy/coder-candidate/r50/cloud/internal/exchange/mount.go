package exchange

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type MountEntry struct {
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

// VerifyMount is deliberately a startup gate. A data directory that is merely
// a subdirectory of the container root filesystem is not an acceptable PVC
// mount, even if it is writable. The optional expected fstype/source checks are
// supplied by the controlled publisher when the Longhorn evidence is known.
func VerifyMount(dataDir, mountInfoPath, expectedFSType, expectedSource string) error {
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
	found := false
	for _, entry := range entries {
		if filepath.Clean(entry.MountPoint) != abs {
			continue
		}
		found = true
		if expectedFSType != "" && entry.FSType != expectedFSType {
			return fmt.Errorf("data mount fstype %q does not match %q", entry.FSType, expectedFSType)
		}
		if expectedSource != "" && !strings.Contains(entry.Source, expectedSource) {
			return fmt.Errorf("data mount source does not contain expected handle")
		}
		break
	}
	if !found {
		return fmt.Errorf("data directory %q is not a mount point", abs)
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
