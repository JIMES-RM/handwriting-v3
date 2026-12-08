@echo off
chcp 936 >nul
title 手写模拟器 v3
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"

rem 1) 便携运行时（可选，把 python 放到 runtime\ 下即可免安装）
if exist "%~dp0runtime\pythonw.exe" (
    start "" "%~dp0runtime\pythonw.exe" "%~dp0app.py"
    exit /b 0
)

rem 2) Windows 自带的 py 启动器
py -3 -c "import PIL, numpy" >nul 2>&1
if not errorlevel 1 (
    start "" pyw -3 "%~dp0app.py"
    exit /b 0
)

rem 3) PATH 里的 python
python -c "import PIL, numpy" >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0app.py"
    exit /b 0
)

echo.
echo 没有找到装好依赖的 Python 3.9+。
echo 请先安装 Python（安装时勾选 Add Python to PATH），然后执行：
echo.
echo     pip install pillow numpy fonttools python-docx
echo.
pause
