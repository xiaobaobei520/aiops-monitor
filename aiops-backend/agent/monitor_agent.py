#!/usr/bin/env python3
"""
AIOps Smart Monitor - 跨平台采集 Agent
- 仅依赖 psutil + requests，轻量守护运行
- 能力：CPU/内存/磁盘分区水位/网络吞吐率/Top5 进程快照/指定日志最新 Error 行
- Token 自动注册 + 每 10 秒心跳上报
用法：
  export AGENT_SERVER_URL=http://<server>:8000
  export AGENT_TOKEN=<token>
  # 日志收集（可选）：每个文件可标注服务分类（路径:分类）
  export AGENT_LOG_FILES=/var/log/nginx/access.log:前端,/var/log/app/app.log:后端
  export AGENT_LOG_LEVEL=ERROR        # ERROR(默认)/WARN/INFO/ALL 级别阈值
  export AGENT_LOG_MAX_LINES=50       # 单次心跳最多上报行数
  python3 monitor_agent.py                # 前台运行
  python3 monitor_agent.py --daemon       # 守护运行（nohup 模式）
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import psutil
    import requests
except ImportError:
    print("缺少依赖，请执行: pip install psutil requests")
    sys.exit(1)

# ---------------- 配置（环境变量优先，支持配置文件） ----------------
SERVER_URL = os.getenv("AGENT_SERVER_URL", "http://127.0.0.1:8000")
TOKEN = os.getenv("AGENT_TOKEN", "")
HEARTBEAT_INTERVAL = int(os.getenv("AGENT_INTERVAL", "10"))
# 日志收集：多文件（逗号分隔）；兼容旧变量 AGENT_ERROR_LOG_FILE
# 支持"路径:分类"格式为每个文件标注服务分类，如：
#   AGENT_LOG_FILES=/var/log/nginx/access.log:前端,/var/log/app/app.log:后端
# 不带冒号的文件归入"未分类"
LOG_FILES_RAW = [
    p.strip() for p in
    os.getenv("AGENT_LOG_FILES", os.getenv("AGENT_ERROR_LOG_FILE", "")).split(",")
    if p.strip()
]
def _parse_log_files(raw_list):
    """解析 '路径:分类' → [(路径, 分类)]；无冒号归类为 未分类"""
    out = []
    for item in raw_list:
        if ":" in item:
            path, _, cat = item.rpartition(":")
            # 防止 Windows 盘符 C:\ 误切
            if len(path) == 1:
                out.append((item, "未分类"))
                continue
            out.append((path.strip(), cat.strip() or "未分类"))
        else:
            out.append((item, "未分类"))
    return out

LOG_FILES = _parse_log_files(LOG_FILES_RAW)
# 级别阈值：ERROR（默认，只收 ERROR）/ WARN（ERROR+WARN）/ INFO 或 ALL（全收）
LOG_LEVEL = os.getenv("AGENT_LOG_LEVEL", "ERROR")
LOG_MAX_LINES = int(os.getenv("AGENT_LOG_MAX_LINES", "50"))
STATE_FILE = Path(os.getenv("AGENT_STATE_FILE", str(Path.home() / ".aiops_agent_state.json")))

API_REGISTER = f"{SERVER_URL.rstrip('/')}/api/v1/agent/register"
API_HEARTBEAT = f"{SERVER_URL.rstrip('/')}/api/v1/agent/heartbeat"

LAST_NET_IO = {"ts": 0.0, "sent": 0, "recv": 0}


# ---------------- 状态持久化（保存注册返回的稳定 Token） ----------------
def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state: dict) -> None:
    try:
        STATE_FILE.write_text(json.dumps(state))
    except Exception:
        pass


# ---------------- 采集函数 ----------------
def collect_disks() -> list:
    disks = []
    seen = set()
    for part in psutil.disk_partitions(all=False):
        if "loop" in part.device or part.mountpoint in seen:
            continue
        seen.add(part.mountpoint)
        try:
            usage = psutil.disk_usage(part.mountpoint)
            total_gb = usage.total / (1024 ** 3)
            if total_gb < 0.5:  # 忽略微型挂载点
                continue
            disks.append({
                "mount": part.mountpoint,
                "total_gb": round(total_gb, 2),
                "used_gb": round(usage.used / (1024 ** 3), 2),
                "usage": round(usage.percent, 1),
            })
        except (PermissionError, OSError):
            continue
    return disks


def collect_net_rates() -> tuple:
    """基于两次采样差值计算网络吞吐 (KB/s)"""
    global LAST_NET_IO
    now = time.time()
    io = psutil.net_io_counters()
    if LAST_NET_IO["ts"] > 0 and now - LAST_NET_IO["ts"] > 1:
        dt = now - LAST_NET_IO["ts"]
        in_kbps = max((io.bytes_recv - LAST_NET_IO["recv"]) / dt / 1024, 0)
        out_kbps = max((io.bytes_sent - LAST_NET_IO["sent"]) / dt / 1024, 0)
    else:
        in_kbps, out_kbps = 0.0, 0.0
    LAST_NET_IO = {"ts": now, "sent": io.bytes_sent, "recv": io.bytes_recv}
    return round(in_kbps, 1), round(out_kbps, 1)


def collect_top_processes(top_n: int = 5) -> list:
    procs = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "cpu_percent", "memory_percent", "status"]):
        try:
            info = p.info
            if info["pid"] in (0,) or not info["name"]:
                continue
            procs.append({
                "pid": info["pid"],
                "name": info["name"][:120],
                "cmdline": " ".join(info["cmdline"] or [])[:300] or info["name"],
                "cpu_percent": round(info["cpu_percent"] or 0, 1),
                "mem_percent": round(info["memory_percent"] or 0, 1),
                "status": info["status"] or "running",
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    # 按 CPU 排序取 Top5；若 CPU 全为 0（首次采样），按内存排序
    key = "cpu_percent" if any(p["cpu_percent"] > 0 for p in procs) else "mem_percent"
    procs.sort(key=lambda p: p[key], reverse=True)
    return procs[:top_n]


def _detect_level(line: str) -> str:
    """按优先级识别日志行级别：ERROR > WARN > INFO"""
    upper = line.upper()
    if "[ERROR]" in upper or "ERROR" in upper or "EXCEPTION" in upper or " FATAL" in upper or "CRITICAL" in upper:
        return "ERROR"
    if "[WARN" in upper or "WARN" in upper or "WARNING" in upper:
        return "WARN"
    return "INFO"


def _parse_line_ts(line: str):
    """尝试从日志行前缀解析时间戳（如 2026-11-14 23:58:01），失败返回 None"""
    import re
    from datetime import datetime
    m = re.match(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)", line)
    if not m:
        return None
    text = m.group(1).replace("T", " ").replace(",", ".")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


# 增量读取位点：{file: {"offset": int, "inode": int}}，随 state 文件持久化
LOG_OFFSETS = {}

LEVEL_RANK = {"ERROR": 3, "WARN": 2, "INFO": 1}


def collect_logs(max_lines: int = 50) -> list:
    """增量收集日志：多文件、多级别（阈值过滤）、位点持久化、轮转检测

    级别阈值 AGENT_LOG_LEVEL=ERROR 时收集 ERROR；WARN 时收集 ERROR+WARN；INFO/ALL 收集全部。
    """
    import json as _json

    global LOG_OFFSETS
    if not LOG_FILES:
        return []
    # 恢复位点
    if not LOG_OFFSETS:
        LOG_OFFSETS = load_state().get("log_offsets", {})

    min_rank = LEVEL_RANK.get(LOG_LEVEL.upper(), 3)
    entries = []
    new_offsets = dict(LOG_OFFSETS)

    for path, category in LOG_FILES:
        if not path or not os.path.exists(path):
            continue
        try:
            st = os.stat(path)
            pos = LOG_OFFSETS.get(path, {})
            offset = pos.get("offset", 0)
            inode = pos.get("inode", st.st_ino)
            # 轮转/截断检测：inode 变化（新文件）或 offset 超过文件大小（truncate）
            if st.st_ino != inode or offset > st.st_size:
                offset = 0
            if offset == st.st_size:
                new_offsets[path] = {"offset": offset, "inode": st.st_ino}
                continue  # 无新内容
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(offset)
                read_bytes = 0
                for raw in f:
                    line = raw.rstrip("\r\n")
                    read_bytes += len(raw.encode("utf-8", "replace"))
                    if not line.strip():
                        continue
                    level = _detect_level(line)
                    if LEVEL_RANK.get(level, 1) < min_rank:
                        continue
                    ts = _parse_line_ts(line)
                    entries.append({
                        "file": path,
                        "category": category,
                        "level": level,
                        "ts": ts.isoformat() if ts else None,
                        "message": line[:2000],
                    })
                new_offsets[path] = {"offset": offset + read_bytes, "inode": st.st_ino}
        except Exception:
            continue

    LOG_OFFSETS = new_offsets
    state = load_state()
    state["log_offsets"] = new_offsets
    save_state(state)

    # 按时间排序，最多上报 max_lines 条（超出部分下次心跳继续）
    entries.sort(key=lambda e: e["ts"] or "", reverse=False)
    return entries[-max_lines:]


def _os_info() -> str:
    if hasattr(os, "uname"):
        return f"{os.uname().sysname} {os.uname().release} {os.uname().machine}"
    import platform
    return f"{platform.system()} {platform.release()}"


def collect_payload(token: str) -> dict:
    cpu_percent = psutil.cpu_percent(interval=1)
    mem = psutil.virtual_memory()
    in_kbps, out_kbps = collect_net_rates()
    try:
        load1 = psutil.getloadavg()[0]
    except (AttributeError, OSError):
        load1 = 0.0
    return {
        "token": token,
        "hostname": os.uname().nodename if hasattr(os, "uname") else os.getenv("COMPUTERNAME", "unknown"),
        "ip": detect_local_ip(),
        "os_info": _os_info(),
        "cpu_cores": psutil.cpu_count(logical=True) or 0,
        "total_mem_mb": round(mem.total / (1024 ** 2), 1),
        "cpu_usage": round(cpu_percent, 1),
        "mem_usage": round(mem.percent, 1),
        "net_in_kbps": in_kbps,
        "net_out_kbps": out_kbps,
        "load1": round(load1, 2),
        "disks": collect_disks(),
        "top_processes": collect_top_processes(),
    }
    # 结构化日志 + 兼容的 error_logs 拼接（ERROR 级，供 AI RCA 上下文）
    entries = collect_logs()
    payload["logs"] = entries
    payload["error_logs"] = "\n".join(
        e["message"] for e in entries if e["level"] == "ERROR"
    )[-4000:]
    return payload


def detect_local_ip() -> str:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------- 注册与心跳 ----------------
def register() -> str:
    """携带 Token 注册，返回服务端分配的稳定 Agent Token"""
    state = load_state()
    token = state.get("agent_token") or TOKEN
    payload = {
        "token": token,
        "hostname": os.uname().nodename if hasattr(os, "uname") else os.getenv("COMPUTERNAME", "unknown"),
        "ip": detect_local_ip(),
        "os_info": f"{os.uname().sysname} {os.uname().release}" if hasattr(os, "uname") else os.name,
        "cpu_cores": psutil.cpu_count(logical=True) or 0,
        "total_mem_mb": round(psutil.virtual_memory().total / (1024 ** 2), 1),
    }
    r = requests.post(API_REGISTER, json=payload, timeout=10)
    r.raise_for_status()
    data = r.json()
    if data.get("agent_token") and data["agent_token"] != token:
        state["agent_token"] = data["agent_token"]
        save_state(state)
        token = data["agent_token"]
    print(f"[{now_str()}] 注册成功 server_id={data['server_id']} created={data.get('created')}")
    return token


def heartbeat(token: str) -> None:
    payload = collect_payload(token)
    r = requests.post(API_HEARTBEAT, json=payload, timeout=10)
    r.raise_for_status()
    data = r.json()
    if data.get("pending_heal_command"):
        # 预留：Agent 侧自愈命令执行通道（当前自愈由后端 SSH/本地执行）
        print(f"[{now_str()}] 收到待执行自愈命令: {data['pending_heal_command']}")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def main() -> None:
    global SERVER_URL, TOKEN
    parser = argparse.ArgumentParser(description="AIOps Smart Monitor Agent")
    parser.add_argument("--server", default=SERVER_URL, help="后端地址")
    parser.add_argument("--token", default=TOKEN, help="注册 Token")
    parser.add_argument("--daemon", action="store_true", help="守护进程模式（双 fork）")
    parser.add_argument("--interval", type=int, default=HEARTBEAT_INTERVAL, help="心跳间隔秒数")
    args = parser.parse_args()
    SERVER_URL = args.server.rstrip("/")
    TOKEN = args.token

    if args.daemon and os.name != "nt":
        # 双 fork 守护进程化
        import signal
        if os.fork():
            sys.exit(0)
        os.setsid()
        if os.fork():
            sys.exit(0)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        sys.stdout = open("/var/log/aiops-agent.log", "a", buffering=1)
        sys.stderr = sys.stdout

    if not TOKEN and not load_state().get("agent_token"):
        print("错误: 未配置 AGENT_TOKEN（环境变量或 --token）")
        sys.exit(1)

    print(f"[{now_str()}] AIOps Agent 启动 -> {SERVER_URL} (间隔 {args.interval}s)")
    token = TOKEN or load_state().get("agent_token")

    # 注册（带重试）
    for attempt in range(5):
        try:
            token = register()
            break
        except Exception as e:
            print(f"[{now_str()}] 注册失败({attempt + 1}/5): {e}")
            time.sleep(5)
    else:
        sys.exit(1)

    while True:
        try:
            heartbeat(token)
        except requests.exceptions.ConnectionError:
            print(f"[{now_str()}] 后端不可达，稍后重试")
        except Exception as e:
            print(f"[{now_str()}] 心跳异常: {e}")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
