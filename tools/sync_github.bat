@echo off
chcp 65001 > nul
cd /d "%~dp0.."
git add .gitignore .nojekyll index.html files.json card_images.json TOEIC_Daily_Vocabulary.md TOEIC_Listening_Vocabulary.md tools/TOEIC_Player.html tools/TOEIC_Player.py tools/TOEIC_Player.bat tools/sync_github.bat
git commit -m "Update TOEIC vocabulary"
git push
echo.
echo [OK] 已同步到 GitHub！約 30 秒後手機網頁就會更新。
pause
