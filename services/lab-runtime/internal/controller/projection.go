package controller

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/exchangevolume"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// desiredExchange keeps the full storage binding used by the renderer.
func desiredExchange(ex *policy.ExchangeProjection) *desired.Exchange {
	if ex == nil {
		return nil
	}
	return &desired.Exchange{StorageID: ex.StorageID, Claim: ex.Claim, PosixUID: ex.PosixUID,
		CapacityBytes: ex.CapacityBytes, Generation: ex.Generation, Phase: ex.Phase,
		PVCUID: ex.PVCUID, VolumeHandle: ex.VolumeHandle, FullAccountDisabled: ex.FullAccountDisabled}
}

func (c *Controller) verifyExchange(ctx context.Context, user policy.User) error {
	ex := user.Exchange
	if ex == nil {
		return nil
	}
	if user.Home.UID != nil && *user.Home.UID != ex.PosixUID {
		return fmt.Errorf("exchange posix uid does not match the Home uid")
	}
	return exchangevolume.Verify(ctx, c.Client, user.Namespace, user.UserID, ex)
}

func (c *Controller) exchangeMountState(ctx context.Context, user policy.User) (string, error) {
	pods, err := c.Client.ListObjects(ctx, project.PodResource, user.Namespace, "")
	if err != nil {
		return "", err
	}
	for _, pod := range pods {
		volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
		for _, raw := range volumes {
			volume, _ := raw.(map[string]any)
			claimRef, _ := volume["persistentVolumeClaim"].(map[string]any)
			if stringValue(claimRef["claimName"]) == user.Exchange.Claim {
				return "old-mount-present", nil
			}
		}
	}
	return "old-mount-absent", nil
}

// desiredUser maps the verified Policy response to the namespace renderer.
func desiredUser(user policy.User) desired.User {
	q := user.Quota
	return desired.User{
		ManagedStudent: user.ManagedStudent,
		ProjectViewID:  user.ProjectViewID,
		CloudMode:      user.CloudMode,
		UserID:         user.UserID,
		Username:       user.Username,
		Status:         user.Status,
		Tier:           user.Tier,
		Revision:       user.Revision,
		HomeReady:      user.Home.Ready,
		Quota: desired.Quota{
			CPUMillicores:    q.CPUMillicores,
			MemoryBytes:      q.MemoryBytes,
			GPUTotal:         q.GPUTotal,
			GPUStandard:      q.GPUStandard,
			GPUPremium:       q.GPUPremium,
			Pods:             q.Pods,
			ScratchBytes:     q.EphemeralStorageByte,
			HomeStorageBytes: q.HomeStorageBytes,
		},
		Home: desired.Home{
			Claim:           user.Home.Claim,
			Volume:          user.Home.Volume,
			Ready:           user.Home.Ready,
			BackendKind:     user.Home.BackendKind,
			StorageClass:    user.Home.StorageClass,
			CSIDriver:       user.Home.CSIDriver,
			Requested:       homeRequested(user.Home),
			Enforce:         user.Home.Enforce,
			UID:             homeInt64(user.Home.UID),
			GID:             homeInt64(user.Home.GID),
			Initialized:     user.Home.Initialized,
			BackupEnabled:   user.Home.BackupEnabled,
			BackupFrequency: user.Home.BackupFrequency,
		},
		Scratch:            desired.Scratch{StorageClass: user.Scratch.StorageClass, MaxGiB: user.Scratch.MaxGiB},
		SSD:                desiredSSD(user.SSD),
		Exchange:           desiredExchange(user.Exchange),
		PublicVolumeClaims: user.PublicVolumeClaims,
	}
}

func homeInt64(value *int64) int64 {
	if value == nil {
		return 0
	}
	return *value
}

func homeRequested(home policy.HomeProjection) int64 {
	if home.RequestedBytes != nil {
		return *home.RequestedBytes
	}
	if home.HardLimitBytes != nil {
		return *home.HardLimitBytes
	}
	return 0
}

func desiredSSD(ssd *policy.SSDProjection) *desired.SSD {
	if ssd == nil {
		return nil
	}
	out := &desired.SSD{SpaceID: ssd.SpaceID, OwnerID: ssd.OwnerID, Status: ssd.Status,
		BackendReady: ssd.BackendReady, BindingReady: ssd.BindingReady,
		Claim: ssd.Claim, PV: ssd.PV, NFSServer: ssd.NFSServer, NFSPath: ssd.NFSPath,
		Revision: ssd.Revision}
	if ssd.UID != nil {
		out.UID = int64(*ssd.UID)
	}
	if ssd.GID != nil {
		out.GID = int64(*ssd.GID)
	}
	if ssd.DesiredBytes != nil {
		out.DesiredBytes = *ssd.DesiredBytes
	}
	if ssd.Capacity != nil {
		out.CapacityBytes = *ssd.Capacity
	}
	return out
}
