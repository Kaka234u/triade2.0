"""Loja VORTEX 7 rodando sozinha."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, redirect

from vortex7.routes import app as vortex7_bp, init_db

app = Flask(__name__)
secret = os.environ.get("SECRET_KEY")
if not secret:
    secret_file = Path(__file__).with_name(".session-secret")
    if not secret_file.exists():
        secret_file.write_text(secrets.token_hex(32), encoding="utf-8")
    secret = secret_file.read_text(encoding="utf-8").strip()
app.secret_key = secret
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=2), MAX_CONTENT_LENGTH=8 * 1024 * 1024)
app.register_blueprint(vortex7_bp, url_prefix="/vortex7")


@app.route("/")
def home():
    return redirect("/vortex7/")


with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
