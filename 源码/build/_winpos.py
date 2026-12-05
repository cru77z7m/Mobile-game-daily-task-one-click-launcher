"""UI 回归脚本的窗口落点：默认放「显示器 1」，别盖住用户正在用的主屏。

用法就一行（放在 import daily_launcher 之前）：

    import _winpos  # noqa: F401

只设 setdefault，所以外部想换屏时直接 `set DL_TEST_DISPLAY=2` 或
`--display 2` 就能覆盖。运行的是 normal 启动流程，不受影响。
"""
import os

os.environ.setdefault("DL_TEST_DISPLAY", "1")
