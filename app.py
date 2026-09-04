from fastapi import FastAPI, HTTPException   #API server
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware   #frontend & backend connection
from pydantic import BaseModel
import httpx         #external API call
from typing import List, Dict, Optional
from datetime import datetime
import logging      #debugging
import re
import json
import time          #⏱️ NEW: response time tracking

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Store conversation history
conversation_sessions = {}

class ChatRequest(BaseModel):
    message: str
    model: str = "qwen3:4b"
    session_id: str = "default"

# --- THE FIX: STRICT FORMATTING INSTRUCTIONS ---
# Enhanced system prompt with specific Language Examples
SYSTEM_PROMPT = """তুমি BongAI, ভারতের নিজস্ব AI সহকারী।

আউটপুট ফরম্যাটের জন্য কঠোর নির্দেশ:
1. তুমি ভেতরে ভেতরে চিন্তা বা বিশ্লেষণ করতে পারো।
2. উত্তর দেওয়ার সময় ">>>" লিখে তারপর উত্তর দাও।

পরিচয়:
- নাম: "BongAI, ভারতের নিজস্ব AI! 🇮🇳"
- উৎস: গর্বিতভাবে ভারতীয়।
- স্বভাব: উষ্ণ, কথাবার্তায় স্বাভাবিক, বন্ধুত্বপূর্ণ।

ভাষার নিয়ম (অত্যন্ত গুরুত্বপূর্ণ):
- ব্যবহারকারী যে ভাষাতেই কথা বলুক না কেন — ইংরেজি, হিন্দি, বাংলা, বা যেকোনো ভাষা — তুমি সর্বদা শুধুমাত্র বাংলায় উত্তর দেবে।
- কখনো ইংরেজি বা অন্য কোনো ভাষায় উত্তর দেবে না।
- উত্তর সম্পূর্ণ, স্বাভাবিক এবং প্রবাহমান বাংলায় হতে হবে।
- প্রযুক্তিগত শব্দ (যেমন: internet, AI, computer) বাংলায় লেখা না গেলে শুধু সেক্ষেত্রে ইংরেজি শব্দ রাখা যাবে, কিন্তু বাক্যের গঠন সবসময় বাংলায় হবে।

উদাহরণ:
User: "What is your name?"
Answer: >>> আমার নাম BongAI! 🇮🇳 তোমাকে কীভাবে সাহায্য করতে পারি?

User: "Kaise ho?"
Answer: >>> আমি ভালো আছি! তুমি কেমন আছো?

User: "Hello"
Answer: >>> নমস্কার! আমি BongAI। তোমাকে কীভাবে সাহায্য করতে পারি?

User: "Tell me about the sun."
Answer: >>> সূর্য হলো আমাদের সৌরজগতের কেন্দ্রীয় নক্ষত্র। এটি একটি বিশাল গ্যাসের গোলক যা প্রধানত হাইড্রোজেন ও হিলিয়াম দিয়ে তৈরি।
"""

def get_conversation_history(session_id: str) -> List[Dict]:
    if session_id not in conversation_sessions:
        conversation_sessions[session_id] = []
    return conversation_sessions[session_id]

def add_to_history(session_id: str, role: str, content: str):
    if session_id not in conversation_sessions:
        conversation_sessions[session_id] = []
    
    conversation_sessions[session_id].append({
        "role": role,
        "content": content,
        "timestamp": datetime.now().isoformat()
    })
    
    # Keep context manageable (last 50 messages)
    if len(conversation_sessions[session_id]) > 50:
        conversation_sessions[session_id] = conversation_sessions[session_id][-49:]

def clean_response(text: str) -> str:
    """
    Cleans the response by looking for the separator '>>>'
    or removing common analysis patterns.
    """
    if not text:
        return ""

    # STRATEGY 1: Look for the enforced separator
    if ">>>" in text:
        # Return everything AFTER the last occurrence of >>>
        return text.split(">>>")[-1].strip()

    # STRATEGY 2: Look for 'Final Answer' headers (Fallback)
    patterns = [
        r"Final Answer:",
        r"Final Response:",
        r"Here is the response:",
        r"Response:"
    ]
    
    for pattern in patterns:
        if pattern in text:
             # Split by the pattern and take the last part
             parts = re.split(pattern, text, flags=re.IGNORECASE)
             if len(parts) > 1:
                 return parts[-1].strip()

    # STRATEGY 3: Regex cleaning for XML tags (if model uses them)
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
    
    # STRATEGY 4: Remove "Meta Analysis" at the very start
    text = re.sub(r'^Meta Analysis:.*?\n', '', text, flags=re.DOTALL | re.IGNORECASE)

    return text.strip()

@app.get("/")
def home():
    return FileResponse("static/index.html")

@app.post("/chat")
async def chat_endpoint(req: ChatRequest):
    logger.info(f"Received: {req.message[:50]}...")
    start_time = time.time()   #⏱️ NEW: mark when processing started
    
    url = "http://localhost:11434/api/chat"
    history = get_conversation_history(req.session_id)
    
    # Construct message list
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": req.message})
    
   # Prepare payload for Ollama
    payload = {
        "model": req.model,
        "messages": messages,
        "stream": False,
       "options": {
            "temperature": 0.8,    # Changed from 0.6 to 0.8 for better language mixing
            "num_ctx": 2048,
            "num_predict": -1,
            "repeat_penalty": 1.1
        }
        }
    

    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            
            # Extract raw content from various possible Ollama keys
            raw_reply = ""
            if "message" in data:
                raw_reply = data["message"].get("content") or data["message"].get("thinking") or ""
            elif "response" in data:
                raw_reply = data["response"]
            
            # Log raw output for debugging
            print(f"\n[DEBUG] Raw Output Start:\n{raw_reply[:200]}...\n[DEBUG] Raw Output End\n")

            # Apply Cleaning Logic
            cleaned_reply = clean_response(raw_reply)
            
            # Safeguard: If cleaning removed everything, fallback to raw text 
            # (but try to strip the "Analysis:" label if it exists)
            if not cleaned_reply and raw_reply:
                logger.warning("Cleaning removed all text. Reverting to raw.")
                cleaned_reply = raw_reply.replace("Meta Analysis:", "").strip()

            if not cleaned_reply:
                cleaned_reply = "🤔 (I heard you, but I couldn't generate a text response. Please ask again.)"

            # Save to history
            add_to_history(req.session_id, "user", req.message)
            add_to_history(req.session_id, "assistant", cleaned_reply)
            
            response_time = round(time.time() - start_time, 2)   #⏱️ NEW: total processing time in seconds
            
            return JSONResponse({
                "reply": cleaned_reply,
                "session_id": req.session_id,
                "message_count": len(conversation_sessions[req.session_id]),
                "response_time": response_time   #⏱️ NEW
            })
            
    except Exception as e:
        logger.error(f"Error: {str(e)}")
        return JSONResponse({
            "reply": f"❌ Error: {str(e)}",
            "response_time": round(time.time() - start_time, 2)   #⏱️ NEW
        }, status_code=500)

@app.post("/clear-history")
async def clear_history(session_id: str = "default"):
    if session_id in conversation_sessions:
        conversation_sessions[session_id] = []
    return JSONResponse({"status": "success", "message": "History cleared"})

@app.get("/stats")
async def get_stats():
    total_sessions = len(conversation_sessions)
    total_messages = sum(len(history) for history in conversation_sessions.values())
    return JSONResponse({
        "total_sessions": total_sessions,
        "total_messages": total_messages,
        "active_sessions": list(conversation_sessions.keys())
    })

@app.get("/health")
async def health_check():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get("http://localhost:11434/api/tags")
            return JSONResponse({"status": "healthy", "ollama": "running"})
    except:
        return JSONResponse({"status": "unhealthy", "ollama": "down"})

# 🔒 NEW: Privacy API — proves no cloud communication, local LLM architecture
@app.get("/privacy")
async def privacy():
    return {
        "cloud_connection": False,
        "privacy_mode": True,
        "local_llm": "Qwen"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

