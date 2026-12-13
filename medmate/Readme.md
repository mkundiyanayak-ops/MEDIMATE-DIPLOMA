# MediMate AI — Agentic RAG Healthcare Assistant

A full-stack healthcare assistant powered by **React + Vite**, **Flask**, **Agentic AI**, **Transformer RAG (`all-MiniLM-L6-v2` + FAISS)**, **Ollama (`llama3.2`)**, **OpenAI Whisper / pyttsx3**, **OpenCV**, and **MongoDB**.

![MediMate Architecture](./image.png)

## Project Structure

```
MEDIMATE/medmate/
├── image.png                      # System architecture & data flow diagram
├── Procfile                       # Process entrypoint
├── backend/
│   ├── app.py                     # Flask REST API & SPA server
│   ├── agent_orchestrator.py      # Multi-step Agentic AI (Triage -> RAG -> Synthesis)
│   ├── rag_engine.py              # SentenceTransformer + FAISS vector retrieval
│   ├── llm_handler.py             # Ollama local LLM client
│   ├── image_detector.py          # OpenCV image exposure/redness analyzer
│   ├── data/medical_knowledge.json# Grounded clinical guidelines KB
│   └── requirements.txt           # Python dependencies
└── frontend/
    ├── package.json               # React + Vite dependencies
    ├── vite.config.js             # Dev proxy to Flask (:5001)
    └── src/                       # Reactive React UI
```

## Running the Application

1. **Prerequisites**: Ensure MongoDB (`mongod`) and Ollama (`ollama serve` with `llama3.2`) are running.
2. **Start the Backend (serves built React UI + API on port 5001)**:
   ```bash
   cd backend
   .venv/bin/python -m flask --app app run --host 127.0.0.1 --port 5001
   ```
3. **Optional — React Dev Mode (hot reload on port 5173)**:
   ```bash
   cd frontend
   npm run dev
   ```
