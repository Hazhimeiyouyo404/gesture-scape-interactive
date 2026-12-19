@echo off
chcp 65001 >nul
title 手势骨架 - 安装依赖
color 0E

set "TD_PY=D:\工具\TouchDesigner\bin\python.exe"

echo.
echo ============================================================
echo   手势骨架 · 安装 MediaPipe 到 TouchDesigner 自带的 Python
echo ============================================================
echo.

if not exist "%TD_PY%" (
    echo [错误] 找不到 TouchDesigner 的 python.exe：
    echo        %TD_PY%
    echo.
    echo 如果 TouchDesigner 装在别的位置，请修改本文件里的 TD_PY 路径。
    pause
    exit /b 1
)

echo [1/3] 使用清华镜像安装 mediapipe...
"%TD_PY%" -m pip install mediapipe -i https://pypi.tuna.tsinghua.edu.cn/simple --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo [提示] 镜像安装失败，改用官方源重试...
    "%TD_PY%" -m pip install mediapipe --disable-pip-version-check
)
if errorlevel 1 (
    echo.
    echo [错误] mediapipe 安装失败，请检查网络后重试。
    pause
    exit /b 1
)

echo.
echo [2/3] 修正 pyparsing 版本（避免与 TD 内置包冲突）...
"%TD_PY%" -m pip install "pyparsing==3.0.9" --disable-pip-version-check >nul 2>&1

echo.
echo [3/3] 验证安装...
"%TD_PY%" -c "import mediapipe, numpy; from mediapipe.tasks.python import vision; print('OK  mediapipe', mediapipe.__version__, ' numpy', numpy.__version__); print('手势识别类:', hasattr(vision, 'GestureRecognizer'))"

if errorlevel 1 (
    echo.
    echo [错误] 验证失败，请把上面的报错截图发给老师/同学。
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   安装完成！
echo   下一步：打开 TouchDesigner，按 Alt+T 打开 Textport，
echo   粘贴这两行里的第二行（先进入文件夹或直接用绝对路径）：
echo.
echo   exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\build_project.py", encoding="utf-8").read())
echo ============================================================
echo.
pause
