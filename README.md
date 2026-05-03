# Vera Rebuilt - AI Merchant Assistant

## Overview
This repository contains the rebuilt version of **Vera**, magicpin's AI merchant assistant. The goal was to build a WhatsApp chatbot capable of highly specific, category-aware, and compulsion-driven conversations with merchants.

## Approach & Architecture
We used a **Dynamic System Prompting** approach, built on **FastAPI** and the **Google Gemini API** (using `google-genai`).

1. **Stateful Context:** 
   The bot maintains an in-memory dictionary of all pushed contexts (Category, Merchant, Customer, Trigger) and conversation histories. 

2. **Dynamic System Prompt (The Composer):**
   Instead of a generic prompt, the composer function `generate_system_prompt()` constructs a dynamic system prompt based on the specific `CategoryContext`.
   - **Voice Match:** It explicitly uses the `tone`, `vocab_allowed`, and strictly avoids `taboos` based on the category.
   - **Curiosity Hooks:** It integrates the `digest` items as recent research or news to be used as hooks in the messages.
   - **Performance Anchor:** It includes the `MerchantContext` performance metrics (e.g., Views, Calls) to ensure specificity and avoid generic copy.

3. **Auto-Reply Filter:**
   In the `/v1/reply` endpoint, the bot intercepts auto-replies before they reach the LLM. It detects canned phrases ("automated message", "thank you for contacting") or repeated verbatim messages from the merchant. If detected, it exits gracefully with `action: end`.

4. **Intent Handoff / State Switcher:**
   The `reply` endpoint adds specific situational instructions to the LLM. If the merchant signals intent (e.g., "Yes", "Let's do it"), the LLM is instructed to immediately switch to ACTION mode ("Great, I've started the process") and output `action: send`, rather than looping back to qualifying questions.

## Execution Requirements
To run this application locally against the judge simulator, you need to provide a `GEMINI_API_KEY`.
1. Install dependencies: `pip install fastapi uvicorn pydantic google-genai`
2. Set API Key: `export GEMINI_API_KEY="your_api_key_here"`
3. Run the bot: `uvicorn bot:app --port 8080`
4. In another terminal, run the judge: `python judge_simulator.py`

*(Note: The codebase has fallback logic enabled if no API key is found so that it does not crash, but an API key is required for full functionality.)*

## Tradeoffs Made
1. **In-Memory Store vs Persistent DB:** 
   We used Python dictionaries for state management to optimize for speed and simplicity in this challenge. In a real-world scenario, this would be replaced by Redis (for session state) and PostgreSQL/MongoDB (for long-term context).
2. **Generative vs Template-Based Logic:** 
   We relied heavily on the LLM's reasoning for determining the `action` and `body` instead of strict rule-based state machines. While this improves conversation flow and adaptability, it could increase latency and cost at scale.
3. **LLM Provider:**
   We utilized the `google-genai` SDK with Gemini 1.5 Pro. It provides excellent reasoning for intent detection, but the logic can easily be swapped for Claude 3.5 Sonnet or GPT-4o by changing the client configuration in `bot.py`.
