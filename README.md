# cfys · Cloudflare CDN IP 优选与测速工具

**Cloudflare CDN IP Benchmark & Selection (Python CLI)**

cfys 是一个 Python 3.11+ 命令行工具，用于对指定的 Cloudflare CDN IP 候选进行 TCP 延迟和下载带宽测试，按地区和综合评分筛选节点。适用于 CDN 网络质量评估、节点质量对比和结果列表维护。测速结果取决于运行地点、线路和测试时间，不保证全网最优。

cfys benchmarks specified Cloudflare CDN IP candidates by TCP latency and download throughput, ranks results by region and a weighted score, and optionally publishes the selected lists to authorized Cloudflare DNS, KV or GitHub destinations.

## 适用场景 / Use cases

- 比较同一测量环境下的多个 CDN 候选节点延迟和下载带宽。
- 使用地区筛选与可配置评分，维护适合自身网络的候选节点列表。
- 在有明确授权时，将筛选结果同步到自己的 Cloudflare DNS、KV 或 GitHub 仓库。

| 输入 / Input | 输出 / Output |
| --- | --- |
| 本地 `ips.txt` 或配置的远程 `IP:Port#Region` 数据源 | `full_ips.txt` 测速记录（延迟、带宽、综合评分） |
| CIDR 候选源、TOML 测试和地区筛选参数 | `best_ips.txt` 地区精选列表；高速节点可累计到输入文件 |
| 可选且明确配置的发布目标 | DNS、KV 或 GitHub 同步；不是运行测速必需步骤 |

这是本地测速与排序工具，不是 VPN、代理服务器或 AI 模型。请限定在自己有权测试和管理的目标范围内运行，避免未经授权的大规模探测或发布。

## 工作流程

```
拉取数据源 → TCP 延迟测试 → 下载速度测试 → 写入结果 → 推送
```

1. **数据源拉取** — 远程 URL + 本地文件合并去重
2. **TCP 延迟测试** — asyncio 并发 TCP 连接，发现未知地区，按地区保留延迟最低的候选
3. **下载速度测试** — curl 子进程请求 20 MiB 下载测试数据，标记高速节点
4. **结果输出** — `full_ips.txt`（完整）和 `best_ips.txt`（按地区精选）
5. **推送** — 可选，推送到 edgetunnel KV / Cloudflare DNS / GitHub

若本轮没有任何有效下载测速结果（有限且大于 0 Mbps），程序返回非零退出码，保留已有结果文件并跳过所有推送；仅部分节点测速失败时，仍沿用原有评分、筛选和输出规则。

## 安装

```bash
pip install -r requirements.txt
```

- Python 3.11+（依赖 `tomllib`）
- 系统 `curl`（速度测试依赖）

## 先离线体验 / Offline example

在仓库根目录使用 Python 3.11+ 运行以下纯本地示例，无需 `config.toml`、网络访问或 API Token。示例 IP 为文档专用保留地址，延迟与带宽数据均为合成测试值，不是实际测速结果。

```bash
python -c "from src.parser import parse_node; from src.score import compute_score_values; print(parse_node('192.0.2.1:443#HK')); print(compute_score_values([20.0, 10.0], [100.0, 50.0]))"
```

预期可看到 `Node(ip='192.0.2.1', port=443, region='HK')` 和评分 `[85.0, 30.0]`。此示例仅验证节点解析和评分逻辑，不运行真实测速、不写入结果、不修改任何远端资源。

## 使用

**运行范围提醒：** `python main.py` 会测试配置的候选节点，还会加载代码内置的 CIDR 源（优先使用本地 `ips-v4.txt`，缺失时尝试远程拉取），每个 /24 采样一个地址；目前无法仅通过 TOML 配置关闭这个内置源。随附的 CIDR 列表覆盖数千个网段，模板 TCP 并发为 500；降低并发只能减少同时进行的连接数，不能排除内置范围。只有确认对相关内置源及其他全部待测候选均有授权时才运行，否则使用上方无网络的离线示例。

```bash
# 首次使用：从模板复制配置，不覆盖已有配置
test -f config.toml || cp config.example.toml config.toml
# 编辑 config.toml 配置数据源和参数
python main.py
```

Windows PowerShell 下首次复制配置可使用：

```powershell
if (-not (Test-Path config.toml)) { Copy-Item config.example.toml config.toml }
```

### 仅测速，不发布 / Benchmark without publishing

实际执行 `python main.py` 会访问配置的数据源、CIDR 数据源和测速节点；它不是离线模式。仅测速时，在 `config.toml` 中确认 `[push] ENABLED`、`[dns] ENABLED` 和 `[github] ENABLED` 均为 `false`（模板默认关闭）。按需要调低并发，并在运行前核对包括内置 CIDR 源在内的全部测试范围；不要运行单独的推送脚本。只想了解算法时使用上面的离线示例。

## 配置

所有配置在 `config.toml` 中。该文件可能包含 API Token，不要提交到 Git；仅提交不含真实凭证的 [config.example.toml](config.example.toml)。

### 数据源

```toml
[app]
INPUT_FILE = "ips.txt"          # 本地节点文件

# 远程源（可追加多个）
[[ADDITIONAL_SOURCES]]
url = "https://example.com/nodes.txt"
enabled = true
```

节点格式：`IP:Port#Region`，例如 `1.2.3.4:443#US`

### TCP 测试 `[tcp]`

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `TIMEOUT` | 连接超时（秒） | `1.5` |
| `WORKERS` | 并发数 | `500` |
| `TOP_PER_REGION` | 每地区保留候选数 | `10` |

### 速度测试 `[speed]`

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `TIMEOUT` | 下载超时（秒） | `6.0` |
| `PROCESS_BUFFER` | 进程缓冲时间（秒） | `8.0` |
| `WORKERS` | 并发数 | `16` |
| `MIN_MBPS` | 高速标记阈值（Mbps） | `10.0` |

### 地区筛选 `[regions]`

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `LIST` | 地区代码列表 | `["HK","JP","KR","US","TW"]` |
| `MAX_PER_REGION` | 每地区最多保留数 | `5` |

### 综合评分 `[score]`

| 字段 | 说明 | 模板值 |
|---|---|---|
| `SPEED_WEIGHT` | 带宽权重，延迟权重为 1 减去该值 | `0.7` |
| `MIN_SCORE` | 精选列表与高速累积的最低评分 | `20.0` |

评分实现见 [src/score.py](src/score.py)；带宽按当批候选相对归一化，延迟按最小有效延迟比值计分。DNS 筛选可在 `[dns]` 中配置独立权重与阈值，未配置时沿用 `[score]`；已有文件评分优先使用。不再使用旧版 `PREFER_FAST` 参数，详见 [更新日志](CHANGELOG.md)。

### 输出 `[output]`

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `FULL_FILE` | 完整结果文件 | `full_ips.txt` |
| `BEST_FILE` | 精选结果文件 | `best_ips.txt` |
| `EXTRA_FILE` | 额外地址文件（追加到精选结果） | `add.txt` |

### 数据源拉取 `[fetch]`

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `MAX_RETRIES` | 最大重试次数 | `3` |
| `RETRY_DELAY` | 重试间隔（秒） | `3` |
| `TIMEOUT` | HTTP 响应超时（秒） | `10` |
| `CONNECT_TIMEOUT` | HTTP 连接超时（秒） | `5` |

### 推送到 edgetunnel `[push]`

将结果推送到 [edgetunnel](https://github.com/cmliu/edgetunnel) 的 KV 存储。

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `ENABLED` | 是否启用 | `false` |
| `ACCOUNT_ID` | CF Account ID | |
| `API_TOKEN` | CF API Token（需 KV:Edit 权限） | |
| `KV_NAMESPACE_ID` | KV 命名空间 ID | |
| `INPUT_FILE` | 推送源文件 | `best_ips.txt` |
| `EXTRA_ENABLED` | 合并额外地址文件 | `false`（模板为 `true`） |
| `EXTRA_FILE` | 额外地址文件路径 | `add.txt` |

也可单独运行：`python push_proxyip.py`

### 推送到 Cloudflare DNS `[dns]`

从测速结果中按端口、地区、可选 ping 检查与综合评分筛选，批量更新已授权的 Cloudflare DNS A 记录。

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `ENABLED` | 是否启用 | `false` |
| `ZONE_ID` | CF Zone ID | |
| `API_TOKEN` | CF API Token（需 DNS:Edit 权限） | |
| `RECORD_NAME` | DNS 记录名（如 `proxy.example.com`） | |
| `TTL` | TTL（秒） | `120` |
| `PROXIED` | 启用代理（橙色云朵） | `false` |
| `TARGET_COUNT` | A 记录数量上限 | `15`（模板为 `3`） |
| `BLOCKED_REGIONS` | 地区过滤列表 | `[]` |
| `REGIONS_WHITELIST` | 白名单模式 | `false` |
| `PING_CHECK` | 推送前 ping 检查 | `true` |

也可单独运行：`python push_dns.py`

### 推送到 GitHub `[github]`

将结果文件同步到 GitHub 仓库。

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `ENABLED` | 是否启用 | `false` |
| `REPO` | 仓库地址（HTTPS） | |
| `BRANCH` | 目标分支 | `main` |
| `TOKEN` | GitHub Token | |
| `PROXY` | 代理地址（http/https/socks5） | |
| `FALLBACK_NO_PROXY` | 代理失败时尝试直连 | `true` |

也可单独运行：`python push_github.py`

## 项目结构

```
├── main.py              # 入口，4 阶段流水线
├── push_proxyip.py      # 推送到 edgetunnel KV
├── push_dns.py          # 推送到 Cloudflare DNS
├── push_github.py       # 推送到 GitHub
├── config.example.toml  # 配置模板（无真实凭证）
├── config.toml          # 本地配置，不提交 Git
├── requirements.txt     # Python 依赖
├── src/
│   ├── config.py        # 配置加载（TOML → dataclass）
│   ├── models.py        # 数据结构（Node, TcpResult, SpeedResult）
│   ├── parser.py        # 节点行解析（IP:Port#Region）
│   ├── sources.py       # 远程/本地数据源拉取与去重
│   ├── tcp.py           # TCP 延迟测试 + 候选筛选
│   ├── speed.py         # curl 下载速度测试
│   ├── region.py        # 未知地区发现
│   ├── score.py         # 延迟与带宽综合评分
│   └── output.py        # 结果写入 + 统计摘要
├── full_ips.txt         # 完整测速结果（运行后生成）
├── best_ips.txt         # 精选节点（运行后生成）
└── add.txt              # 额外地址（可选，追加到精选结果）
```
