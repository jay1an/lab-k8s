package params

import (
	"encoding/json"
	"os"
	"testing"
)

type pair = struct{ Name, Value string }

func TestPortalAndCoderSizes(t *testing.T) {
	data, err := os.ReadFile("../model/testdata/workspace_sizes.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		CPU, Memory       string
		Millicores, Bytes int64
	}
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	if len(cases) == 0 {
		t.Fatal("empty workspace sizes")
	}
	for _, tc := range cases {
		spec, err := Spec([]pair{{NameCPU, tc.CPU}, {NameMemory, tc.Memory}})
		if err != nil || spec.CPUMillicores != tc.Millicores || spec.MemoryBytes != tc.Bytes {
			t.Errorf("CPU=%s memory=%s: got %d m, %d bytes (%v); want %d m, %d bytes", tc.CPU, tc.Memory, spec.CPUMillicores, spec.MemoryBytes, err, tc.Millicores, tc.Bytes)
		}
	}
}

func TestCoderParameterForms(t *testing.T) {
	for _, tc := range []struct {
		cpu, memory       string
		millicores, bytes int64
	}{
		{"500m", "2.5Gi", 500, 2684354560},
		{"0.001", "0.001", 1, 1073742},
		{"1.500", "1.000Gi", 1500, 1073741824},
		{"64000m", "1024", 64000, 1099511627776},
	} {
		got, err := Spec([]pair{{NameCPU, tc.cpu}, {NameMemory, tc.memory}, {"environment", "jupyterlab"}})
		if err != nil || got.CPUMillicores != tc.millicores || got.MemoryBytes != tc.bytes {
			t.Errorf("CPU=%s memory=%s: %+v (%v)", tc.cpu, tc.memory, got, err)
		}
	}
}

func TestRejectAmbiguousWorkspaceSizes(t *testing.T) {
	for _, tc := range []struct{ cpu, mem string }{
		{"0", "1"}, {"1", "0Gi"}, {"1.0001", "1"}, {"1", "1.0001Gi"}, {"64001m", "2"},
		{"64.001", "2"}, {"2", "1024.001"}, {"-1", "4"}, {"1", "-2"}, {"1e0", "2"}, {"2", "1e0"},
		{"0.000", "1"}, {"NaN", "1"}, {"2", "Inf"}, {"1.1m", "2"}, {"1", "4GiB"},
		{"1.", "1"}, {"1", ".5"}, {"01", "1"}, {"1", "01Gi"},
	} {
		if _, err := Spec([]pair{{NameCPU, tc.cpu}, {NameMemory, tc.mem}}); err == nil {
			t.Errorf("accepted invalid CPU=%s memory=%s", tc.cpu, tc.mem)
		}
	}
	if _, err := Spec([]pair{{NameCPU, "2"}, {NameMemory, "2"}, {NameCPU, "1"}}); err == nil {
		t.Error("accepted duplicate CPU")
	}
}
