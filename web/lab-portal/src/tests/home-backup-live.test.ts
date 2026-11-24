import { afterEach, describe, expect, it, vi } from "vitest";
import { LiveApi } from "../api/client";

const active = { backup_id: "uuid-1", owner_id: "u", status: "PENDING", trigger: "manual", generation: "gen-1", consistency_mode: "snapshot", source_snapshot_at: null, completed_at: null, files: 0, bytes: 0, error_code: "", error_message: "", created_at: "2026-11-24T00:00:00Z", updated_at: "2026-11-24T00:00:00Z" };
afterEach(() => vi.unstubAllGlobals());

describe("LiveApi Home backup producer DTO", () => {
  it("原样读取 items/active/latest 与 backup_id", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: [active], active, latest: active }), { status: 200, headers: { "Content-Type": "application/json" } })));
    const api = new LiveApi("http://portal.test/api/v2/lab/platform");
    const status = await api.getMyHomeBackupStatus!();
    expect(status.active?.backup_id).toBe("uuid-1");
    expect(status.active?.status).toBe("PENDING");
    expect(status.latest?.backup_id).toBe("uuid-1");
    expect(status.items).toHaveLength(1);
  });

  it("settings target_configured/target_state 原样消费", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ enabled: false, frequency: "manual", target_configured: false, target_state: "UNAVAILABLE", last_success_at: null, active: null, latest: null }), { status: 200, headers: { "Content-Type": "application/json" } })));
    const api = new LiveApi("http://portal.test/api/v2/lab/platform");
    const settings = await api.getMyHomeBackupSettings!();
    expect(settings.target_state).toBe("UNAVAILABLE");
    expect(settings.target_configured).toBe(false);
  });
});
