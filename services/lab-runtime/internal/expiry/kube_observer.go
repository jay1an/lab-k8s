package expiry

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

// KubeObserver confirms release from real Pod observations. It is conservative:
// any Pod carrying the workspace label means the workspace is not yet gone.
type KubeObserver struct {
	Client *kube.Client
}

func (o *KubeObserver) PodsGone(ctx context.Context, namespace, workspaceID, buildID string) (bool, error) {
	if o == nil || o.Client == nil {
		return false, fmt.Errorf("kube observer is not configured")
	}
	pods, err := o.Client.ListObjects(ctx, project.PodResource, namespace,
		project.WorkspaceIDLabel+"="+workspaceID)
	if err != nil {
		return false, fmt.Errorf("list workspace pods: %w", err)
	}
	return len(pods) == 0, nil
}
