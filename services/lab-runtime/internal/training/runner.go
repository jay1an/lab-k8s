package training

import (
	"archive/zip"
	"bytes"
	"embed"
	"encoding/base64"
	"strings"
)

// Only the reviewed package is part of the launcher. embed excludes the host's
// timestamps and paths. AddFS traverses names in order, so the leader and
// validating webhook reconstruct exactly the same command, even after restart.
//
//go:embed lab_runner/*.py
var modules embed.FS

//go:embed runner.py
var launcher string

var runner = bundleRunner()

// RunnerSource exposes the exact Job program to the offline review command.
func RunnerSource() string {
	return runner
}

func bundleRunner() string {
	const marker = "@LAB_RUNNER_ZIP@"
	if strings.Count(launcher, marker) != 1 {
		panic("missing or repeated training package placeholder")
	}
	var data bytes.Buffer
	payload := zip.NewWriter(&data)
	if err := payload.AddFS(modules); err != nil {
		panic(err)
	}
	if err := payload.Close(); err != nil {
		panic(err)
	}
	return strings.Replace(launcher, marker, base64.StdEncoding.EncodeToString(data.Bytes()), 1)
}
