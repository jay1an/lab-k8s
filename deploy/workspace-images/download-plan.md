# Download plan (not executed this round)

Single downloader (W1) holds `target/image-download.lock`. Reuse cached artifacts
first, then a trusted mainland mirror carrying the exact version, then official
direct downloads. A proxy is the last fallback and its current address must be
provided explicitly; the former LAN proxy is not a current default.
Keep `curl --limit-rate 5000000`; no parallel 5 MB/s streams, no npm/pip install
scripts or OCI pulls outside this cap. Do not restart downloads already running.

| artifact | version | source | status |
| --- | --- | --- | --- |
| code-server | 4.145.2 | node cache (already present) | reuse, no download |
| @openai/codex | 0.170.0 | npm registry | pending |
| @anthropic-ai/claude-code | 2.1.327 | npm registry | pending |
| @deepseek-ai/dsh | 0.2.2-rc.1 | npm registry | pending |
| CUDA 12.8.1 base | cached base | node cache | reuse base only |
| CUDA devel + PyTorch wheel | not selected | official index | blocked on T4 compatibility |

Builds must be performed from an offline npm cache populated by this plan, not by
running `npm install` with network inside the Dockerfile builder.
