"""MaaFgo 启动前「把游戏打开」这一步的回归。

背景（2026-12-02 实测）：`MuMuManager.exe control -v 1 app launch -pkg <pkg>`
返回 `{"errcode": 0, "errmsg": ""}`，但前台还停在安卓桌面 —— 游戏根本没起来。
启动器这边按 240 秒「等游戏启动」死等，界面上就是「等游戏启动 96s」卡住。
改用 adb 的 monkey 拉（`monkey -p <pkg> -c LAUNCHER 1`）后 3 秒就到前台。

这里只验证代码顺序：monkey 在前，MuMuManager 在后兜底。
"""
import inspect
from pathlib import Path
import sys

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


src = inspect.getsource(a.Runner.start_maafgo)

i_monkey = src.find('"monkey"')
i_mumu = src.find('"app", "launch"')
check("启动游戏先用 adb monkey", i_monkey != -1, "没找到 monkey")
check("MuMuManager 仍作为兜底", i_mumu != -1, "没找到 app launch")
check("monkey 在 MuMuManager 之前",
      -1 < i_monkey < i_mumu, "monkey@%s mumu@%s" % (i_monkey, i_mumu))
check("只在还没起来时才调 MuMuManager",
      "if not self.emu_game_pid(idx, pkg, port):" in src)
check("monkey 用的是实例自己的端口",
      '"127.0.0.1:%d" % port' in src)
check("monkey 指定 LAUNCHER 类别",
      "android.intent.category.LAUNCHER" in src)

# 等游戏启动的超时后仍然放行（不能因为没检测到就永远不启动 MaaFgo）
check("等不到游戏也会继续启动 MaaFgo", "它自己会尝试拉起" in src)

print("\n%d 项检查，%d 项失败" % (CHECKS, len(FAILED)))
if FAILED:
    print("失败：" + "、".join(FAILED))
    sys.exit(1)
print("全部 PASS")
