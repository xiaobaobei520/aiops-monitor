"""
AI 根因分析 (RCA) 服务
- 已配置 LLM_API_KEY：通过 OpenAI SDK 兼容接口（DeepSeek/OpenAI 等）异步生成结构化诊断
- 未配置 Key：内置高质量智能规则诊断 Fallback 仿真器，保证演示 100% 可用
"""
import asyncio
import json
import re
from typing import List, Optional

from .. import config


# ================================================================
# 智能规则诊断 Fallback 仿真器
# ================================================================
_SIM_DIAGNOSIS_DB = {
    "cpu_usage": [
        {
            "keywords": ["java", "jvm"],
            "root_cause": "JVM 进程疑似发生 GC 频繁或 Full GC 风暴，导致 CPU 持续飙高（Top 进程中 java 进程占用显著）",
            "suggestions": [
                "jstat -gcutil <pid> 1000 10 观察 GC 频率与老年代占用",
                "jstack <pid> > /tmp/jstack.log 抓取线程栈分析热点线程",
                "检查堆内存配置 -Xmx 是否与容器/物理内存匹配，必要时调整 GC 策略为 G1",
            ],
        },
        {
            "keywords": ["python", "uvicorn", "gunicorn"],
            "root_cause": "Python 服务疑似存在计算密集型任务或死循环，工作进程 CPU 占用异常",
            "suggestions": [
                "py-spy dump --pid <pid> 采集当前调用栈定位热点函数",
                "排查是否有大量同步阻塞或未限流的定时任务",
                "必要时扩容实例数并开启限流熔断保护",
            ],
        },
        {
            "keywords": ["mysqld", "mysql"],
            "root_cause": "MySQL 数据库进程 CPU 消耗异常，疑似慢查询/大事务或连接数突增",
            "suggestions": [
                "执行 SHOW FULL PROCESSLIST 查看活跃连接与执行中的语句",
                "SELECT * FROM information_schema.processlist WHERE time > 60 排查长事务",
                "开启慢查询日志并使用 EXPLAIN 分析 TOP SQL 执行计划",
            ],
        },
    ],
    "mem_usage": [
        {
            "keywords": ["java"],
            "root_cause": "JVM 堆外/堆内存疑似泄漏，java 进程 RSS 持续增长挤压系统可用内存",
            "suggestions": [
                "jmap -histo:live <pid> | head -30 查看对象直方图定位泄漏类",
                "检查 NIO DirectBuffer / Metaspace 是否配置过大",
                "规划滚动重启窗口并限制容器内存上限，配置 OOM 保护",
            ],
        },
        {
            "keywords": ["redis"],
            "root_cause": "Redis 实例内存水位告急，疑似大 Key 或未设置过期策略导致内存持续上涨",
            "suggestions": [
                "redis-cli --bigkeys 扫描大 Key 并评估拆分",
                "执行 info memory 观察 mem_fragmentation_ratio 碎片率",
                "为缓存 Key 统一增加 TTL，必要时启用 maxmemory-policy allkeys-lru",
            ],
        },
    ],
    "disk_usage": [
        {
            "keywords": ["log", "日志"],
            "root_cause": "应用日志目录膨胀（滚动策略失效或 DEBUG 级别日志失控），导致磁盘分区使用率超阈值",
            "suggestions": [
                "du -sh /var/log/* | sort -rh | head -10 定位最大日志目录",
                "清理滚动过期日志：find /var/log/app -name '*.log.*' -mtime +7 -delete",
                "检查 logback/log4j2 滚动配置并降低日志级别为 INFO/WARN",
            ],
        },
        {
            "keywords": ["docker", "containerd"],
            "root_cause": "容器运行时镜像/日志占用异常增长，疑似悬空镜像与容器 stdout 日志未清理",
            "suggestions": [
                "docker system df 查看磁盘占用分布",
                "docker image prune -a --filter 'until=72h' 清理过期镜像",
                "配置容器日志轮转 max-size/max-file 限制单容器日志体积",
            ],
        },
    ],
}

_DEFAULT_DIAG = {
    "cpu_usage": {
        "root_cause": "系统 CPU 持续超阈值，Top 进程快照显示主要消耗方为业务进程，疑似流量突增或异常任务堆积",
        "suggestions": [
            "top -H 观察线程级热点，确认是否存在单线程打满",
            "结合近期发布记录排查是否为变更引入，必要时回滚",
            "确认容量水位，考虑横向扩容分担流量",
        ],
    },
    "mem_usage": {
        "root_cause": "内存水位持续超阈值，疑似进程内存泄漏或缓存膨胀，存在触发 OOM Killer 风险",
        "suggestions": [
            "ps aux --sort=-rss | head 观察内存 TOP 进程增长趋势",
            "使用 free -h 与 /proc/meminfo 区分页缓存与进程 RSS 占用",
            "为关键进程配置内存上限与 OOM 告警，规划扩容或重启",
        ],
    },
    "disk_usage": {
        "root_cause": "磁盘分区使用率超阈值，常见原因为日志/数据文件膨胀或临时文件未清理",
        "suggestions": [
            "df -h 与 du -sh /* 逐级定位大文件目录",
            "清理过期日志与大文件，检查是否有持续写入的临时文件",
            "评估分区扩容或数据归档策略",
        ],
    },
}


def _simulate_diagnosis(
    metric: str,
    top_processes: Optional[List[dict]],
    error_logs: str,
) -> dict:
    procs_text = json.dumps(top_processes or [], ensure_ascii=False).lower()
    logs_text = (error_logs or "").lower()
    candidates = _SIM_DIAGNOSIS_DB.get(metric, [])
    best: Optional[dict] = None
    best_score = 0
    for cand in candidates:
        score = sum(2 for kw in cand["keywords"] if kw in procs_text)
        score += sum(1 for kw in cand["keywords"] if kw in logs_text)
        if score > best_score:
            best, best_score = cand, score
    if best is None:
        best = _DEFAULT_DIAG.get(metric, _DEFAULT_DIAG["cpu_usage"])

    root_cause = best["root_cause"]
    suggestions = list(best["suggestions"])
    if logs_text and ("error" in logs_text or "exception" in logs_text):
        first_err = (error_logs or "").strip().splitlines()[0][:120]
        root_cause += f"；同时捕获到近期异常日志线索：{first_err}"
        suggestions.insert(1, "结合上述异常日志时间点交叉核对应用变更与依赖服务状态")
    confidence = 82 + (best_score * 3)
    confidence = min(confidence, 94)
    return {
        "root_cause": root_cause,
        "confidence": confidence,
        "suggestions": suggestions,
        "source": "simulator",
    }


# ================================================================
# LLM 真实调用（OpenAI SDK 兼容格式）
# ================================================================
_SYSTEM_PROMPT = (
    "你是一名资深 SRE 专家。根据服务器监控告警上下文（指标、Top 进程快照、错误日志片段）"
    "进行根因分析。只输出 JSON：{\"root_cause\": \"中文根因推测(不超过120字)\", "
    "\"confidence\": 0-100整数, \"suggestions\": [\"排查命令或修复建议1\", \"建议2\", \"建议3\"]}"
)


def _extract_json(text: str) -> Optional[dict]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        if "root_cause" in data:
            data.setdefault("confidence", 85)
            data.setdefault("suggestions", [])
            data["source"] = "llm"
            return data
    except (json.JSONDecodeError, ValueError):
        pass
    return None


async def _llm_diagnosis(metric: str, current: float, threshold: float,
                         top_processes: Optional[List[dict]], error_logs: str) -> dict:
    from openai import AsyncOpenAI  # 延迟导入，未安装时走 Fallback

    client = AsyncOpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL)
    user_content = json.dumps({
        "alert_metric": metric,
        "current_value": round(current, 2),
        "threshold": threshold,
        "top_processes": top_processes or [],
        "recent_error_logs": (error_logs or "")[:2000],
    }, ensure_ascii=False)
    resp = await client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        temperature=0.3,
        max_tokens=600,
    )
    data = _extract_json(resp.choices[0].message.content or "")
    if data is None:
        raise ValueError("LLM 返回内容无法解析为结构化诊断")
    return data


# ================================================================
# 对外统一入口：有 Key 走 LLM，失败/无 Key 走仿真 Fallback
# ================================================================
async def diagnose(
    metric: str,
    current_value: float,
    threshold: float,
    top_processes: Optional[List[dict]] = None,
    error_logs: str = "",
) -> dict:
    if config.LLM_API_KEY:
        try:
            return await asyncio.wait_for(
                _llm_diagnosis(metric, current_value, threshold, top_processes, error_logs),
                timeout=25,
            )
        except Exception as e:  # LLM 异常时降级
            sim = _simulate_diagnosis(metric, top_processes, error_logs)
            sim["root_cause"] = f"[LLM 调用降级: {type(e).__name__}] " + sim["root_cause"]
            return sim
    return _simulate_diagnosis(metric, top_processes, error_logs)
