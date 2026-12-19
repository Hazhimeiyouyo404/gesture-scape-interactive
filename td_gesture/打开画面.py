# -*- coding: utf-8 -*-
"""
一键打开最终画面（浮动查看器）。
在 TouchDesigner 的 Textport 里运行：

    exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\打开画面.py", encoding="utf-8").read())

想改成无边框（更干净、适合演示）：把下面的 BORDERS 改成 False。
"""

APP = "/project1/gesture_app"
OUT_PATH = APP + "/post/out"
BORDERS = True          # False = 无边框窗口

out = op(OUT_PATH)

if out is None:
    print("[打开画面] 找不到 " + OUT_PATH)
    print("           工程好像没生成，先运行 build_project.py")
else:
    try:
        out.openViewer(unique=False, borders=BORDERS)
        print("[打开画面] 已打开：" + OUT_PATH)
        print("           关闭：op('/project1/gesture_app/post/out').closeViewer()")
        print("           无边框：把本文件的 BORDERS 改成 False 再运行一次")
    except Exception as exc:  # noqa: BLE001
        print("[打开画面] 打开失败: %s" % exc)
