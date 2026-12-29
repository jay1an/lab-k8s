package training

import "testing"

func TestLibrarySelection(t *testing.T) {
	for _, source := range []string{"datasets", "models"} {
		for _, phase := range []string{"prepare", "train"} {
			t.Run(phase+"-"+source, func(t *testing.T) {
				p := plan()
				p.JobUID = testJob
				p.Spec.InputSource, p.Spec.Input = source, "图像 集/训练"
				if phase == "prepare" {
					p.Phase, p.Seconds, p.Status, p.Claims, p.Contract = phase, 300, "preparing", []string{source}, ""
				}
				pod := fixturePod(p)
				if err := MatchPod(p, pod, false); err != nil {
					t.Fatal(err)
				}
				spec := field(pod, "spec")
				container := spec["containers"].([]any)[0].(obj)
				seen := map[string]bool{}
				for _, volume := range spec["volumes"].([]any) {
					v := volume.(obj)
					if v["name"] == source {
						ref := field(v, "persistentVolumeClaim")
						if ref["claimName"] != source || ref["readOnly"] != true {
							t.Fatal("invalid PVC")
						}
						seen["pvc"] = true
					}
				}
				for _, volume := range container["volumeMounts"].([]any) {
					v := volume.(obj)
					if v["name"] != source {
						continue
					}
					if v["readOnly"] != true {
						t.Fatal("source writable")
					}
					mount := v["mountPath"].(string)
					if mount == "/input" && v["subPath"] != p.Spec.Input {
						t.Fatal("invalid subfolder")
					}
					seen[mount] = true
				}
				if !seen["pvc"] || !seen["/"+source] || seen["/input"] != (phase == "train") {
					t.Fatalf("%v", seen)
				}
				p.Claims = nil
				if Valid(p) {
					t.Fatal("no grant")
				}
				p.Claims = []string{"datasets", "models"}
				if phase == "prepare" && Valid(p) {
					t.Fatal("extra library")
				}
				p.Spec.InputSource = "shared"
				if Valid(p) {
					t.Fatal("unknown library")
				}
			})
		}
	}
}

func TestPublicLibraryRootOnly(t *testing.T) {
	p := plan()
	p.JobUID = testJob
	p.Spec.Input = "."
	for _, source := range []string{"", "exchange", "archive", "datasets", "models"} {
		p.Spec.InputSource = source
		if source != "datasets" && source != "models" {
			if Valid(p) {
				t.Fatal("non-library root accepted")
			}
			continue
		}
		pod := fixturePod(p)
		if err := MatchPod(p, pod, false); err != nil {
			t.Fatal(err)
		}
		container := field(pod, "spec")["containers"].([]any)[0].(obj)
		seen := 0
		for _, mount := range container["volumeMounts"].([]any) {
			m := mount.(obj)
			if m["mountPath"] == "/input" {
				seen++
				if m["name"] != source || m["readOnly"] != true || m["subPath"] != nil {
					t.Fatal("incorrect root mount")
				}
			}
		}
		if seen != 1 {
			t.Fatal("missing or ambiguous root mount")
		}
	}
}

func TestSingleFileSources(t *testing.T) {
	for _, p := range []Plan{plan(), exchangePlan()} {
		p.Spec.Project, p.Spec.SingleFile, p.Spec.Script = "孤立文件.py", true, "孤立文件.py"
		p.Spec.Input, p.Spec.InputSource = "flowers", "datasets"
		if p.Exchange != nil {
			p.Spec.ProjectSource = "exchange"
		}
		if !Valid(p) {
			t.Fatal("single script rejected")
		}
		p.Spec.Requirements = true
		if Valid(p) {
			t.Fatal("unexpected requirements")
		}
		p.Spec.Requirements = false
		p.Spec.Script = "other.py"
		if Valid(p) {
			t.Fatal("script outside file selection")
		}
	}
}
