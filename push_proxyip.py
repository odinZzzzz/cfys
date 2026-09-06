"""推送优选 IP 到 edgetunnel 的 KV 存储 (ADD.txt)

原样读取结果文件，通过 CF KV API 更新。
推送前过滤：仅保留 `IP:Port#Region` 格式行并去掉评分尾注
（KV 消费者只认纯格式，best_ips.txt 里的 `[延迟|速度|评分]` 尾注与
add.txt 的域名行不会写入 KV）。
"""

import re
from pathlib import Path

import requests

from src.config import load_config

# 仅匹配 IP:Port#Region 行（严格 IPv4:端口#地区），如 1.2.3.4:443#HK
_IP_LINE_RE = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d):\d{1,5}#[A-Za-z0-9_-]+"
)


def read_file(filepath: Path) -> str:
    """原样读取文件内容（跳过空行和注释）

    Raises:
        FileNotFoundError: 文件不存在时抛出
    """
    if not filepath.exists():
        raise FileNotFoundError(f"未找到文件 {filepath}")

    lines = []
    with filepath.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
    return "\n".join(lines)


def read_file_safe(filepath: Path) -> str:
    """安全读取文件内容（文件不存在时返回空字符串）"""
    if not filepath.exists():
        return ""

    lines = []
    with filepath.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
    return "\n".join(lines)


def push_to_kv(account_id: str, api_token: str, namespace_id: str, content: str) -> bool:
    """调用 CF KV API 写入 ADD.txt"""
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/storage/kv/namespaces/{namespace_id}/values/ADD.txt"
    )
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "text/plain",
    }
    resp = requests.put(url, data=content.encode("utf-8"), headers=headers, timeout=30)
    if resp.status_code == 200 and resp.json().get("success"):
        return True

    print(f"KV 写入失败 (HTTP {resp.status_code}):")
    print(resp.text)
    return False


def run(cfg=None) -> int:
    """供 main.py 调用的入口"""
    if cfg is None:
        cfg = load_config()

    push = cfg.push
    if not push.enabled:
        print("推送未启用，跳过")
        return 0

    if not all([push.account_id, push.api_token, push.kv_namespace_id]):
        print("错误：请在 config.toml [push] 中填写 account_id、api_token、kv_namespace_id")
        return 1

    try:
        content = read_file(push.input_file)
    except FileNotFoundError as e:
        print(f"错误：{e}")
        return 1
    if not content:
        print("文件为空，跳过推送")
        return 0

    # 合并额外地址文件
    if push.extra_enabled:
        extra_content = read_file_safe(push.extra_file)
        if extra_content:
            content = content + "\n" + extra_content
            print(f"[推送] 已合并额外地址文件 {push.extra_file}")
        else:
            print(f"[推送] 额外地址文件 {push.extra_file} 不存在或为空，跳过合并")

    lines = []
    for line in content.splitlines():
        token = line.strip().split(None, 1)[0] if line.strip() else ""
        # 仅保留 IP:Port#Region 纯格式行（去掉评分尾注，跳过域名行）
        if _IP_LINE_RE.match(token):
            lines.append(token)
    print(f"\n[推送] 共 {len(lines)} 行 → KV (ADD.txt) ...")
    if push_to_kv(push.account_id, push.api_token, push.kv_namespace_id, "\n".join(lines)):
        print("[推送] 成功 ✓")
        return 0
    else:
        print("[推送] 失败")
        return 1


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
