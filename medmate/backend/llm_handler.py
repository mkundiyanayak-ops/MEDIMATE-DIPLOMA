import os
from ollama import Client

# Initialize Ollama client
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
ollama_client = Client(host=OLLAMA_HOST)


def generate_response(prompt, system_prompt=None):
    """Generate a response from the local Ollama LLM."""
    try:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = ollama_client.chat(
            model=OLLAMA_MODEL,
            messages=messages,
        )
        return response["message"]["content"]
    except Exception as e:
        return f"⚠️ Error generating response: {str(e)}"
