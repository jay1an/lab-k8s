import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "../App";

describe("校内试用指南", () => {
  it("普通成员可打开中文指南并看到登录/个人盘/创建/终端/停止步骤", async () => {
    window.history.replaceState(null, "", "/lab/guide?mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "校内试用指南" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "试用指南" })).toBeInTheDocument();
    expect(screen.getByText("1. 首次登录")).toBeInTheDocument();
    expect(screen.getByText("2. 等待个人盘就绪")).toBeInTheDocument();
    expect(screen.getByText("3. 创建 CPU 工作区")).toBeInTheDocument();
    expect(screen.getByText("4. 进入终端与 VS Code Web")).toBeInTheDocument();
    expect(screen.getByText("5. 停止与再次启动")).toBeInTheDocument();
    expect(screen.getByText(/不自行更改网络策略/)).toBeInTheDocument();
    expect(screen.getByText(/停止后个人文件保留/)).toBeInTheDocument();
  });
});
