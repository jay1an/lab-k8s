package kube

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"strings"
)

type NamespacedName struct {
	Namespace string `json:"namespace"`
	Name      string `json:"name"`
}

// ObjectVersion is an opaque identity. Only equality is meaningful. A
// replacement with the same name must never inherit its predecessor's state.
type ObjectVersion struct {
	UID             string `json:"uid"`
	ResourceVersion string `json:"resourceVersion"`
}

func (v ObjectVersion) Valid() bool { return v.UID != "" && v.ResourceVersion != "" }

// VersionAt is for GET and write responses, including the cluster-scoped
// namespace object. Never borrow a version from a different identity.
func VersionAt(obj map[string]any, key NamespacedName) ObjectVersion {
	m, _ := obj["metadata"].(map[string]any)
	ns, _ := m["namespace"].(string)
	if key.Name == "" || m["name"] != key.Name || ns != key.Namespace || m["deletionTimestamp"] != nil {
		return ObjectVersion{}
	}
	uid, _ := m["uid"].(string)
	version, _ := m["resourceVersion"].(string)
	return ObjectVersion{UID: uid, ResourceVersion: version}
}

const metadataList = "application/json;as=PartialObjectMetadataList;g=meta.k8s.io;v=v1"

type versionList struct {
	APIVersion string `json:"apiVersion"`
	Kind       string `json:"kind"`
	Metadata   struct {
		ResourceVersion string `json:"resourceVersion"`
		Continue        string `json:"continue"`
		Remaining       *int64 `json:"remainingItemCount"`
	} `json:"metadata"`
	Items []struct {
		APIVersion string `json:"apiVersion"`
		Kind       string `json:"kind"`
		Metadata   struct {
			NamespacedName
			ObjectVersion
			DeletionTimestamp *string `json:"deletionTimestamp"`
		} `json:"metadata"`
	} `json:"items"`
}

// ListVersions makes a current, filtered read with no resourceVersion=0,
// cached response or full-object fallback. Reject partial lists as a unit.
// Callers can still use their normal write path when this is unsupported.
func (c *Client) ListVersions(ctx context.Context, r Resource, labels, fields string) (map[NamespacedName]ObjectVersion, error) {
	if !r.Namespaced || (labels == "" && fields == "") {
		return nil, errors.New("expected a filtered namespaced version list")
	}
	query := url.Values{}
	if labels != "" {
		query.Set("labelSelector", labels)
	}
	if fields != "" {
		query.Set("fieldSelector", fields)
	}
	return c.listVersions(ctx, r, "", query)
}

// ListNamespaceVersions reads identities only within one namespace. For
// absence checks, filtering by an owner label would hide name collisions.
func (c *Client) ListNamespaceVersions(ctx context.Context, r Resource, namespace string) (map[NamespacedName]ObjectVersion, error) {
	if !r.Namespaced || namespace == "" || strings.ContainsAny(namespace, "/.%") {
		return nil, errors.New("expected a specific namespace")
	}
	return c.listVersions(ctx, r, namespace, nil)
}

func (c *Client) listVersions(ctx context.Context, r Resource, namespace string, query url.Values) (map[NamespacedName]ObjectVersion, error) {
	path := pathFor(r, namespace, "")
	if len(query) > 0 {
		path += "?" + query.Encode()
	}
	status, data, err := c.request(ctx, http.MethodGet, path, metadataList, "", nil)
	if err != nil {
		return nil, err
	}
	if status != http.StatusOK {
		return nil, fmt.Errorf("list %s metadata: HTTP %d", r.Plural, status)
	}
	var list versionList
	if json.Unmarshal(data, &list) != nil || list.APIVersion != "meta.k8s.io/v1" || list.Kind != "PartialObjectMetadataList" ||
		list.Metadata.ResourceVersion == "" || list.Metadata.Continue != "" || list.Items == nil ||
		(list.Metadata.Remaining != nil && *list.Metadata.Remaining != 0) {
		return nil, fmt.Errorf("invalid or incomplete %s version list", r.Plural)
	}
	out := make(map[NamespacedName]ObjectVersion, len(list.Items))
	uids := make(map[string]bool, len(list.Items))
	for _, item := range list.Items {
		m := item.Metadata
		_, duplicate := out[m.NamespacedName]
		if item.APIVersion != list.APIVersion || item.Kind != "PartialObjectMetadata" || m.Namespace == "" ||
			(namespace != "" && m.Namespace != namespace) || m.Name == "" || !m.Valid() || duplicate || uids[m.UID] {
			return nil, fmt.Errorf("ambiguous %s object identity", r.Plural)
		}
		uids[m.UID] = true
		v := m.ObjectVersion
		if m.DeletionTimestamp != nil {
			v = ObjectVersion{}
		}
		out[m.NamespacedName] = v
	}
	return out, nil
}
