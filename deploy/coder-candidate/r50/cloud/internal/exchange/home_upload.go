package exchange

import (
	"context"
	"crypto/rand"
	"errors"
	"os"

	"golang.org/x/net/webdav"
)

func (v homeView) Mkdir(ctx context.Context, name string, _ os.FileMode) error {
	parts, err := v.components(name)
	state := stateFromContext(ctx)
	if err != nil || v.results || len(parts) == 0 || state == nil || state.method != "MKCOL" || !state.current() {
		return os.ErrPermission
	}
	parent, err := v.directory(parts[:len(parts)-1], true)
	if err != nil {
		return err
	}
	defer parent.Close()
	if !state.current() {
		return ErrUploadRevoked
	}
	return parent.Mkdir(parts[len(parts)-1], 0700)
}

// Deleting or moving a seemingly empty directory could discard .git,
// a Python environment or other private material invisible to Cloud.
func (homeView) RemoveAll(context.Context, string) error      { return os.ErrPermission }
func (homeView) Rename(context.Context, string, string) error { return os.ErrPermission }

func (s *requestState) current() bool {
	return s.ctx.Err() == nil && (s.auth == nil || s.auth.GenerationCurrent(s.generation))
}

type homeUpload struct {
	*stagedFile
	view   homeView
	parent *os.Root
	parts  []string
	before os.FileInfo
}

func (v homeView) upload(ctx context.Context, parts []string, flag int) (webdav.File, error) {
	s := stateFromContext(ctx)
	if v.results || len(parts) == 0 || flag != os.O_RDWR|os.O_CREATE|os.O_TRUNC ||
		s == nil || s.method != "PUT" || !s.current() {
		return nil, os.ErrPermission
	}

	parent, err := v.directory(parts[:len(parts)-1], true)
	if err != nil {
		return nil, err
	}
	name := parts[len(parts)-1]
	mode := os.FileMode(0600)
	before, err := parent.Lstat(name)
	if err == nil {
		if !personalObject(before) || !before.Mode().IsRegular() || before.Mode().Perm()&0200 == 0 {
			parent.Close()
			return nil, os.ErrPermission
		}
		mode = before.Mode().Perm()
	} else if !errors.Is(err, os.ErrNotExist) {
		parent.Close()
		return nil, err
	}
	temp := ".lab-upload-" + rand.Text() + ".part"
	f, err := parent.OpenFile(temp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		parent.Close()
		return nil, err
	}
	return &homeUpload{view: v, parent: parent, parts: parts, before: before, stagedFile: &stagedFile{
		File: f, target: name, temp: temp, state: s, perm: mode, method: s.method, contentLength: s.contentLength,
	}}, nil
}

// Keep the old version intact until the final byte, fsync, authorization,
// directory identity and target checks have all succeeded.
func (u *homeUpload) Close() error {
	if u.closed {
		return nil
	}
	u.closed = true
	defer u.parent.Close()
	defer u.parent.Remove(u.temp)
	temp, err := u.File.Stat()
	if err != nil || !personalObject(temp) || u.failed || u.state.readError() != nil ||
		(u.contentLength >= 0 && u.bytesWritten != u.contentLength) || !u.state.current() {
		u.File.Close()
		return ErrUploadIncomplete
	}
	if err = u.File.Chmod(u.perm); err == nil {
		err = u.File.Sync()
	}
	if closeErr := u.File.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	d, err := u.view.directory(u.parts[:len(u.parts)-1], false)
	if err != nil || d == nil {
		return ErrUploadIncomplete
	}
	defer d.Close()
	check, err := d.Lstat(u.temp)
	if err != nil || !os.SameFile(temp, check) || !personalObject(check) {
		return ErrUploadIncomplete
	}
	if u.before == nil {
		// Link creates the name only if it is still unused.
		if !u.state.current() {
			return ErrUploadRevoked
		}
		return d.Link(u.temp, u.target)
	}
	current, err := d.Lstat(u.target)
	if err != nil || !personalObject(current) || !os.SameFile(u.before, current) ||
		current.Mode() != u.before.Mode() || current.Size() != u.before.Size() ||
		!current.ModTime().Equal(u.before.ModTime()) {
		return os.ErrExist
	}
	if !u.state.current() {
		return ErrUploadRevoked
	}
	return d.Rename(u.temp, u.target)
}
