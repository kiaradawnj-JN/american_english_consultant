
import os
import sys
import json
import asyncio
import uuid
import logging
from flask import Flask, request, abort, send_from_directory
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (
    MessageEvent, TextMessage, TextSendMessage, AudioSendMessage
)
import google.generativeai as genai
import edge_tts
from dotenv import load_dotenv
from pyngrok import ngrok

# Load environment variables
load_dotenv()

# Configure Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Set ngrok authtoken
NGROK_AUTHTOKEN = os.getenv("NGROK_AUTHTOKEN")
if NGROK_AUTHTOKEN:
    ngrok.set_auth_token(NGROK_AUTHTOKEN)

# LINE Bot Credentials
CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET")

if not CHANNEL_ACCESS_TOKEN or not CHANNEL_SECRET:
    logger.error("Missing LINE Channel Access Token or Secret")
    sys.exit(1)

line_bot_api = LineBotApi(CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(CHANNEL_SECRET)

# Gemini Configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    logger.error("Missing GEMINI_API_KEY")
    sys.exit(1)

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash') # Switch to 2.5 Flash for better stability

# Static Directory
STATIC_DIR = os.path.join(os.getcwd(), "static")
if not os.path.exists(STATIC_DIR):
    os.makedirs(STATIC_DIR)

from gtts import gTTS

async def generate_audio_file(text, voice, filename, rate="0%"):
    if not os.path.exists(STATIC_DIR):
        os.makedirs(STATIC_DIR)
    file_path = os.path.join(STATIC_DIR, filename)
    logger.info(f"Generating audio to: {file_path}")

    # Try 1: Edge-TTS (Better Quality & Speed Control)
    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(file_path)
        logger.info(f"Edge-TTS Audio generated successfully: {file_path}")
        return True
    except Exception as e:
        logger.warning(f"Edge-TTS failed ({e}), switching to gTTS fallback...", exc_info=True)
        
        # Try 2: gTTS (Standard Google TTS, reliable but simplistic)
        try:
            # Determining language code based on voice/context
            lang = 'zh-TW' if "zh-TW" in voice else 'en'
            tts = gTTS(text=text, lang=lang)
            tts.save(file_path)
            logger.info(f"gTTS Audio generated successfully: {file_path}")
            return True
        except Exception as e2:
            logger.error(f"FATAL: Both TTS engines failed. gTTS Error: {e2}", exc_info=True)
            return False


# Generation Config
generation_config = {
  "temperature": 0.7,
  "top_p": 0.95,
  "top_k": 64,
  "max_output_tokens": 8192,
  "response_mime_type": "application/json",
}

def get_gemini_response(user_text):
    prompt = f"""
    You are an American English consultant. 
    Analyze the following text: "{user_text}"
    
    Provide the output in this specific JSON format:
    {{
        "casual": "Colloquial/Slang American English version",
        "formal": "Polite/Business English version",
        "vocabulary": [
            {{"word": "word1", "meaning": "Traditional Chinese meaning", "usage": "Example sentence"}}
        ],
        "pronunciation_tips": ["Tip 1", "Tip 2"],
        "audio_script": "A script for teaching this content in Traditional Chinese"
    }}
    Ensure all explanations are in Traditional Chinese (Taiwan).
    """
    try:
        response = model.generate_content(prompt, generation_config=generation_config)
        clean_text = response.text.replace('```json', '').replace('```', '')
        return json.loads(clean_text.strip())
    except Exception as e:
        logger.error(f"Gemini API Error: {e}")
        return {"error": str(e)} # Return error dict instead of None

# --- Routes ---

@app.route("/callback", methods=['POST'])
def callback():
    # get X-Line-Signature header value
    signature = request.headers['X-Line-Signature']

    # get request body as text
    body = request.get_data(as_text=True)
    logger.info("Request body: " + body)

    # handle webhook body
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)

    return 'OK'

@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory(STATIC_DIR, filename)

@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    user_text = event.message.text
    reply_token = event.reply_token

    # 1. Get Gemini Response
    data = get_gemini_response(user_text)
    
    if not data or "error" in data:
        error_msg = data.get("error", "Unknown error") if data else "No response"
        line_bot_api.reply_message(
            reply_token,
            TextSendMessage(text=f"抱歉，AI 老師現在有點忙 (Error: {error_msg})，請稍後再試！")
        )
        return

    # 2. Extract Data
    casual_text = data.get("casual", "")
    
    # Determine Public URL
    # On Render, RENDER_EXTERNAL_URL is set automatically.
    # On local ngrok, we might lack it in this scope, so we fallback or need a better way.
    # For now, prioritizing Render environment.
    public_url_base = os.getenv("RENDER_EXTERNAL_URL")
    if not public_url_base:
        # Fallback to request.host_url (and ensure https)
        public_url_base = request.url_root.replace("http://", "https://")
    
    if public_url_base.endswith("/"):
        public_url_base = public_url_base[:-1]

    casual_text = data.get("casual", "")
    formal_text = data.get("formal", "")
    vocab_list = data.get("vocabulary", [])
    tips = data.get("pronunciation_tips", [])
    script = data.get("audio_script", "")
    
    messages = []
    
    # Message 1: Translation Text
    translation_msg = f"🗣️ 日常 (Casual):\n{casual_text}\n\n👔 正式 (Formal):\n{formal_text}"
    messages.append(TextSendMessage(text=translation_msg))
    
    # Generate Audios (Async run in Sync handler)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    # Audio 1: Casual
    if casual_text:
        casual_filename = f"casual_{uuid.uuid4().hex[:8]}.mp3"
        if loop.run_until_complete(generate_audio_file(casual_text, "en-US-JennyNeural", casual_filename)):
             # Important: HTTPS required for LINE
             audio_url = f"{public_url_base}/static/{casual_filename}"
             # Duration is required, but can be hardcoded for simple implementation if unknown. 
             # Ideally use pydub or mutagen to get duration. LINE accepts strict formats.
             # For simplicity, we assume < 1 min and just provide the file.
             # Note: duration is milliseconds. 1000 = 1s.
             # Edge-TTS doesn't give duration directly. We'll estimate or just set a safe value like 3000 (3s) or 5000.
             # Or better, just send the audio. LINE *requires* duration.
             messages.append(AudioSendMessage(original_content_url=audio_url, preview_url=audio_url, duration=3000))

    # Audio 2: Formal
    if formal_text:
        formal_filename = f"formal_{uuid.uuid4().hex[:8]}.mp3"
        if loop.run_until_complete(generate_audio_file(formal_text, "en-US-JennyNeural", formal_filename)):
             audio_url = f"{public_url_base}/static/{formal_filename}"
             messages.append(AudioSendMessage(original_content_url=audio_url, preview_url=audio_url, duration=3000))
             
    # Message 2: Vocab & Tips Text
    vocab_str = ""
    for v in vocab_list:
        vocab_str += f"• {v.get('word')} ({v.get('meaning')}): {v.get('usage')}\n"
    
    tips_str = "\n".join([f"• {t}" for t in tips]) if isinstance(tips, list) else tips
    
    teaching_msg = f"📚 單字筆記:\n{vocab_str}\n🔍 發音重點:\n{tips_str}"
    messages.append(TextSendMessage(text=teaching_msg))
    
    # Audio 3: Teaching Script
    if script:
        # Clean script
        script = script.replace("**", "").replace("*", "")
        # Fallback if empty script
        if not script and tips: script = " ".join(tips)
        
        tips_filename = f"tips_{uuid.uuid4().hex[:8]}.mp3"
        # Slower rate for teaching
        if loop.run_until_complete(generate_audio_file(script, "zh-TW-YunJheNeural", tips_filename, rate="-10%")):
             audio_url = f"{public_url_base}/static/{tips_filename}"
             # Teaching audio is usually longer, set duration to 10s (10000ms) as estimate
             messages.append(AudioSendMessage(original_content_url=audio_url, preview_url=audio_url, duration=10000))
             
    # Close loop
    loop.close()
    
    # Send Reply
    # LINE allows max 5 messages. We have potentially: Text, Audio, Audio, Text, Audio = 5. Perfect.
    # Send Reply
    try:
        line_bot_api.reply_message(reply_token, messages)
        logger.info(f"Reply sent successfully to {reply_token}")
    except Exception as e:
        logger.error(f"Error sending message: {e}")
        # Try sending text-only fallback if audio failed
        try:
            line_bot_api.reply_message(reply_token, TextSendMessage(text=f"語音傳送失敗，請稍後再試。\n錯誤: {str(e)}"))
        except Exception as e2:
            logger.error(f"Fatal error sending fallback: {e2}")

@app.route("/")
def home():
    return "LINE Bot Server is Running!"

if __name__ == "__main__":
    # Start ngrok
    port = 5000
    public_url = ngrok.connect(port).public_url
    PUBLIC_URL = public_url.replace("http://", "https://")
    print(f" * ngrok tunnel \"{PUBLIC_URL}\" -> \"http://127.0.0.1:{port}\"")
    print(f" * Please update your LINE Webhook URL to: {PUBLIC_URL}/callback")
    
    # Debug: Print all registered routes
    print("Registered Routes:")
    print(app.url_map)
    
    app.run(port=port)
