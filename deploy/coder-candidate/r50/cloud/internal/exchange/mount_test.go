package exchange

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func testMountInfo(dataDir, fstype, source string) string {
	return "100 1 0:50 / " + dataDir + " rw,relatime - " + fstype + " " + source + " rw\n"
}

func TestParseMountInfoEscapes(t *testing.T) {
	entries, err := ParseMountInfo("1 2 3:4 / /tmp/a\\040b rw - nfs4 src rw\n")
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 1 || entries[0].MountPoint != "/tmp/a b" {
		t.Fatalf("entries = %#v", entries)
	}
}

func TestVerifyMountRequiresExactMountPoint(t *testing.T) {
	data := t.TempDir()
	info := filepath.Join(t.TempDir(), "mountinfo")
	if err := os.WriteFile(info, []byte(testMountInfo(data, "nfs4", "source")), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(data, info, "nfs4", "source"); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(data, info, "ext4", "source"); err == nil {
		t.Fatal("wrong fstype accepted")
	}
	if err := VerifyMount(data, info, "nfs4", "other"); err == nil {
		t.Fatal("wrong source accepted")
	}
	if err := VerifyMount(filepath.Join(data, "nested"), info, "", ""); err == nil {
		t.Fatal("subdirectory accepted as a mount point")
	}
	if err := VerifyMount("/", info, "", ""); err == nil {
		t.Fatal("root filesystem accepted")
	}
}

func TestVerifyMountRejectsSymlinkAndMalformedInfo(t *testing.T) {
	target := t.TempDir()
	link := filepath.Join(t.TempDir(), "link")
	if err := os.Symlink(target, link); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(link, filepath.Join(t.TempDir(), "missing"), "", ""); err == nil {
		t.Fatal("symlink data directory accepted")
	}
	info := filepath.Join(t.TempDir(), "mountinfo")
	if err := os.WriteFile(info, []byte("not enough fields\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(target, info, "", ""); err == nil || !strings.Contains(err.Error(), "malformed") {
		t.Fatalf("malformed mountinfo error = %v", err)
	}
}

func TestVerifyWritableUsesReservedTemporaryName(t *testing.T) {
	data := t.TempDir()
	if err := VerifyWritable(data); err != nil {
		t.Fatal(err)
	}
	entries, err := os.ReadDir(data)
	if err != nil {
		t.Fatal(err)
	}
	for _, entry := range entries {
		if strings.HasPrefix(entry.Name(), tempPrefix) {
			t.Fatalf("startup probe was not cleaned: %s", entry.Name())
		}
	}
}
