package hardware

import (
	"bytes"
	"encoding/json"
	"slices"
	"strings"
	"testing"
)

func sample(t *testing.T) (TrainingProfile, TrainingProfile) {
	t.Helper()
	old := Request{}.Candidates()
	if len(old) != 1 || !old[0].legacy() {
		t.Fatal("legacy training changed")
	}
	p := old[0]
	p.GPUTypeID, p.Product, p.NodeModel, p.Compute = "example-80gb", "Example GPU 80", "Example-GPU-80", "9.0"
	p.VisibleMiB, p.NominalGiB, p.MaxCards = 81000, 80, 8
	return old[0], p
}

func encoded(t *testing.T, rows ...TrainingProfile) []byte {
	t.Helper()
	data, err := json.Marshal(rows)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestEmbeddedCatalog(t *testing.T) {
	p := Profiles()
	// A round trip also catches edits with duplicate keys, case aliases,
	// omitted fields and unknown values before the service is built.
	var compact bytes.Buffer
	if err := json.Compact(&compact, approved); err != nil || !bytes.Equal(compact.Bytes(), encoded(t, p...)) {
		t.Fatal("catalog.json must contain every field once in profile order")
	}
	p[0].ImageDigest = "changed"
	if Profiles()[0].ImageDigest == "changed" {
		t.Fatal("catalogue exposed its backing slice")
	}
}

func TestAutomaticAndEightCardSelection(t *testing.T) {
	legacy, large := sample(t)
	other := large
	other.GPUTier = "premium"
	other.GPUTypeID, other.NodeModel, other.Product = "premium-80", "Premium-80", "Premium 80"
	other.Environment, other.ImageDigest = "other", "sha256:"+strings.Repeat("b", 64)
	profiles, err := decode(encoded(t, large, other, legacy))
	if err != nil {
		t.Fatal(err)
	}
	eight, nine, one := 8, 9, 1
	for _, tc := range []struct {
		request Request
		want    []TrainingProfile
	}{
		{Request{}, []TrainingProfile{legacy}},
		{Request{GPUCount: &one}, []TrainingProfile{large, legacy}},
		{Request{GPUCount: &eight, Launcher: "torchrun", MinGPUMemoryGiB: 79}, []TrainingProfile{large}},
		{Request{GPUCount: &eight, MinGPUMemoryGiB: 80}, nil},
		{Request{GPUCount: &eight, GPUTypeID: legacy.GPUTypeID}, nil},
		{Request{GPUCount: &nine}, nil},
		{Request{GPUCount: &one, Launcher: "torchrun"}, nil},
		{Request{GPUCount: &eight, Environment: other.Environment}, nil},
		{Request{GPUCount: &eight, Environment: other.Environment, GPUTier: "premium"}, []TrainingProfile{other}},
	} {
		if got := tc.request.candidates(profiles); !slices.Equal(got, tc.want) {
			t.Errorf("%+v returned %+v", tc.request, got)
		}
	}
}

func TestRejectDrift(t *testing.T) {
	legacy, large := sample(t)
	for _, raw := range [][]byte{
		nil, []byte("[]"), []byte(`[{"other":true}]`), append(encoded(t, legacy), []byte("null")...),
		encoded(t, large), encoded(t, legacy, legacy), encoded(t, legacy, large, large),
	} {
		if _, err := decode(raw); err == nil {
			t.Fatalf("unexpected catalogue accepted: %s", raw)
		}
	}
	for name, change := range map[string]func(*TrainingProfile){
		"type":         func(p *TrainingProfile) { p.GPUTypeID = legacy.GPUTypeID },
		"label":        func(p *TrainingProfile) { p.NodeModel = legacy.NodeModel },
		"product":      func(p *TrainingProfile) { p.Product = strings.ToUpper(legacy.Product) },
		"selector":     func(p *TrainingProfile) { p.NodeModel = "bad/selector" },
		"cards":        func(p *TrainingProfile) { p.MaxCards = 9 },
		"memory":       func(p *TrainingProfile) { p.VisibleMiB = 82000 },
		"image":        func(p *TrainingProfile) { p.ImageDigest = "lab.local/other:latest" },
		"environment":  func(p *TrainingProfile) { p.ImageDigest = "sha256:" + strings.Repeat("0", 64) },
		"unknown cuda": func(p *TrainingProfile) { p.CUDA = "not a version" },
		"wrong cuda":   func(p *TrainingProfile) { p.CUDA = "12.9" },
		"python":       func(p *TrainingProfile) { p.Python = "3.14.0" },
		"image alias":  func(p *TrainingProfile) { p.Environment = "alternative" },
	} {
		t.Run(name, func(t *testing.T) {
			p := large
			change(&p)
			if _, err := decode(encoded(t, legacy, p)); err == nil {
				t.Fatal("drift accepted")
			}
		})
	}
}

func TestDriver(t *testing.T) {
	p := TrainingProfile{CUDA: "12.8"}
	for _, v := range []string{"12.8", "12.10", "13.0"} {
		if !p.SupportedBy("580.178.04", v) {
			t.Fatal(v)
		}
	}
	for _, v := range []string{"12.7", "99.999", "+13.0", "13.0.0", "x", ""} {
		if p.SupportedBy("580.178.04", v) {
			t.Fatal(v)
		}
	}
	if p.SupportedBy("", "13.0") || p.SupportedBy("??", "13.0") {
		t.Fatal("invalid driver accepted")
	}
}
