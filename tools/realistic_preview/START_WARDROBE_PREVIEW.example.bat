@echo off
rem Copy to C:\Users\Emma\DaveAI\START_WARDROBE_PREVIEW.bat. Starts ComfyUI (if it is not running) and the preview service.
cd /d C:\Users\Emma\DaveAI
curl -s -o nul http://127.0.0.1:8188/ || start "ComfyUI" /low /min ComfyUI_windows_portable\python_embeded\python.exe ComfyUI_windows_portable\ComfyUI\main.py --listen 127.0.0.1 --port 8188 --reserve-vram 2.5
start "Real Dave preview" /belownormal /min ComfyUI_windows_portable\python_embeded\python.exe preview\server.py --config preview\config.json
start "" "https://emmachilds98-wq.github.io/Wardrobe/?real=1"
