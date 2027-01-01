package resume

import (
	"encoding/json"
	"os"
	"path"
	"strings"
	"testing"
)

func TestCheckpointSelection(t *testing.T) {
	r := Request{JobID: "00000000-0000-4000-8000-000000000001", Argument: "--resume"}
	if !r.Valid(nil) {
		t.Fatal("auto")
	}
	for _, bad := range []string{"../last.pt", "outputs/.key/last.pt", "/foo.pt", "A//a.pt", "LabRuns/id/a.pt", "a\nb.pt", "a:1.pt", "secret.pt", "unrelated.zip", "last.pt.part", "checkpoint-", "tmp", "~/.ssh/id_rsa", "foo/last.pt/..", "models/..\\a.pt"} {
		r.Path = bad
		if r.Valid(nil) {
			t.Errorf("accepted %q", bad)
		}
	}
	for _, file := range []string{"outputs/last.ckpt", "outputs/last.fsdp.zip", "checkpoint-150", "检查点/last model.pth.tar", "checkpoint.safetensors"} {
		r.Path = file
		c := Checkpoint{Path: file, Bytes: 17, SHA256: strings.Repeat("e", 64), Directory: file == "checkpoint-150"}
		if !r.Valid(nil) || !c.Matches(&r) {
			t.Errorf("rejected %q", file)
		}
		c.Directory = !c.Directory
		if c.Matches(&r) {
			t.Error("wrong type")
		}
	}
	for _, args := range [][]string{{"--resume=old"}, {"--checkpoint", "old"}, {"--"}, {"--ckpt_path=last.pt"}} {
		if r.Valid(args) {
			t.Error("ambiguous argument", args)
		}
	}
	for _, bad := range []string{"", "--token", "--resume=x", "--resume y", "/bin/sh"} {
		r.Argument = bad
		if r.Valid(nil) {
			t.Error("argument accepted", bad)
		}
	}
}

func TestStandaloneSelectionAndReceipt(t *testing.T) {
	data, err := os.ReadFile("testdata/selection.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Path      string
		Component bool
	}
	if err := json.Unmarshal(data, &cases); err != nil || len(cases) == 0 {
		t.Fatal("invalid selection cases", err)
	}
	for _, tc := range cases {
		t.Run(tc.Path, func(t *testing.T) {
			r := Request{JobID: "00000000-0000-4000-8000-000000000001", Argument: "--resume", Path: tc.Path}
			c := Checkpoint{Path: tc.Path, Directory: step.MatchString(path.Base(tc.Path)), SHA256: strings.Repeat("a", 64), Bytes: 1}
			if r.Valid(nil) == tc.Component || c.Matches(&r) == tc.Component {
				t.Errorf("unexpected manual selection, component=%t", tc.Component)
			}
			r.Path = ""
			if c.Matches(&r) == tc.Component {
				t.Errorf("unexpected automatic receipt, component=%t", tc.Component)
			}
		})
	}
}
