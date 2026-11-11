import os
from flask import Flask, request
import telebot

# Импортируем вашего бота и токен из bot.py
# ВАЖНО: В bot.py уберите последнюю строчку bot.infinity_polling() !!!
from bot import bot, TOKEN 

app = Flask(__name__)

# Убираем старый вебхук при запуске
bot.remove_webhook()

# Устанавливаем новый вебхук (Render даст вам URL)
RENDER_URL = os.environ.get('RENDER_EXTERNAL_URL')
if RENDER_URL:
    bot.set_webhook(url=f"{RENDER_URL}/{TOKEN}")

@app.route(f'/{TOKEN}', methods=['POST'])
def getMessage():
    json_string = request.get_data().decode('utf-8')
    update = telebot.types.Update.de_json(json_string)
    bot.process_new_updates([update])
    return "!", 200

@app.route('/')
def index():
    return "Bot is running", 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get('PORT', 5000)))