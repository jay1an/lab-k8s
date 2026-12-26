package httpapi

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"gopkg.in/yaml.v3"
)

type recordedRoutes map[string]bool

func (routes recordedRoutes) HandleFunc(pattern string, _ func(http.ResponseWriter, *http.Request)) {
	if routes[pattern] {
		panic("duplicate HTTP registration " + pattern)
	}
	routes[pattern] = true
}

type routeParameter struct {
	Name   string
	In     string
	Schema struct{ Enum []string }
}

// A bounded action parameter (e.g. image approval) describes several
// concrete handlers. UUID and other dynamic path variables retain their names.
func expandRoutes(path string, parameters []routeParameter) []string {
	paths := []string{path}
	for _, p := range parameters {
		if p.In != "path" || len(p.Schema.Enum) == 0 {
			continue
		}
		var expanded []string
		for _, entry := range paths {
			for _, action := range p.Schema.Enum {
				expanded = append(expanded, strings.ReplaceAll(entry, "{"+p.Name+"}", action))
			}
		}
		paths = expanded
	}
	return paths
}

func contractRoutes(t *testing.T, name string) []string {
	t.Helper()
	raw, err := os.ReadFile(name)
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Servers []struct{ URL string }
		Paths   map[string]map[string]yaml.Node
	}
	if err = yaml.Unmarshal(raw, &doc); err != nil {
		t.Fatal(name, err)
	}
	if len(doc.Servers) != 1 || doc.Servers[0].URL != "/api/v2/lab/platform" || len(doc.Paths) == 0 {
		t.Fatalf("%s must describe the same-origin public platform API", name)
	}
	var routes []string
	for path, item := range doc.Paths {
		var shared []routeParameter
		if params, ok := item["parameters"]; ok {
			if err := params.Decode(&shared); err != nil {
				t.Fatal(name, path, err)
			}
		}
		for method, node := range item {
			switch method {
			case "get", "post", "put", "patch", "delete", "options", "head", "trace":
			case "parameters", "summary", "description":
				continue
			default:
				t.Fatalf("unhandled path field %s %s in %s", method, path, name)
			}
			var op struct{ Parameters []routeParameter }
			if err := node.Decode(&op); err != nil {
				t.Fatal(name, path, err)
			}
			for _, p := range expandRoutes(path, append(shared, op.Parameters...)) {
				routes = append(routes, strings.ToUpper(method)+" "+doc.Servers[0].URL+p)
			}
		}
	}
	return routes
}

func TestPublicRoutesMatchPortalContracts(t *testing.T) {
	root := filepath.Join("..", "..", "..", "..", "contracts")
	raw, err := os.ReadFile(filepath.Join(root, "portal-apis.json"))
	if err != nil {
		t.Fatal(err)
	}
	var entries map[string]struct{ Document string }
	if err = json.Unmarshal(raw, &entries); err != nil {
		t.Fatal(err)
	}
	actual := recordedRoutes{}
	new(Server).registerPublic(actual)
	declared := map[string]string{}
	for key, entry := range entries {
		for _, pattern := range contractRoutes(t, filepath.Join(root, entry.Document)) {
			if previous, dup := declared[pattern]; dup {
				t.Errorf("%s declared in both %s and %s", pattern, previous, key)
			}
			declared[pattern] = key
			if !actual[pattern] {
				t.Errorf("%s documents an unregistered route %s", key, pattern)
			}
		}
	}
	paths := map[string]bool{}
	for pattern := range actual {
		_, path, _ := strings.Cut(pattern, " ")
		paths[path] = true
		if _, ok := declared[pattern]; !ok {
			t.Errorf("missing public contract for %s", pattern)
		}
	}
	t.Logf("%d operations on %d paths in %d contracts", len(actual), len(paths), len(entries))
}
