import os, io, re, time, urllib.parse
import requests
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

TOKEN = os.environ["BOT_TOKEN"]
TEXT_URL = "https://text.pollinations.ai/openai"
IMG_URL = "https://image.pollinations.ai/prompt/"
HISTORY = {}
SYSTEM = ("Ты — дружелюбный ассистент в Telegram. Отвечай по-русски, кратко и по делу, "
          "если не просят подробнее. Используй markdown.")

def llm(messages):
    for attempt in range(3):
        try:
            r = requests.post(TEXT_URL, json={"model": "openai-fast", "messages": messages}, timeout=120)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)

async def cmd_start(update, ctx):
    await update.message.reply_text(
        "Привет! Я ИИ-бот 🤖\n\n"
        "Просто пиши — отвечу на вопрос.\n"
        "Напиши «картинка: <описание>» — нарисую картинку.\n"
        "Пришли фото — опишу его.\n"
        "Добавь «🔊» в начале — отвечу голосом.\n\n/help — подробнее")

async def cmd_help(update, ctx):
    await update.message.reply_text(
        "Команды: /start, /help, /clear\n\nПримеры:\n"
        "• картинка: кот в смокинге в дождливом переулке\n"
        "• картинка: киберпанк-город, 16:9\n"
        "• Почему небо голубое?\n"
        "• 🔊 расскажи анекдот")

async def cmd_clear(update, ctx):
    HISTORY.pop(update.effective_chat.id, None)
    await update.message.reply_text("История очищена.")

async def make_image(prompt, ratio="1:1"):
    sizes = {"1:1": (768, 768), "16:9": (768, 432), "9:16": (432, 768)}
    w, h = sizes.get(ratio, (768, 768))
    url = f"{IMG_URL}{urllib.parse.quote(prompt)}?width={w}&height={h}&nologo=true&seed={int(time.time())}"
    resp = requests.get(url, timeout=180)
    resp.raise_for_status()
    return resp.content

async def tts(text):
    clean = re.sub(r"[*_`#]", "", text)[:600]
    url = ("https://translate.google.com/translate_tts?ie=UTF-8&tl=ru&client=tw-ob&q="
           + urllib.parse.quote(clean))
    r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.content

async def handle_msg(update, ctx):
    msg = update.message
    chat_id = msg.chat.id
    text = (msg.text or msg.caption or "").strip()
    if not text:
        return
    voice = False
    if text.startswith("🔊"):
        voice = True
        text = text[1:].strip()

    m = re.match(r"^(картинка|картинку|image|picture)[:\s]+(.+)$", text, re.I | re.S)
    if m:
        prompt = m.group(2).strip()
        ratio = "16:9" if "16:9" in prompt else ("9:16" if "9:16" in prompt else "1:1")
        prompt = re.sub(r"\b(16:9|9:16|1:1)\b", "", prompt).strip()
        st = await msg.reply_text("🎨 Рисую, минутку...")
        try:
            data = await make_image(prompt, ratio)
            await st.edit_text("Готово! ✨")
            await msg.reply_photo(photo=io.BytesIO(data))
        except Exception as e:
            await st.edit_text(f"Не получилось: {e}\nПопробуй через минуту (лимит ~1 картинка в 45 сек).")
        return

    if msg.photo:
        st = await msg.reply_text("👀 Смотрю...")
        try:
            fh = await ctx.bot.get_file(msg.photo[-1].file_id)
            msgs = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": [
                        {"type": "text", "text": "Опиши это фото подробно и ответь на возможный вопрос."},
                        {"type": "image_url", "image_url": {"url": f"https://api.telegram.org/file/bot{TOKEN}/{fh.file_path}"}}]}]
            ans = llm(msgs)
            await st.edit_text(ans[:4000])
        except Exception as e:
            await st.edit_text(f"Не разобрал фото: {e}")
        return

    st = await msg.reply_text("…")
    try:
        h = HISTORY.setdefault(chat_id, [{"role": "system", "content": SYSTEM}])
        h.append({"role": "user", "content": text})
        ans = llm(h)
        h.append({"role": "assistant", "content": ans})
        HISTORY[chat_id] = h[-20:]
        if voice:
            await st.delete()
            try:
                await ctx.bot.send_voice(chat_id, voice=io.BytesIO(await tts(ans)), caption=ans[:1000])
            except Exception:
                await msg.reply_text(ans[:4000])
        else:
            await st.delete()
            for chunk in re.findall(r"[\s\S]{1,4000}", ans):
                await msg.reply_text(chunk)
    except Exception as e:
        await st.edit_text(f"Ошибка: {e}\nПопробуй ещё раз чуть позже.")

def main():
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("clear", cmd_clear))
    app.add_handler(MessageHandler(filters.TEXT | filters.CAPTION | filters.PHOTO, handle_msg))
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()