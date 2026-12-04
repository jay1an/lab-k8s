package main

import (
	"context"
	"net"
	"path/filepath"
	"testing"
	"time"

	"google.golang.org/grpc"
	v1 "k8s.io/kubelet/pkg/apis/podresources/v1"
)

type fakeLister struct {
	v1.UnimplementedPodResourcesListerServer
	allocated bool
	fail      bool
}

func (f *fakeLister) List(context.Context, *v1.ListPodResourcesRequest) (*v1.ListPodResourcesResponse, error) {
	if f.fail {
		return nil, context.DeadlineExceeded
	}
	out := &v1.ListPodResourcesResponse{}
	if f.allocated {
		out.PodResources = []*v1.PodResources{{Name: "ws", Namespace: "coder-u-test",
			Containers: []*v1.ContainerResources{{Name: "dev", Devices: []*v1.ContainerDevices{{
				ResourceName: "nvidia.com/gpu", DeviceIds: []string{"GPU-a"}}}}}}}
	}
	return out, nil
}

func (f *fakeLister) GetAllocatableResources(context.Context, *v1.AllocatableResourcesRequest) (*v1.AllocatableResourcesResponse, error) {
	return &v1.AllocatableResourcesResponse{Devices: []*v1.ContainerDevices{{
		ResourceName: "nvidia.com/gpu", DeviceIds: []string{"GPU-a", "GPU-b"}}}}, nil
}

func TestReadPodResourcesSocketStates(t *testing.T) {
	path := filepath.Join(t.TempDir(), "kubelet.sock")
	listener, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	fake := &fakeLister{allocated: true}
	server := grpc.NewServer()
	v1.RegisterPodResourcesListerServer(server, fake)
	done := make(chan error, 1)
	go func() { done <- server.Serve(listener) }()
	defer func() { server.Stop(); <-done }()

	snap := readPodResources(context.Background(), path)
	if !snap.ListOK || !snap.AllocOK || len(snap.Allocations["GPU-a"]) != 1 || !snap.Allocatable["GPU-b"] {
		t.Fatalf("allocated snapshot: %+v", snap)
	}
	fake.allocated = false
	snap = readPodResources(context.Background(), path)
	if len(snap.Allocations) != 0 || !snap.Allocatable["GPU-a"] {
		t.Fatalf("release snapshot: %+v", snap)
	}
	fake.fail = true
	snap = readPodResources(context.Background(), path)
	if snap.ListOK || snap.AllocOK {
		t.Fatalf("read failure must not look valid: %+v", snap)
	}
	_ = time.Second
}
