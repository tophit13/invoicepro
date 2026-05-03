from flask import Flask, request, jsonify, render_template, session, redirect, url_for, flash
from openai import OpenAI
from dotenv import load_dotenv
from functools import wraps
import os
import json
import uuid
from database import init_db, log_message, get_sessions, get_session_messages

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-me-to-something-random")

client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com"
)

CONFIG_PATH = "config.json"

def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)

def save_config(config):
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)

init_db()


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def index():
    config = load_config()
    return render_template("index.html", config=config)


@app.route("/chat", methods=["POST"])
def chat():
    config = load_config()
    data = request.json
    history = data.get("history", [])
    user_message = data.get("message", "")
    session_id = data.get("session_id") or str(uuid.uuid4())

    if not user_message:
        return jsonify({"error": "No message provided"}), 400

    messages = [{"role": "system", "content": config["system_prompt"]}] + history + [
        {"role": "user", "content": user_message}
    ]

    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=messages,
        max_tokens=512
    )

    reply = response.choices[0].message.content
    log_message(session_id, "user", user_message)
    log_message(session_id, "assistant", reply)

    return jsonify({"reply": reply, "session_id": session_id})


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        config = load_config()
        if request.form.get("password") == config.get("admin_password", "admin123"):
            session["admin"] = True
            return redirect(url_for("admin_panel"))
        flash("Wrong password")
    return render_template("login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("admin_login"))


@app.route("/admin")
@admin_required
def admin_panel():
    config = load_config()
    sessions = get_sessions()
    return render_template("admin.html", config=config, sessions=sessions)


@app.route("/admin/save", methods=["POST"])
@admin_required
def admin_save():
    config = load_config()
    config["business_name"]  = request.form.get("business_name", config["business_name"])
    config["primary_color"]  = request.form.get("primary_color", config["primary_color"])
    config["logo_url"]       = request.form.get("logo_url", config["logo_url"])
    config["welcome_message"]= request.form.get("welcome_message", config["welcome_message"])
    config["system_prompt"]  = request.form.get("system_prompt", config["system_prompt"])
    new_pw = request.form.get("admin_password", "").strip()
    if new_pw:
        config["admin_password"] = new_pw
    save_config(config)
    flash("Settings saved successfully!")
    return redirect(url_for("admin_panel"))


@app.route("/admin/session/<session_id>")
@admin_required
def view_session(session_id):
    messages = get_session_messages(session_id)
    return jsonify([{"role": r, "content": c, "timestamp": t} for r, c, t in messages])


if __name__ == "__main__":
    app.run(debug=True)
