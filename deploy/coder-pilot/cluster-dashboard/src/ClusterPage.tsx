import { RefreshCwIcon, ServerIcon } from "lucide-react";
import { useQuery } from "react-query";
import { Alert } from "#/components/Alert/Alert";
import { Button } from "#/components/Button/Button";
import { Loader } from "#/components/Loader/Loader";
import { pageTitle } from "#/utils/page";

type Node = {
	name: string;
	role: string;
	ready: "True" | "False" | "Unknown";
	cordoned: boolean;
	cpuCapacityMillis: number;
	cpuAllocatableMillis: number;
	ramCapacityBytes: number;
	ramAllocatableBytes: number;
	gpuModel?: string;
	gpuCount: number;
	gpuAllocatable: number;
	usage?: { observedAt: string; cpuMillis: number; ramBytes: number };
	allocated?: {
		cpuMillis: number;
		ramBytes: number;
		scratchBytes: number;
		gpus: number;
	};
	scratchAllocatableBytes?: number;
	telemetry?: {
		observedAt: string;
		disks?: {
			role: string;
			medium: string;
			capacityBytes: number;
			usedBytes: number;
			availableBytes: number;
		}[];
		gpus?: {
			index: number;
			model: string;
			utilization?: number;
			memoryUsedMiB: number;
			memoryTotalMiB: number;
			allocation: string;
		}[];
	};
};

type ClusterSnapshot = { observedAt: string; nodes: Node[] };

const clusterQueryKey = ["lab-cluster-snapshot"];
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const roles: Record<string, string> = {
	Compute: "Compute node",
	"Control plane": "Control plane",
	Other: "Other node",
};
const states = { True: "Ready", False: "Not ready", Unknown: "Unknown" };

async function getClusterSnapshot(): Promise<ClusterSnapshot> {
	const response = await fetch("/api/v2/lab/cluster", {
		cache: "no-store",
		credentials: "same-origin",
		redirect: "error",
	});
	if (!response.ok) {
		throw new Error("Could not load cluster status");
	}
	return response.json();
}

function formatTime(value: string): string {
	return new Date(value).toLocaleTimeString("en-US");
}

function Resource({
	label,
	used,
	capacity,
	allocatable,
	allocated,
	unit,
}: {
	label: string;
	used?: number;
	capacity: number;
	allocatable: number;
	allocated?: number;
	unit: string;
}) {
	const percent =
		used !== undefined && capacity > 0
			? Math.min(100, (100 * used) / capacity)
			: 0;
	return (
		<div className="flex flex-col gap-2">
			<div className="flex flex-wrap justify-between gap-x-3 gap-y-1">
				<span className="text-sm font-medium text-content-secondary">
					{label}
				</span>
				<span className="text-sm tabular-nums">
					{used === undefined
						? "No usage sample"
						: `${number.format(used)} / ${number.format(capacity)} ${unit}`}
				</span>
			</div>
			<div
				aria-hidden="true"
				className="h-1.5 overflow-hidden rounded-full bg-surface-secondary"
			>
				<div
					className="h-full rounded-full bg-content-link"
					style={{ width: `${percent}%` }}
				/>
			</div>
			<div className="text-xs text-content-secondary">
				Capacity {number.format(capacity)} {unit} · Allocatable{" "}
				{number.format(allocatable)} {unit}
			</div>
			<div className="text-xs text-content-secondary">
				{allocated === undefined
					? "Allocation unavailable"
					: `Requested ${number.format(allocated)} ${unit} · ${number.format(Math.max(0, allocatable - allocated))} ${unit} remaining by requests`}
			</div>
		</div>
	);
}

export default function ClusterPage() {
	const snapshot = useQuery({
		queryKey: clusterQueryKey,
		queryFn: getClusterSnapshot,
		refetchInterval: 30_000,
		retry: false,
	});
	const nodes = snapshot.isError ? undefined : snapshot.data?.nodes;

	return (
		<section
			aria-labelledby="lab-cluster-heading"
			className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-8"
		>
			<title>{pageTitle("Cluster")}</title>
			<div className="flex flex-wrap items-start justify-between gap-4">
				<div className="flex flex-col gap-2">
					<h1
						id="lab-cluster-heading"
						className="m-0 text-3xl font-semibold tracking-tight"
					>
						Cluster
					</h1>
					{nodes && snapshot.data && (
						<p className="m-0 text-sm text-content-secondary">
							{nodes.filter((node) => node.ready === "True").length} /{" "}
							{nodes.length} nodes ready · Updated at{" "}
							{formatTime(snapshot.data.observedAt)}
						</p>
					)}
				</div>
				<Button
					variant="outline"
					disabled={snapshot.isFetching}
					onClick={() => void snapshot.refetch()}
				>
					<RefreshCwIcon className="size-4" />
					Refresh
				</Button>
			</div>
			{snapshot.isLoading && <Loader />}
			{snapshot.isError && (
				<Alert severity="error">
					Could not load cluster status. Try refreshing.
				</Alert>
			)}
			{nodes?.length === 0 && (
				<p className="text-content-secondary">No nodes have been reported.</p>
			)}
			{nodes && nodes.length > 0 && (
				<ul className="m-0 grid list-none grid-cols-1 gap-4 p-0 md:grid-cols-2">
					{nodes.map((node) => (
						<li
							key={node.name}
							className="flex min-w-0 flex-col gap-5 rounded-lg border border-solid border-border bg-surface-primary p-5"
						>
							<div className="flex items-start gap-3">
								<ServerIcon
									aria-hidden="true"
									className="mt-0.5 size-5 shrink-0 text-content-secondary"
								/>
								<div className="min-w-0">
									<h2 className="m-0 break-words text-lg font-semibold">
										{node.name}
									</h2>
									<p className="mb-0 mt-1 text-sm text-content-secondary">
										{roles[node.role] ?? node.role} · {states[node.ready]}
										{node.cordoned && " · Scheduling disabled"}
									</p>
								</div>
							</div>
							<Resource
								label="CPU"
								used={node.usage && node.usage.cpuMillis / 1000}
								capacity={node.cpuCapacityMillis / 1000}
								allocatable={node.cpuAllocatableMillis / 1000}
								allocated={node.allocated && node.allocated.cpuMillis / 1000}
								unit="cores"
							/>
							<Resource
								label="Memory"
								used={node.usage && node.usage.ramBytes / 2 ** 30}
								capacity={node.ramCapacityBytes / 2 ** 30}
								allocatable={node.ramAllocatableBytes / 2 ** 30}
								allocated={node.allocated && node.allocated.ramBytes / 2 ** 30}
								unit="GiB"
							/>
							<div className="flex flex-wrap justify-between gap-2 border-0 border-t border-solid border-border pt-3 text-sm">
								<span className="font-medium text-content-secondary">
									Registered GPUs
								</span>
								<span>
									{node.gpuCount
										? `${node.gpuCount} · ${node.gpuModel || "Model unavailable"}${node.allocated ? ` · ${node.allocated.gpus} requested` : ""}`
										: "0"}
								</span>
							</div>
							{node.gpuCount > 0 && (
								<div className="flex flex-col gap-2 text-sm">
									{node.allocated && (
										<span className="text-content-secondary">
											{Math.max(0, node.gpuAllocatable - node.allocated.gpus)}{" "}
											GPUs remaining by requests
										</span>
									)}
									{node.telemetry?.gpus?.map((gpu) => (
										<div
											key={gpu.index}
											className="rounded-md border border-solid border-border p-2"
										>
											<div className="flex flex-wrap justify-between gap-2">
												<span>
													GPU {gpu.index} · {gpu.model}
												</span>
												<span>{gpu.allocation}</span>
											</div>
											<div className="text-xs text-content-secondary">
												{gpu.utilization === undefined
													? "Utilization unavailable"
													: `${gpu.utilization}% utilization`}
												{" · "}
												{number.format(gpu.memoryUsedMiB / 1024)} /{" "}
												{number.format(gpu.memoryTotalMiB / 1024)} GiB VRAM
											</div>
										</div>
									))}
									{!node.telemetry?.gpus?.length && (
										<span className="text-content-secondary">
											Per-GPU telemetry unavailable
										</span>
									)}
								</div>
							)}
							<div className="flex flex-col gap-2 border-0 border-t border-solid border-border pt-3 text-sm">
								<span className="font-medium">Storage</span>
								{node.telemetry?.disks?.map((disk) => (
									<div
										key={disk.role}
										className="flex flex-wrap justify-between gap-2"
									>
										<span>
											{disk.role} · {disk.medium}
										</span>
										<span>
											{number.format(disk.usedBytes / 2 ** 30)} /{" "}
											{number.format(disk.capacityBytes / 2 ** 30)} GiB used ·{" "}
											{number.format(disk.availableBytes / 2 ** 30)} GiB
											available
										</span>
									</div>
								))}
								{!node.telemetry?.disks?.length && (
									<span className="text-content-secondary">
										Disk usage unavailable
									</span>
								)}
								{node.scratchAllocatableBytes !== undefined && (
									<div className="text-xs text-content-secondary">
										Ephemeral storage:{" "}
										{node.allocated
											? `${number.format(node.allocated.scratchBytes / 2 ** 30)} GiB requested · `
											: ""}
										{number.format(node.scratchAllocatableBytes / 2 ** 30)} GiB
										allocatable
									</div>
								)}
							</div>
							{node.gpuAllocatable !== node.gpuCount && (
								<span className="text-xs text-content-secondary">
									GPU Allocatable {node.gpuAllocatable}
								</span>
							)}
							{node.usage && (
								<time
									dateTime={node.usage.observedAt}
									className="text-xs text-content-secondary"
								>
									Usage sampled at {formatTime(node.usage.observedAt)}
								</time>
							)}
						</li>
					))}
				</ul>
			)}
		</section>
	);
}
