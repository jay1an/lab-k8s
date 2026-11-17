import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HomeCard } from "../components/HomeCard";
import { copy } from "../i18n/zh";
import observed from "../fixtures/r13-observed-state.json";
import type { Home } from "../api/types";

const member = observed.admin_users[0];
const admin = observed.admin_users[1];

function observedHome(user: typeof member): Home {
  return user.home as unknown as Home;
}

describe("Home 状态与额度区分", () => {
  it("额度存在但 Home NOT_CONFIGURED 时不说管理员未填容量", () => {
    render(<HomeCard home={observedHome(member)} limitBytes={member.limits.home_bytes} isAdmin />);
    expect(screen.getByText(/Home 额度已设置.*Home 尚未创建/)).toBeInTheDocument();
    expect(screen.queryByText(copy.home.noCapacity)).not.toBeInTheDocument();
    expect(screen.getByText("100 GiB")).toBeInTheDocument();
  });

  it("PROVISIONING 显示任务处理中，不冒充 READY/执行器在线", () => {
    render(<HomeCard home={observedHome(admin)} limitBytes={admin.limits.home_bytes} isAdmin />);
    expect(screen.getByText(copy.home.taskSubmitted)).toBeInTheDocument();
    expect(screen.getByText(copy.home.processingBody)).toBeInTheDocument();
    expect(screen.getByText(copy.home.enforceUnknown)).toBeInTheDocument();
    expect(screen.queryByText(copy.home.readyTitle)).not.toBeInTheDocument();
  });

  it("READY 与 FAILED 自动切换由同一卡片反映", () => {
    const { rerender } = render(
      <HomeCard home={{ ...observedHome(admin), status: "READY" }} limitBytes={admin.limits.home_bytes} isAdmin />,
    );
    expect(screen.getByText(copy.home.readyTitle)).toBeInTheDocument();
    rerender(
      <HomeCard
        home={{ ...observedHome(admin), status: "FAILED", last_error: { code: "failed", message: "synthetic" } }}
        limitBytes={admin.limits.home_bytes}
        isAdmin
      />,
    );
    expect(screen.getByText(copy.home.failed)).toBeInTheDocument();
    expect(screen.queryByText(copy.home.readyTitle)).not.toBeInTheDocument();
  });
});
