package exchange

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"testing"
	"testing/iotest"
)

func testFS(t *testing.T) (*SecureFS, string) {
	t.Helper()
	root := t.TempDir()
	fs, err := NewSecureFS(root)
	if err != nil {
		t.Fatal(err)
	}
	return fs, root
}

func stateContext(method string, length int64, auth *AuthManager, generation int) context.Context {
	return context.WithValue(context.Background(), requestStateKey{}, &requestState{
		generation: generation, method: method, contentLength: length,
		ctx: context.Background(), auth: auth,
	})
}

func TestReadWriteRenameAndDirectory(t *testing.T) {
	fs, _ := testFS(t)
	ctx := stateContext("PUT", 5, nil, 1)
	f, err := fs.OpenFile(ctx, "/a.txt", os.O_RDWR|os.O_CREATE|os.O_TRUNC, 0644)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(f, strings.NewReader("hello")); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if err := fs.Mkdir(stateContext("MKCOL", 0, nil, 1), "/dir", 0755); err != nil {
		t.Fatal(err)
	}
	if err := fs.Mkdir(stateContext("MKCOL", 0, nil, 1), "/dir/sub", 0755); err != nil {
		t.Fatal(err)
	}
	if err := fs.Rename(stateContext("MOVE", 0, nil, 1), "/dir", "/renamed"); err != nil {
		t.Fatal(err)
	}
	if _, err := fs.Stat(stateContext("PROPFIND", 0, nil, 1), "/renamed/sub"); err != nil {
		t.Fatal(err)
	}
	if err := fs.RemoveAll(stateContext("DELETE", 0, nil, 1), "/renamed"); err != nil {
		t.Fatal(err)
	}
	if _, err := fs.Stat(stateContext("PROPFIND", 0, nil, 1), "/renamed"); err == nil {
		t.Fatal("removed directory still exists")
	}
}

func TestStagedReadFromPreservesTailAndDiscardsReadFailures(t *testing.T) {
	fs, root := testFS(t)
	filename := filepath.Join(root, "model.bin")
	for _, n := range []int{0, 1, 65535, 65536, 65537, 131077} {
		payload := strings.Repeat("x", n)
		ctx := stateContext("PUT", int64(n), nil, 1)
		file, err := fs.OpenFile(ctx, "/model.bin", os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0600)
		if err != nil {
			t.Fatal(err)
		}
		// Exercise short TLS-like records and a final read returning data + EOF.
		src := iotest.DataErrReader(iotest.HalfReader(strings.NewReader(payload)))
		written, err := io.Copy(file, src)
		if closeErr := file.Close(); err != nil || closeErr != nil || written != int64(n) {
			t.Fatalf("size %d: written %d, copy %v, close %v", n, written, err, closeErr)
		}
		if got, err := os.ReadFile(filename); err != nil || string(got) != payload {
			t.Fatalf("published content differs for size %d", n)
		}
	}

	old, err := os.ReadFile(filename)
	if err != nil {
		t.Fatal(err)
	}
	file, err := fs.OpenFile(stateContext("PUT", -1, nil, 1), "/model.bin", os.O_RDWR|os.O_TRUNC, 0600)
	if err != nil {
		t.Fatal(err)
	}
	stream := io.MultiReader(strings.NewReader(strings.Repeat("y", 65541)), iotest.ErrReader(io.ErrUnexpectedEOF))
	// Hide MultiReader.WriteTo so the buffered ReadFrom receives the error.
	_, err = io.Copy(file, struct{ io.Reader }{stream})
	if closeErr := file.Close(); !errors.Is(err, io.ErrUnexpectedEOF) || !errors.Is(closeErr, ErrUploadIncomplete) {
		t.Fatalf("disconnected upload: copy %v, close %v", err, closeErr)
	}
	if got, err := os.ReadFile(filename); err != nil || string(got) != string(old) {
		t.Fatal("failed upload replaced previous content")
	}
}

func TestIncompletePutNeverPublishes(t *testing.T) {
	fs, _ := testFS(t)
	ctx := stateContext("PUT", 10, nil, 1)
	f, err := fs.OpenFile(ctx, "/half.txt", os.O_RDWR|os.O_CREATE|os.O_TRUNC, 0644)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("half")); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); !errors.Is(err, ErrUploadIncomplete) {
		t.Fatalf("close error = %v", err)
	}
	if _, err := fs.Stat(stateContext("PROPFIND", 0, nil, 1), "/half.txt"); err == nil {
		t.Fatal("incomplete file was published")
	}
	entries, err := os.ReadDir(fs.Root())
	if err != nil {
		t.Fatal(err)
	}
	for _, entry := range entries {
		if strings.HasPrefix(entry.Name(), tempPrefix) {
			t.Fatalf("temporary upload was left behind: %s", entry.Name())
		}
	}
}

func TestPathTraversalAndSymlinkRefused(t *testing.T) {
	fs, root := testFS(t)
	ctx := stateContext("GET", 0, nil, 1)
	if _, err := fs.Stat(ctx, "/../outside"); err == nil {
		t.Fatal("traversal accepted")
	}
	if _, err := fs.OpenFile(ctx, "/../outside", os.O_CREATE|os.O_WRONLY, 0600); err == nil {
		t.Fatal("traversal write accepted")
	}
	outside := filepath.Join(t.TempDir(), "outside.txt")
	if err := os.WriteFile(outside, []byte("outside"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(root, "link.txt")); err != nil {
		t.Fatal(err)
	}
	if _, err := fs.Stat(ctx, "/link.txt"); err == nil {
		t.Fatal("symlink stat accepted")
	}
	if _, err := fs.OpenFile(ctx, "/link.txt", os.O_RDONLY, 0); err == nil {
		t.Fatal("symlink open accepted")
	}
	if _, err := fs.OpenFile(ctx, "/link.txt", os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0644); err == nil {
		t.Fatal("symlink overwrite accepted")
	}
	f, err := fs.OpenFile(ctx, "/", os.O_RDONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	infos, err := f.Readdir(0)
	f.Close()
	if err != nil {
		t.Fatal(err)
	}
	for _, info := range infos {
		if info.Name() == "link.txt" {
			t.Fatal("symlink appeared in directory listing")
		}
	}
}

func TestSpecialFileRefused(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("FIFO test is Linux-specific")
	}
	fs, root := testFS(t)
	fifo := filepath.Join(root, "pipe")
	if err := syscall.Mkfifo(fifo, 0600); err != nil {
		t.Fatal(err)
	}
	ctx := stateContext("GET", 0, nil, 1)
	if _, err := fs.Stat(ctx, "/pipe"); err == nil {
		t.Fatal("special file stat accepted")
	}
	if _, err := fs.OpenFile(ctx, "/pipe", os.O_RDONLY, 0); err == nil {
		t.Fatal("special file open accepted")
	}
}

func TestStagedUploadRevokedGenerationNeverPublishes(t *testing.T) {
	fs, _ := testFS(t)
	authPath := writeTestAuth(t, testAuthConfig(true, 1, "token-one"))
	auth, err := NewAuthManager(authPath)
	if err != nil {
		t.Fatal(err)
	}
	ctx := stateContext("PUT", 4, auth, 1)
	f, err := fs.OpenFile(ctx, "/revoked.txt", os.O_RDWR|os.O_CREATE|os.O_TRUNC, 0644)
	if err != nil {
		t.Fatal(err)
	}
	next := testAuthConfig(true, 2, "token-two")
	raw, _ := json.Marshal(next)
	if err := os.WriteFile(authPath, raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("data")); !errors.Is(err, ErrUploadRevoked) {
		t.Fatalf("staged write after revocation error = %v", err)
	}
	if err := f.Close(); !errors.Is(err, ErrUploadIncomplete) {
		t.Fatalf("close after revocation error = %v", err)
	}
	if _, err := fs.Stat(stateContext("PROPFIND", 0, nil, 1), "/revoked.txt"); err == nil {
		t.Fatal("revoked upload was published")
	}
}

func TestCleanupStaleTemps(t *testing.T) {
	fs, _ := testFS(t)
	temp := filepath.Join(fs.Root(), tempPrefix+"stale"+tempSuffix)
	if err := os.WriteFile(temp, []byte("partial"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := CleanupStaleTemps(fs.Root()); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(temp); !os.IsNotExist(err) {
		t.Fatalf("stale temporary was not removed: %v", err)
	}
}
