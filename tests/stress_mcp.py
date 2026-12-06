"""py-tdx-mcp 本地 MCP 服务压力测试（手动脚本，不参与 pytest 收集）。

用法（服务需已启动）：
    python tests/stress_mcp.py --port 3100 --requests 200 --phases 1,4,8,16,32,64
    python tests/stress_mcp.py --port 3100 --phases 0 --sustain 90 --sustain-conc 32
    python tests/stress_mcp.py --port 3100 --server-pid <服务端 pid>   # 顺带采样 RSS

两个阶段：
  1) 阶梯并发：每个并发档位发固定数量的请求，统计吞吐与延迟分位
  2) 持续压测：固定并发 + 固定时长，期间每 5s 采样 /health 与进程 RSS，
     用来观察工作池的自动扩缩容

说明：
  - 用 httpx 而不是 aiohttp：本机 Windows 证书库里有损坏的证书，
    `import aiohttp` 会直接失败（见 CLAUDE.md 的 Common Issues）
  - psutil 是可选依赖：不给 --server-pid 就不需要它
"""
import argparse
import asyncio
import json
import statistics
import time

try:
    import httpx
except ImportError:  # pragma: no cover
    raise SystemExit("需要 httpx：pip install httpx")

TOOLS = [
    ("get_stock_info", {"stockCode": "000001.SZ"}, 4),
    ("get_stock_info", {"stockCode": "600519.SH"}, 4),
    ("get_market_data", {"stockList": ["000001.SZ"], "period": "1d", "count": 1}, 3),
    ("get_market_snapshot", {"stockCode": "000001.SZ"}, 2),
    ("get_trading_calendar", {"market": "SH", "startTime": "20260101", "endTime": "20260201"}, 1),
]


def build_samples():
    out = []
    for name, args, w in TOOLS:
        out.extend([(name, args)] * w)
    return out


class Stats:
    def __init__(self):
        self.lat = []
        self.errors = []
        self.ok = 0
        self.by_tool = {}

    def add(self, tool, ms, err):
        self.lat.append(ms)
        st = self.by_tool.setdefault(tool, {"n": 0, "ms": [], "err": 0})
        st["n"] += 1
        st["ms"].append(ms)
        if err:
            st["err"] += 1
            self.errors.append((tool, err))
        else:
            self.ok += 1


async def one_call(client, base, tool, args, timeout):
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": tool, "arguments": args}}
    t0 = time.perf_counter()
    try:
        r = await client.post(base + "/mcp", json=payload, timeout=timeout)
        ms = (time.perf_counter() - t0) * 1000
        if r.status_code != 200:
            return tool, ms, f"HTTP {r.status_code}: {r.text[:120]}"
        data = r.json()
        if "error" in data:
            return tool, ms, f"RPC {data['error']}"
        text = data["result"]["content"][0]["text"]
        try:
            inner = json.loads(text)
        except Exception:
            return tool, ms, f"bad payload: {text[:80]}"
        if isinstance(inner, dict) and str(inner.get("ErrorId", "0")) != "0":
            return tool, ms, f"ErrorId={inner.get('ErrorId')} {str(inner.get('Error'))[:60]}"
        return tool, ms, None
    except httpx.TimeoutException:
        return tool, (time.perf_counter() - t0) * 1000, "timeout"
    except Exception as e:
        return tool, (time.perf_counter() - t0) * 1000, f"{type(e).__name__}: {e}"


async def health(base):
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(base + "/health")
            return r.json()
    except Exception as e:
        return {"error": str(e)}


def proc_mem(pid):
    """服务端主进程 + 子进程的 RSS（MB）与子进程数；psutil 缺失或进程已死时返回 None"""
    try:
        import psutil
        p = psutil.Process(pid)
        kids = p.children(recursive=True)
        return (p.memory_info().rss,
                sum(k.memory_info().rss for k in kids),
                len(kids))
    except Exception:
        return None


async def phase(base, concurrency, total, samples, timeout):
    stats = Stats()
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(limits=limits) as client:
        queue = asyncio.Queue()
        for i in range(total):
            queue.put_nowait(samples[i % len(samples)])

        async def worker():
            while True:
                try:
                    tool, args = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                t, ms, err = await one_call(client, base, tool, args, timeout)
                stats.add(t, ms, err)

        t0 = time.perf_counter()
        await asyncio.gather(*[worker() for _ in range(concurrency)])
        elapsed = time.perf_counter() - t0

    lat = sorted(stats.lat)
    s = {
        "n": len(lat), "ok": stats.ok, "err": len(stats.errors),
        "rps": len(lat) / elapsed if elapsed else 0,
        "elapsed": elapsed,
        "p50": statistics.median(lat) if lat else 0,
        "p95": lat[int(len(lat) * 0.95)] if lat else 0,
        "p99": lat[int(len(lat) * 0.99)] if lat else 0,
        "max": lat[-1] if lat else 0,
        "mean": statistics.fmean(lat) if lat else 0,
    }
    return s, stats


def mem_line(mem):
    if not mem:
        return ""
    return f" | RSS 主 {mem[0]//1048576}MB 子 {mem[1]//1048576}MB({mem[2]}个)"


async def main():
    ap = argparse.ArgumentParser(description="py-tdx-mcp 压力测试")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=3100)
    ap.add_argument("--requests", type=int, default=200, help="每个并发档位的请求数")
    ap.add_argument("--phases", default="1,4,8,16,32,64", help="阶梯并发档位，0 表示跳过")
    ap.add_argument("--timeout", type=float, default=120, help="单次请求超时（秒）")
    ap.add_argument("--sustain", type=float, default=0, help="持续压测时长（秒），0 表示跳过")
    ap.add_argument("--sustain-conc", type=int, default=32)
    ap.add_argument("--server-pid", type=int, default=0, help="服务端 pid，用于采样 RSS（需要 psutil）")
    args = ap.parse_args()

    base = f"http://{args.host}:{args.port}"
    samples = build_samples()
    print(f"目标: {base}   阶段并发: {args.phases}   每阶段请求数: {args.requests}")
    print(f"起始 /health: {await health(base)}")
    print()

    for c in [int(x) for x in args.phases.split(",") if x.strip()]:
        s, stats = await phase(base, c, args.requests, samples, args.timeout)
        h = await health(base)
        mem = proc_mem(args.server_pid) if args.server_pid else None
        print(f"并发 {c:>3} | 请求 {s['n']:>4} 耗时 {s['elapsed']:>6.2f}s | "
              f"吞吐 {s['rps']:>7.1f} rps | 成功 {s['ok']:>4} 失败 {s['err']:>3} | "
              f"p50 {s['p50']:>7.1f} p95 {s['p95']:>7.1f} p99 {s['p99']:>7.1f} max {s['max']:>8.1f} ms")
        print(f"         | health {h}" + mem_line(mem))
        if s["err"]:
            kinds = {}
            for _, e in stats.errors:
                k = e.split(":")[0][:70]
                kinds[k] = kinds.get(k, 0) + 1
            print(f"         | 失败类型: {kinds}")
        for tool, st in stats.by_tool.items():
            print(f"         |   {tool:<24} n={st['n']:<4} 平均 {statistics.fmean(st['ms']):>7.1f}ms "
                  f"最大 {max(st['ms']):>7.1f}ms 失败 {st['err']}")
        print()

    if args.sustain:
        print(f"=== 持续压测: 并发 {args.sustain_conc}, {args.sustain}s ===")
        stop = time.time() + args.sustain
        tot = {"n": 0, "err": 0, "lat": []}
        kinds = {}
        limits = httpx.Limits(max_connections=args.sustain_conc, max_keepalive_connections=args.sustain_conc)
        async with httpx.AsyncClient(limits=limits) as client:
            async def worker(i):
                while time.time() < stop:
                    tool, a = samples[(i * 7) % len(samples)]
                    t, ms, err = await one_call(client, base, tool, a, args.timeout)
                    tot["n"] += 1
                    tot["lat"].append(ms)
                    if err:
                        tot["err"] += 1
                        k = err.split(":")[0][:70]
                        kinds[k] = kinds.get(k, 0) + 1
            async def sampler():
                while time.time() < stop:
                    h = await health(base)
                    mem = proc_mem(args.server_pid) if args.server_pid else None
                    print(f"  [采样] health={h}" + mem_line(mem))
                    await asyncio.sleep(5)
            t0 = time.perf_counter()
            await asyncio.gather(sampler(), *[worker(i) for i in range(args.sustain_conc)])
            el = time.perf_counter() - t0
        lat = sorted(tot["lat"])
        print(f"\n持续压测: {tot['n']} 请求 / {el:.1f}s = {tot['n']/el:.1f} rps, "
              f"失败 {tot['err']} ({tot['err']/max(1,tot['n'])*100:.2f}%), "
              f"p50 {statistics.median(lat):.0f}ms p95 {lat[int(len(lat)*0.95)]:.0f}ms "
              f"p99 {lat[int(len(lat)*0.99)]:.0f}ms max {lat[-1]:.0f}ms")
        print(f"最终 /health: {await health(base)}")
        if kinds:
            print(f"失败类型: {kinds}")
        mem = proc_mem(args.server_pid) if args.server_pid else None
        if mem:
            print(f"服务端内存: 主 {mem[0]//1048576}MB, 子进程合计 {mem[1]//1048576}MB ({mem[2]} 个)")


if __name__ == "__main__":
    asyncio.run(main())
