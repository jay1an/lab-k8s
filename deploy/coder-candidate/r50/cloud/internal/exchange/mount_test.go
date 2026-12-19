package exchange

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func testMountInfo(dataDir, root, fstype, source string) string {
	return "100 1 0:50 " + root + " " + dataDir + " rw,relatime - " + fstype + " " + source + " rw\n"
}

func TestParseMountInfoEscapes(t *testing.T) {
	entries, err := ParseMountInfo("1 2 3:4 / /tmp/a\\040b rw - nfs4 src rw\n")
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 1 || entries[0].Root != "/" || entries[0].MountPoint != "/tmp/a b" {
		t.Fatalf("entries = %#v", entries)
	}
}

const (
	longhornHandleA = "pvc-f4a948dc-a9ab-4a55-b2ad-83a1d044f0ae"
	longhornHandleB = "pvc-c162fe23-a0be-45c4-b484-3e5564de36f3"
)

// The two node samples are the real Longhorn NFSv4 subPath=files lines from
// COORDINATOR-R50-REVIEW-03, with only the mount point changed to /data.
func TestVerifyMountActualLonghornNFSv4TwoNodeSamples(t *testing.T) {
	cases := []struct {
		name, host, handle, line string
	}{
		{"node-a", "172.21.65.149", longhornHandleA,
			"5484 5476 0:446 / /data rw,relatime - nfs4 172.21.65.149:/" + longhornHandleA + "/files rw,vers=4.1"},
		{"node-b", "172.21.229.120", longhornHandleB,
			"4507 4456 0:388 / /data rw,relatime - nfs4 172.21.229.120:/" + longhornHandleB + "/files rw,vers=4.1"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			data := t.TempDir()
			info := filepath.Join(t.TempDir(), "mountinfo")
			line := strings.Replace(tc.line, " /data ", " "+data+" ", 1)
			if err := os.WriteFile(info, []byte(line+"\n"), 0600); err != nil {
				t.Fatal(err)
			}
			if err := VerifyMount(data, info, "nfs4", tc.handle); err != nil {
				t.Fatalf("observed subPath shape rejected: %v", err)
			}
			rootLine := strings.Replace(line, ":/"+tc.handle+"/files", ":/"+tc.handle, 1)
			if err := os.WriteFile(info, []byte(rootLine+"\n"), 0600); err != nil {
				t.Fatal(err)
			}
			if err := VerifyMount(data, info, "nfs4", tc.handle); err == nil {
				t.Fatal("volume-root source with kernel root / accepted")
			}
			normalRootLine := strings.Replace(line, " / "+data, " /files "+data, 1)
			normalRootLine = strings.Replace(normalRootLine, ":/"+tc.handle+"/files", ":/"+tc.handle, 1)
			if err := os.WriteFile(info, []byte(normalRootLine+"\n"), 0600); err != nil {
				t.Fatal(err)
			}
			if err := VerifyMount(data, info, "nfs4", tc.handle); err != nil {
				t.Fatalf("root /files with exact handle source rejected: %v", err)
			}
		})
	}
}

func TestVerifyMountRejectsPathConfusionAndWrongShape(t *testing.T) {
	data := t.TempDir()
	host := "172.21.65.149"
	validRootSource := host + ":/" + longhornHandleA + "/files"
	validFilesSource := host + ":/" + longhornHandleA
	cases := []struct {
		name       string
		root       string
		fstype     string
		source     string
		wantAccept bool
	}{
		{"root-slash-subdir-source", "/", "nfs4", validRootSource, true},
		{"root-files-handle-source", "/files", "nfs4", validFilesSource, true},
		{"root-slash-volume-root", "/", "nfs4", validFilesSource, false},
		{"root-files-duplicate-files", "/files", "nfs4", validRootSource, false},
		{"wrong-handle", "/", "nfs4", host + ":/pvc-other/files", false},
		{"prefix-collision", "/", "nfs4", host + ":/x" + longhornHandleA + "/files", false},
		{"suffix-collision", "/", "nfs4", host + ":/" + longhornHandleA + "x/files", false},
		{"extra-level", "/", "nfs4", host + ":/" + longhornHandleA + "/extra/files", false},
		{"duplicate-files", "/", "nfs4", host + ":/" + longhornHandleA + "/files/files", false},
		{"wrong-directory", "/", "nfs4", host + ":/" + longhornHandleA + "/other", false},
		{"dot-segment", "/", "nfs4", host + ":/" + longhornHandleA + "/./files", false},
		{"dotdot-segment", "/", "nfs4", host + ":/" + longhornHandleA + "/x/../files", false},
		{"double-slash", "/", "nfs4", host + ":/" + longhornHandleA + "//files", false},
		{"trailing-slash", "/", "nfs4", host + ":/" + longhornHandleA + "/files/", false},
		{"root-files-wrong-source", "/files", "nfs4", host + ":/" + longhornHandleA + "/other", false},
		{"root-other", "/other", "nfs4", validRootSource, false},
		{"wrong-fstype", "/", "ext4", validRootSource, false},
		{"source-without-colon", "/", "nfs4", "/" + longhornHandleA + "/files", false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			info := filepath.Join(t.TempDir(), "mountinfo")
			if err := os.WriteFile(info, []byte(testMountInfo(data, tc.root, tc.fstype, tc.source)), 0600); err != nil {
				t.Fatal(err)
			}
			err := VerifyMount(data, info, "nfs4", longhornHandleA)
			if tc.wantAccept && err != nil {
				t.Fatalf("valid shape rejected: %v", err)
			}
			if !tc.wantAccept && err == nil {
				t.Fatal("invalid mount shape accepted")
			}
		})
	}
}

func TestVerifyMountRequiresUniqueExactMountRecord(t *testing.T) {
	data := t.TempDir()
	valid := testMountInfo(data, "/", "nfs4", "172.21.65.149:/"+longhornHandleA+"/files")
	info := filepath.Join(t.TempDir(), "mountinfo")
	if err := os.WriteFile(info, []byte(valid), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(data, info, "nfs4", longhornHandleA); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(filepath.Join(data, "nested"), info, "nfs4", longhornHandleA); err == nil {
		t.Fatal("subdirectory accepted as a mount point")
	}
	if err := VerifyMount("/", info, "nfs4", longhornHandleA); err == nil {
		t.Fatal("root filesystem accepted")
	}
	empty := t.TempDir()
	if err := VerifyMount(empty, info, "nfs4", longhornHandleA); err == nil {
		t.Fatal("data directory without a mount entry accepted")
	}
	if err := os.WriteFile(info, []byte(valid+valid), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(data, info, "nfs4", longhornHandleA); err == nil {
		t.Fatal("ambiguous duplicate mount records accepted")
	}
}

func TestVerifyMountRejectsSymlinkAndMalformedInfo(t *testing.T) {
	target := t.TempDir()
	link := filepath.Join(t.TempDir(), "link")
	if err := os.Symlink(target, link); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(link, filepath.Join(t.TempDir(), "missing"), "nfs4", "source"); err == nil {
		t.Fatal("symlink data directory accepted")
	}
	info := filepath.Join(t.TempDir(), "mountinfo")
	if err := os.WriteFile(info, []byte("not enough fields\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyMount(target, info, "nfs4", "source"); err == nil || !strings.Contains(err.Error(), "malformed") {
		t.Fatalf("malformed mountinfo error = %v", err)
	}
}

func TestVerifyDataDirectoryOwnerAndMode(t *testing.T) {
	data := t.TempDir()
	if err := os.Chmod(data, 0o700); err != nil {
		t.Fatal(err)
	}
	uid := os.Geteuid()
	if err := VerifyDataDirectory(data, uid); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(data, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := VerifyDataDirectory(data, uid); err == nil {
		t.Fatal("non-0700 data directory accepted")
	}
	if err := os.Chmod(data, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := VerifyDataDirectory(data, uid+1); err == nil {
		t.Fatal("wrong data directory owner accepted")
	}
	link := filepath.Join(t.TempDir(), "link")
	if err := os.Symlink(data, link); err != nil {
		t.Fatal(err)
	}
	if err := VerifyDataDirectory(link, uid); err == nil {
		t.Fatal("symlink data directory accepted")
	}
}

func TestCleanupTempsDoesNotSkipLostFound(t *testing.T) {
	root := t.TempDir()
	lost := filepath.Join(root, "lost+found")
	if err := os.Mkdir(lost, 0o000); err != nil {
		t.Fatal(err)
	}
	defer os.Chmod(lost, 0o700)
	if err := CleanupStaleTemps(root); err == nil {
		t.Fatal("lost+found traversal was skipped instead of failing closed")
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
