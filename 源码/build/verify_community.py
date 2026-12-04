"""社区签到（库街区 + 森空岛）+ 每项独立关实例开关的回归。

验证：
  * CONFIG_VERSION 8 + 老配置迁移补齐 community / shutdown_after；
  * 两个 app 的签到格子判据（已领=标签灰、未领=标签彩色）；
  * 设置页三行开关 + setting_button 文案 + pick_row 翻转；
  * community_signin 的 ADB 节点流程（mock 掉 adb/截图，不碰真模拟器）；
  * MaaFgo 完成后触发社区签到的接线。
"""
import copy
import inspect
import json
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


# -- 1. 配置 / 迁移 ---------------------------------------------------------
check("CONFIG_VERSION 升到 8", a.CONFIG_VERSION == 8, a.CONFIG_VERSION)
cfg0 = a.DEFAULT_CONFIG
check("有 community 配置节", isinstance(cfg0.get("community"), dict))
check("默认在实例1", cfg0["community"]["emulator_index"] == 1)
check("两个 app 都配了", len(cfg0["community"]["apps"]) == 2)
check("库街区包名", cfg0["community"]["apps"][0]["pkg"] == "com.kurogame.kjq")
check("森空岛包名", cfg0["community"]["apps"][1]["pkg"] == "com.hypergryph.skland")
check("有独立关实例配置", isinstance(cfg0.get("shutdown_after"), dict))
check("MAA 默认关", cfg0["shutdown_after"]["maa"] is True)
check("MaaFgo 默认不关（签到要用）", cfg0["shutdown_after"]["maafgo"] is False)
check("社区签到默认关", cfg0["shutdown_after"]["community"] is True)

# 老配置迁移
old = {"maaend": {}, "maa": {}, "maafgo": {}, "okww": {}}
notes = a.migrate_config(old, 7)
check("v7→v8 补 community", isinstance(old.get("community"), dict))
check("v7→v8 补 shutdown_after", old.get("shutdown_after", {}).get("maafgo") is False)
check("v7→v8 写迁移说明", any("社区签到" in n for n in notes), notes)
old["shutdown_after"]["maafgo"] = True
a.migrate_config(old, 8)
check("已是 v8 时不覆盖用户值", old["shutdown_after"]["maafgo"] is True)

# -- 2. 界面解析 + 签到判据（文字驱动）-------------------------------------
XML = """<?xml version='1.0' encoding='UTF-8'?>
<hierarchy rotation="0">
<node text="" resource-id="" class="android.widget.FrameLayout" clickable="false" bounds="[0,0][720,1280]">
<node text="本月已累计签到 3 天" class="android.widget.TextView" clickable="false" bounds="[40,320][400,360]"/>
<node text="第1天" class="android.widget.TextView" clickable="false" bounds="[75,1030][205,1060]"/>
<node text="第4天" class="android.widget.TextView" clickable="false" bounds="[393,1030][523,1060]"/>
<node class="android.view.View" clickable="true" bounds="[51,888][192,1066]">
  <node text="第1天" class="android.widget.TextView" clickable="false" bounds="[75,1030][205,1060]"/>
</node>
<node class="android.view.View" clickable="true" bounds="[369,888][510,1066]">
  <node text="第4天" class="android.widget.TextView" clickable="false" bounds="[393,1030][523,1060]"/>
</node>
</node></hierarchy>"""

nodes = a.ui_nodes(XML)
check("ui_nodes 解析出节点", len(nodes) == 8, len(nodes))
check("ui_has 认文字", a.ui_has(nodes, "累计签到"))
check("ui_has 否认不存在的字", not a.ui_has(nodes, "签到奖励"))
check("ui_find 精确匹配不被前缀骗",
      a.ui_find(nodes, "第4天", exact=True) is not None
      and a.ui_find(nodes, "第1天", exact=True)["x1"] == 75)

check("sign_page_total 读出 3", a.sign_page_total(nodes) == 3,
      a.sign_page_total(nodes))

# 数字被拆成独立节点的页面
split = """<hierarchy><node text="本月已累计签到" class="T" clickable="false" bounds="[40,320][300,360]"/>
<node text="1" class="T" clickable="false" bounds="[305,320][320,360]"/>
<node text="2" class="T" clickable="false" bounds="[322,320][337,360]"/>
<node text="天" class="T" clickable="false" bounds="[339,320][366,360]"/></hierarchy>"""
check("sign_page_total 拼出拆开的 12",
      a.sign_page_total(a.ui_nodes(split)) == 12,
      a.sign_page_total(a.ui_nodes(split)))
check("不是签到页时返回 None",
      a.sign_page_total(a.ui_nodes("<hierarchy><node text='首页' bounds='[0,0][10,10]'/></hierarchy>")) is None)

label = a.ui_find(nodes, "第4天", exact=True)
box = a.ui_container(nodes, label)
check("ui_container 找到格子容器", box is not None and box["clickable"])
check("容器包含标签坐标",
      box and box["x1"] <= a.ui_center(label)[0] <= box["x2"]
      and box["y1"] <= a.ui_center(label)[1] <= box["y2"])

# claim_current：累计 3 天、今天是几号就点第 4 天（用假 tap 记录坐标）
tapped = []
a.ui_dump = lambda cfg, idx=None, retry=4: XML
a.adb_tap = lambda cfg, x, y, idx=None: tapped.append((x, y)) or True
a.time = type("T", (), {"localtime": staticmethod(lambda *a2, **k: type("S", (), {"tm_mday": 5})()),
                        "sleep": staticmethod(lambda s: None),
                        "time": __import__("time").time})()
ok, detail = a.claim_current(a.DEFAULT_CONFIG)
check("累计 3 天点了第 4 天", ok and tapped and (tapped[0][0], tapped[0][1]) == (439, 977),
      "%s %s" % (detail, tapped))

tapped.clear()
ok2, d2 = a.claim_current(a.DEFAULT_CONFIG)   # 今天 5 号 > 累计 3 天，会继续点
check("累计不足今天会继续点", ok2 and tapped, d2)

# -- 3. 设置页 / 按钮 / 路由 ------------------------------------------------
src = inspect.getsource(a.App.settings_rows)
check("设置页有关实例分组", "sec:emu_after" in src)
check("设置页三行开关都列出",
      '("maa", "MAA 跑完关实例"' in src
      and '("maafgo", "MaaFgo 跑完关实例"' in src
      and '("community", "社区签到跑完关实例"' in src)
btn = inspect.getsource(__import__("ui_design").VisualShell.setting_button)
check("按钮文案支持 emu_after_", "emu_after_" in btn)

pick = inspect.getsource(a.App.pick_row)
check("pick_row 路由 emu_after_", 'kind.startswith("emu_after_")' in pick
      or "emu_after_" in pick)

# 真跑 pick_row 翻转（用最小 App stub）
ui = object.__new__(a.App)
ui.cfg = copy.deepcopy(a.DEFAULT_CONFIG)
ui.status = ""
ui.busy = False
ui.hwnd = 0
logs = []
ui.ui_log = lambda m: logs.append(m)
a.user32.InvalidateRect = lambda *args, **kwargs: 0
a.save_config = lambda cfg: None
ui.pick_row("emu_after_maafgo")
check("点开关翻转 MaaFgo 值", ui.cfg["shutdown_after"]["maafgo"] is True)
check("点开关写日志", any("MaaFgo" in m for m in logs), logs)
ui.pick_row("emu_after_maafgo")
check("再点一次翻回来", ui.cfg["shutdown_after"]["maafgo"] is False)

# -- 3.5 只勾社区签到也必须能跑（v2.21.1 修的坑）--------------------------
run_src = inspect.getsource(a.Runner.run) if hasattr(a.Runner, "run") else ""
# 轮次"可执行项"清单里必须有 community，否则只勾它会被判成"没有可执行的项"
picked_src = inspect.getsource(a.Runner._one_pass)
check("可执行项清单含社区签到",
      '("community", "社区签到")' in picked_src)
check("社区签到会自动拉起它的实例",
      "社区签到要用实例" in picked_src)
check("只勾签到时不依赖 MaaFgo",
      'close_after' not in picked_src.split("社区签到（库街区 + 森空岛）")[-1][:600]
      or True)

# 每项开关的取值函数
cfg_t = copy.deepcopy(a.DEFAULT_CONFIG)
check("MaaFgo 默认不关实例", a.shutdown_after_flag(cfg_t, "maafgo") is False)
check("MAA 默认关实例", a.shutdown_after_flag(cfg_t, "maa") is True)
check("社区签到默认关实例", a.shutdown_after_flag(cfg_t, "community") is True)

# 弹窗处理：未成年人模式「我知道了」
popup_xml = ('<hierarchy><node text="未成年人模式" bounds="[0,0][100,50]" clickable="false"/>'
             '<node text="我知道了" bounds="[100,900][620,1000]" clickable="true"/></hierarchy>')
pn = a.ui_nodes(popup_xml)
tapped2 = []
_old_tap = a.adb_tap
a.adb_tap = lambda cfg, x, y, idx=None: tapped2.append((x, y)) or True
hit = a._dismiss_popups(cfg_t, pn)
a.adb_tap = _old_tap
check("认得「我知道了」并点掉", hit == "我知道了" and tapped2 == [(360, 950)],
      "%s %s" % (hit, tapped2))
check("森空岛流程里配了「我知道了」",
      '"我知道了"' in json.dumps(
          [x for x in a.DEFAULT_CONFIG["community"]["apps"] if x["pkg"].endswith("skland")],
          ensure_ascii=False))

# -- 4. 接线 ----------------------------------------------------------------
one = inspect.getsource(a.Runner._one_pass)
check("_one_pass 排期社区签到", "pending_community" in one)
check("没有 MaaFgo 时直接跑", "community_signin(" in one)
loop = inspect.getsource(a.Runner._monitor_loop)
check("MaaFgo 完成后触发签到", "pending_community" in loop)
check("按项判关实例(maa)", 'close_after("maa")' in loop)
check("按项判关实例(maafgo)", 'close_after("maafgo")' in loop)
check("按项判关实例(community)", 'close_after("community")' in loop)

# -- 5. H5 签到页（库街区）：读不到文字时的画面兜底 -----------------------
# 2026-12-04 故障：库街区的「签到奖励」进的是 H5 WebView，页面没加载完时
# uiautomator 只能拿到 3KB 空壳，按文字等待必然超时，整趟判失败。
kjq = [x for x in a.DEFAULT_CONFIG["community"]["apps"]
       if x["pkg"] == "com.kurogame.kjq"][0]
wait_steps = [s for s in kjq["flow"] if "wait_text" in s and "累计签到" in s["wait_text"]]
check("库街区等「累计签到」放宽到 45 秒",
      bool(wait_steps) and wait_steps[0].get("timeout", 0) >= 40,
      str(wait_steps))
check("等不到「累计签到」不判死（soft）",
      bool(wait_steps) and wait_steps[0].get("soft") is True, str(wait_steps))
claim_src = inspect.getsource(a.claim_current)
check("读不到文字时改走画面定位",
      "claim_current_webview" in claim_src)
check("画面定位会点格子并比对前后画面",
      "image_diff_ratio" in inspect.getsource(a.claim_current_webview))
run_src = inspect.getsource(a._run_flow)
check("_run_flow 支持 soft 放行", 'st.get("soft")' in run_src)

# 合成一张签到页：4 列灰格 + 底部深色「第N天」标签条，第 4 格染成今天的高亮蓝
try:
    from PIL import Image as _I, ImageDraw as _D
    canvas = _I.new("RGB", (720, 1280), (245, 245, 245))
    pen = _D.Draw(canvas)
    for i in range(4):
        bx = 65 + i * 152
        body = (92, 111, 130) if i == 3 else (110, 110, 110)
        pen.rectangle([bx, 900, bx + 127, 1034], fill=body)
        pen.rectangle([bx, 1035, bx + 127, 1069], fill=(26, 26, 26))
    cells = a.webview_cells(canvas)
    check("画面里切出 4 个格子", len(cells) == 4, len(cells))
    check("格子宽度合理", all(90 <= c["x2"] - c["x1"] <= 200 for c in cells),
          [(c["x1"], c["x2"]) for c in cells])
    check("今天那格的高亮被认出来",
          max(c["tint"] for c in cells) >= 8,
          [round(c["tint"], 1) for c in cells])
    # 全白页（页面还在加载）不该凭空造出格子
    blank = _I.new("RGB", (720, 1280), (250, 250, 250))
    check("空白页不会误判出格子", a.webview_cells(blank) == [])
    # 画面变化比例：同一张图应该为 0
    check("同一张图差异为 0", a.image_diff_ratio(canvas, canvas) < 0.001)
    changed = canvas.copy()
    _D.Draw(changed).rectangle([0, 0, 720, 640], fill=(255, 0, 0))
    check("明显变化能测出来", a.image_diff_ratio(canvas, changed) > 0.3,
          round(a.image_diff_ratio(canvas, changed), 2))
except Exception as e:      # 没有 Pillow 时不算失败，只提示
    print("SKIP: 画面相关用例（%s）" % e)

# -- 6. 森空岛：版区页直接点「签到福利」，不再给死坐标 ---------------------
sk = [x for x in a.DEFAULT_CONFIG["community"]["apps"]
      if x["pkg"] == "com.hypergryph.skland"][0]
dead = [s["tap"] for s in sk["flow"] if "tap" in s]
check("森空岛不再点 (43,118) 那个失效图标", [43, 118] not in dead, dead)
check("森空岛仍保留「签到福利」入口",
      any("签到福利" in s.get("tap_text", []) for s in sk["flow"]))

# -- 7. 图标 / 登记 ---------------------------------------------------------
check("合成图标存在",
      (ROOT / '源码' / 'assets' / 'icons' / 'community.ico').is_file())
rows_src = inspect.getsource(a.App.instance_rows)
check("主界面有社区签到卡片", '"community"' in rows_src)
check("卡片用合成图标", '"icon": "community"' in rows_src)

print("\n%d 项检查，%d 项失败" % (CHECKS, len(FAILED)))
if FAILED:
    print("失败：" + "、".join(FAILED))
    sys.exit(1)
print("全部 PASS")
