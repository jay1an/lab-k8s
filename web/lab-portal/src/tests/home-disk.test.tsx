import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HomeCard } from "../components/HomeCard";
import ready from "../fixtures/r21/home-longhorn-ready.json";
import type { Home } from "../api/types";

function homeWithDisk(disk_usage: Record<string, unknown>): Home {
  return { ...(ready as unknown as Home), disk_usage } as unknown as Home;
}

describe("个人磁盘用量", () => {
  it("fresh 显示采集时间与真实已用/可用，不显示重复上限", () => {
    render(<HomeCard home={homeWithDisk({ status: "fresh", total_bytes: 1024 ** 3, used_bytes: 16 * 1024 ** 2, available_bytes: 1008 * 1024 ** 2, observed_at: "2026-11-26T01:00:00Z", source: "coder_agent" })} limitBytes={1024 ** 3} />);
    expect(screen.getByText(/用量采样于/)).toBeInTheDocument();
    expect(screen.queryByText("设定上限")).not.toBeInTheDocument();
    expect(screen.getByLabelText("个人磁盘已用")).toBeInTheDocument();
  });

  it("stale 标注上次采集与已过期，unavailable 显示暂未采集且不填 0", () => {
    const { rerender } = render(<HomeCard home={homeWithDisk({ status: "stale", total_bytes: 1024 ** 3, used_bytes: 1, available_bytes: 1024 ** 3 - 1, observed_at: "2026-11-26T01:00:00Z" })} limitBytes={1024 ** 3} />);
    expect(screen.getByText(/已过期/)).toBeInTheDocument();
    rerender(<HomeCard home={homeWithDisk({ status: "unavailable", total_bytes: null, used_bytes: null, available_bytes: null, observed_at: null })} limitBytes={1024 ** 3} />);
    expect(screen.getByText(/暂时无法获取磁盘用量/)).toBeInTheDocument();
    expect(screen.queryByText(/0 B/)).not.toBeInTheDocument();
  });
});
