import os
import re
import json
import random
import logging
from typing import Dict, List, Tuple
import torch
import torch.nn.functional as F
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from langdetect import detect, DetectorFactory
from transformers import AutoTokenizer, AutoModel

TRANSLATOR_BACKEND = None
try:
    from deep_translator import GoogleTranslator as DeepGoogleTranslator
    TRANSLATOR_BACKEND = "deep-translator"
except Exception:
    try:
        from googletrans import Translator as GoogletransTranslator
        TRANSLATOR_BACKEND = "googletrans"
    except Exception:
        TRANSLATOR_BACKEND = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
DetectorFactory.seed = 0
app = FastAPI(title="NextGen Indic Multilingual Chatbot")

@app.get("/", response_class=HTMLResponse)
def root():
    if os.path.exists("static/index.html"):
        return FileResponse("static/index.html")
    return HTMLResponse("<h3>Chatbot running!</h3><p>UI not found.</p>")

class ChatRequest(BaseModel):
    message: str

INTENTS_PATH = "intents.json"
if not os.path.exists(INTENTS_PATH):
    logging.error("intents.json not found.")
    INTENTS = []
else:
    with open(INTENTS_PATH, "r", encoding="utf-8") as f:
        INTENTS = json.load(f).get("intents", [])

MODEL_NAME = "ai4bharat/indic-bert-v2"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
tokenizer = None
model = None
INTENT_EMBEDDINGS: Dict[str, torch.Tensor] = {}
INTENT_TAGS: List[str] = []
MODEL_READY = False

def safe_translate(text: str, src: str = "auto", dest: str = "en") -> str:
    if not text or src == dest:
        return text
    try:
        if TRANSLATOR_BACKEND == "deep-translator":
            return DeepGoogleTranslator(source=src, target=dest).translate(text)
        elif TRANSLATOR_BACKEND == "googletrans":
            translator = GoogletransTranslator()
            res = translator.translate(text, src=src if src != "auto" else "auto", dest=dest)
            return res.text
    except Exception as e:
        logging.warning(f"Translation failed ({src}->{dest}): {e}")
    return text

def get_embedding(text: str) -> torch.Tensor:
    global tokenizer, model
    if model is None or tokenizer is None:
        dummy_size = 768
        if model is not None and hasattr(model.config, "hidden_size"):
            dummy_size = model.config.hidden_size
        return torch.zeros((1, dummy_size), device=DEVICE)
    if not text:
        return torch.zeros((1, model.config.hidden_size), device=DEVICE)
    inputs = tokenizer(text, return_tensors="pt", truncation=True, padding=True).to(DEVICE)
    with torch.no_grad():
        out = model(**inputs)
        emb = out.last_hidden_state.mean(dim=1)
        emb = F.normalize(emb, p=2, dim=1)
        return emb

def build_intent_embeddings():
    global INTENT_EMBEDDINGS, INTENT_TAGS
    INTENT_EMBEDDINGS = {}
    INTENT_TAGS = []
    logging.info("Building intent embeddings...")
    for intent in INTENTS:
        tag = intent.get("tag")
        patterns = intent.get("patterns", [])
        if not tag:
            continue
        pattern_embs = [get_embedding(normalize_text_for_intent(p)) for p in patterns]
        if not pattern_embs:
            avg = get_embedding(tag)
        else:
            stacked = torch.cat(pattern_embs, dim=0)
            avg = F.normalize(stacked.mean(dim=0, keepdim=True), p=2, dim=1)
        INTENT_EMBEDDINGS[tag] = avg
        INTENT_TAGS.append(tag)
    logging.info(f"Built embeddings for {len(INTENT_TAGS)} intents.")

CODE_SWITCH_MAP = {
    "namaste": "hello",
    "kaise ho": "how are you",
    "main thik hoon": "i am fine",
    "tum kya kar rahe ho": "what are you doing",
    "phir milenge": "bye",
    "acha": "good",
    "kemon acho": "how are you",
    "ami bhalo achi": "i am fine",
    "bhalo achen": "how are you",
    "ki korcho": "what are you doing",
    "biday": "bye",
    "valo": "good",
    "kaise": "how",
    "kemon": "how",
    "thik": "fine",
    "bhalo": "good",
}

def normalize_text_for_intent(msg: str) -> str:
    if not msg:
        return ""
    msg = msg.strip().lower()
    for k, v in CODE_SWITCH_MAP.items():
        msg = re.sub(r'\b' + re.escape(k) + r'\b', v, msg)
    msg = re.sub(r'\s+', ' ', msg).strip()
    return msg

def detect_lang(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return "en"
    if re.search(r'[\u0980-\u09FF]', t):
        return "bn"
    if re.search(r'[\u0900-\u097F]', t):
        return "hi"
    lower = t.lower()
    if any(tok in lower for tok in ["kaise", "kemon", "bhalo", "ami", "thik", "acha", "korcho", "namaste"]):
        return "mixed"
    try:
        val = detect(t)
        return val if val else "en"
    except Exception:
        return "en"

def match_intent_by_embedding(user_text: str) -> Tuple[str, float]:
    if not INTENT_EMBEDDINGS:
        return "unknown", 0.0
    user_emb = get_embedding(normalize_text_for_intent(user_text))
    best_tag = "unknown"
    best_score = -1.0
    for tag, emb in INTENT_EMBEDDINGS.items():
        score = float(torch.cosine_similarity(user_emb, emb).item())
        if score > best_score:
            best_score = score
            best_tag = tag
    conf = max(0.0, (best_score + 1.0) / 2.0)
    return best_tag, conf

def rule_based_intent(msg_en: str) -> Tuple[str, float]:
    msg = msg_en.lower()
    for intent in INTENTS:
        for pattern in intent.get("patterns", []):
            if pattern.lower() in msg:
                return intent["tag"], 0.95
    return "unknown", 0.0

def get_response_for_intent(tag: str, lang: str) -> str:
    intent_data = next((i for i in INTENTS if i.get("tag") == tag), None)
    if not intent_data:
        fallback = random.choice(["I'm not sure I understand 🤔", "Can you rephrase that?", "Sorry, I didn't get that."])
        if lang in ["hi", "bn"]:
            if lang == "hi":
                return "माफ़ कीजिए, समझ नहीं पाया।"
            if lang == "bn":
                return "দুঃখিত, বুঝতে পারিনি।"
        return fallback
    responses = intent_data.get("responses", {})
    if lang in responses:
        return random.choice(responses[lang])
    reply_en = random.choice(responses.get("en", ["I'm not sure I understand 🤔"]))
    if lang in ("hi", "bn"):
        translated = safe_translate(reply_en, src="en", dest=lang)
        return translated
    return reply_en

@app.on_event("startup")
def load_model_and_cache():
    global tokenizer, model, MODEL_READY
    try:
        logging.info("Loading IndicBERT tokenizer & model...")
        tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        model = AutoModel.from_pretrained(MODEL_NAME).to(DEVICE)
        MODEL_READY = True
        logging.info(f"Model loaded on {DEVICE}: {MODEL_NAME}")
        build_intent_embeddings()
    except Exception as e:
        MODEL_READY = False
        logging.exception(f"Failed to load IndicBERT model: {e}")

@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    global MODEL_READY
    user_msg = (req.message or "").strip()
    if not user_msg:
        return {"response": "Please say something!", "intent": "unknown", "detected_lang": "en", "confidence": 0.0}
    detected = detect_lang(user_msg)
    normalized = normalize_text_for_intent(user_msg)
    msg_for_model = normalized
    if not MODEL_READY:
        try:
            msg_for_model = safe_translate(normalized, src="auto", dest="en")
        except Exception:
            msg_for_model = normalized
    best_tag, confidence = "unknown", 0.0
    if MODEL_READY:
        try:
            best_tag, confidence = match_intent_by_embedding(msg_for_model)
        except Exception as e:
            logging.warning(f"Embedding intent match error: {e}")
            MODEL_READY = False
    if (not MODEL_READY) or (confidence < 0.4):
        best_tag, confidence = rule_based_intent(msg_for_model)
    logging.info(f"[{detected}] {user_msg} -> intent: {best_tag} (conf={confidence:.3f})")
    response_text = get_response_for_intent(best_tag, detected)
    return {"response": response_text, "intent": best_tag, "detected_lang": detected, "confidence": round(confidence, 3)}

@app.get("/health")
def health():
    return {"status": "ok", "model_ready": MODEL_READY, "device": DEVICE, "intents": len(INTENT_TAGS)}

@app.post("/reload_intents")
def reload_intents():
    global INTENTS
    if os.path.exists(INTENTS_PATH):
        with open(INTENTS_PATH, "r", encoding="utf-8") as f:
            INTENTS = json.load(f).get("intents", [])
        build_intent_embeddings()
        return {"status": "ok", "intents_loaded": len(INTENT_TAGS)}
    return {"status": "error", "reason": "intents.json missing"}
