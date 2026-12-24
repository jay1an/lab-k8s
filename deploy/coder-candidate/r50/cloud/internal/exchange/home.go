package exchange

// The personal disk has two logical views. No request is ever resolved
// relative to the unfiltered home directory. In particular a run exposes
// its project copy, keeping the runner, log and dependency tree private.

import (
	"context"
	"errors"
	"io"
	"os"
	"regexp"
	"strings"
	"syscall"
	"time"
	"unicode"
	"unicode/utf8"

	"golang.org/x/net/webdav"
)

type homeView struct {
	home    string
	results bool
}

var runID = regexp.MustCompile("^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")

func visibleName(name string) bool {
	if !utf8.ValidString(name) || name == "" || strings.HasPrefix(name, ".") ||
		strings.ContainsAny(name, "/\\") || strings.IndexFunc(name, unicode.IsControl) >= 0 ||
		strings.TrimSpace(name) != name {
		return false
	}
	lower := strings.ToLower(name)
	switch lower {
	case "env", "envs", "venv", "venvs", "virtualenv", "virtualenvs", "__pycache__",
		"__pypackages__", "site-packages", "dist-packages", "node_modules", "cache", "caches",
		"conda-meta", "pyvenv.cfg", "miniconda3", "anaconda3", "micromamba", "pip-cache",
		"lost+found", "id_rsa", "id_ed25519", "credentials.json", "service-account.json":
		return false
	}
	for _, suffix := range []string{".pyc", ".pyo", ".pem", ".key", ".p12", ".pfx"} {
		if strings.HasSuffix(lower, suffix) {
			return false
		}
	}
	return true
}

func (v homeView) components(name string) ([]string, error) {
	parts, ok := cleanRelativePath(name)
	if !ok || len(parts) > 64 || len(name) > 4096 {
		return nil, os.ErrNotExist
	}
	for _, part := range parts {
		if !visibleName(part) {
			return nil, os.ErrNotExist
		}
	}
	if v.results && len(parts) > 0 && !runID.MatchString(parts[0]) {
		return nil, os.ErrNotExist
	}
	return parts, nil
}

// Test environment markers even on directories with user-chosen names.
// Any error other than absence makes the directory unavailable.
func environment(d *os.Root) bool {
	for _, marker := range []string{"pyvenv.cfg", "conda-meta", "bin/activate", "Scripts/activate.bat"} {
		if _, err := d.Lstat(marker); !errors.Is(err, os.ErrNotExist) && !errors.Is(err, syscall.ENOTDIR) {
			return true
		}
	}
	return false
}

func personalObject(info os.FileInfo) bool {
	stat, ok := info.Sys().(*syscall.Stat_t)
	return ok && int(stat.Uid) == os.Geteuid() &&
		(info.IsDir() || (info.Mode().IsRegular() && stat.Nlink == 1))
}

// Every intermediate step owns a separate directory handle. Before using
// the next handle compare its inode to a non-following lookup. A concurrent
// rename cannot redirect a subsequent open via an unvalidated symlink.
func personalDir(parent *os.Root, name string) (*os.Root, error) {
	entry, err := parent.Lstat(name)
	if err != nil {
		return nil, err
	}
	if !entry.IsDir() || !personalObject(entry) {
		return nil, os.ErrNotExist
	}
	child, err := parent.OpenRoot(name)
	if err != nil {
		return nil, err
	}
	info, err := child.Stat(".")
	if err != nil || !os.SameFile(info, entry) || environment(child) {
		child.Close()
		return nil, os.ErrNotExist
	}
	return child, nil
}

// Browse absent roots as empty. Only an explicit write creates projects.
// An existing path which fails validation must never be replaced.
func (v homeView) top(create bool) (*os.Root, error) {
	parent, err := os.OpenRoot(v.home)
	if err != nil {
		return nil, err
	}
	defer parent.Close()
	name := "projects"
	if v.results {
		name = "LabRuns"
	}
	if _, err = parent.Lstat(name); errors.Is(err, os.ErrNotExist) {
		if !create || v.results {
			return nil, nil
		}
		if err = parent.Mkdir(name, 0700); err != nil && !errors.Is(err, os.ErrExist) {
			return nil, err
		}
	} else if err != nil {
		return nil, err
	}
	return personalDir(parent, name)
}

func (v homeView) descend(parent *os.Root, name string, top bool) (*os.Root, error) {
	if v.results && top {
		if !runID.MatchString(name) {
			return nil, os.ErrNotExist
		}
		run, err := personalDir(parent, name)
		if err != nil {
			return nil, err
		}
		defer run.Close()
		return personalDir(run, "project")
	}
	return personalDir(parent, name)
}

func (v homeView) directory(parts []string, createRoot bool) (*os.Root, error) {
	d, err := v.top(createRoot)
	if err != nil {
		return nil, err
	}
	for i, name := range parts {
		if d == nil {
			return nil, os.ErrNotExist
		}
		child, err := v.descend(d, name, i == 0)
		d.Close()
		if err != nil {
			return nil, err
		}
		d = child
	}
	return d, nil
}

type viewInfo struct {
	os.FileInfo
	name string
}

func (i viewInfo) Name() string { return i.name }

// An empty view needs stable DAV metadata independent of HOME's timestamps.
type emptyRoot struct{}

func (emptyRoot) Name() string       { return "/" }
func (emptyRoot) Size() int64        { return 0 }
func (emptyRoot) Mode() os.FileMode  { return os.ModeDir | 0700 }
func (emptyRoot) ModTime() time.Time { return time.Unix(1, 0) }
func (emptyRoot) IsDir() bool        { return true }
func (emptyRoot) Sys() any           { return nil }

func (v homeView) entry(parent *os.Root, name string, top bool) (os.FileInfo, error) {
	if parent == nil || !visibleName(name) {
		return nil, os.ErrNotExist
	}
	if !v.results || !top {
		info, err := parent.Lstat(name)
		if err != nil {
			return nil, err
		}
		if !personalObject(info) {
			return nil, os.ErrNotExist
		}
		if !info.IsDir() {
			return info, nil
		}
	}
	d, err := v.descend(parent, name, top)
	if err != nil {
		return nil, err
	}
	defer d.Close()
	info, err := d.Stat(".")
	if err != nil {
		return nil, err
	}
	return viewInfo{info, name}, nil
}

func (v homeView) Stat(_ context.Context, name string) (os.FileInfo, error) {
	parts, err := v.components(name)
	if err != nil {
		return nil, err
	}
	if len(parts) == 0 {
		d, err := v.top(false)
		if err != nil {
			return nil, err
		}
		if d == nil {
			return emptyRoot{}, nil
		}
		defer d.Close()
		info, err := d.Stat(".")
		if err != nil {
			return nil, err
		}
		return viewInfo{info, "/"}, nil
	}
	parent, err := v.directory(parts[:len(parts)-1], false)
	if err != nil {
		return nil, err
	}
	if parent == nil {
		return nil, os.ErrNotExist
	}
	defer parent.Close()
	return v.entry(parent, parts[len(parts)-1], len(parts) == 1)
}

func (v homeView) OpenFile(ctx context.Context, name string, flag int, _ os.FileMode) (webdav.File, error) {
	parts, err := v.components(name)
	if err != nil {
		return nil, err
	}
	if flag != os.O_RDONLY {
		return v.upload(ctx, parts, flag)
	}
	info, err := v.Stat(ctx, name)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		d, err := v.directory(parts, false)
		if err != nil {
			return nil, err
		}
		list := &viewDirectory{view: v, info: info, dir: d, top: len(parts) == 0}
		if d != nil {
			list.stream, err = d.Open(".")
			if err != nil {
				d.Close()
				return nil, err
			}
		}
		return list, nil
	}
	parent, err := v.directory(parts[:len(parts)-1], false)
	if err != nil {
		return nil, err
	}
	if parent == nil {
		return nil, os.ErrNotExist
	}
	defer parent.Close()
	f, err := parent.OpenFile(parts[len(parts)-1], os.O_RDONLY|syscall.O_NONBLOCK|syscall.O_NOFOLLOW, 0)
	if err != nil {
		return nil, err
	}
	current, err := f.Stat()
	if err != nil || !os.SameFile(current, info) || !personalObject(current) {
		f.Close()
		return nil, os.ErrNotExist
	}
	return f, nil
}

// Do not embed the underlying directory. Its unfiltered listing must
// never be reachable through Readdir or an optimized io.Copy method.
type viewDirectory struct {
	view   homeView
	info   os.FileInfo
	dir    *os.Root
	stream *os.File
	top    bool
}

func (d *viewDirectory) Stat() (os.FileInfo, error)     { return d.info, nil }
func (d *viewDirectory) Read([]byte) (int, error)       { return 0, syscall.EISDIR }
func (d *viewDirectory) Write([]byte) (int, error)      { return 0, os.ErrPermission }
func (d *viewDirectory) Seek(int64, int) (int64, error) { return 0, os.ErrInvalid }
func (d *viewDirectory) Close() error {
	if d.dir == nil {
		return nil
	}
	defer d.dir.Close()
	return d.stream.Close()
}
func (d *viewDirectory) Readdir(n int) ([]os.FileInfo, error) {
	var result []os.FileInfo
	if d.stream != nil {
		for n <= 0 || len(result) < n {
			count := 128
			if n > 0 {
				count = min(count, n-len(result))
			}
			names, err := d.stream.Readdirnames(count)
			for _, name := range names {
				info, lookup := d.view.entry(d.dir, name, d.top)
				if lookup == nil {
					result = append(result, info)
				} else if !errors.Is(lookup, os.ErrNotExist) {
					return nil, lookup
				}
			}
			if err == io.EOF {
				break
			}
			if err != nil {
				return nil, err
			}
		}
	}
	if n > 0 && len(result) == 0 {
		return nil, io.EOF
	}
	return result, nil
}
