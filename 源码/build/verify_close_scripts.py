"""「关闭模拟器和脚本」按钮 + 启动时清残留脚本的回归验证。

背景（2026-11-29 用户实测）：任务跑完后脚本进程还留在前台。MAA / MaaFgo /
MaaEnd 是单实例 GUI，ok-ww 有单实例互斥量 —— 再带 --autostart 起一次只会被
"已在运行，跳过" 吞掉，于是「夜间启动」只是把昨天的旧窗口摆到前台，任务没重跑。

这里验证两件事：
  1) 按钮文案/宽度，以及 shutdown_all 确实连四类脚本一起关；
  2) run() 在启动任何项目之前清掉残留脚本，且 ok-ww 按窗口 pid 关、
     绝不按 pythonw.exe 名字误杀别的 Python 程序。
"""
import ast
import copy
import inspect
import re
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


src = (ROOT / '源码' / 'daily_launcher.py').read_text(encoding='utf-8')
ui = (ROOT / '源码' / 'ui_design.py').read_text(encoding='utf-8')
tree = ast.parse(src)
classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
runner_cls = classes['Runner']
fns = {n.name: n for n in runner_cls.body if isinstance(n, ast.FunctionDef)}


def body_calls(fn):
    return [n.func.attr for n in ast.walk(fn)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]


def line_of(fn, name):
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr == name:
            return n.lineno
    return -1


# -- 1. 版本 / 按钮 ----------------------------------------------------------
def _vt(v):
    return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())


check("版本号 ≥ v2.21.0", _vt(a.APP_VERSION) >= (2, 21, 0), a.APP_VERSION)
check('按钮文案是「关闭模拟器和脚本」', "'关闭模拟器和脚本'" in ui)
check('旧的「关闭模拟器」文案已移除', "'关闭模拟器'" not in ui)
check('主界面按钮已加宽到 195',
      re.search(r'"shutdown",\s*195', src) is not None)
check('非主界面按钮也留了宽度',
      re.search(r'"shutdown",\s*155', src) is not None)

# -- 2. run() 入口清残留 -----------------------------------------------------
run_fn = fns['run']
calls = body_calls(run_fn)
check('Runner 有 close_scripts 方法', 'close_scripts' in fns)
check('run() 调了 close_scripts', 'close_scripts' in calls, calls[:12])
check('run() 在收桌宠之后清理',
      line_of(run_fn, 'hide_deskpets') < line_of(run_fn, 'close_scripts'))
check('run() 在编排/启动之前清理',
      line_of(run_fn, 'close_scripts') < line_of(run_fn, 'planned_rounds')
      < line_of(run_fn, '_one_pass'))

# -- 3. shutdown_all 无条件关脚本 -------------------------------------------
sa_fn = fns['shutdown_all']
sa_calls = body_calls(sa_fn)
check('shutdown_all 调了 close_scripts', 'close_scripts' in sa_calls)
check('shutdown_all 不再看 close_tools_with_emulator',
      'close_tools_with_emulator' not in ast.dump(sa_fn))
check('shutdown_all 把 okww 卡片也置 idle',
      "'okww'" in ast.dump(sa_fn))
check('shutdown_all 仍会关模拟器', 'shutdown' in ast.dump(sa_fn)
      or 'mumu_manager' in ast.dump(sa_fn))

# -- 4. okww_pids 按窗口反查，不扫通用进程名 --------------------------------
ok_src = inspect.getsource(a.okww_pids)
ok_code = re.sub(r'""".*?"""', '', ok_src, flags=re.S)   # 去掉说明性 docstring
check('okww_pids 走 GetWindowThreadProcessId',
      'GetWindowThreadProcessId' in ok_code)
check('okww_pids 不按 pythonw.exe 名字找',
      'pythonw' not in ok_code.lower() and 'proc_pids' not in ok_code)

# -- 5. 动态跑一遍 close_scripts --------------------------------------------
cfg = copy.deepcopy(a.DEFAULT_CONFIG)
cfg['maa']['path'] = r'C:\Fake\MAA.exe'
cfg['maafgo']['path'] = r'C:\Fake\MaaFgo.exe'
cfg['maaend']['path'] = r'C:\Fake\MaaEnd.exe'

runner = object.__new__(a.Runner)
runner.cfg = cfg
runner.logs = []
runner.log = runner.logs.append
steps = []
runner.step = lambda k, s, d: steps.append((k, s, d))

INITIAL = {'MAA.exe': [101], 'MaaFgo.exe': [], 'MaaEnd.exe': [103]}
INIT_OKWW = [104]
killed = []
seen_names = []
orig = {k: getattr(a, k) for k in ('proc_pids', 'kill_pids', 'okww_pids')}


def fake_proc_pids(name):
    seen_names.append(name)
    return [p for p in INITIAL.get(name, []) if p not in killed]


def fake_kill(pids, log=None):
    killed.extend(pids)


def fake_okww_pids():
    return [p for p in INIT_OKWW if p not in killed]


try:
    a.proc_pids = fake_proc_pids
    a.kill_pids = fake_kill
    a.okww_pids = fake_okww_pids

    n = runner.close_scripts()
    check('关掉 3 个残留脚本（MAA/MaaEnd/ok-ww）', n == 3, n)
    check('kill 的 pid 正确', killed == [101, 103, 104], killed)
    check('没关不在运行的 MaaFgo',
          ('maafgo', 'idle', '') not in steps, steps)
    check('MAA / MaaEnd / ok-ww 卡片都清了',
          all(x in steps for x in [('maa', 'idle', ''),
                                   ('maaend', 'idle', ''),
                                   ('okww', 'idle', '')]), steps)
    check('从不查 pythonw.exe 进程名',
          all('pythonw' not in x.lower() for x in seen_names), seen_names)
    check('日志说明清理原因',
          any('残留' in x and '已清掉' in x for x in runner.logs), runner.logs)

    before = len(runner.logs)
    n2 = runner.close_scripts(quiet=True)
    check('quiet=True 时不再刷汇总日志',
          n2 == 0 and len(runner.logs) == before)
finally:
    for k, v in orig.items():
        setattr(a, k, v)

# -- 6. shutdown_all 真的调用了 close_scripts（动态） ------------------------
called = []
runner.emits = []
runner.emit = lambda k, v: runner.emits.append((k, v))
runner.close_scripts = lambda quiet=False: called.append(quiet) or 1
orig_mgr, orig_restore = a.mumu_manager, a.restore_deskpets
try:
    a.mumu_manager = lambda root: r'C:\NoSuch\MuMuManager.exe'
    a.restore_deskpets = lambda log=None: None
    runner.shutdown_all()
    check('shutdown_all 实际调到了 close_scripts', called == [True], called)
    check('shutdown_all 没有异常日志',
          not any('关闭异常' in x for x in runner.logs), runner.logs[-3:])
finally:
    a.mumu_manager, a.restore_deskpets = orig_mgr, orig_restore

print("\n%d 项检查，%d 项失败" % (CHECKS, len(FAILED)))
if FAILED:
    print("失败：" + "、".join(FAILED))
    sys.exit(1)
print("全部 PASS")
