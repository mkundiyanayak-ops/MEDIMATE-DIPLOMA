from rag_engine import MedicalRAGEngine
from llm_handler import generate_response

RED_FLAG_KEYWORDS = [
    "chest pain",
    "can't breathe",
    "difficulty breathing",
    "shortness of breath",
    "unconscious",
    "severe bleeding",
    "stroke",
    "slurred speech",
    "numbness on one side",
    "anaphylaxis",
    "suicidal",
]


class MediMateAgentOrchestrator:
    """
    Agentic AI Orchestrator coordinating:
      1. Triage & Intent Classification Agent
      2. Transformer RAG Retrieval Tool
      3. Grounded LLM Synthesis & Safety Guardrail Agent
    """

    def __init__(self):
        self.rag = MedicalRAGEngine()

    def _triage_agent(self, user_query: str) -> dict:
        q = user_query.lower()
        if any(kw in q for kw in RED_FLAG_KEYWORDS):
            return {
                "urgency": "HIGH (Emergency Red Flag)",
                "intent": "emergency_triage",
            }
        if any(w in q for w in ["fever", "pain", "cough", "rash", "headache", "nausea", "vomit", "symptom"]):
            return {
                "urgency": "MODERATE (Symptom Guidance)",
                "intent": "symptom_check",
            }
        return {
            "urgency": "LOW (Wellness & Prevention)",
            "intent": "wellness_advice",
        }

    def run(self, user_query: str, image_finding: str = None) -> dict:
        steps = []

        # Step 1: Triage Agent
        triage = self._triage_agent(user_query)
        steps.append({
            "agent": "Triage & Intent Agent",
            "status": "completed",
            "detail": f"Intent: {triage['intent']} | Urgency: {triage['urgency']}",
        })

        # Step 2: RAG Retrieval Tool (SentenceTransformer + FAISS)
        rag_query = f"{user_query} {image_finding}".strip() if image_finding else user_query
        retrieved_docs = self.rag.retrieve(rag_query, top_k=3)
        steps.append({
            "agent": "Transformer RAG Retriever",
            "status": "completed",
            "detail": f"Retrieved {len(retrieved_docs)} grounded clinical guidelines",
        })

        context_blocks = "\n".join(
            f"- [{d['category']} - {d['title']}] (score={d['score']}): {d['content']}"
            for d in retrieved_docs
        )

        # Step 3: Optional Vision Tool context
        vision_context = ""
        if image_finding:
            vision_context = f"\nUploaded Image Observation: {image_finding}\n"
            steps.append({
                "agent": "Vision Context Tool",
                "status": "completed",
                "detail": image_finding,
            })

        # Step 4: Synthesis & Safety Guardrail Agent
        if image_finding:
            format_instructions = (
                "Format your response using these exact markdown section headings:\n"
                "### Visual Image Analysis\n"
                "(Provide a thorough, descriptive explanation of the visual cues observed in the uploaded image and how they relate to the user's symptoms.)\n\n"
                "### Combined Clinical Assessment\n"
                "(Synthesize the image observations, the user's text description, and the retrieved RAG guidelines.)\n\n"
                "### Recommended Care Steps\n"
                "(Provide clear numbered steps for safe home care and symptom relief.)\n\n"
                "### When to Seek Medical Attention\n"
                "(List warning signs requiring a doctor or urgent care, and include a brief medical disclaimer.)"
            )
        else:
            format_instructions = (
                "Format your response using these exact markdown section headings:\n"
                "### Clinical Assessment\n"
                "(Summarize the likely context based on the user's symptoms and retrieved RAG guidelines.)\n\n"
                "### Recommended Care Steps\n"
                "(Provide clear numbered steps for safe care and relief.)\n\n"
                "### When to Seek Medical Attention\n"
                "(List red-flag warning signs requiring medical care, and include a brief medical disclaimer.)"
            )

        system_prompt = (
            "You are MediMate, an empathetic, evidence-grounded healthcare assistant. "
            "Use the retrieved clinical guidelines below to write a well-structured, descriptive response. "
            "If urgency is HIGH, advise immediate emergency medical care first.\n\n"
            f"{format_instructions}"
        )

        augmented_prompt = (
            f"Triage Level: {triage['urgency']}\n"
            f"Retrieved Medical Guidelines (RAG):\n{context_blocks}\n"
            f"{vision_context}\n"
            f"User Question: {user_query}"
        )

        answer = generate_response(augmented_prompt, system_prompt=system_prompt)
        steps.append({
            "agent": "Synthesis & Safety Agent",
            "status": "completed",
            "detail": "Generated grounded response with safety guardrails",
        })

        return {
            "response": answer,
            "triage": triage,
            "agent_steps": steps,
            "sources": [
                {
                    "id": d["id"],
                    "category": d["category"],
                    "title": d["title"],
                    "score": d["score"],
                }
                for d in retrieved_docs
            ],
        }
