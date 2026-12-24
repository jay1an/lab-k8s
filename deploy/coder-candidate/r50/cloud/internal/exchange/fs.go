package exchange

import (
	"context"
	"errors"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"

	"golang.org/x/net/webdav"
)

const (
	tempPrefix = ".w4-exchange-upload-"
	tempSuffix = ".part"
)

var (
	ErrUnsafePath       = errors.New("exchange path is outside the authorized root or uses a forbidden object")
	ErrReservedName     = errors.New("exchange upload temporary name is reserved")
	ErrUploadRevoked    = errors.New("exchange credential generation was revoked during upload")
	ErrUploadIncomplete = errors.New("exchange upload was incomplete")
)

type requestState struct {
	mu            sync.Mutex
	generation    int
	method        string
	contentLength int64
	readErr       error
	ctx           context.Context
	auth          *AuthManager
}

func (s *requestState) setReadError(err error) {
	if err == nil || errors.Is(err, io.EOF) {
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.readErr == nil {
		s.readErr = err
	}
}

func (s *requestState) readError() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.readErr
}

type requestStateKey struct{}

func stateFromContext(ctx context.Context) *requestState {
	state, _ := ctx.Value(requestStateKey{}).(*requestState)
	return state
}

type SecureFS struct {
	root string
}

func NewSecureFS(root string) (*SecureFS, error) {
	abs, err := filepath.Abs(root)
	if err != nil {
		return nil, err
	}
	abs = filepath.Clean(abs)
	info, err := os.Lstat(abs)
	if err != nil {
		return nil, err
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.IsDir() {
		return nil, ErrUnsafePath
	}
	return &SecureFS{root: abs}, nil
}

func (s *SecureFS) Root() string { return s.root }

func cleanRelativePath(name string) ([]string, bool) {
	if name == "" || name == "/" {
		return nil, true
	}
	if !strings.HasPrefix(name, "/") || strings.ContainsRune(name, '\x00') || strings.Contains(name, "\\") {
		return nil, false
	}
	trimmed := strings.TrimSuffix(name, "/")
	raw := strings.TrimPrefix(trimmed, "/")
	if raw == "" {
		return nil, true
	}
	parts := strings.Split(raw, "/")
	for _, part := range parts {
		if part == "" || part == "." || part == ".." {
			return nil, false
		}
		if strings.HasPrefix(part, tempPrefix) {
			return nil, false
		}
	}
	return parts, true
}

// resolve walks existing components with Lstat and refuses symlinks and
// special files before opening anything. A missing suffix is allowed so callers
// can create a file below an existing safe parent.
func (s *SecureFS) resolve(name string, allowRoot bool) (string, []string, error) {
	parts, ok := cleanRelativePath(name)
	if !ok {
		return "", nil, ErrUnsafePath
	}
	if len(parts) == 0 {
		if !allowRoot {
			return "", nil, ErrUnsafePath
		}
		return s.root, nil, nil
	}
	current := s.root
	for i, part := range parts {
		current = filepath.Join(current, part)
		info, err := os.Lstat(current)
		if err != nil {
			if os.IsNotExist(err) {
				// Remaining components cannot exist either. Their names have
				// already been validated above.
				return filepath.Join(append([]string{current}, parts[i+1:]...)...), parts, nil
			}
			return "", nil, err
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return "", nil, ErrUnsafePath
		}
		if !info.Mode().IsRegular() && !info.IsDir() {
			return "", nil, ErrUnsafePath
		}
	}
	return current, parts, nil
}

func requireParentDirectory(path string) error {
	parent := filepath.Dir(path)
	info, err := os.Lstat(parent)
	if err != nil {
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.IsDir() {
		return ErrUnsafePath
	}
	return nil
}

func (s *SecureFS) Mkdir(ctx context.Context, name string, perm os.FileMode) error {
	target, _, err := s.resolve(name, false)
	if err != nil {
		return err
	}
	if err := requireParentDirectory(target); err != nil {
		return err
	}
	if _, err := os.Lstat(target); err == nil {
		return os.ErrExist
	} else if !os.IsNotExist(err) {
		return err
	}
	if perm == 0 {
		perm = 0755
	}
	return os.Mkdir(target, perm&0777)
}

func (s *SecureFS) OpenFile(ctx context.Context, name string, flag int, perm os.FileMode) (webdav.File, error) {
	target, _, err := s.resolve(name, true)
	if err != nil {
		return nil, err
	}
	isWrite := flag&(os.O_WRONLY|os.O_RDWR|os.O_CREATE|os.O_TRUNC|os.O_APPEND) != 0
	if !isWrite {
		info, err := os.Lstat(target)
		if err != nil {
			return nil, err
		}
		if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
			return nil, ErrUnsafePath
		}
		f, err := os.OpenFile(target, flag, perm)
		if err != nil {
			return nil, err
		}
		if info.IsDir() {
			return &filteredDir{File: f}, nil
		}
		return f, nil
	}

	// A staged file starts empty and replaces its target on Close, even if
	// the caller wrote zero bytes. Only a whole-file replacement can use it.
	// In particular O_RDWR alone is also used for metadata operations.
	if flag&os.O_TRUNC == 0 || flag&os.O_APPEND != 0 {
		return nil, os.ErrPermission
	}
	if _, err := os.Lstat(target); err == nil {
		info, statErr := os.Lstat(target)
		if statErr != nil {
			return nil, statErr
		}
		if info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {
			return nil, ErrUnsafePath
		}
	} else if !os.IsNotExist(err) {
		return nil, err
	} else if flag&os.O_CREATE == 0 {
		return nil, os.ErrNotExist
	}
	if err := requireParentDirectory(target); err != nil {
		return nil, err
	}
	temp, err := os.CreateTemp(filepath.Dir(target), tempPrefix+"*"+tempSuffix)
	if err != nil {
		return nil, err
	}
	if err := temp.Chmod(0600); err != nil {
		temp.Close()
		os.Remove(temp.Name())
		return nil, err
	}
	state := stateFromContext(ctx)
	if state == nil {
		state = &requestState{ctx: ctx}
	}
	return &stagedFile{
		File:          temp,
		target:        target,
		temp:          temp.Name(),
		state:         state,
		perm:          perm,
		method:        state.method,
		contentLength: state.contentLength,
	}, nil
}

func (s *SecureFS) RemoveAll(ctx context.Context, name string) error {
	target, _, err := s.resolve(name, false)
	if err != nil {
		return err
	}
	info, err := os.Lstat(target)
	if err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
		return ErrUnsafePath
	}
	return os.RemoveAll(target)
}

func (s *SecureFS) Rename(ctx context.Context, oldName, newName string) error {
	oldPath, _, err := s.resolve(oldName, false)
	if err != nil {
		return err
	}
	newPath, _, err := s.resolve(newName, false)
	if err != nil {
		return err
	}
	if err := requireParentDirectory(newPath); err != nil {
		return err
	}
	if info, err := os.Lstat(oldPath); err != nil {
		return err
	} else if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
		return ErrUnsafePath
	}
	if info, err := os.Lstat(newPath); err == nil {
		if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
			return ErrUnsafePath
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	return os.Rename(oldPath, newPath)
}

func (s *SecureFS) Stat(ctx context.Context, name string) (os.FileInfo, error) {
	target, _, err := s.resolve(name, true)
	if err != nil {
		return nil, err
	}
	info, err := os.Lstat(target)
	if err != nil {
		return nil, err
	}
	if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
		return nil, ErrUnsafePath
	}
	return info, nil
}

type filteredDir struct {
	*os.File
}

func (d *filteredDir) Readdir(n int) ([]os.FileInfo, error) {
	infos, err := d.File.Readdir(n)
	out := infos[:0]
	for _, info := range infos {
		if strings.HasPrefix(info.Name(), tempPrefix) {
			continue
		}
		if info.Mode()&os.ModeSymlink != 0 || (!info.Mode().IsRegular() && !info.IsDir()) {
			continue
		}
		out = append(out, info)
	}
	return out, err
}

type stagedFile struct {
	*os.File
	target        string
	temp          string
	state         *requestState
	perm          os.FileMode
	method        string
	contentLength int64
	bytesWritten  int64
	failed        bool
	closed        bool
}

func (f *stagedFile) Write(p []byte) (int, error) {
	if f.failed {
		return 0, ErrUploadIncomplete
	}
	if f.state.auth != nil && !f.state.auth.GenerationCurrent(f.state.generation) {
		f.failed = true
		return 0, ErrUploadRevoked
	}
	n, err := f.File.Write(p)
	f.bytesWritten += int64(n)
	if err != nil {
		f.failed = true
	}
	return n, err
}

// WriteString is promoted from *os.File. Override it so io.WriteString cannot
// bypass the staged writer and its authorization/length checks.
func (f *stagedFile) WriteString(s string) (int, error) {
	return f.Write([]byte(s))
}

// ReadFrom is deliberately implemented so io.Copy cannot select the embedded
// *os.File.ReadFrom and bypass staged writes, length checks and revocation.
func (f *stagedFile) ReadFrom(r io.Reader) (int64, error) {
	buf := make([]byte, 64*1024)
	var total int64
	var pending int
	for {
		// A TLS record can be smaller than the filesystem write size.
		// Each read and each actual write still checks the live generation.
		n, readErr := r.Read(buf[pending:])
		pending += n
		if readErr != nil && readErr != io.EOF {
			f.failed = true
			f.state.setReadError(readErr)
			return total, readErr
		}
		if pending == len(buf) || (pending > 0 && readErr == io.EOF) {
			written, writeErr := f.Write(buf[:pending])
			total += int64(written)
			if writeErr != nil {
				return total, writeErr
			}
			if written != pending {
				f.failed = true
				return total, io.ErrShortWrite
			}
			pending = 0
		}
		if readErr == io.EOF {
			return total, nil
		}
	}
}

func (f *stagedFile) Close() error {
	if f.closed {
		return nil
	}
	f.closed = true
	invalid := f.failed || f.state.readError() != nil || f.state.ctx.Err() != nil
	if f.method == "PUT" && f.contentLength >= 0 && f.bytesWritten != f.contentLength {
		invalid = true
	}
	if f.state.auth != nil && !f.state.auth.GenerationCurrent(f.state.generation) {
		invalid = true
	}
	if invalid {
		_ = f.File.Close()
		_ = os.Remove(f.temp)
		return ErrUploadIncomplete
	}
	perm := f.perm & 0777
	if perm == 0 {
		perm = 0644
	}
	if err := f.File.Chmod(perm); err != nil {
		_ = f.File.Close()
		_ = os.Remove(f.temp)
		return err
	}
	if err := f.File.Sync(); err != nil {
		_ = f.File.Close()
		_ = os.Remove(f.temp)
		return err
	}
	if err := f.File.Close(); err != nil {
		_ = os.Remove(f.temp)
		return err
	}
	if err := requireParentDirectory(f.target); err != nil {
		_ = os.Remove(f.temp)
		return err
	}
	if err := os.Rename(f.temp, f.target); err != nil {
		_ = os.Remove(f.temp)
		return err
	}
	return nil
}

func CleanupStaleTemps(root string) error {
	return filepath.WalkDir(root, func(path string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.Type()&os.ModeSymlink != 0 {
			if d.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		if d.IsDir() {
			return nil
		}
		if strings.HasPrefix(d.Name(), tempPrefix) {
			if d.Type().IsRegular() {
				if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
					return err
				}
			}
		}
		return nil
	})
}

// Keep the imports used by the webdav File contract explicit; these checks
// catch accidental removal of methods when the file is refactored.
var (
	_ webdav.FileSystem = (*SecureFS)(nil)
	_ webdav.File       = (*stagedFile)(nil)
	_ http.File         = (*filteredDir)(nil)
)
