import functools      # 用來固定函式的部分參數（底下用 partial 把 directory 綁定給 Handler）
import http.server    # Python 內建的簡易網頁伺服器模組
import json           # 用來把 Python 的 list/dict 轉成 JSON 字串，或解析前端送來的 JSON
import os             # 用來處理檔案路徑與讀取資料夾內容
import re             # 用來清除 Markdown 語法以便比對單字名稱
import socketserver   # 提供底層 TCP 網路伺服器功能
import threading      # 用來開背景計時器（讓伺服器啟動後自動開瀏覽器）
import webbrowser     # 用來自動開啟電腦的預設瀏覽器


PREFERRED_PORT = 48217  # 固定埠號，讓圖片卡的學習進度下次開啟還在


def clean_markdown(text):
    """把 Markdown 粗體、反引號、連結語法去掉，方便比對單字"""
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text.strip()


# 自訂一個 HTTP 請求處理器，繼承自內建的 SimpleHTTPRequestHandler（預設就會處理靜態檔案下載）
class PlayerHandler(http.server.SimpleHTTPRequestHandler):
    # 覆寫 log_message，讓終端機不要印出一堆「127.0.0.1 - GET ...」的雜訊
    def log_message(self, format, *args):
        pass

    def send_json(self, status, data):
        """統一回傳 JSON 格式回應的輔助函式"""
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    # 當瀏覽器發送 GET 請求時會呼叫這個方法
    def do_GET(self):
        # 去掉網址問號後面的參數（例如 ?t=123），檢查是不是來詢問檔案清單的 API
        if self.path.split("?")[0] == "/api/files":
            english_dir = self.directory  # 取得目前伺服器鎖定的資料夾路徑（也就是 English 資料夾）

            # 掃描資料夾內所有檔案，只保留副檔名為 .md 且確實是檔案（不是資料夾）的項目
            md_files = [
                f for f in os.listdir(english_dir)
                if f.lower().endswith(".md") and os.path.isfile(os.path.join(english_dir, f))
            ]

            # 排序：讓 TOEIC_Daily_Vocabulary.md 永遠排在第一個，其餘依檔名字母排序
            md_files.sort(key=lambda name: (0 if name == "TOEIC_Daily_Vocabulary.md" else 1, name.lower()))

            self.send_json(200, md_files)
            return

        # 如果不是 /api/files，就交給父類別原本的功能去讀取一般檔案（例如 HTML、MD 檔）
        super().do_GET()

    # 當瀏覽器發送 POST 請求時會呼叫這個方法（用來處理刪除單字）
    def do_POST(self):
        if self.path.split("?")[0] != "/api/delete":
            self.send_json(404, {"ok": False, "error": "Unknown endpoint"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self.send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        # 只取純檔名並確認是 English 資料夾內的 .md 檔，防止路徑穿越
        filename = os.path.basename(str(body.get("file", "")))
        word = str(body.get("word", "")).strip()
        line_num = body.get("line")

        target_path = os.path.join(self.directory, filename)
        if not filename.lower().endswith(".md") or not os.path.isfile(target_path):
            self.send_json(404, {"ok": False, "error": "File not found"})
            return

        if not isinstance(line_num, int) or line_num < 1:
            self.send_json(400, {"ok": False, "error": "Invalid line number"})
            return

        with open(target_path, "r", encoding="utf-8") as f:
            raw = f.read()

        # 保留原本檔案的換行符號（Windows 常見 \r\n 或 \n）
        newline = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.splitlines()
        idx = line_num - 1

        # 雙重確認該行確實是表格列且包含目標單字，避免誤刪
        if idx >= len(lines):
            self.send_json(404, {"ok": False, "error": "Line out of range"})
            return

        target_line = lines[idx].strip()
        if not (target_line.startswith("|") and target_line.endswith("|")):
            self.send_json(400, {"ok": False, "error": "Target line is not a table row"})
            return

        cells = [clean_markdown(c) for c in target_line[1:-1].split("|")]
        if word not in cells:
            self.send_json(409, {"ok": False, "error": "Word mismatch, please refresh"})
            return

        # 刪除該行並寫回 .md 檔案
        lines.pop(idx)
        new_content = newline.join(lines) + (newline if raw.endswith(("\n", "\r")) else "")
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(new_content)

        self.send_json(200, {"ok": True})


def main():
    # __file__ 是目前這支 .py 檔的完整路徑；abspath 確保是絕對路徑，dirname 取出它所在的 tools 資料夾
    tools_dir = os.path.dirname(os.path.abspath(__file__))

    # 再往上一層取 dirname，就會拿到外層的 English 資料夾
    english_dir = os.path.dirname(tools_dir)

    # 把 english_dir 預先綁定成 PlayerHandler 的 directory 參數，這樣伺服器就會以 English 當作網站根目錄
    handler = functools.partial(PlayerHandler, directory=english_dir)

    # 在本機 127.0.0.1 建立 TCP 伺服器。優先使用固定埠號，因為瀏覽器是依「網址＋埠號」保存圖片卡進度；
    # 若該埠號已被占用，就改用 0，讓作業系統自動挑選一個空閒埠號（這次的進度會分開記錄）
    try:
        server = socketserver.TCPServer(("127.0.0.1", PREFERRED_PORT), handler)
    except OSError:
        server = socketserver.TCPServer(("127.0.0.1", 0), handler)

    with server as httpd:
        port = httpd.server_address[1]                             # 取得系統剛才自動分配到的埠號
        url = f"http://127.0.0.1:{port}/tools/TOEIC_Player.html"   # 組合出播放器網頁的完整網址
        print(f"TOEIC 單字發音播放器已啟動：{url}")                 # 在終端機印出啟動網址
        print(f"筆記資料夾：{english_dir}")                         # 在終端機印出目前對應的筆記資料夾
        print("關閉此視窗即可停止服務。")                            # 提示使用者如何關閉

        # 設定 0.4 秒後在背景自動開啟預設瀏覽器連到該網址（先讓下面的 serve_forever 跑起來）
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

        try:
            httpd.serve_forever()      # 讓伺服器持續運作，等待並處理瀏覽器傳來的請求
        except KeyboardInterrupt:      # 如果使用者在終端機按 Ctrl+C 中斷程式
            pass                       # 優雅地結束程式，不印出錯誤訊息


# Python 標準寫法：只有當這支檔案被「直接執行」時才跑 main()，被別支程式 import 時不會自動執行
if __name__ == "__main__":
    main()
