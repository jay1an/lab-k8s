package main

import (
	"context"
	"net"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	v1 "k8s.io/kubelet/pkg/apis/podresources/v1"
)

const podResourcesSocket = "/var/lib/kubelet/pod-resources/kubelet.sock"

// readPodResources reads the node-local kubelet PodResources API only. It
// returns a snapshot marked failed if either RPC fails; callers must keep the
// affected cards unknown rather than treating them as free.
func readPodResources(ctx context.Context, socket string) resourceSnapshot {
	result := resourceSnapshot{Allocations: map[string][]podRef{}, Allocatable: map[string]bool{}}
	if socket == "" {
		socket = podResourcesSocket
	}
	ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	var dialer net.Dialer
	conn, err := grpc.NewClient("passthrough:///kubelet-podresources",
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
			return dialer.DialContext(ctx, "unix", socket)
		}))
	if err != nil {
		return result
	}
	defer conn.Close()
	client := v1.NewPodResourcesListerClient(conn)
	listed, err := client.List(ctx, &v1.ListPodResourcesRequest{})
	if err != nil {
		return result
	}
	result.ListOK = true
	for _, pod := range listed.GetPodResources() {
		for _, container := range pod.GetContainers() {
			for _, device := range container.GetDevices() {
				if device.GetResourceName() != "nvidia.com/gpu" {
					continue
				}
				for _, uuid := range device.GetDeviceIds() {
					if uuid == "" {
						continue
					}
					result.Allocations[uuid] = append(result.Allocations[uuid], podRef{
						Namespace: pod.GetNamespace(), Name: pod.GetName(), Container: container.GetName(),
					})
				}
			}
		}
	}
	allocatable, err := client.GetAllocatableResources(ctx, &v1.AllocatableResourcesRequest{})
	if err != nil {
		return result
	}
	result.AllocOK = true
	for _, device := range allocatable.GetDevices() {
		if device.GetResourceName() != "nvidia.com/gpu" {
			continue
		}
		for _, uuid := range device.GetDeviceIds() {
			result.Allocatable[uuid] = true
		}
	}
	result.At = time.Now().UTC()
	return result
}
