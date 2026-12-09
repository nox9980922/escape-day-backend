"""API 路由。每個檔案一個 Blueprint，在 register() 裡統一註冊。"""

from __future__ import annotations


def register(app) -> None:
    from routes import auth, catalog, rooms, system, trips

    for module in (system, auth, catalog, rooms, trips):
        app.register_blueprint(module.bp)
