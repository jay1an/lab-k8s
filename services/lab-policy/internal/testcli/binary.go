// Package testcli builds the real command once for a package's subprocess tests.
package testcli

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

type Binary struct {
	path string
}

// RunTests is called by TestMain. Returning lets Go propagate m.Run's exit
// code after cleanup. Calling os.Exit here would bypass the deferred removal.
func (b *Binary) RunTests(m *testing.M) {
	dir, err := os.MkdirTemp("", "lab-policy-cli-")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(dir)

	b.path = filepath.Join(dir, "command")
	build := exec.Command("go", "build", "-o", b.path, ".")
	build.Stderr = os.Stderr
	if err := build.Run(); err != nil {
		panic(err)
	}
	m.Run()
}

func (b Binary) Command(args ...string) *exec.Cmd {
	return exec.Command(b.path, args...)
}
