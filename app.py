"""
進入點。

  Render：  gunicorn app:app --workers 2 --threads 4 --timeout 60
  本機：    python app.py      （http://127.0.0.1:5001，讀 .env）

.env 只在本機用（load_dotenv 找不到檔案時什麼都不做）；Render 上的設定填在
Environment 頁面，見 README 的架設 SOP。
"""

from __future__ import annotations

from dotenv import load_dotenv

load_dotenv()

from server import create_app  # noqa: E402  先讀 .env 再建 app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)
