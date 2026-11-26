import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HomeCard } from "../components/HomeCard";
import pending from "../fixtures/r21/home-longhorn-pending.json";
import ready from "../fixtures/r21/home-longhorn-ready.json";
import type { Home } from "../api/types";

describe("Longhorn Home DTO", () => {
  it("区分已批准目标与实际生效，未知用量不画 0", () => {
    render(<HomeCard home={pending as unknown as Home} limitBytes={pending.quota.hard_limit_bytes} isAdmin />);
    expect(screen.getByText("已批准目标")).toBeInTheDocument();
    expect(screen.getByText("1 GiB")).toBeInTheDocument();
    expect(screen.getAllByText("未知").length).toBeGreaterThan(0);
  });

  it("READY 且用量未知时不显示 0 B", () => {
    render(<HomeCard home={ready as unknown as Home} limitBytes={ready.quota.hard_limit_bytes} />);
    expect(screen.queryByText("0 B")).not.toBeInTheDocument();
  });
});
