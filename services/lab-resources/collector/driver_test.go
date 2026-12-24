package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestOptionalSensors(t *testing.T) {
	sample, err := parseSMI("0, GPU-A, Tesla T4, 15360, 88, 0, 580.178.04, 7.5, 39, 13.2, 70\n1, GPU-B, Tesla T4, 15360, 2, 0, 580.178.04, 7.5, [N/A], NaN, 0", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	d := driverInfo{"580.178.04", "13.0"}
	d.attach(context.Background(), "/unused", &sample)
	a, b := sample.GPUs[0].Details, sample.GPUs[1].Details
	if a.Driver != "580.178.04" || a.Compute != "7.5" || a.CUDA != "13.0" || *a.Temperature != 39 || *a.Power != 13.2 || *a.PowerLimit != 70 ||
		b.Temperature != nil || b.Power != nil || b.PowerLimit != nil || b.CUDA != a.CUDA {
		t.Fatal(a, b)
	}
	sample, err = parseSMI("0, GPU-A, Tesla T4, 15360, 88, 0, 600.01, 7.5, 39, 9, 70", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	d.attach(context.Background(), "/missing", &sample)
	if sample.GPUs[0].Details.CUDA != "" {
		t.Fatal("old driver version carried over")
	}
}

func TestDriverQueryAndFallback(t *testing.T) {
	path := filepath.Join(t.TempDir(), "smi")
	fake := `#!/bin/sh
case "$1" in
  -q) echo '<nvidia_smi_log><driver_version>580.99</driver_version><cuda_version>13.0</cuda_version></nvidia_smi_log>' ;;
  *power.limit*) echo '0,GPU-T4,Tesla T4,15360,256,4,580.99,7.5,0,0,100' ;;
  *) exit 1 ;;
esac
`
	if err := os.WriteFile(path, []byte(fake), 0700); err != nil {
		t.Fatal(err)
	}
	d := driverInfo{}
	doc, err := readSMI(path, &d)
	if err != nil || doc.GPUs[0].Details.CUDA != "13.0" || *doc.GPUs[0].Details.Power != 0 {
		t.Fatal(doc, err)
	}
	fallback := `#!/bin/sh
case "$1" in
 *power.limit*) exit 1 ;;
 *) echo '0,GPU-T4,Tesla T4,15360,256,4' ;;
esac
`
	if err := os.WriteFile(path, []byte(fallback), 0700); err != nil {
		t.Fatal(err)
	}
	doc, err = readSMI(path, &d)
	if err != nil || doc.GPUs[0].Details != nil {
		t.Fatal(doc, err)
	}
}
