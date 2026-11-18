package admission

// A small, local CEL-subset evaluator used to exercise the real expressions in
// deploy/lab-runtime/policies/static-rules.yaml. It implements only the syntax
// those policies use (field selection, has(), !, &&, ||, comparisons, in,
// indexing and list.all()); an unsupported construct fails the test instead of
// being silently accepted.

import (
	"os"
	"regexp"
	"strconv"
	"strings"
	"testing"
)

type value = any

type env map[string]value

type missingKey struct{ path string }

func (m missingKey) Error() string { return "no such key: " + m.path }

type token struct {
	kind string
	text string
}

func lex(input string) ([]token, error) {
	var out []token
	for i := 0; i < len(input); {
		c := input[i]
		switch {
		case c == ' ' || c == '\t' || c == '\n':
			i++
		case c == '\'' || c == '"':
			j := i + 1
			for j < len(input) && input[j] != c {
				j++
			}
			if j >= len(input) {
				return nil, missingKey{"unterminated string"}
			}
			out = append(out, token{"str", input[i+1 : j]})
			i = j + 1
		case c >= '0' && c <= '9':
			j := i
			for j < len(input) && (input[j] >= '0' && input[j] <= '9' || input[j] == '.') {
				j++
			}
			out = append(out, token{"num", input[i:j]})
			i = j
		case c == '&' || c == '|':
			if i+1 < len(input) && input[i+1] == c {
				out = append(out, token{"op", input[i : i+2]})
				i += 2
				continue
			}
			return nil, missingKey{"bad operator"}
		case c == '=' || c == '!' || c == '<' || c == '>':
			if i+1 < len(input) && input[i+1] == '=' {
				out = append(out, token{"op", input[i : i+2]})
				i += 2
				continue
			}
			out = append(out, token{"op", string(c)})
			i++
		case strings.ContainsRune("().[],", rune(c)):
			out = append(out, token{"punct", string(c)})
			i++
		case c == '_' || c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z':
			j := i
			for j < len(input) && (input[j] == '_' || input[j] >= 'a' && input[j] <= 'z' || input[j] >= 'A' && input[j] <= 'Z' || input[j] >= '0' && input[j] <= '9') {
				j++
			}
			out = append(out, token{"ident", input[i:j]})
			i = j
		default:
			return nil, missingKey{"unexpected character " + string(c)}
		}
	}
	return out, nil
}

type node interface{}

type literal struct{ v value }
type ident struct{ name string }
type selectNode struct {
	obj   node
	field string
}
type indexNode struct {
	obj node
	key node
}
type unary struct {
	op string
	x  node
}
type binary struct {
	op   string
	l, r node
}
type hasNode struct{ x node }
type allNode struct {
	list node
	name string
	body node
}

type parser struct {
	tokens []token
	pos    int
}

func (p *parser) peek() token {
	if p.pos >= len(p.tokens) {
		return token{"eof", ""}
	}
	return p.tokens[p.pos]
}

func (p *parser) next() token { t := p.peek(); p.pos++; return t }

func (p *parser) expect(kind, text string) error {
	t := p.next()
	if t.kind != kind || (text != "" && t.text != text) {
		return missingKey{"expected " + kind + " " + text + ", got " + t.text}
	}
	return nil
}

func (p *parser) parse() (node, error) { return p.parseOr() }

func (p *parser) parseOr() (node, error) {
	left, err := p.parseAnd()
	if err != nil {
		return nil, err
	}
	for p.peek().kind == "op" && p.peek().text == "||" {
		p.next()
		right, err := p.parseAnd()
		if err != nil {
			return nil, err
		}
		left = binary{"||", left, right}
	}
	return left, nil
}

func (p *parser) parseAnd() (node, error) {
	left, err := p.parseCompare()
	if err != nil {
		return nil, err
	}
	for p.peek().kind == "op" && p.peek().text == "&&" {
		p.next()
		right, err := p.parseCompare()
		if err != nil {
			return nil, err
		}
		left = binary{"&&", left, right}
	}
	return left, nil
}

func (p *parser) parseCompare() (node, error) {
	left, err := p.parseIn()
	if err != nil {
		return nil, err
	}
	t := p.peek()
	if t.kind == "op" && (t.text == "==" || t.text == "!=" || t.text == "<" || t.text == ">" || t.text == "<=" || t.text == ">=") {
		p.next()
		right, err := p.parseIn()
		if err != nil {
			return nil, err
		}
		return binary{t.text, left, right}, nil
	}
	return left, nil
}

func (p *parser) parseIn() (node, error) {
	left, err := p.parseUnary()
	if err != nil {
		return nil, err
	}
	if p.peek().kind == "ident" && p.peek().text == "in" {
		p.next()
		right, err := p.parseUnary()
		if err != nil {
			return nil, err
		}
		return binary{"in", left, right}, nil
	}
	return left, nil
}

func (p *parser) parseUnary() (node, error) {
	if p.peek().kind == "op" && p.peek().text == "!" {
		p.next()
		x, err := p.parseUnary()
		if err != nil {
			return nil, err
		}
		return unary{"!", x}, nil
	}
	return p.parsePostfix()
}

func (p *parser) parsePostfix() (node, error) {
	base, err := p.parsePrimary()
	if err != nil {
		return nil, err
	}
	for {
		switch {
		case p.peek().kind == "punct" && p.peek().text == ".":
			p.next()
			name := p.next()
			if name.kind != "ident" {
				return nil, missingKey{"expected field name"}
			}
			if name.text == "all" {
				if err := p.expect("punct", "("); err != nil {
					return nil, err
				}
				v := p.next()
				if v.kind != "ident" {
					return nil, missingKey{"expected all() variable"}
				}
				if err := p.expect("punct", ","); err != nil {
					return nil, err
				}
				body, err := p.parseOr()
				if err != nil {
					return nil, err
				}
				if err := p.expect("punct", ")"); err != nil {
					return nil, err
				}
				base = allNode{base, v.text, body}
				continue
			}
			base = selectNode{base, name.text}
		case p.peek().kind == "punct" && p.peek().text == "[":
			p.next()
			key, err := p.parseOr()
			if err != nil {
				return nil, err
			}
			if err := p.expect("punct", "]"); err != nil {
				return nil, err
			}
			base = indexNode{base, key}
		default:
			return base, nil
		}
	}
}

func (p *parser) parsePrimary() (node, error) {
	t := p.next()
	switch {
	case t.kind == "str":
		return literal{t.text}, nil
	case t.kind == "num":
		f, err := strconv.ParseFloat(t.text, 64)
		if err != nil {
			return nil, err
		}
		return literal{f}, nil
	case t.kind == "punct" && t.text == "(":
		x, err := p.parseOr()
		if err != nil {
			return nil, err
		}
		return x, p.expect("punct", ")")
	case t.kind == "ident" && t.text == "true":
		return literal{true}, nil
	case t.kind == "ident" && t.text == "false":
		return literal{false}, nil
	case t.kind == "ident" && t.text == "has":
		if err := p.expect("punct", "("); err != nil {
			return nil, err
		}
		x, err := p.parseOr()
		if err != nil {
			return nil, err
		}
		return hasNode{x}, p.expect("punct", ")")
	case t.kind == "ident":
		return ident{t.text}, nil
	}
	return nil, missingKey{"unexpected token " + t.text}
}

func lookup(v value, field string) (value, error) {
	switch m := v.(type) {
	case env:
		x, ok := m[field]
		if !ok {
			return nil, missingKey{field}
		}
		return x, nil
	case map[string]any:
		x, ok := m[field]
		if !ok {
			return nil, missingKey{field}
		}
		return x, nil
	}
	return nil, missingKey{field}
}

func eval(n node, e env) (value, error) {
	switch x := n.(type) {
	case literal:
		return x.v, nil
	case ident:
		return lookup(e, x.name)
	case selectNode:
		obj, err := eval(x.obj, e)
		if err != nil {
			return nil, err
		}
		return lookup(obj, x.field)
	case indexNode:
		obj, err := eval(x.obj, e)
		if err != nil {
			return nil, err
		}
		key, err := eval(x.key, e)
		if err != nil {
			return nil, err
		}
		return lookup(obj, key.(string))
	case unary:
		v, err := eval(x.x, e)
		if err != nil {
			return nil, err
		}
		return !v.(bool), nil
	case hasNode:
		_, err := eval(x.x, e)
		return err == nil, nil
	case binary:
		switch x.op {
		case "&&":
			l, err := eval(x.l, e)
			if err != nil {
				return nil, err
			}
			if !l.(bool) {
				return false, nil
			}
			return eval(x.r, e)
		case "||":
			l, err := eval(x.l, e)
			if err != nil {
				return nil, err
			}
			if l.(bool) {
				return true, nil
			}
			return eval(x.r, e)
		case "in":
			l, err := eval(x.l, e)
			if err != nil {
				return nil, err
			}
			r, err := eval(x.r, e)
			if err != nil {
				return nil, err
			}
			switch m := r.(type) {
			case map[string]any:
				_, ok := m[l.(string)]
				return ok, nil
			case []any:
				for _, item := range m {
					if item == l {
						return true, nil
					}
				}
				return false, nil
			}
			return nil, missingKey{"unsupported in"}
		}
		l, err := eval(x.l, e)
		if err != nil {
			return nil, err
		}
		r, err := eval(x.r, e)
		if err != nil {
			return nil, err
		}
		switch x.op {
		case "==":
			return l == r, nil
		case "!=":
			return l != r, nil
		case "<=", ">=", "<", ">":
			lf, lok := l.(float64)
			rf, rok := r.(float64)
			if !lok || !rok {
				return nil, missingKey{"comparison on non-number"}
			}
			switch x.op {
			case "<=":
				return lf <= rf, nil
			case ">=":
				return lf >= rf, nil
			case "<":
				return lf < rf, nil
			default:
				return lf > rf, nil
			}
		}
	case allNode:
		list, err := eval(x.list, e)
		if err != nil {
			return nil, err
		}
		items, ok := list.([]any)
		if !ok {
			return nil, missingKey{"all() on non-list"}
		}
		for _, item := range items {
			inner := env{}
			for k, v := range e {
				inner[k] = v
			}
			inner[x.name] = item
			v, err := eval(x.body, inner)
			if err != nil {
				return nil, err
			}
			if !v.(bool) {
				return false, nil
			}
		}
		return true, nil
	}
	return nil, missingKey{"unsupported node"}
}

func policyExpressions(t *testing.T, path string) map[string][]string {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read policies: %v", err)
	}
	expr := regexp.MustCompile(`expression: "(.*)"`)
	docs := strings.Split(string(raw), "kind: ValidatingAdmissionPolicy")
	out := map[string][]string{}
	for _, doc := range docs[1:] {
		name := regexp.MustCompile(`(?m)^  name: (\S+)`).FindStringSubmatch(doc)
		if name == nil {
			continue
		}
		for _, m := range expr.FindAllStringSubmatch(doc, -1) {
			out[name[1]] = append(out[name[1]], m[1])
		}
	}
	return out
}

func allowed(t *testing.T, expressions []string, object, oldObject map[string]any, operation string) (bool, error) {
	t.Helper()
	for _, source := range expressions {
		tokens, err := lex(source)
		if err != nil {
			return false, err
		}
		node, err := (&parser{tokens: tokens}).parse()
		if err != nil {
			return false, err
		}
		value, err := eval(node, env{"object": object, "oldObject": oldObject, "request": map[string]any{"operation": operation}})
		if err != nil {
			return false, err
		}
		if value != true {
			return false, nil
		}
	}
	return true, nil
}

func pod(spec map[string]any) map[string]any { return map[string]any{"spec": spec} }

func minimalPodSpec() map[string]any {
	return map[string]any{
		"containers": []any{map[string]any{"name": "dev", "image": "workspace@sha256:" + strings.Repeat("a", 64),
			"securityContext": map[string]any{"runAsNonRoot": true}}},
		"nodeSelector": map[string]any{"lab.example/role": "compute"},
	}
}

func workload(spec map[string]any) map[string]any {
	return map[string]any{"spec": map[string]any{"template": map[string]any{"spec": spec}}}
}

func TestStaticPoliciesAllowDefaultsAndRejectBypasses(t *testing.T) {
	exprs := policyExpressions(t, "../../../../deploy/lab-runtime/policies/static-rules.yaml")
	podRules, workloadRules := exprs["lab-runtime-static-pod"], exprs["lab-runtime-static-workload"]
	if len(podRules) != 6 || len(workloadRules) != 7 {
		t.Fatalf("unexpected rule counts: pod=%d workload=%d", len(podRules), len(workloadRules))
	}

	base := minimalPodSpec()
	if ok, err := allowed(t, podRules, pod(base), nil, "CREATE"); err != nil || !ok {
		t.Fatalf("a default field-omitting pod must pass: ok=%v err=%v", ok, err)
	}
	for name, mutate := range map[string]func(map[string]any){
		"hostNetwork": func(s map[string]any) { s["hostNetwork"] = true },
		"hostPID":     func(s map[string]any) { s["hostPID"] = true },
		"hostIPC":     func(s map[string]any) { s["hostIPC"] = true },
		"hostPath": func(s map[string]any) {
			s["volumes"] = []any{map[string]any{"name": "h", "hostPath": map[string]any{"path": "/"}}}
		},
		"hostPort": func(s map[string]any) {
			s["containers"] = []any{map[string]any{"name": "dev", "securityContext": map[string]any{},
				"ports": []any{map[string]any{"containerPort": float64(80), "hostPort": float64(8080)}}}}
		},
		"privileged": func(s map[string]any) {
			s["containers"] = []any{map[string]any{"name": "dev", "securityContext": map[string]any{"privileged": true}}}
		},
		"nodeName": func(s map[string]any) { s["nodeName"] = "lab-t4-01" },
	} {
		obj := minimalPodSpec()
		mutate(obj)
		if ok, err := allowed(t, podRules, pod(obj), nil, "CREATE"); err != nil || ok {
			t.Fatalf("%s must be rejected: ok=%v err=%v", name, ok, err)
		}
	}

	// A scheduler-updated nodeName must not be re-judged as a bypass.
	withNode := minimalPodSpec()
	withNode["nodeName"] = "lab-t4-01"
	if ok, err := allowed(t, podRules, pod(withNode), pod(withNode), "UPDATE"); err != nil || !ok {
		t.Fatalf("unchanged nodeName on UPDATE must pass: ok=%v err=%v", ok, err)
	}
	moved := minimalPodSpec()
	moved["nodeName"] = "lab-t4-02"
	if ok, err := allowed(t, podRules, pod(moved), pod(withNode), "UPDATE"); err != nil || ok {
		t.Fatalf("changing nodeName on UPDATE must fail: ok=%v err=%v", ok, err)
	}

	work := workload(minimalPodSpec())
	if ok, err := allowed(t, workloadRules, work, nil, "CREATE"); err != nil || !ok {
		t.Fatalf("a default field-omitting deployment must pass: ok=%v err=%v", ok, err)
	}
	hostNet := workload(minimalPodSpec())
	hostNet["spec"].(map[string]any)["template"].(map[string]any)["spec"].(map[string]any)["hostNetwork"] = true
	if ok, err := allowed(t, workloadRules, hostNet, nil, "CREATE"); err != nil || ok {
		t.Fatalf("deployment hostNetwork must be rejected: ok=%v err=%v", ok, err)
	}
	twoReplicas := workload(minimalPodSpec())
	twoReplicas["spec"].(map[string]any)["replicas"] = float64(2)
	if ok, err := allowed(t, workloadRules, twoReplicas, nil, "CREATE"); err != nil || ok {
		t.Fatalf("two replicas must be rejected: ok=%v err=%v", ok, err)
	}
}
