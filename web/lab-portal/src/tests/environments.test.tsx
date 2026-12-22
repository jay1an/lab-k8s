import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import App from "../App";
import { clearPreviewMode } from "../api";

beforeEach(() => {
  clearPreviewMode();
  window.sessionStorage.clear();
});

describe("环境目录空状态与需求表单", () => {
  it("无发布目录时显示真实空状态和申请入口，不展示规划镜像", async () => {
    window.history.replaceState({}, "", "/lab/environments?mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "环境目录" })).toBeInTheDocument();
    expect(await screen.findByText("暂无已发布环境")).toBeInTheDocument();
    expect(await screen.findByText("环境目录暂不可用")).toBeInTheDocument();
    expect(screen.queryByText("cpu-dev")).not.toBeInTheDocument();
    expect(screen.queryByText("pytorch-gpu")).not.toBeInTheDocument();
  });

  it("需求提交待接入时保留表单输入", async () => {
    window.history.replaceState({}, "", "/lab/environments/request?mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "申请新环境或升级" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: "训练环境" } });
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: "pytorch 2.6" } });
    fireEvent.change(screen.getByLabelText(/参考基础环境/), { target: { value: "cpu-dev" } });
    fireEvent.click(screen.getByRole("button", { name: "提交需求" }));
    expect(await screen.findByText(/当前为演示模式，内容已保留，未提交/)).toBeInTheDocument();
    expect((screen.getByLabelText(/用途/) as HTMLInputElement).value).toBe("训练环境");
  });
});
