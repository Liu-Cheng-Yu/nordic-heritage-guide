@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在啟動北歐歷史攻略助手（公開 HTTPS 跨網路測試模式）...
python server.py --public
pause
