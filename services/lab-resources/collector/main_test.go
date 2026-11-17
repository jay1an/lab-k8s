package main

import (
	"strings"
	"testing"
	"time"
)

const fixture = `0, GPU-1111, Tesla T4, 15360, 0, 0
1, GPU-2222, Tesla T4, 15360, 1024, 37
`

func TestParseSMIFourCardsAndZeroUtil(t *testing.T) {
	now := time.Date(2026, 11, 17, 8, 0, 0, 0, time.UTC)
	doc, err := parseSMI(fixture+`2, GPU-3333, Tesla T4, 15360, 0, 0
3, GPU-4444, Tesla T4, 15360, 512, 5
`, now)
	if err != nil {
		t.Fatal(err)
	}
	if len(doc.GPUs) != 4 || doc.GPUs[0].Utilization == nil || *doc.GPUs[0].Utilization != 0 {
		t.Fatalf("cards: %+v", doc.GPUs)
	}
	if doc.GPUs[0].Model != "Tesla T4" || doc.GPUs[0].UUID != "GPU-1111" || doc.GPUs[0].MemoryTotal != 15360 {
		t.Fatalf("fields: %+v", doc.GPUs[0])
	}
	if !doc.ObservedAt.Equal(now) {
		t.Fatalf("observed: %v", doc.ObservedAt)
	}
}

func TestParseSMIRejectsInvalid(t *testing.T) {
	for name, body := range map[string]string{
		"empty": "", "bad-index": "x, u, m, 1, 0, 0", "dup": fixture + "0, GPU-9, Tesla T4, 1, 0, 0",
		"used>total": "0, u, m, 100, 200, 0", "bad-util": "0, u, m, 100, 0, 101",
		"no-model": "0, u, , 100, 0, 0", "short": "0, u, m",
	} {
		if _, err := parseSMI(body, time.Now()); err == nil {
			t.Fatalf("%s: accepted", name)
		}
	}
}

func TestUnknownAllocationNeverMeansFree(t *testing.T) {
	doc, err := parseSMI(fixture, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	for _, card := range doc.GPUs {
		if card.Allocation != "unknown" || !strings.Contains(strings.ToLower(card.Allocation), "unknown") {
			t.Fatalf("allocation must stay unknown without PodResources: %+v", card)
		}
	}
}
