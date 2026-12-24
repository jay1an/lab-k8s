"""Exercise a real ipykernel in the temporary QA workspace."""
from jupyter_client import KernelManager

manager = KernelManager(kernel_name="python3")
manager.start_kernel()
try:
    client = manager.blocking_client()
    client.start_channels()
    try:
        client.wait_for_ready(timeout=20)
        for command in ("!workspace-status", "!workspace-stauts"):
            request = client.execute(command, allow_stdin=False, store_history=False)
            output = []
            while True:
                message = client.get_iopub_msg(timeout=12)
                if message["parent_header"].get("msg_id") != request:
                    continue
                body = message["content"]
                kind = message["msg_type"]
                if kind == "error":
                    raise RuntimeError(body.get("ename", "cell error"))
                if kind == "stream":
                    output.append(body["text"])
                if kind == "status" and body["execution_state"] == "idle":
                    break
            text = "".join(output)
            assert text.count("工作区资源监控") == 1
            assert not any(word in text for word in ("Traceback", "not found", "\x1b", "q 退出"))
            assert all(word in text for word in ("CPU", "内存", "个人盘", "GPU", "进程"))
    finally:
        client.stop_channels()
finally:
    manager.shutdown_kernel(now=True)
