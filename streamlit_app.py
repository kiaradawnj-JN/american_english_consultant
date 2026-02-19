import streamlit as st
import google.generativeai as genai
import asyncio
import edge_tts
import os
from dotenv import load_dotenv

# --- 1. 設定 & 初始化 ---
load_dotenv()  # 載入 .env 檔案

# Page config must be the first Streamlit command
st.set_page_config(
    page_title="道地美語顧問",
    page_icon="🇺🇸",
    layout="wide"
)

# API Key Handling
api_key = os.getenv("GEMINI_API_KEY")

# Attempt to check Streamlit secrets if env var is missing
if not api_key:
    try:
        # Check if secrets file exists to avoid FileNotFoundError
        if "GEMINI_API_KEY" in st.secrets:
            api_key = st.secrets["GEMINI_API_KEY"]
    except FileNotFoundError:
        pass # No secrets file found, proceed to check if api_key is still None
    except Exception:
        pass # Handle other potential errors during secrets access

if not api_key:
    st.error("🔑 找不到 API 金鑰！")
    st.info("請在專案目錄下建立 `.env` 檔案，並填入 `GEMINI_API_KEY=你的金鑰`，或是設定 Streamlit secrets。")
    st.stop()

# --- Model Selection ---
# 讓使用者可以在側邊欄選擇模型，以應對 Quota 限制或模型不支援的問題
# --- Model Selection ---
# 根據使用者提供的建議，列出詳細的模型選項與限制
model_options = {
    "gemini-3-flash-preview": "Gemini 3 Flash (最強最快 | 10-15 RPM)",
    "gemini-2.5-pro": "Gemini 2.5 Pro (邏輯推理最強 | 5 RPM)",
    "gemini-2.5-flash": "Gemini 2.5 Flash (平衡首選 | 10 RPM)",
    "gemini-2.5-flash-lite": "Gemini 2.5 Flash-Lite (極速低延遲 | 15 RPM)",
    "gemini-2.0-flash": "Gemini 2.0 Flash (即將停用 | 15 RPM)",
}

# 預設使用 Gemini 2.5 Flash (index=2)
model_name = st.sidebar.selectbox(
    "選擇 AI 模型",
    options=list(model_options.keys()),
    format_func=lambda x: model_options[x],
    index=2
)

try:
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(model_name)
except Exception as e:
    st.error(f"Gemini API 設定失敗: {e}")
    st.stop()


# --- 2. 語音功能 ---

async def speak(text, voice="en-US-JennyNeural", output_file="output.mp3", rate="+0%"):
    """
    Generate audio from text using edge-tts.
    """
    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(output_file)
        return output_file
    except Exception as e:
        return None  # Return None on error to handle gracefully later

# Wrapper to run async function in synchronous Streamlit environment
def generate_audio(text, voice="en-US-JennyNeural", filename="output.mp3", rate="+0%"):
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(speak(text, voice, filename, rate))
    except Exception as e:
        return None


# --- 3. UI 介面 ---
st.title("💡 粘粘老師的道地美語顧問")
st.markdown("---")

# 側邊欄設定
st.sidebar.header("功能設定")
mode = st.sidebar.radio("選擇模式", ["道地美語翻譯", "自由對話練習"])
st.sidebar.markdown("---")
st.sidebar.caption(f"v1.6 | Model: {model_name}")
st.sidebar.info("這是一個幫助你練習道地美語的 AI 助手。輸入你想說的中文，我會教你怎麼用母語者的口氣說出來！")

if mode == "道地美語翻譯":
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.subheader("你想表達什麼？(中文)")
        user_ch = st.text_area("例如：我想問這件衣服有沒有大一點的尺寸？", height=150, key="ch_input")
        
        generate_btn = st.button("轉換成道地美語", type="primary", use_container_width=True)

    with col2:
        st.subheader("🇺🇸 AI 建議說法")
        if generate_btn and user_ch:
            prompt = f"""
            你是一位專業的道地美語顧問。請將以下中文轉換成道地美語。
            
            使用者輸入：『{user_ch}』
            
            請務必回傳 **純 JSON 格式** 的字串，不要包含 markdown code block 標記。
            JSON 結構如下：
            {{
                "casual": "日常口語 (Casual) 的英文說法",
                "formal": "正式用法 (Formal) 的英文說法",
                "vocabulary": [
                    {{"word": "單字1", "meaning": "中文意思", "usage": "為什麼這裡用這個字？(用法情境解析)"}},
                    {{"word": "單字2", "meaning": "中文意思", "usage": "..."}}
                ], 
                "pronunciation_tips": ["發音重點1", "發音重點2", "..."],  
                "audio_script": "請撰寫一段『口語化教學廣播稿』，由一位親切開朗的男老師講解。重點：1. **必須包含『單字與用法』的教學** (解釋 heading 這種字的含義與情境)。 2. **必須涵蓋所有的『發音重點』**。 3. 語氣要專業但親切，像是在對朋友教學。 4. 遇到英文單字或句子時，請確保拼寫正確。 5. **絕對不要使用任何 markdown 標記 (如 **bold**)，因為語音合成會讀出來。**"
            }}
            """
            
            generation_config = genai.GenerationConfig(response_mime_type="application/json")
            with st.spinner('AI 老師思考中...'):
                try:
                    response = model.generate_content(prompt, generation_config=generation_config)
                    res_text = response.text
                    
                    # 嘗試解析 JSON
                    import json
                    try:
                        # Clean up potentially messy JSON response (e.g. if model still wraps in ```json ... ```)
                        clean_text = res_text.strip()
                        if clean_text.startswith("```json"):
                            clean_text = clean_text[7:]
                        if clean_text.startswith("```"):
                            clean_text = clean_text[3:]
                        if clean_text.endswith("```"):
                            clean_text = clean_text[:-3]
                        clean_text = clean_text.strip()
                        
                        data = json.loads(clean_text)
                        
                        # --- 1. 日常口語 ---
                        st.markdown(f"### 🗣️ 日常口語 (Casual)")
                        st.info(data.get("casual", ""))
                        if data.get("casual"):
                            audio_casual = generate_audio(data["casual"], "en-US-JennyNeural", "casual.mp3")
                            if audio_casual: st.audio(audio_casual, autoplay=False)

                        # --- 2. 正式用法 ---
                        st.markdown(f"### 👔 正式用法 (Formal)")
                        st.success(data.get("formal", ""))
                        if data.get("formal"):
                            audio_formal = generate_audio(data["formal"], "en-US-JennyNeural", "formal.mp3")
                            if audio_formal: st.audio(audio_formal, autoplay=False)
                        
                        # --- 3. 單字與用法教學 ---
                        vocab_list = data.get("vocabulary", [])
                        if vocab_list:
                            st.markdown(f"### 📚 單字與用法解析")
                            for vocab in vocab_list:
                                start_txt = f"**{vocab.get('word')}** ({vocab.get('meaning')})"
                                # Use dictionary-like display or simple text
                                st.info(f"{start_txt}\n\n💡 {vocab.get('usage')}")

                        # --- 4. 發音重點 ---
                        st.markdown(f"### 🔍 發音重點")
                        tips = data.get("pronunciation_tips", [])
                        
                        # Handle both list and string just in case
                        if isinstance(tips, str):
                            tips = [tips]
                            
                        for tip in tips:
                            st.warning(f"• {tip}")
                            
                        # Generate Audio for Tips (Chinese Male Voice - Conversational)
                        # We use the specific 'audio_script' designed for spoken output
                        script = data.get("audio_script", "")
                        if not script and tips:
                             script = " ".join(tips) # Fallback if no script is generated
                             
                        if script:
                            # Clean up the script to remove any lingering markdown asterisks
                            script = script.replace("**", "").replace("*", "")
                            
                            # using zh-TW-YunJheNeural for a friendly male voice
                            # Slower rate for better clarity on techincal explanations
                            audio_tips = generate_audio(script, "zh-TW-YunJheNeural", "tips.mp3", rate="-10%")
                            if audio_tips: 
                                st.caption("👨‍🏫 聽聽老師的親切解說：")
                                st.audio(audio_tips, autoplay=False)
                        
                    except json.JSONDecodeError:
                        st.error("JSON 解析失敗，顯示原始回應：")
                        st.markdown(res_text)
                        
                except Exception as e:
                    if "403" in str(e) or "429" in str(e):
                         if "403" in str(e):
                             st.warning("⚠️ 語音生成服務暫時無法使用 (403 Forbidden)。")
                         elif "429" in str(e):
                            st.error("⚠️ 系統忙碌中 (Quota Exceeded)")
                            st.warning(f"目前的模型 ({model_name}) 使用額度已滿，請切換其他模型。")
                    else:
                        st.error(f"發生錯誤: {e}")

    # (Fix chat mode message loop issue if present, but primarily focusing on translation UI)
    if mode == "自由對話練習":
        st.subheader("🗣️ 自由對話練習 (Free Talk)")
    st.info("用英文跟我聊天吧！我會像朋友一樣回應你，並在需要時偷偷告訴你怎麼說更好。")

    # Initialize chat history
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # Display chat messages from history on app rerun
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # Accept user input
    if prompt := st.chat_input("Say something in English..."):
        # Add user message to chat history
        st.session_state.messages.append({"role": "user", "content": prompt})
        # Display user message in chat message container
        with st.chat_message("user"):
            st.markdown(prompt)

        # Display assistant response in chat message container
        with st.chat_message("assistant"):
            message_placeholder = st.empty()
            full_response = ""
            
            # Construct the conversation history for Gemini
            # We filter out system messages if we were using the chat history directly, 
            # but here we build the prompt context manually or use the chat history object.
            # Simple approach: concatenate history.
            
            conversation_history = [
                {"role": "user", "parts": [m["content"]]} if m["role"] == "user" 
                else {"role": "model", "parts": [m["content"]]}
                for m in st.session_state.messages
            ]

            # System instruction for the chat model
            system_instruction = """
            You are a friendly American English tutor. 
            1. Respond naturally to the user's input as a friend would. Keep it casual and engaging.
            2. IF the user makes a grammar mistake or uses awkward phrasing, append a "Tips" section at the end of your response using a horizontal rule (---).
            3. In the "Tips" section, gently correct the mistake and explain why, or suggest a more natural native expression.
            4. If the user's English is perfect, do NOT show the Tips section.
            """
            
            # We can't easily pass system instruction to `model.start_chat` or `generate_content` with history list directly in this SDK version sometimes,
            # but we can prepend it to the history or strictly use `model = genai.GenerativeModel(..., system_instruction=...)`
            # Let's re-instantiate a specific chat model for this view or just pass it in the prompt.
            # Re-instantiating with system_instruction is cleaner.
            
            chat_model = genai.GenerativeModel(
                model_name,
                system_instruction=system_instruction
            )
            
            try:
                # Use the chat object to manage history automatically? 
                # Or stateless request with full history? Stateless might be easier to control here.
                # Let's use `start_chat` with history.
                chat = chat_model.start_chat(history=conversation_history[:-1]) # exclude current prompt which we send next
                response = chat.send_message(prompt)
                
                full_response = response.text
                message_placeholder.markdown(full_response)
                
                # Add assistant response to chat history
                st.session_state.messages.append({"role": "assistant", "content": full_response})
                
                # TTS for the AI's natural response part (ignoring the tips for better flow?)
                # Parsing out the Tips part
                tts_text = full_response.split("---")[0].strip()
                
                # Optional: Add a button to play audio. 
                # Since st.audio auto-playing every time might be annoying in chat, 
                # let's try to auto-play but maybe offer a way to stop? 
                # Streamlit's audio player is simple. Let's strict auto-play for immersion.
                
                # Streamlit's audio player is simple. Let's strict auto-play for immersion.
                
                audio_file = generate_audio(tts_text, voice="en-US-JennyNeural", output_file="chat_output.mp3")
                if audio_file:
                    st.audio(audio_file, autoplay=True)

            except Exception as e:
                # 簡化錯誤訊息，避免嚇到使用者
                if "403" in str(e):
                     st.warning("⚠️ 語音生成服務暫時無法使用 (403 Forbidden)。")
                elif "429" in str(e):
                    st.error("⚠️ 系統忙碌中 (Quota Exceeded)")
                    st.warning(f"目前的模型 ({model_name}) 使用額度已滿，請在左側側邊欄切換其他模型 (例如 gemini-2.5-flash) 再試一次。")
                else:
                    st.error(f"Error: {e}")
