package admission

import (
	"context"
	"fmt"
	"strconv"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/project"
)

type namespaceEntry struct {
	info    namespaceInfo
	managed bool
	expires time.Time
}

type namespaceInfo struct {
	ManagedTraining      bool
	Owner                string
	Tier                 string
	HomeClaim            string
	HomeReady            bool
	ScratchClass         string
	Suspended            bool
	ProjectViewID        string
	ProjectHandle        string
	ProjectUID           int64
	ExchangeStorageID    string
	ExchangeClaim        string
	ExchangePhase        string
	ExchangeGeneration   int64
	ExchangeUID          int64
	ExchangePVCUID       string
	ExchangeVolumeHandle string
}

func (h *Handler) namespaceInfo(ctx context.Context, namespace string) (namespaceInfo, bool, error) {
	if namespace == "" {
		return namespaceInfo{}, false, nil
	}
	now := h.now()
	h.mu.Lock()
	if entry, ok := h.cache[namespace]; ok && now.Before(entry.expires) {
		h.mu.Unlock()
		return entry.info, entry.managed, nil
	}
	h.mu.Unlock()

	obj, found, err := h.Client.GetObject(ctx, project.NamespaceResource, "", namespace)
	if err != nil {
		return namespaceInfo{}, false, err
	}
	entry := namespaceEntry{expires: now.Add(h.ttl())}
	if !found {
		h.store(namespace, entry)
		return namespaceInfo{}, false, nil
	}
	labels := stringMap(mapOf(obj, "metadata")["labels"])
	entry.managed = labels[project.ManagedByLabel] == project.ManagedByValue
	if entry.managed {
		owner := labels[project.OwnerIDLabel]
		switch {
		case !uuidPattern.MatchString(owner):
			return namespaceInfo{}, false, fmt.Errorf("namespace %q carries an invalid owner label", namespace)
		case desired.Namespace(owner) != namespace:
			return namespaceInfo{}, false, fmt.Errorf("namespace %q does not belong to owner %q", namespace, owner)
		}
		annotations := stringMap(mapOf(obj, "metadata")["annotations"])
		generation, _ := strconv.ParseInt(annotations[project.ExchangeGenerationAnno], 10, 64)
		exchangeUID, _ := strconv.ParseInt(annotations[project.ExchangeUIDAnno], 10, 64)
		projectUID, _ := strconv.ParseInt(annotations[project.ProjectUIDAnno], 10, 64)
		entry.info = namespaceInfo{
			Owner:                owner,
			Tier:                 labels[project.OwnerTierLabel],
			HomeClaim:            annotations[project.HomeClaimAnno],
			HomeReady:            annotations[project.HomeReadyAnno] == "true",
			ManagedTraining:      annotations[project.TrainingAnno] == "true",
			ScratchClass:         annotations[project.ScratchClassAnno],
			Suspended:            labels[project.SuspendedLabel] == "true",
			ProjectViewID:        annotations[project.ProjectViewAnno],
			ProjectHandle:        annotations[project.ProjectHandleAnno],
			ProjectUID:           projectUID,
			ExchangeStorageID:    annotations[project.ExchangeStorageAnno],
			ExchangeClaim:        annotations[project.ExchangeClaimAnno],
			ExchangePhase:        annotations[project.ExchangePhaseAnno],
			ExchangeGeneration:   generation,
			ExchangeUID:          exchangeUID,
			ExchangePVCUID:       annotations[project.ExchangePVCUIDAnno],
			ExchangeVolumeHandle: annotations[project.ExchangeVolumeHandleAnno],
		}
	}
	h.store(namespace, entry)
	return entry.info, entry.managed, nil
}

func (h *Handler) store(namespace string, entry namespaceEntry) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.cache == nil {
		h.cache = map[string]namespaceEntry{}
	}
	if len(h.cache) > 4096 {
		h.cache = map[string]namespaceEntry{}
	}
	h.cache[namespace] = entry
}

func (h *Handler) ttl() time.Duration {
	if h.NamespaceTTL > 0 {
		return h.NamespaceTTL
	}
	return 10 * time.Second
}

func (h *Handler) now() time.Time {
	if h.Now != nil {
		return h.Now()
	}
	return time.Now()
}
