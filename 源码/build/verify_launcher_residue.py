"""鹰角启动器「有进程无窗口」残留的兜底清理回归。

2026-12-01 实测：Games.exe 从 11-30 10:25 就一直在跑，但没有可见主窗口。
MaaEnd 的 LaunchGamePC 启动 Launcher.exe（外壳）后，单实例请求被转发给这个
残留进程，窗口没被创建 —— MaaEnd 按 ^鹰角启动器$ 等满 300 秒报
`launcher window not found`。11:47 窗口终于出现后 33 秒就成功。

这里验证 close_hypergryph_launcher()：
  * 窗口找不到但进程还在 → 按配置结束 Games.exe / Launcher.exe；
  * 用户选「留着不动」→ 一个进程都不碰；
  * 窗口正常可见时仍只发 WM_CLOSE，不动进程；
  * 残留进程杀不掉要写警告，不假装成功。
"""
import copy
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '源码'))
import daily_launcher as a          # noqa: E402

CHECKS = 0
FAILED = []


def check(name, ok, detail=""):
    global CHECKS
    CHECKS += 1
    if ok:
        print("PASS: %s" % name)
    else:
        FAILED.append(name)
        print("FAIL: %s  %s" % (name, detail))


def _vt(v):
    return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())


check("版本号 ≥ v2.21.0", _vt(a.APP_VERSION) >= (2, 21, 0), a.APP_VERSION)

src = inspect.getsource(a.close_hypergryph_launcher)
check('兜底查 Games.exe', '"Games.exe"' in src)
check('兜底查 Launcher.exe', '"Launcher.exe"' in src)
check('兜底走 proc_pids', 'proc_pids' in src)
check('兜底走 kill_pids', 'kill_pids' in src)
check('仍受 close_launcher_when_done 控制',
      'close_launcher_when_done' in src)

ORIG = {k: getattr(a, k) for k in ('find_windows_by', 'proc_pids', 'kill_pids', 'time')}
ORIG_POST = a.user32.PostMessageW


def make_cfg(on=True):
    cfg = copy.deepcopy(a.DEFAULT_CONFIG)
    cfg['maaend']['close_launcher_when_done'] = on
    return cfg


def fresh():
    logs = []
    return logs, lambda msg: logs.append(msg)


def fast_time():
    """让 8 秒等待循环跑一拍就结束：0(t0) → 1(进循环) → 1000(退出)"""
    vals = [0, 1, 1000]

    class T:
        def __init__(self):
            self.i = 0

        def time(self):
            v = vals[min(self.i, len(vals) - 1)]
            self.i += 1
            return v

        def sleep(self, _s):
            pass
    return T()


try:
    # -- 1. 有进程无窗口：按配置清掉 ----------------------------------------
    logs, log = fresh()
    seen = []
    killed = []
    a.find_windows_by = lambda **kw: []
    a.time = fast_time()

    def fake_pids(name):
        seen.append(name)
        base = [101] if name == 'Games.exe' else []
        return [p for p in base if p not in killed]

    a.proc_pids = fake_pids
    a.kill_pids = lambda pids, lg=None: killed.extend(pids)
    n = a.close_hypergryph_launcher(make_cfg(), log)
    check('残留时返回关闭个数', n == 1, n)
    check('只查启动器自己的两个进程名',
          set(seen) <= {'Games.exe', 'Launcher.exe'}, seen)
    check('实际 kill 了残留 pid', killed == [101], killed)
    check('日志说明为什么必须清',
          any('没有可见窗口' in x and '残留' in x for x in logs), logs)
    check('日志确认冷启动恢复',
          any('残留进程已清掉' in x for x in logs), logs)

    # -- 2. 用户选「留着不动」：完全不碰 ------------------------------------
    logs, log = fresh()
    seen2 = []
    a.proc_pids = lambda name: seen2.append(name) or [101]
    n = a.close_hypergryph_launcher(make_cfg(on=False), log)
    check('关闭开关时不返回关闭数', n == 0, n)
    check('关闭开关时连进程都不查', not seen2, seen2)
    check('关闭开关时不写日志', not logs, logs)

    # -- 3. 窗口正常可见：仍只发 WM_CLOSE ----------------------------------
    logs, log = fresh()
    wins = [(0x1234, '鹰角启动器', 'Qt5158QWindowIcon')]
    wcalls = [0]

    def fake_windows(**kw):
        wcalls[0] += 1
        return list(wins) if wcalls[0] == 1 else []   # 关掉后就没有了

    a.find_windows_by = fake_windows
    posted = []
    a.user32.PostMessageW = lambda h, m, w, l: posted.append((h, m)) or 1
    seen3 = []
    a.proc_pids = lambda name: seen3.append(name) or []
    a.kill_pids = lambda pids, lg=None: killed.append(('BAD', pids))
    n = a.close_hypergryph_launcher(make_cfg(), log)
    check('有窗口时走 WM_CLOSE', posted == [(0x1234, a.WM_CLOSE)], posted)
    check('有窗口时不查残留进程', not seen3, seen3)
    check('有窗口时不强杀', not any(isinstance(x, tuple) for x in killed), killed)
    check('有窗口时返回成功', n == 1, n)

    # -- 4. 残留进程杀不掉：明确警告，不假装成功 ----------------------------
    logs, log = fresh()
    a.time = fast_time()          # 伪时钟要从头计数，否则差值恒为 0
    a.find_windows_by = lambda **kw: []
    a.proc_pids = lambda name: [101] if name == 'Games.exe' else []
    a.kill_pids = lambda pids, lg=None: None
    n = a.close_hypergryph_launcher(make_cfg(), log)
    check('杀不掉时返回 0', n == 0, n)
    check('杀不掉时写警告',
          any('没退干净' in x and '超时' in x for x in logs), logs)
finally:
    for k, v in ORIG.items():
        setattr(a, k, v)
    a.user32.PostMessageW = ORIG_POST

print("\n%d 项检查，%d 项失败" % (CHECKS, len(FAILED)))
if FAILED:
    print("失败：" + "、".join(FAILED))
    sys.exit(1)
print("全部 PASS")
