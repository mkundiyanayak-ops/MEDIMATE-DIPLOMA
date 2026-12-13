import os
import re
import subprocess
import uuid
from datetime import datetime, timezone

import imageio_ffmpeg

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VENV_BIN = os.path.join(BASE_DIR, ".venv", "bin")
FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
os.environ["PATH"] = f"{VENV_BIN}{os.pathsep}{os.path.dirname(FFMPEG_EXE)}{os.pathsep}{os.environ.get('PATH', '')}"

from flask import Flask, request, jsonify, session, send_file, send_from_directory
from flask_cors import CORS
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
from gtts import gTTS
import pyttsx3
import whisper
from pydub import AudioSegment

AudioSegment.converter = FFMPEG_EXE

from agent_orchestrator import MediMateAgentOrchestrator
from image_detector import analyze_image

FRONTEND_DIST = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend", "dist"))

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "medimate_dev_secret_key")
CORS(
    app,
    supports_credentials=True,
    origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5001",
        "http://localhost:5001",
    ],
)

# MongoDB setup
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
client = MongoClient(MONGO_URI)
db = client.medmate
chat_collection = db.chat_history
user_collection = db.users

# Directories
VOICE_DIR = os.path.join(BASE_DIR, "static", "voice")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(VOICE_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Voice output (TTS) and input (STT)
engine = pyttsx3.init()
whisper_model = whisper.load_model("base")

# Agentic AI + Transformer RAG Orchestrator
orchestrator = MediMateAgentOrchestrator()


def _verify_password(stored_pw: str, candidate_pw: str) -> bool:
    if stored_pw.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(stored_pw, candidate_pw)
    return stored_pw == candidate_pw


def _synthesize_voice(text: str) -> str:
    clean_text = re.sub(r"[*_`#]+", "", text).strip()
    filename = f"{uuid.uuid4()}.mp3"
    voice_path = os.path.join(VOICE_DIR, filename)
    try:
        tts = gTTS(text=clean_text[:1500], lang="en")
        tts.save(voice_path)
    except Exception:
        engine.save_to_file(clean_text[:1500], voice_path)
        engine.runAndWait()
    return f"/static/voice/{filename}"


# ---------- HEALTH & REACT SPA ROUTES ----------

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "rag_documents": len(orchestrator.rag.documents),
        "embedder_loaded": orchestrator.rag.embedder is not None,
        "faiss_enabled": orchestrator.rag.index is not None,
        "llm_model": os.getenv("OLLAMA_MODEL", "llama3.2"),
    })


@app.route("/")
def serve_spa():
    return send_from_directory(FRONTEND_DIST, "index.html")


@app.route("/assets/<path:filename>")
def serve_react_assets(filename):
    return send_from_directory(os.path.join(FRONTEND_DIST, "assets"), filename)


# ---------- AUTH API ----------

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400
    if user_collection.find_one({"username": username}):
        return jsonify({"error": "Username already exists"}), 409

    user_collection.insert_one({
        "username": username,
        "password": generate_password_hash(password),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    session["username"] = username
    return jsonify({"username": username}), 201


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    user = user_collection.find_one({"username": username})
    if user and _verify_password(user.get("password", ""), password):
        session["username"] = username
        return jsonify({"username": username})
    return jsonify({"error": "Invalid username or password"}), 401


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.pop("username", None)
    return jsonify({"ok": True})


@app.route("/api/auth/me", methods=["GET"])
def api_me():
    if "username" in session:
        return jsonify({"authenticated": True, "username": session["username"]})
    return jsonify({"authenticated": False, "username": None})


# ---------- CHAT, HISTORY & MULTIMODAL API ----------

@app.route("/api/history", methods=["GET", "DELETE"])
def api_history():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    if request.method == "DELETE":
        chat_collection.delete_many({"username": session["username"]})
        return jsonify({"ok": True})

    records = list(
        chat_collection.find(
            {"username": session["username"]},
            {
                "_id": 1,
                "user_message": 1,
                "bot_response": 1,
                "triage": 1,
                "sources": 1,
                "agent_steps": 1,
                "created_at": 1,
            },
        )
        .sort("created_at", 1)
        .limit(50)
    )
    return jsonify({"history": records})


@app.route("/api/chat", methods=["POST"])
def chat():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    try:
        if request.content_type and "multipart/form-data" in request.content_type:
            user_input = (request.form.get("message") or "").strip()
            with_voice = request.form.get("with_voice", "false").lower() == "true"
            image_finding = request.form.get("image_finding") or None

            if "image" in request.files and request.files["image"].filename:
                img_file = request.files["image"]
                filename = f"img_{uuid.uuid4()}_{img_file.filename}"
                filepath = os.path.join(UPLOAD_DIR, filename)
                img_file.save(filepath)
                try:
                    image_finding = analyze_image(filepath)
                finally:
                    if os.path.exists(filepath):
                        os.remove(filepath)
        else:
            data = request.get_json(silent=True) or {}
            user_input = (data.get("message") or "").strip()
            image_finding = data.get("image_finding")
            with_voice = bool(data.get("with_voice", False))

        if not user_input and image_finding:
            user_input = "Please provide a detailed visual and clinical analysis of this uploaded image."
        if not user_input:
            return jsonify({"error": "Message cannot be empty"}), 400

        username = session["username"]
        result = orchestrator.run(user_input, image_finding=image_finding)

        voice_url = None
        if with_voice:
            try:
                voice_url = _synthesize_voice(result["response"])
            except Exception as voice_err:
                print(f"TTS warning: {voice_err}")

        chat_id = str(uuid.uuid4())
        chat_collection.insert_one({
            "_id": chat_id,
            "username": username,
            "user_message": user_input,
            "bot_response": result["response"],
            "triage": result["triage"],
            "sources": result["sources"],
            "agent_steps": result["agent_steps"],
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

        return jsonify({
            "id": chat_id,
            "response": result["response"],
            "triage": result["triage"],
            "agent_steps": result["agent_steps"],
            "sources": result["sources"],
            "voice_url": voice_url,
        })
    except Exception as e:
        print(f"Error: {e}")
        return jsonify({"response": "Something went wrong. Please try again."}), 500


@app.route("/api/analyze-image", methods=["POST"])
def api_analyze_image():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if "image" not in request.files:
        return jsonify({"error": "No image file provided"}), 400

    img_file = request.files["image"]
    filename = f"img_{uuid.uuid4()}_{img_file.filename}"
    filepath = os.path.join(UPLOAD_DIR, filename)
    img_file.save(filepath)
    try:
        finding = analyze_image(filepath)
        return jsonify({"finding": finding, "filename": filename})
    finally:
        if os.path.exists(filepath):
            os.remove(filepath)


@app.route("/api/voice", methods=["POST"])
def voice_to_text():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if "audio" not in request.files:
        return jsonify({"error": "No audio file provided"}), 400

    audio_file = request.files["audio"]
    ext = os.path.splitext(audio_file.filename or "")[1] or ".webm"
    raw_path = os.path.join(UPLOAD_DIR, f"raw_{uuid.uuid4()}{ext}")
    wav_path = os.path.join(UPLOAD_DIR, f"conv_{uuid.uuid4()}.wav")
    audio_file.save(raw_path)

    try:
        subprocess.run(
            [FFMPEG_EXE, "-y", "-i", raw_path, "-ac", "1", "-ar", "16000", wav_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        result = whisper_model.transcribe(wav_path, fp16=False)
        text = (result.get("text") or "").strip()
        return jsonify({"text": text})
    except Exception as e:
        print(f"Voice transcription error: {e}")
        return jsonify({"error": f"Voice transcription failed: {str(e)}"}), 500
    finally:
        for p in (raw_path, wav_path):
            if os.path.exists(p):
                os.remove(p)


@app.route("/static/voice/<filename>")
def serve_voice(filename):
    return send_file(os.path.join(VOICE_DIR, filename), mimetype="audio/mpeg")


if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", 5001)))
