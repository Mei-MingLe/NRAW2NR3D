@echo off
chcp 65001 >nul
cd /d "%~dp0"
title NEV -^> R3D 小助手
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo 启动失败：没有找到 Python 3。
  echo 请先安装 Python 3.9+ 并在安装时勾选 "Add Python to PATH"，
  echo 或者直接用免安装版 exe（dist\NEV转R3D小助手.exe）。
  echo.
  pause
  exit /b 1
)
%PY% "%~dp0tools\nev2r3d_simple.py"
if errorlevel 1 (
  echo.
  echo 程序异常退出，错误码 %errorlevel%。
  pause
)