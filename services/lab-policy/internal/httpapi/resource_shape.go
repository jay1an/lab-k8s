package httpapi

import (
	"encoding/json"
	"fmt"
)

// requireVector checks an object vector; nullable allows the whole object to be
// null, but never lets a present object omit or null an inner amount.
func requireVector(m map[string]json.RawMessage, ctx, key string, nullable bool) error {
	raw, ok := m[key]
	if !ok {
		return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	if isNull(raw) {
		if nullable {
			return nil
		}
		return fmt.Errorf("%w: %s.%s must not be null", errBadUpstream, ctx, key)
	}
	obj, err := objectKeys(raw, ctx+"."+key)
	if err != nil {
		return err
	}
	return requireNumbers(obj, ctx+"."+key, "cpu_millis", "memory_bytes", "gpu_cards")
}

func checkSourcesPresence(m map[string]json.RawMessage, ctx string) error {
	if err := requireKeys(m, ctx, "inventory", "allocations", "metrics", "gpu_telemetry"); err != nil {
		return err
	}
	for _, k := range []string{"inventory", "allocations", "metrics", "gpu_telemetry"} {
		src, err := requireObject(m, ctx, k)
		if err != nil {
			return err
		}
		if err := requireKeys(src, ctx+"."+k, "status", "observed_at", "fresh_until", "reason_code"); err != nil {
			return err
		}
		if !isString(src["status"]) {
			return fmt.Errorf("%w: %s.%s.status type", errBadUpstream, ctx, k)
		}
		for _, f := range []string{"observed_at", "fresh_until", "reason_code"} {
			if !isNull(src[f]) && !isString(src[f]) {
				return fmt.Errorf("%w: %s.%s.%s type", errBadUpstream, ctx, k, f)
			}
		}
	}
	return nil
}

// checkSnapshotPresence enforces the frozen required fields on the raw object
// before decoding, so a missing capacity cannot silently become zero.
func checkSnapshotPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "snapshot")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "snapshot", "generated_at", "sources", "summary", "nodes"); err != nil {
		return err
	}
	if !isString(m["generated_at"]) {
		return fmt.Errorf("%w: generated_at type", errBadUpstream)
	}
	srcObj, err := requireObject(m, "snapshot", "sources")
	if err != nil {
		return err
	}
	if err := checkSourcesPresence(srcObj, "snapshot.sources"); err != nil {
		return err
	}
	sum, err := requireObject(m, "snapshot", "summary")
	if err != nil {
		return err
	}
	if err := requireKeys(sum, "summary", "scope", "node_count", "ready_node_count", "eligible_node_count",
		"physical_gpu_count", "capacity", "allocatable", "allocated", "remaining", "usage"); err != nil {
		return err
	}
	if !isString(sum["scope"]) {
		return fmt.Errorf("%w: summary.scope is not a string", errBadUpstream)
	}
	if err := requireNumbers(sum, "summary", "node_count", "ready_node_count"); err != nil {
		return err
	}
	for _, k := range []string{"eligible_node_count", "physical_gpu_count"} {
		if !isNull(sum[k]) && !isNumber(sum[k]) {
			return fmt.Errorf("%w: summary.%s is not a number or null", errBadUpstream, k)
		}
	}
	if err := requireVector(sum, "summary", "capacity", false); err != nil {
		return err
	}
	if err := requireVector(sum, "summary", "allocatable", false); err != nil {
		return err
	}
	for _, k := range []string{"allocated", "remaining"} {
		if err := requireVector(sum, "summary", k, true); err != nil {
			return err
		}
	}
	if raw, ok := sum["usage"]; !ok {
		return fmt.Errorf("%w: summary is missing %q", errBadUpstream, "usage")
	} else if !isNull(raw) {
		obj, err := objectKeys(raw, "summary.usage")
		if err != nil {
			return err
		}
		if err := requireNumbers(obj, "summary.usage", "cpu_millis", "memory_bytes"); err != nil {
			return err
		}
	}
	nodes, err := requireArray(m, "snapshot", "nodes")
	if err != nil {
		return err
	}
	for i, nraw := range nodes {
		n, err := objectKeys(nraw, fmt.Sprintf("nodes[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(n, "node", "name", "role", "role_note", "ready", "cordoned",
			"workspace_eligible", "capacity", "allocatable", "allocated", "remaining", "usage",
			"physical_gpu_count", "gpu_devices_complete", "gpu_devices", "sources"); err != nil {
			return err
		}
		if !isString(n["name"]) || !isString(n["role"]) {
			return fmt.Errorf("%w: node name/role type", errBadUpstream)
		}
		// Older Resources snapshots omit labels. They remain readable; GPU
		// verification simply cannot use them until a newer snapshot arrives.
		if raw, ok := n["labels"]; ok && !isNull(raw) {
			labels, err := requireObject(n, "node", "labels")
			if err != nil {
				return err
			}
			for k, v := range labels {
				if k == "" || !isString(v) || len(k) > 253 {
					return fmt.Errorf("%w: node labels", errBadUpstream)
				}
			}
		}
		for _, k := range []string{"role_note"} {
			if !isNull(n[k]) && !isString(n[k]) {
				return fmt.Errorf("%w: node.%s type", errBadUpstream, k)
			}
		}
		for _, k := range []string{"ready", "workspace_eligible"} {
			if !isNull(n[k]) && !isBool(n[k]) {
				return fmt.Errorf("%w: node.%s type", errBadUpstream, k)
			}
		}
		if !isBool(n["cordoned"]) || !isBool(n["gpu_devices_complete"]) {
			return fmt.Errorf("%w: node boolean type", errBadUpstream)
		}
		if !isNull(n["physical_gpu_count"]) && !isNumber(n["physical_gpu_count"]) {
			return fmt.Errorf("%w: node physical_gpu_count type", errBadUpstream)
		}
		if err := requireVector(n, "node", "capacity", false); err != nil {
			return err
		}
		if err := requireVector(n, "node", "allocatable", false); err != nil {
			return err
		}
		for _, k := range []string{"allocated", "remaining"} {
			if err := requireVector(n, "node", k, true); err != nil {
				return err
			}
		}
		if raw, ok := n["usage"]; !ok {
			return fmt.Errorf("%w: node is missing %q", errBadUpstream, "usage")
		} else if !isNull(raw) {
			obj, err := objectKeys(raw, "node.usage")
			if err != nil {
				return err
			}
			if err := requireNumbers(obj, "node.usage", "cpu_millis", "memory_bytes"); err != nil {
				return err
			}
		}
		nodeSrc, err := requireObject(n, "node", "sources")
		if err != nil {
			return err
		}
		if err := checkSourcesPresence(nodeSrc, "node.sources"); err != nil {
			return err
		}
		devices, err := requireArray(n, "node", "gpu_devices")
		if err != nil {
			return err
		}
		for j, draw := range devices {
			d, err := objectKeys(draw, fmt.Sprintf("gpu_devices[%d]", j))
			if err != nil {
				return err
			}
			if err := requireKeys(d, "gpu_device", "index", "model", "memory_total_bytes",
				"memory_used_bytes", "utilization_percent", "allocation", "pool_id", "permission_label"); err != nil {
				return err
			}
			if !isNumber(d["index"]) || !isString(d["allocation"]) {
				return fmt.Errorf("%w: gpu_device index/allocation type", errBadUpstream)
			}
			for _, k := range []string{"memory_total_bytes", "memory_used_bytes", "utilization_percent"} {
				if !isNull(d[k]) && !isNumber(d[k]) {
					return fmt.Errorf("%w: gpu_device.%s type", errBadUpstream, k)
				}
			}
			if raw, ok := d["uuid"]; ok && !isNull(raw) && !isString(raw) {
				return fmt.Errorf("%w: gpu_device.uuid type", errBadUpstream)
			}
			for _, k := range []string{"model", "pool_id", "permission_label"} {
				if !isNull(d[k]) && !isString(d[k]) {
					return fmt.Errorf("%w: gpu_device.%s type", errBadUpstream, k)
				}
			}
		}
	}
	return nil
}
