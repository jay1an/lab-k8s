package members

import "testing"

func TestDisplayName(t *testing.T) {
	for _, row := range []struct{ role, name, first, last string }{
		{"student", "", "@2026100299", "同学"},
		{"student", "李云", "李云", "同学"},
		{"teacher", "王老师", "王", "老师"},
		{"student", "陈 同学", "陈", "同学"},
		{"teacher", "老师", "@2026100299", "老师"},
		{"teacher", "老师傅", "老师傅", "老师"},
	} {
		first, last := profileName(Target{Username: "2026100299", Name: row.name, Role: row.role})
		if first != row.first || last != row.last {
			t.Errorf("%q: got %q %q", row.name, first, last)
		}
	}
}
