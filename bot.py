import telebot
from telebot import types
import datetime
import random
import json
import sqlite3 
# ==========================================
# НАСТРОЙКИ (ОБЯЗАТЕЛЬНО ЗАМЕНИТЕ!)
# ==========================================
TOKEN = '9021680484:AAEl_SO1-MzDnOabA5SY9kY-e5SOQwu9tYw' 
ADMIN_ID = 1740884803 # <-- ВАШ ID

bot = telebot.TeleBot(TOKEN)
# НОВЫЙ БЛОК: Подключение к базе данных
conn = sqlite3.connect('users.db', check_same_thread=False)
cursor = conn.cursor()

# Создаем таблицу для пользователей (баллы)
cursor.execute('''CREATE TABLE IF NOT EXISTS users
                  (id INTEGER PRIMARY KEY, score INTEGER)''')
# Создаем таблицу для прогресса квеста (какие локации прошел)
cursor.execute('''CREATE TABLE IF NOT EXISTS quest_progress
                  (user_id INTEGER, week INTEGER, location TEXT)''')
conn.commit()

# Функции для работы с баллами
def get_user_score(user_id):
    cursor.execute("SELECT score FROM users WHERE id = ?", (user_id,))
    res = cursor.fetchone()
    return res[0] if res else 0

def add_score(user_id, amount):
    cursor.execute("INSERT OR IGNORE INTO users (id, score) VALUES (?, 0)", (user_id,))
    cursor.execute("UPDATE users SET score = score + ? WHERE id = ?", (amount, user_id))
    conn.commit()
# ==========================================
# БАЗА ВСЕХ ЛОКАЦИЙ
# ==========================================
ALL_LOCATIONS = [
    "Буфет", "Китайская столовая", "Библиотека", 
    "Балкон Фкти", "Актовый зал", "Стенд профбюро",
    "Кофейный автомат", "Деканат факультета", "Гардероб на 1 этаже",
    "Читальный зал", "Фото в зеркале библиотеки 1 корпуса", "Памятник студенту",
    "Кафедра английского и восточных языков", "Столовая", "Кафедра банковского дела",
    "Тренажерный зал", "Бассейн", "Спортзал", "Физкультурно-оздоровительный центр",
    "Кафедра бух. учета, анализа и аудита в отраслях народного хозяйства", "Кафедра бух.учета, анализа и аудита в промышленности",
    "Кафедра бух. учета, анализа и аудита в торговле, транспорте и АПК", "Кафедра бух. учета, экономики и права", "Кафедра высшей математики",
    "Кафедра государственно-правовых дисциплин", "Кафедра делового английского языка", "Кафедра денежного обращения, кредита и фондового рынка", 
    "Кафедра информационных технологий","Кафедра коммерческой деятельности и рынка недвижимости","Кафедра логистики и ценовой политики", 
    "Кафедра маркетинга", "Кафедра математических методов в экономике", "Кафедра международного бизнеса", 
    "Кафедра международного эк. права", "Кафедра межкультурной экономической коммуникации", "Кафедра мировой экономики", 
    "Кафедра налогов и налогообложения", "Кафедра национальной экономики и государственного управления", "Кафедра немецкого и романских языков", 
    "Кафедра общеобразовательных дисциплин", "Кафедра организации и управления", "Кафедра политологии", "Кафедра промышленного маркетинга и коммуникаций"
]

# ==========================================
# ХРАНИЛИЩА ДАННЫХ
# ==========================================
users_with_checkin = set()
checkin_dates = {}
user_question_history = {}
active_quizzes = {}
quiz_last_played = {}
user_weekly_locations = {} 
user_completed_locations = {} 
pending_quests = {} 
# Новое хранилище для QR-кодов
pending_qr = {} # {admin_msg_id: user_id}
referrals_count = {}
referred_users = set()
user_ideas_history = {} 
user_activated_qr = {}
# Хранилище активных идей на проверке: {admin_msg_id: {"user_id": user_id, "idea_text": text}}
pending_ideas = {}

try:
    with open('questions.json', 'r', encoding='utf-8') as f:
        QUESTIONS_POOL = json.load(f)
except FileNotFoundError:
    print("ОШИБКА: Файл questions.json не найден!")
    QUESTIONS_POOL = []

# ==========================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================================
def get_week_key():
    today = datetime.date.today()
    return today.isocalendar()[1]

def get_user_quest_locations(user_id):
    week = get_week_key()
    if user_id not in user_weekly_locations or user_weekly_locations[user_id].get("week") != week:
        random_locs = random.sample(ALL_LOCATIONS, min(10, len(ALL_LOCATIONS)))
        user_weekly_locations[user_id] = {
            "week": week,
            "locations": random_locs
        }
        user_completed_locations[user_id] = []
    return user_weekly_locations[user_id]["locations"]

def get_available_locations(user_id):
    all_user_locs = get_user_quest_locations(user_id)
    completed = user_completed_locations.get(user_id, [])
    return [loc for loc in all_user_locs if loc not in completed]

def get_main_keyboard(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    btn_tasks = types.KeyboardButton('Список заданий')
    btn_balance = types.KeyboardButton('Мой баланс')
    btn_rules = types.KeyboardButton('Правила')
    markup.row(btn_tasks, btn_balance, btn_rules)
    if user_id in users_with_checkin:
        markup.row(types.KeyboardButton('✅ Отметиться'))
    return markup

# ==========================================
# СТАРТ И МЕНЮ
# ==========================================
@bot.message_handler(commands=['start'])
def start_message(message):
    user_id = message.chat.id
    
    # 1. ПРОВЕРКА РЕФЕРАЛЬНОЙ ССЫЛКИ
    # Telegram передает параметры в виде: /start 123456789
    if len(message.text.split()) > 1:
        referrer_id = message.text.split()[1]
        
        if referrer_id.isdigit() and int(referrer_id) != user_id:
            referrer_id = int(referrer_id)
            
            if user_id not in referred_users:
                referred_users.add(user_id) # Запоминаем друга
                referrals_count[referrer_id] = referrals_count.get(referrer_id, 0) + 1
                add_score(referrer_id, 30) 
                # Уведомляем пригласившего (если он не заблокировал бота)
                try:
                    bot.send_message(referrer_id, f"🎉 <b>Ура!</b> По твоей ссылке зашел новый друг!\nТебе начислено <b>+30 баллов</b>.", parse_mode='HTML')
                except:
                    pass 
                
                bot.send_message(user_id, "👋 Привет! Ты зашел по приглашению друга. Добро пожаловать!")

    # 2. СТАНДАРТНАЯ ЛОГИКА СТАРТА
    if user_id in users_with_checkin:
        users_with_checkin.remove(user_id)
        
    # Отправляем ваше красивое приветствие
    welcome_text = (
        "Привет! 👋 Добро пожаловать в официальный бот Профбюро БГЭУ!\n\n"
        "Здесь мы превращаем твою активность в реальные призы. 🎁\n\n"
        "Хочешь получить брендированный термос, бутылку или крутой блокнот просто за активность? 😎\n\n"
        "Всё просто: выполняй задания в этом боте, копи баллы и выигрывай на финальном аукционе в конце семестра!\n\n"
        "👉 Нажми «Меню», чтобы увидеть список доступных заданий. Погнали! 🚀"
    )
    
    bot.send_message(
        message.chat.id, 
        welcome_text, 
        reply_markup=get_main_keyboard(message.chat.id)
    )

@bot.message_handler(func=lambda message: message.text == 'Список заданий')
def show_tasks_menu(message):
    markup = types.InlineKeyboardMarkup(row_width=1) 
    markup.add(
        types.InlineKeyboardButton('📅 Отметиться на сегодня', callback_data='task_checkin'),
        types.InlineKeyboardButton('🧠 Пройти квиз', callback_data='task_quiz'),
        types.InlineKeyboardButton('📍 Найти локацию (Квест)', callback_data='task_quest'),
        # НОВАЯ КНОПКА QR-КОДА
        types.InlineKeyboardButton('📸 Сканировать QR (Мероприятие)', callback_data='task_qr'),
        types.InlineKeyboardButton('🎁 Пригласить друга', callback_data='task_ref'),
        types.InlineKeyboardButton('💡 Предложить идею', callback_data='task_idea')
    )
    bot.send_message(message.chat.id, 'Вот список заданий, которые ты можешь выполнять для получения баллов:', reply_markup=markup)

# ==========================================
# ОБРАБОТКА КНОПОК МЕНЮ
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data.startswith('task_'))
def handle_task_buttons(call):
    user_id = call.message.chat.id
    
    if call.data == 'task_checkin':
        users_with_checkin.add(user_id)
        text = (
            "🔥 <b>Чек-ин дня</b>\n"
            "Заходишь в бота каждый день и жмёшь одну кнопку — всё, баллы твои!\n\n"
            "<b>Как делать:</b>\n"
            "1. Нажми «✅ Отметиться» раз в день\n"
            "2. Не пропускай — за серию дней дают больше!\n\n"
            "<b>Сколько дают:</b>\n"
            "• День 1 — +2 балла\n"
            "• День 7 подряд — +15 бонусом 🎁\n"
            "• День 30 подряд — +100 бонусом 🏆\n\n"
            "⏰ Отметка работает с 00:00 до 23:59. Пропустил день — стрик сгорает, "
            "но начать заново никогда не поздно!\n\n"
            "Жми кнопку — и погнали! 🚀"
        )
        bot.send_message(user_id, text, parse_mode='HTML', reply_markup=get_main_keyboard(user_id))
        
    elif call.data == 'task_quiz':
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton('🎯 Играть', callback_data='quiz_start'))
        text = (
            "🎯 <b>Викторина дня</b>\n"
            "Три вопроса в день — проверь себя и заработай баллы!\n\n"
            "<b>Как делать:</b>\n"
            "1. Жми «🎯 Играть»\n"
            "2. Выбери один из 4 вариантов ответа\n"
            "3. Увидишь результат и короткий факт-пояснение\n\n"
            "<b>Сколько дают:</b>\n"
            "• Правильный ответ — +5 баллов\n"
            "• 7 дней подряд без ошибок — +20 бонусом 🔥\n"
            "• 30 дней подряд — +100 бонусом 🏆\n\n"
            "⚠️ Одна попытка на вопрос — переиграть нельзя. "
            "Вопросы живут только сегодня, до 23:59.\n\n"
            "Готов? Жми «🎯 Играть»! 🧠"
        )
        bot.send_message(user_id, text, parse_mode='HTML', reply_markup=markup)
        
    elif call.data == 'task_quest':
        text = (
            "🏛 <b>Квест по корпусу</b>\n"
            "Исследуй БГЭУ и находи спрятанные локации — за каждую дают баллы!\n\n"
            "<b>Как делать:</b>\n"
            "1. Жми «🏛 Начать квест» — бот даст подсказки\n"
            "2. Найди локации в корпусе\n"
            "3. Сделай фото на их фоне и отправь боту\n"
            "4. Получай баллы за найденные локации\n\n"
            "Найди все 10 локаций за неделю!\n\n"
            "<b>Сколько дают:</b>\n"
            "• Одна найденная локация — +15 баллов\n"
            "• Прошёл весь квест (все локации) — +30 бонусом 🎁\n\n"
            "⚠️ Фото проверяет модератор — снимай так, чтобы локацию было видно.\n\n"
            "Готов к приключению? Жми «🏛 Начать квест»! 🗺"
        )
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton('🏛 Начать квест', callback_data='quest_start'))
        bot.send_message(user_id, text, parse_mode='HTML', reply_markup=markup)
        
        # ОБРАБОТКА КНОПКИ QR-КОДА (ОТКРЫТИЕ МИНИ-ПРИЛОЖЕНИЯ)
    elif call.data == 'task_qr':
        text = (
            "📸 <b>Сканирование QR-кода</b>\n\n"
            "Посетил мероприятие профбюро? Найди там плакат с QR-кодом и отсканируй его!\n\n"
            "1. Нажми кнопку «📸 Открыть сканер» ниже.\n"
            "2. Наведи камеру на QR-код с плаката.\n"
            "3. Бот автоматически получит код и начислит баллы.\n\n"
            "⚠️ Баллы начисляются только за реальное присутствие на мероприятии!"
        )
        web_app_info = types.WebAppInfo(url="https://anna10934.github.io/my-bot-scanner/")
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton('📸 Открыть сканер', web_app=web_app_info))
        bot.send_message(user_id, text, parse_mode='HTML', reply_markup=markup)  # <-- ЗДЕСЬ ДОЛЖНА БЫТЬ ЗАКРЫВАЮЩАЯ СКОБКА
        
    elif call.data == 'task_ref':
        bot_info = bot.get_me()
        bot_username = bot_info.username
        ref_link = f"https://t.me/{bot_username}?start={user_id}"
        invited = referrals_count.get(user_id, 0)
        
        text = (
            "🎁 <b>Пригласи друга</b>\n\n"
            "Отправь эту ссылку другу. Если он зайдет в бота и нажмет «Старт», "
            "ты получишь <b>+30 баллов</b>!\n\n"
            f"👥 Ты уже пригласил: <b>{invited}</b> чел.\n\n"
            f"Твоя ссылка: {ref_link}\n\n"
            "Просто нажми на неё или скопируй и отправь другу!"
        )
        bot.send_message(user_id, text, parse_mode='HTML')
        
    elif call.data == 'task_idea':
        text = (
            "💡 <b>Предложи идею</b>\n"
            "Есть крутая мысль, что провести в БГЭУ? Расскажи — и получи баллы, если её одобрят!\n\n"
            "<b>Как делать:</b>\n"
            "1. Жми «💡 Предложить идею»\n"
            "2. Опиши свою идею для мероприятия\n"
            "3. Отправь — идея уйдёт на модерацию в профбюро\n"
            "4. Дождись ответа: ✅ одобрено / ❌ отклонено\n\n"
            "<b>Сколько дают:</b>\n"
            "• Идею одобрили — +50 баллов\n\n"
            "⚠️ До 3 идей в неделю. Баллы дают за качество, а не за количество — спам не пройдёт 😉\n\n"
            "Есть идея? Жми «💡 Предложить идею» — и, может, именно твоё мероприятие пройдёт следующим! 🔥"
        )
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton('💡 Предложить идею', callback_data='idea_start'))
        bot.send_message(user_id, text, parse_mode='HTML', reply_markup=markup)

# ==========================================
# ЛОГИКА QR-КОДА (ПРИЕМ ФОТО И ОТПРАВКА АДМИНУ)
# ==========================================
def receive_qr_photo(message):
    user_id = message.chat.id
    
    if message.content_type != 'photo':
        bot.send_message(user_id, "🤔 Это не фото. Пожалуйста, отправь именно фотографию QR-кода.")
        bot.register_next_step_handler(message, receive_qr_photo)
        return
    
    photo = message.photo[-1].file_id
    bot.send_message(user_id, "✅ Фото QR-кода получено! Отправил на проверку модератору. Жди баллы! 🎉")
    
    markup = types.InlineKeyboardMarkup()
    # Кнопки для админа
    markup.row(
        types.InlineKeyboardButton('✅ Подтвердить', callback_data=f"qr_yes_{user_id}"),
        types.InlineKeyboardButton('❌ Отклонить', callback_data=f"qr_no_{user_id}")
    )
    
    msg = bot.send_photo(
        ADMIN_ID, 
        photo, 
        caption=f"🔔 Фото QR-кода с мероприятия от {user_id}.",
        reply_markup=markup
    )
    pending_qr[msg.message_id] = user_id

# ==========================================
# ОБРАБОТКА РЕШЕНИЯ АДМИНА ПО QR-КОДУ
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data.startswith('qr_'))
def handle_admin_qr_decision(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Ты не админ!")
        return

    parts = call.data.split('_')
    decision = parts[1] # yes или no
    target_user_id = int(parts[2])
    
    msg_id = call.message.message_id
    
    if decision == 'yes':
        bot.send_message(target_user_id, "🎉 <b>Ура!</b> Модератор подтвердил твой QR-код. Баллы за посещение мероприятия начислены! (+15 баллов)", parse_mode='HTML')
        bot.edit_message_caption("✅ QR-код подтвержден", chat_id=ADMIN_ID, message_id=msg_id)
    else:
        bot.send_message(target_user_id, "❌ <b>Увы.</b> Модератор не смог распознать QR-код или это фото уже использовалось. Попробуй еще раз.", parse_mode='HTML')
        bot.edit_message_caption("❌ QR-код отклонен", chat_id=ADMIN_ID, message_id=msg_id)
        
    if msg_id in pending_qr:
        del pending_qr[msg_id]
        
    bot.answer_callback_query(call.id)

# ==========================================
# ЛОГИКА КВЕСТА
# ==========================================
def send_quest_locations_menu(user_id, message_text="Выбери локацию, которую нашел:"):
    available_locs = get_available_locations(user_id)
    
    if not available_locs:
        bot.send_message(user_id, "🏆 Вау! Ты прошел все локации на этой неделе! Жди обновления в понедельник.")
        return
        
    markup = types.InlineKeyboardMarkup(row_width=1)
    
    # Берем ВСЕ локации пользователя на неделю, чтобы знать их индексы
    all_user_locs = get_user_quest_locations(user_id)
    
    for loc in available_locs:
        # Находим индекс этой локации в полном списке
        loc_index = all_user_locs.index(loc)
        # Передаем только короткий индекс! (например, loc_5)
        markup.add(types.InlineKeyboardButton(loc, callback_data=f"loc_{loc_index}"))
        
    bot.send_message(user_id, message_text, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == 'quest_start')
def show_quest_locations(call):
    send_quest_locations_menu(call.message.chat.id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith('loc_'))
def handle_location_choice(call):
    user_id = call.message.chat.id
    # Получаем индекс из кнопки
    loc_index = int(call.data.split('_')[1])
    
    # Достаем полное название локации по индексу из списка этого пользователя
    all_user_locs = get_user_quest_locations(user_id)
    location_name = all_user_locs[loc_index]
    
    bot.send_message(user_id, f"📍 Ты выбрал: <b>{location_name}</b>\n\nЖду твою фотографию!", parse_mode='HTML')
    bot.register_next_step_handler(call.message, receive_quest_photo, location_name)
    bot.answer_callback_query(call.id)

def receive_quest_photo(message, expected_location):
    user_id = message.chat.id
    
    # Проверяем, что прислал пользователь
    if message.content_type != 'photo':
        # Если он прислал текст (например, нажал кнопку меню), 
        # прерываем ожидание фото и обрабатываем его действие.
        text = message.text
        
        if text == 'Список заданий':
            show_tasks_menu(message)
        elif text == 'Мой баланс':
            show_balance(message)
        elif text == 'Правила':
            show_rules(message)
        elif text == '✅ Отметиться':
            process_daily_checkin(message)
        else:
            bot.send_message(user_id, "🤔 Это не фото. Пожалуйста, отправь фотографию локации или выбери другое действие в меню.")
            # Снова ждем фото
            bot.register_next_step_handler(message, receive_quest_photo, expected_location)
        return
    
    # Если это фото — продолжаем логику
    photo = message.photo[-1].file_id
    bot.send_message(user_id, "✅ Фото получено! Отправил на проверку модератору. Жди результата!")
    
    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton('✅ Подтвердить', callback_data=f"admin_yes_{user_id}"),
        types.InlineKeyboardButton('❌ Отклонить', callback_data=f"admin_no_{user_id}")
    )
    
    msg = bot.send_photo(
        ADMIN_ID, 
        photo, 
        caption=f"🔔 Фото на квест от {user_id}.\nЛокация: {expected_location}",
        reply_markup=markup
    )
    pending_quests[msg.message_id] = {"user_id": user_id, "location": expected_location}

@bot.callback_query_handler(func=lambda call: call.data.startswith('loc_'))
def handle_location_choice(call):
    user_id = call.message.chat.id
    loc_index = int(call.data.split('_')[1])
    
    all_user_locs = get_user_quest_locations(user_id)
    location_name = all_user_locs[loc_index]
    
    # Создаем кнопку отмены
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton('❌ Отменить выбор', callback_data='quest_cancel'))
    
    bot.send_message(
        user_id, 
        f"📍 Ты выбрал: <b>{location_name}</b>\n\nЖду твою фотографию! (Или нажми «Отменить», если передумал)", 
        parse_mode='HTML',
        reply_markup=markup
    )
    bot.register_next_step_handler(call.message, receive_quest_photo, location_name)
    bot.answer_callback_query(call.id)

# --- ОТМЕНА ВЫБОРА ЛОКАЦИИ ---
@bot.callback_query_handler(func=lambda call: call.data == 'quest_cancel')
def handle_quest_cancel(call):
    user_id = call.message.chat.id
    bot.send_message(user_id, "👍 Ок, отменил. Выбери другое действие на клавиатуре.")
    
    # Возвращаем пользователя в главное меню или меню квеста
    bot.send_message(user_id, "Что хочешь сделать?", reply_markup=get_main_keyboard(user_id))
    # Если хочешь сразу вернуть к списку локаций, используй:
    # send_quest_locations_menu(user_id, "Выбери другую локацию:")
    
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_'))
def handle_admin_decision(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Ты не админ!")
        return

    parts = call.data.split('_')
    decision = parts[1]
    target_user_id = int(parts[2])
    
    msg_id = call.message.message_id
    quest_info = pending_quests.get(msg_id)
    
    if not quest_info:
        bot.answer_callback_query(call.id, "Ошибка: информация о квесте утеряна.")
        return
        
    location_name = quest_info["location"]
    
    if decision == 'yes':
        if target_user_id not in user_completed_locations:
            user_completed_locations[target_user_id] = []
        if location_name not in user_completed_locations[target_user_id]:
            user_completed_locations[target_user_id].append(location_name)
        week = get_week_key() # (если у вас нет этой функции, используйте: datetime.date.today().isocalendar()[1])
        cursor.execute("INSERT INTO quest_progress (user_id, week, location) VALUES (?, ?, ?)", (target_user_id, week, location_name))
        conn.commit()
        add_score(target_user_id, 15) # Начисляем 15 баллов    
        bot.send_message(target_user_id, f"🎉 <b>Ура!</b> Модератор подтвердил фото. Локация «{location_name}» найдена! +10 баллов.", parse_mode='HTML')
        bot.edit_message_caption(f"✅ Подтверждено: {location_name}", chat_id=ADMIN_ID, message_id=msg_id)
        
        # =======================================================
        # НОВАЯ ПРОВЕРКА: ПРОШЕЛ ЛИ ОН ВЕСЬ КВЕСТ?
        # =======================================================
        # Получаем все локации, которые выпали ему на эту неделю
        weekly_locations = get_user_quest_locations(target_user_id)
        # Получаем то, что он уже прошел
        completed = user_completed_locations.get(target_user_id, [])
        
        # Если количество пройденных совпадает с количеством выданных (все 10)
        if len(completed) >= len(weekly_locations):
            bonus_text = (
                "🏆 <b>Поздравляем!</b>\n\n"
                "Ты нашел <b>ВСЕ</b> локации на этой неделе! Ты настоящий исследователь БГЭУ! 🗺\n\n"
                "За это тебе начисляется дополнительный бонус — <b>+40 баллов</b>! 🎁\n"
                "Жди новых локаций в понедельник!"
            )
            add_score(target_user_id, 40) 
            bot.send_message(target_user_id, bonus_text, parse_mode='HTML')
            # Здесь в будущем можно добавить код для реального начисления +40 баллов в БД
        else:
            # Если прошел не все, просто показываем, сколько осталось
            remaining = len(weekly_locations) - len(completed)
            send_quest_locations_menu(target_user_id, f"Отлично! Осталось найти локаций: {remaining}. Выбирай следующую:")
        # =======================================================
        
    else:
        bot.send_message(target_user_id, f"❌ <b>Увы.</b> На фото не то место. Попробуй найти «{location_name}» еще раз.", parse_mode='HTML')
        bot.edit_message_caption(f"❌ Отклонено: {location_name}", chat_id=ADMIN_ID, message_id=msg_id)
        
        send_quest_locations_menu(target_user_id, "Попробуй другую локацию или эту же:")
        
    del pending_quests[msg_id]
    bot.answer_callback_query(call.id)

# ==========================================
# ВИКТОРИНА (БЕЗ ИЗМЕНЕНИЙ)
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data == 'quiz_start')
def handle_quiz_start(call):
    user_id = call.message.chat.id
    today = str(datetime.date.today()) # Получаем сегодняшнюю дату (например, '2023-10-25')
    
    # 1. ПРОВЕРКА: играл ли он уже сегодня?
    if user_id in quiz_last_played and quiz_last_played[user_id] == today:
        bot.send_message(user_id, "🤔 Ты уже проходил викторину сегодня! Новая порция вопросов появится завтра. Приходи! 😉")
        bot.answer_callback_query(call.id)
        return
        
    # 2. Если не играл, продолжаем логику
    history = user_question_history.get(user_id, [])
    available_questions = [q for i, q in enumerate(QUESTIONS_POOL) if i not in history]
    
    if len(available_questions) < 3:
        bot.send_message(user_id, "Ты ответил на все вопросы в базе! Мы добавим новые совсем скоро. 🚧")
        bot.answer_callback_query(call.id)
        return

    # 3. Запоминаем, что он начал игру сегодня (чтобы завтра пустить)
    quiz_last_played[user_id] = today
    
    selected_questions = random.sample(available_questions, 3)
    for q in selected_questions:
        idx = QUESTIONS_POOL.index(q)
        history.append(idx)
    user_question_history[user_id] = history
    
    active_quizzes[user_id] = {"questions": selected_questions, "current": 0, "score": 0}
    send_question(user_id)
    bot.answer_callback_query(call.id)

# Функция send_question остается без изменений
def send_question(user_id):
    quiz = active_quizzes[user_id]
    q_index = quiz["current"]
    question = quiz["questions"][q_index]
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    for i, option in enumerate(question["options"]):
        markup.add(types.InlineKeyboardButton(option, callback_data=f"quiz_ans_{q_index}_{i}"))
        
    bot.send_message(user_id, f"<b>Вопрос {q_index + 1}/3:</b>\n{question['text']}", parse_mode='HTML', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('quiz_ans_'))
def handle_quiz_answer(call):
    user_id = call.message.chat.id
    if user_id not in active_quizzes:
        bot.answer_callback_query(call.id, "Квиз устарел. Нажми 'Пройти квиз' заново.")
        return
        
    quiz = active_quizzes[user_id]
    parts = call.data.split('_')
    q_index = int(parts[2])
    answer_index = int(parts[3])
    
    if q_index != quiz["current"]:
        bot.answer_callback_query(call.id, "Это не текущий вопрос!")
        return
        
    question = quiz["questions"][q_index]
    
    if answer_index == question["correct"]:
        quiz["score"] += 5
        add_score(user_id, 5)
        result_text = f"✅ <b>Верно!</b> +5 баллов.\n\n💡 <i>{question['fact']}</i>"
    else:
        correct_answer = question["options"][question["correct"]]
        result_text = f"❌ <b>Неверно.</b> Правильный ответ: {correct_answer}\n\n💡 <i>{question['fact']}</i>"
        
    bot.edit_message_text(text=result_text, chat_id=user_id, message_id=call.message.message_id, parse_mode='HTML')
    quiz["current"] += 1
    
    if quiz["current"] < 3:
        send_question(user_id)
    else:
        bot.send_message(user_id, f"🏁 <b>Викторина завершена!</b>\nТвой результат: {quiz['score']} из 15 баллов.", parse_mode='HTML')
        del active_quizzes[user_id] 
        
    bot.answer_callback_query(call.id)

# --- ОБРАБОТКА НАЖАТИЯ НА КНОПКУ "ПРЕДЛОЖИТЬ ИДЕЮ" ---
@bot.callback_query_handler(func=lambda call: call.data == 'idea_start')
def handle_idea_start(call):
    user_id = call.message.chat.id
    week = get_week_key() # Берем текущую неделю (функция у вас уже есть)
    
    # Проверяем, сколько идей пользователь уже отправил на этой неделе
    if user_id not in user_ideas_history:
        user_ideas_history[user_id] = {"week": week, "count": 0}
        
    # Если неделя сменилась, сбрасываем счетчик
    if user_ideas_history[user_id]["week"] != week:
        user_ideas_history[user_id] = {"week": week, "count": 0}
        
    # Проверяем лимит
    if user_ideas_history[user_id]["count"] >= 3:
        bot.send_message(user_id, "🤔 Ты уже предложил 3 идеи на этой неделе. Лимит исчерпан! Приходи с новыми идеями в понедельник.")
        bot.answer_callback_query(call.id)
        return

    bot.send_message(user_id, "✍️ Напиши свою идею следующим сообщением. Постарайся описать её подробно, чтобы модератор понял, как это можно реализовать.")
    
    # Переводим в режим ожидания текста
    bot.register_next_step_handler(call.message, receive_idea_text)
    bot.answer_callback_query(call.id)

# ==========================================
# ЧЕК-ИН
# ==========================================
@bot.message_handler(func=lambda message: message.text == '✅ Отметиться')
def process_daily_checkin(message):
    user_id = message.chat.id
    today = str(datetime.date.today())
    if user_id in checkin_dates and checkin_dates[user_id] == today:
        bot.send_message(user_id, "🤔 Ты уже отметился сегодня! Баллы за этот день уже начислены. Приходи завтра!")
    else:
        checkin_dates[user_id] = today
        add_score(user_id, 2)
        bot.send_message(user_id, "🎉 Отлично! Ты отметился на сегодня. +2 балла")

# ==========================================
# ЗАГЛУШКИ И ЗАПУСК
# ==========================================
@bot.message_handler(func=lambda message: message.text == 'Мой баланс')
def show_balance(message):
    user_id = message.chat.id
    score = get_user_score(user_id) # Берем баллы из базы
    bot.send_message(user_id, f"💰 <b>Твой баланс:</b> {score} баллов.\n\nКопи больше, чтобы обменять на призы!", parse_mode='HTML')

@bot.message_handler(func=lambda message: message.text == 'Правила')
def show_rules(message):
    rules_text = (
        "📖 <b>ПРАВИЛА ПРОЕКТА</b> 🎓\n\n"
        "Добро пожаловать в официальный Telegram-бот Профбюро БГЭУ! 👋\n\n"
        "Этот проект создан студентами и для студентов. 🧑‍🎓 Наша цель — сделать твою университетскую жизнь интереснее, а активность — выгодной. 💪 Здесь ты выполняешь простые задания, получаешь за них баллы 🪙 и обмениваешь их на реальный мерч (термосы, бутылки, блокноты и другие призы). 🎁\n\n"
        "⚙️ <b>Как всё устроено?</b>\n"
        "1️⃣ Выбирай любое задание из списка в меню. 📋\n"
        "2️⃣ Выполняй его (отмечайся, отвечай на вопросы, ищи локации или предлагай идеи). 🏃‍♂️\n"
        "3️⃣ Получай баллы за каждое успешное действие. 💰\n"
        "4️⃣ Копи баллы до конца семестра. 📈\n"
        "5️⃣ В конце семестра мы проводим финальный аукцион, где ты сможешь обменять свой баланс на призы. 🏆\n\n"
        "🎯 <b>Система начисления баллов:</b>\n"
        "• Ежедневный чек-ин — от 2 до 100 баллов (в зависимости от серии дней). ✅\n"
        "• Викторина дня — 5 баллов за правильный ответ (плюс бонусы за серии). 🧠\n"
        "• Квест по корпусу — 10 баллов за каждую найденную локацию. 🏛\n"
        "• Приведи друга — 20 баллов тебе и 10 баллов твоему другу. 👥\n"
        "• Идея мероприятия — до 105 баллов за качественную и реализованную идею. 💡\n\n"
        "⚠️ <b>Правила честной игры:</b>\n"
        "• Один аккаунт — один студент. Создание фейковых страниц и мультиаккаунтов запрещено, такие профили будут заблокированы. 🚫\n"
        "• Баллы начисляются только за реальные действия. Если ты отправляешь фото в квесте, его проверяет модератор. Картинки из интернета не принимаются. 📸\n"
        "• В викторине дается только одна попытка на вопрос, переиграть нельзя. 🔒\n"
        "• Спорные ситуации и вопросы по начислениям решает Профбюро БГЭУ. ⚖️\n\n"
        "Если у тебя возникнут вопросы или проблемы с ботом, ты всегда можешь написать нам: @sqiles ✉️\n\n"
        "Копи баллы, участвуй в жизни университета и забирай свои призы! 🚀🎉"
    )
    bot.send_message(message.chat.id, rules_text, parse_mode='HTML')

# ==========================================
# ОБРАБОТКА ДАННЫХ ОТ QR-СКАНЕРА (WEB APP)
# ==========================================
@bot.message_handler(content_types=['web_app_data'])
def handle_web_app_data(message):
    user_id = message.chat.id
    qr_data = message.web_app_data.data # Это текст, который считал сканер
    
    # Проверяем, не пустой ли код
    if not qr_data:
        bot.send_message(user_id, "❌ Сканер не смог распознать код. Попробуй еще раз.")
        return
        
    # 1. ПРОВЕРКА: не использовал ли этот пользователь этот код раньше
    if user_id not in user_activated_qr:
        user_activated_qr[user_id] = set()
        
    if qr_data in user_activated_qr[user_id]:
        bot.send_message(user_id, "🤔 Ты уже активировал этот QR-код! Повторно баллы не начисляются.", parse_mode='HTML')
        return
        
    # 2. НАЧИСЛЕНИЕ БАЛЛОВ
    user_activated_qr[user_id].add(qr_data) # Запоминаем код
    add_score(user_id, 40) # Начисляем 40 баллов в базу
    
    # 3. ОТВЕТ ПОЛЬЗОВАТЕЛЮ
    bot.send_message(
        user_id, 
        "🎉 <b>Ура!</b> QR-код успешно активирован!\n\nТебе начислено <b>+40 баллов</b> за посещение мероприятия. Спасибо, что был с нами! ❤️", 
        parse_mode='HTML'
    )
    
    # 4. УВЕДОМЛЕНИЕ АДМИНУ
    bot.send_message(ADMIN_ID, f"✅ Пользователь {user_id} активировал QR-код.\nКод: <code>{qr_data}</code>", parse_mode='HTML')

# --- ПРИЕМ ТЕКСТА ИДЕИ И ОТПРАВКА АДМИНУ ---
def receive_idea_text(message):
    user_id = message.chat.id
    idea_text = message.text
    
    # Проверяем, что это текст, а не стикер или фото
    if not idea_text:
        bot.send_message(user_id, "🤔 Пожалуйста, опиши идею текстом.")
        bot.register_next_step_handler(message, receive_idea_text)
        return
        
    # Обновляем счетчик отправленных идей
    user_ideas_history[user_id]["count"] += 1
    
    bot.send_message(user_id, "✅ Идея отправлена на модерацию! Если её одобрят, ты получишь +50 баллов. Жди ответа! 🔥")
    
    # Отправляем идею Админу с кнопками
    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton('✅ Одобрить', callback_data=f"idea_yes_{user_id}"),
        types.InlineKeyboardButton('❌ Отклонить', callback_data=f"idea_no_{user_id}")
    )
    
    msg = bot.send_message(
        ADMIN_ID, 
        f"💡 <b>Новая идея от пользователя {user_id}:</b>\n\n{idea_text}", 
        parse_mode='HTML', 
        reply_markup=markup
    )
    # Запоминаем, чья это идея
    pending_ideas[msg.message_id] = user_id

# --- ОБРАБОТКА РЕШЕНИЯ АДМИНА ПО ИДЕЕ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('idea_'))
def handle_admin_idea_decision(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Ты не админ!")
        return

    parts = call.data.split('_')
    decision = parts[1] # yes или no
    target_user_id = int(parts[2])
    
    msg_id = call.message.message_id
    
    if decision == 'yes':
        add_score(target_user_id, 50)
        bot.send_message(target_user_id, "🎉 <b>Ура!</b> Модератор одобрил твою идею! Тебе начислено <b>+50 баллов</b>. Спасибо, что делаешь БГЭУ лучше! ❤️", parse_mode='HTML')
        bot.edit_message_text(f"✅ Идея ОДОБРЕНА (пользователь {target_user_id})", chat_id=ADMIN_ID, message_id=msg_id)
    else:
        bot.send_message(target_user_id, "❌ <b>Увы.</b> Модератор отклонил твою идею. Пока не хватает деталей или она не подходит под формат. Подумай еще, и обязательно присылай новые идеи!", parse_mode='HTML')
        bot.edit_message_text(f"❌ Идея ОТКЛОНЕНА (пользователь {target_user_id})", chat_id=ADMIN_ID, message_id=msg_id)
        
    if msg_id in pending_ideas:
        del pending_ideas[msg_id]
        
    bot.answer_callback_query(call.id)

# ==========================================
# ЗАПУСК БОТА
# ==========================================
print('Бот запущен')
# bot.infinity_polling()