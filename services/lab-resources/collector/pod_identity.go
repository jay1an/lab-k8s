package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"time"
)

type podIdentityBody struct {
	Metadata struct {
		UID               string    `json:"uid"`
		CreationTimestamp time.Time `json:"creationTimestamp"`
	} `json:"metadata"`
	Spec struct {
		NodeName   string `json:"nodeName"`
		Containers []struct {
			Name string `json:"name"`
		} `json:"containers"`
	} `json:"spec"`
	Status struct {
		Phase string `json:"phase"`
	} `json:"status"`
}

func (c *client) podIdentity(ctx context.Context, namespace, name string) podIdentity {
	body, status, err := c.request(ctx, http.MethodGet,
		"/api/v1/namespaces/"+namespace+"/pods/"+name, nil)
	if err != nil || status != http.StatusOK {
		return podIdentity{}
	}
	var object podIdentityBody
	if json.Unmarshal(body, &object) != nil || object.Metadata.UID == "" ||
		object.Metadata.CreationTimestamp.IsZero() {
		return podIdentity{}
	}
	containers := map[string]bool{}
	for _, container := range object.Spec.Containers {
		if container.Name != "" {
			containers[container.Name] = true
		}
	}
	return podIdentity{UID: object.Metadata.UID, NodeName: object.Spec.NodeName,
		Phase: object.Status.Phase, CreatedAt: object.Metadata.CreationTimestamp,
		Containers: containers, Valid: true}
}

func (c *client) identities(ctx context.Context, snapshot resourceSnapshot) map[string]podIdentity {
	result := map[string]podIdentity{}
	for _, pods := range snapshot.Allocations {
		for _, pod := range pods {
			key := pod.Namespace + "/" + pod.Name
			if _, ok := result[key]; ok {
				continue
			}
			identity := c.podIdentity(ctx, pod.Namespace, pod.Name)
			if !identity.Valid {
				fmt.Fprintf(os.Stderr, "collector: pod identity unavailable for %s\n", key)
			}
			result[key] = identity
		}
	}
	return result
}
