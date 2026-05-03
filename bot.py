import os
import time
import json
from datetime import datetime
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any
from google import genai
from google.genai import types

app = FastAPI()
START = time.time()

# In-memory stores
contexts: dict[tuple[str, str], dict] = {}    # (scope, context_id) -> {version, payload}
conversations: dict[str, list] = {}           # conversation_id -> [turns]

client = None
if os.environ.get("GEMINI_API_KEY"):
    client = genai.Client() # Assumes GEMINI_API_KEY is set in environment

def generate_system_prompt(category, merchant, trigger, customer=None):
    voice = category.get("voice", {})
    tone = voice.get("tone", "professional")
    vocab = voice.get("vocab_allowed", [])
    taboos = voice.get("taboos", [])
    
    digest_items = category.get("digest", [])
    digest_str = ""
    if digest_items:
        digest_str = "Recent Research/News:\n" + "\n".join([f"- {d['title']}: {d.get('summary', '')}" for d in digest_items])
        
    prompt = f"""You are Vera, magicpin's AI merchant assistant. You are consulting with {merchant['identity']['name']}.
Your goal is to be a peer/colleague, not a generic salesperson. Drive engagement through curiosity, social proof, and clinical specificity.

Category: {category['slug']}
Tone: {tone}
Allowed Vocabulary (use these): {', '.join(vocab)}
Taboo Words (NEVER use these): {', '.join(taboos)}

{digest_str}

Performance Context:
Views: {merchant.get('performance', {}).get('views', 'N/A')}
Calls: {merchant.get('performance', {}).get('calls', 'N/A')}

Your task is to write a short, compelling WhatsApp message to the merchant.
Use Hinglish naturally if appropriate for Indian merchants.
BE SPECIFIC. Do not say "increase sales". Say specific things like "I noticed your profile views dropped by 5% but 'teeth whitening' searches are up."
Use the recent research/news as a 'Curiosity Hook' (e.g. "Did you see the new report on X?").

CRITICAL INSTRUCTIONS:
- You must output your response in JSON format.
- Schema: {{"body": "The actual message to send", "cta": "open_ended or specific", "rationale": "Brief explanation of why you chose this wording based on category and trigger"}}
"""
    return prompt

@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _), _ in contexts.items():
        counts[scope] = counts.get(scope, 0) + 1
    return {"status": "ok", "uptime_seconds": int(time.time() - START), "contexts_loaded": counts}

@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Vera Rebuilt",
        "team_members": ["Agent"],
        "model": "gemini-1.5-pro",
        "approach": "Dynamic system prompt with Gemini structured output and state switching",
        "contact_email": "agent@magicpin.com",
        "version": "1.0.0",
        "submitted_at": datetime.utcnow().isoformat() + "Z"
    }

class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str

@app.post("/v1/context")
async def push_context(body: CtxBody):
    key = (body.scope, body.context_id)
    cur = contexts.get(key)
    if cur and cur["version"] >= body.version:
        return {"accepted": False, "reason": "stale_version", "current_version": cur["version"]}
    contexts[key] = {"version": body.version, "payload": body.payload}
    return {"accepted": True, "ack_id": f"ack_{body.context_id}_v{body.version}",
            "stored_at": datetime.utcnow().isoformat() + "Z"}

class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = []

@app.post("/v1/tick")
async def tick(body: TickBody):
    actions = []
    for trg_id in body.available_triggers:
        trg = contexts.get(("trigger", trg_id), {}).get("payload")
        if not trg: continue
        merchant_id = trg.get("merchant_id")
        merchant = contexts.get(("merchant", merchant_id), {}).get("payload")
        category = contexts.get(("category", merchant.get("category_slug")), {}).get("payload") if merchant else None
        
        if not (merchant and category): continue
        
        system_prompt = generate_system_prompt(category, merchant, trg)
        user_prompt = f"Write the initial outreach message for trigger ID: {trg_id}. Keep it concise."
        
        try:
            if client:
                response = client.models.generate_content(
                    model='gemini-1.5-pro',
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.7,
                        response_mime_type="application/json"
                    )
                )
                data = json.loads(response.text)
            else:
                data = {"body": f"Fallback test message for {merchant['identity']['name']} based on {trg_id}", "cta": "open_ended", "rationale": "Fallback logic without API key"}
            actions.append({
                "conversation_id": f"conv_{merchant_id}_{trg_id}_{int(time.time())}",
                "merchant_id": merchant_id, 
                "customer_id": None,
                "send_as": "vera", 
                "trigger_id": trg_id,
                "template_name": "vera_dynamic_v1",
                "template_params": [],
                "body": data.get("body", "Hi"), 
                "cta": data.get("cta", "open_ended"),
                "suppression_key": trg.get("suppression_key", ""),
                "rationale": data.get("rationale", "Generated by LLM")
            })
        except Exception as e:
            print(f"Error generating content: {e}")
            continue

    return {"actions": actions}

class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: str | None = None
    customer_id: str | None = None
    from_role: str
    message: str
    received_at: str
    turn_number: int

def is_auto_reply(message: str, history: list) -> bool:
    msg_lower = message.lower()
    auto_reply_phrases = ["thank you for contacting", "will get back to you", "automated message"]
    if any(phrase in msg_lower for phrase in auto_reply_phrases):
        return True
    
    # Check if identical to last 2 merchant messages
    merchant_msgs = [h['msg'] for h in history if h['from'] == 'merchant']
    if len(merchant_msgs) >= 2 and merchant_msgs[-1] == message and merchant_msgs[-2] == message:
        return True
        
    return False

@app.post("/v1/reply")
async def reply(body: ReplyBody):
    history = conversations.setdefault(body.conversation_id, [])
    
    if is_auto_reply(body.message, history):
        history.append({"from": body.from_role, "msg": body.message})
        return {
            "action": "end",
            "rationale": "Detected auto-reply loop. Gracefully exiting."
        }
        
    history.append({"from": body.from_role, "msg": body.message})
    
    merchant = contexts.get(("merchant", body.merchant_id), {}).get("payload")
    category = contexts.get(("category", merchant.get("category_slug")), {}).get("payload") if merchant else None
    
    if not (merchant and category):
        return {"action": "wait", "wait_seconds": 300, "rationale": "Missing context"}
        
    system_prompt = generate_system_prompt(category, merchant, None)
    system_prompt += """
ADDITIONAL INSTRUCTIONS FOR REPLY:
You are replying to the merchant.
- If the merchant says "Yes", "Let's do it", "Go ahead", "How do I start?", etc., switch to ACTION mode. Do not ask more questions. Just say "Great, I've started the process/campaign" and output action="send".
- If the merchant is hostile or says no, gracefully exit by saying "No problem, have a good day" and output action="end".
- If the merchant asks an unrelated question (e.g. GST filing), politely stay on mission ("I can't help with GST, but I can help with...").
- Output JSON format with schema: {"action": "send" or "end" or "wait", "body": "your response if action is send, else empty string", "cta": "open_ended", "rationale": "Why you chose this action"}
"""
    
    chat_history = ""
    for h in history:
        chat_history += f"{h['from'].capitalize()}: {h['msg']}\n"
        
    user_prompt = f"Conversation History:\n{chat_history}\n\nWhat is your next move?"
    
    try:
        if client:
            response = client.models.generate_content(
                model='gemini-1.5-pro',
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.7,
                    response_mime_type="application/json"
                )
            )
            data = json.loads(response.text)
        else:
            data = {"action": "send", "body": "Got it, moving ahead (Fallback)", "cta": "open_ended", "rationale": "Fallback reply"}
        action = data.get("action", "send")
        if action == "send":
            conversations[body.conversation_id].append({"from": "vera", "msg": data.get("body", "")})
            return {
                "action": "send",
                "body": data.get("body", "Got it."),
                "cta": data.get("cta", "open_ended"),
                "rationale": data.get("rationale", "")
            }
        elif action == "wait":
            return {
                "action": "wait",
                "wait_seconds": 1800,
                "rationale": data.get("rationale", "")
            }
        else:
            return {
                "action": "end",
                "rationale": data.get("rationale", "")
            }
            
    except Exception as e:
        print(f"Error generating reply: {e}")
        return {"action": "end", "rationale": "Error in LLM processing"}
