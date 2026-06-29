import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
from datetime import datetime
import json
import os

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# Токен бота
TOKEN = '8640659471:AAFLlC17k5kA1rJ2MjcSWzl2bAzlV4PIS_E'
ADMIN_ID = 191402414

# Файл для хранения данных
DATA_FILE = 'tickets_data.json'

# Состояния пользователей
(WAITING_NICK, WAITING_BUG_DESC, WAITING_BUG_VIDEO,
 WAITING_APPEAL_NICK, WAITING_APPEAL_REASON, WAITING_APPEAL_MODERATOR,
 WAITING_APPEAL_PHOTO, WAITING_REJECT_REASON, WAITING_APPEAL_REJECT_REASON) = range(9)

class TicketSystem:
    def __init__(self):
        self.user_states = {}
        self.temp_data = {}
        self.tickets = {}
        self.active_tickets = {}  # {ticket_id: admin_id}
        self.user_messages = {}  # {user_id: [message_ids]}
        self.ticket_counter = 0
        self.load_data()
    
    def load_data(self):
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self.tickets = data.get('tickets', {})
                self.active_tickets = data.get('active_tickets', {})
                self.ticket_counter = data.get('ticket_counter', 0)
        else:
            self.tickets = {}
            self.active_tickets = {}
            self.ticket_counter = 0
    
    def save_data(self):
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump({
                'tickets': self.tickets,
                'active_tickets': self.active_tickets,
                'ticket_counter': self.ticket_counter
            }, f, ensure_ascii=False, indent=2)
    
    def create_ticket(self, user_id, ticket_type, data):
        self.ticket_counter += 1
        ticket_id = f"TICKET_{self.ticket_counter}"
        ticket = {
            'id': ticket_id,
            'number': self.ticket_counter,
            'user_id': user_id,
            'type': ticket_type,  # 'bug' or 'appeal'
            'data': data,
            'status': 'pending',  # pending, in_progress, approved, rejected
            'admin_id': None,
            'created_at': datetime.now().isoformat(),
            'messages': []
        }
        self.tickets[ticket_id] = ticket
        self.save_data()
        return ticket_id
    
    def assign_ticket(self, ticket_id, admin_id):
        if ticket_id in self.tickets:
            self.tickets[ticket_id]['admin_id'] = admin_id
            self.tickets[ticket_id]['status'] = 'in_progress'
            self.active_tickets[ticket_id] = admin_id
            self.save_data()
            return True
        return False
    
    def update_ticket_status(self, ticket_id, status, reject_reason=None):
        if ticket_id in self.tickets:
            self.tickets[ticket_id]['status'] = status
            if reject_reason:
                self.tickets[ticket_id]['reject_reason'] = reject_reason
            if status in ['approved', 'rejected']:
                if ticket_id in self.active_tickets:
                    del self.active_tickets[ticket_id]
            self.save_data()
            return True
        return False
    
    def get_admin_active_tickets(self, admin_id):
        return [tid for tid, aid in self.active_tickets.items() if aid == admin_id]
    
    def add_user_message(self, user_id, message_id):
        if user_id not in self.user_messages:
            self.user_messages[user_id] = []
        self.user_messages[user_id].append(message_id)
    
    def clear_user_messages(self, user_id):
        if user_id in self.user_messages:
            self.user_messages[user_id] = []
    
    def get_user_messages(self, user_id):
        return self.user_messages.get(user_id, [])

ticket_system = TicketSystem()

# Клавиатура главного меню
def get_main_menu():
    keyboard = [
        [InlineKeyboardButton("🐛 Сообщить баг", callback_data="bug")],
        [InlineKeyboardButton("⚖️ Апелляция", callback_data="appeal")]
    ]
    return InlineKeyboardMarkup(keyboard)

# Клавиатура с кнопкой пропустить
def get_skip_keyboard():
    keyboard = [[InlineKeyboardButton("⏭️ Пропустить", callback_data="skip")]]
    return InlineKeyboardMarkup(keyboard)

# Клавиатура с кнопкой отмены
def get_cancel_keyboard():
    keyboard = [[InlineKeyboardButton("❌ Отмена", callback_data="cancel")]]
    return InlineKeyboardMarkup(keyboard)

# Клавиатура с пропуском и отменой
def get_skip_cancel_keyboard():
    keyboard = [
        [InlineKeyboardButton("⏭️ Пропустить", callback_data="skip")],
        [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
    ]
    return InlineKeyboardMarkup(keyboard)

# Клавиатура с кнопкой отмены для текстовых полей
def get_cancel_only_keyboard():
    keyboard = [[InlineKeyboardButton("❌ Отмена", callback_data="cancel")]]
    return InlineKeyboardMarkup(keyboard)

# Главное меню
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Очищаем состояние пользователя
    if user_id in ticket_system.user_states:
        del ticket_system.user_states[user_id]
    if user_id in ticket_system.temp_data:
        del ticket_system.temp_data[user_id]
    
    # Удаляем старые сообщения
    if user_id in ticket_system.user_messages:
        for msg_id in ticket_system.user_messages[user_id]:
            try:
                await context.bot.delete_message(user_id, msg_id)
            except:
                pass
        ticket_system.user_messages[user_id] = []
    
    msg = await update.message.reply_text(
        "👋 Привет!\nЯ бот-помощник, выбери необходимый пункт!",
        reply_markup=get_main_menu()
    )
    ticket_system.add_user_message(user_id, msg.message_id)

# Обработка кнопок
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    data = query.data
    
    # Обработка отмены
    if data == "cancel":
        # Удаляем все сообщения пользователя в этом диалоге
        if user_id in ticket_system.user_messages:
            for msg_id in ticket_system.user_messages[user_id]:
                try:
                    await context.bot.delete_message(user_id, msg_id)
                except:
                    pass
            ticket_system.user_messages[user_id] = []
        
        # Очищаем состояние
        if user_id in ticket_system.user_states:
            del ticket_system.user_states[user_id]
        if user_id in ticket_system.temp_data:
            del ticket_system.temp_data[user_id]
        
        msg = await query.edit_message_text(
            "❌ Действие отменено.\n\nВыберите необходимый пункт:",
            reply_markup=get_main_menu()
        )
        ticket_system.add_user_message(user_id, msg.message_id)
        return
    
    # Обработка пропуска
    if data == "skip":
        await skip_handler(update, context)
        return
    
    if data == "bug":
        ticket_system.user_states[user_id] = WAITING_NICK
        ticket_system.temp_data[user_id] = {'type': 'bug'}
        
        msg = await query.edit_message_text(
            "🐛 Сообщение о баге\n\nУкажите ваш ник в игре:",
            reply_markup=get_cancel_only_keyboard()
        )
        ticket_system.add_user_message(user_id, msg.message_id)
    
    elif data == "appeal":
        ticket_system.user_states[user_id] = WAITING_APPEAL_NICK
        ticket_system.temp_data[user_id] = {'type': 'appeal'}
        
        msg = await query.edit_message_text(
            "⚖️ Апелляция\n\nУкажите ваш ник в игре:",
            reply_markup=get_cancel_only_keyboard()
        )
        ticket_system.add_user_message(user_id, msg.message_id)
    
    # Кнопки для модератора при апелляции
    elif data.startswith("take_"):
        ticket_id = data.replace("take_", "")
        admin_id = user_id
        
        if ticket_system.assign_ticket(ticket_id, admin_id):
            ticket = ticket_system.tickets[ticket_id]
            user_id_ticket = ticket['user_id']
            
            # Уведомляем пользователя
            try:
                await context.bot.send_message(
                    user_id_ticket,
                    "✅ Ваш тикет был взят в обработку администрацией!"
                )
            except:
                pass
            
            # Кнопки для модератора
            keyboard = [
                [InlineKeyboardButton("✅ Одобрено", callback_data=f"approve_{ticket_id}")],
                [InlineKeyboardButton("❌ Отказано", callback_data=f"reject_appeal_{ticket_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(
                f"📋 Тикет №{ticket['number']}\n"
                f"Пользователь: {ticket['user_id']}\n"
                f"Ник: {ticket['data'].get('nick', 'Не указан')}\n"
                f"Причина: {ticket['data'].get('reason', 'Не указана')}\n"
                f"Модератор: {ticket['data'].get('moderator', 'Не указан')}\n\n"
                f"Выберите действие:",
                reply_markup=reply_markup
            )
        else:
            await query.edit_message_text("❌ Ошибка при взятии тикета")
    
    elif data.startswith("reject_mod_"):
        ticket_id = data.replace("reject_mod_", "")
        ticket_system.user_states[user_id] = WAITING_REJECT_REASON
        ticket_system.temp_data[user_id] = {'ticket_id': ticket_id}
        
        keyboard = [
            [InlineKeyboardButton("⏭️ Пропустить", callback_data="skip")],
            [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            "Укажите причину отказа:",
            reply_markup=reply_markup
        )
    
    elif data.startswith("approve_"):
        ticket_id = data.replace("approve_", "")
        ticket = ticket_system.tickets[ticket_id]
        
        if ticket_system.update_ticket_status(ticket_id, 'approved'):
            user_id_ticket = ticket['user_id']
            
            # Уведомляем пользователя
            try:
                await context.bot.send_message(
                    user_id_ticket,
                    "✅ Ваша апелляция одобрена!\nНаказание будет снято в течение 24 часов."
                )
            except:
                pass
            
            await query.edit_message_text(
                f"✅ Тикет №{ticket['number']} одобрен!\nПользователь уведомлен."
            )
    
    elif data.startswith("reject_appeal_"):
        ticket_id = data.replace("reject_appeal_", "")
        ticket_system.user_states[user_id] = WAITING_APPEAL_REJECT_REASON
        ticket_system.temp_data[user_id] = {'ticket_id': ticket_id}
        
        keyboard = [
            [InlineKeyboardButton("⏭️ Пропустить", callback_data="skip")],
            [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            "Укажите причину отказа:",
            reply_markup=reply_markup
        )
    
    elif data.startswith("bug_reject_"):
        ticket_id = data.replace("bug_reject_", "")
        ticket_system.user_states[user_id] = WAITING_REJECT_REASON
        ticket_system.temp_data[user_id] = {'ticket_id': ticket_id}
        
        keyboard = [
            [InlineKeyboardButton("⏭️ Пропустить", callback_data="skip")],
            [InlineKeyboardButton("❌ Отмена", callback_data="cancel")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            "Укажите причину отказа:",
            reply_markup=reply_markup
        )

# Функция для удаления всех сообщений диалога и показа итога
async def show_summary_and_clear(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id, temp, ticket_number):
    # Удаляем все сообщения пользователя в этом диалоге
    if user_id in ticket_system.user_messages:
        for msg_id in ticket_system.user_messages[user_id]:
            try:
                await context.bot.delete_message(user_id, msg_id)
            except:
                pass
        ticket_system.user_messages[user_id] = []
    
    # Формируем итоговое сообщение
    if temp.get('type') == 'bug':
        summary = f"🐛 Ваш баг отправлен!\n\n"
        summary += f"Ваш ник: {temp.get('nick', 'Не указан')}\n"
        summary += f"Описание бага: {temp.get('description', 'Не указано')}\n"
        summary += f"Видео: {'✅ Прикреплено' if temp.get('video') else '❌ Не прикреплено'}"
    else:  # appeal
        summary = f"⚖️ Ваша апелляция отправлена!\n\n"
        summary += f"Ваш ник: {temp.get('nick', 'Не указан')}\n"
        summary += f"Причина бана/мута: {temp.get('reason', 'Не указана')}\n"
        summary += f"Модератор: {temp.get('moderator', 'Не указан')}\n"
        summary += f"Фото: {'✅ Прикреплено' if temp.get('photo') else '❌ Не прикреплено'}"
    
    summary += f"\n\nНомер тикета: #{ticket_number}"
    summary += "\nОжидайте ответа администрации."
    
    # Отправляем итоговое сообщение с главным меню
    msg = await context.bot.send_message(
        user_id,
        summary,
        reply_markup=get_main_menu()
    )
    ticket_system.add_user_message(user_id, msg.message_id)
    
    # Очищаем состояние
    if user_id in ticket_system.user_states:
        del ticket_system.user_states[user_id]
    if user_id in ticket_system.temp_data:
        del ticket_system.temp_data[user_id]

# Обработка текстовых сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text
    
    # Сохраняем ID сообщения пользователя
    ticket_system.add_user_message(user_id, update.message.message_id)
    
    if user_id not in ticket_system.user_states:
        await start(update, context)
        return
    
    state = ticket_system.user_states[user_id]
    temp = ticket_system.temp_data.get(user_id, {})
    
    try:
        if state == WAITING_NICK:
            temp['nick'] = text
            ticket_system.temp_data[user_id] = temp
            ticket_system.user_states[user_id] = WAITING_BUG_DESC
            
            msg = await update.message.reply_text(
                "Опишите баг подробно:",
                reply_markup=get_cancel_only_keyboard()
            )
            ticket_system.add_user_message(user_id, msg.message_id)
        
        elif state == WAITING_BUG_DESC:
            temp['description'] = text
            ticket_system.temp_data[user_id] = temp
            ticket_system.user_states[user_id] = WAITING_BUG_VIDEO
            
            msg = await update.message.reply_text(
                "Пришлите видео (если есть) или нажмите 'Пропустить':",
                reply_markup=get_skip_cancel_keyboard()
            )
            ticket_system.add_user_message(user_id, msg.message_id)
        
        elif state == WAITING_BUG_VIDEO:
            # Если пользователь ввел текст вместо видео, пробуем создать тикет без видео
            temp['video'] = None
            ticket_system.temp_data[user_id] = temp
            
            # Создаем тикет
            ticket_id = ticket_system.create_ticket(user_id, 'bug', temp)
            ticket = ticket_system.tickets[ticket_id]
            
            # Отправляем админу
            keyboard = [
                [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
                [InlineKeyboardButton("❌ Отказать", callback_data=f"bug_reject_{ticket_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Получаем username пользователя
            user = await context.bot.get_chat(user_id)
            username = f"@{user.username}" if user.username else "Нет username"
            
            # Формируем сообщение для админа
            admin_msg = f"🐛 Новый баг! №{ticket['number']}\n"
            admin_msg += f"Пользователь: {user_id} ({username})\n"
            admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
            admin_msg += f"Описание: {temp.get('description', 'Не указано')}\n"
            admin_msg += f"Видео: Не предоставлено"
            
            await context.bot.send_message(
                ADMIN_ID,
                admin_msg,
                reply_markup=reply_markup
            )
            
            # Показываем итог и очищаем сообщения
            await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
        
        elif state == WAITING_APPEAL_NICK:
            temp['nick'] = text
            ticket_system.temp_data[user_id] = temp
            ticket_system.user_states[user_id] = WAITING_APPEAL_REASON
            
            msg = await update.message.reply_text(
                "Укажите причину бана/мута:",
                reply_markup=get_cancel_only_keyboard()
            )
            ticket_system.add_user_message(user_id, msg.message_id)
        
        elif state == WAITING_APPEAL_REASON:
            temp['reason'] = text
            ticket_system.temp_data[user_id] = temp
            ticket_system.user_states[user_id] = WAITING_APPEAL_MODERATOR
            
            msg = await update.message.reply_text(
                "Укажите ник модератора, который вас наказал:",
                reply_markup=get_cancel_only_keyboard()
            )
            ticket_system.add_user_message(user_id, msg.message_id)
        
        elif state == WAITING_APPEAL_MODERATOR:
            temp['moderator'] = text
            ticket_system.temp_data[user_id] = temp
            ticket_system.user_states[user_id] = WAITING_APPEAL_PHOTO
            
            msg = await update.message.reply_text(
                "Пришлите скриншот доказательства бана/мута (или нажмите 'Пропустить'):",
                reply_markup=get_skip_cancel_keyboard()
            )
            ticket_system.add_user_message(user_id, msg.message_id)
        
        elif state == WAITING_APPEAL_PHOTO:
            # Если пользователь ввел текст вместо фото, пробуем создать тикет без фото
            temp['photo'] = None
            ticket_system.temp_data[user_id] = temp
            
            # Создаем тикет
            ticket_id = ticket_system.create_ticket(user_id, 'appeal', temp)
            ticket = ticket_system.tickets[ticket_id]
            
            # Отправляем админу
            keyboard = [
                [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
                [InlineKeyboardButton("❌ Отказать", callback_data=f"reject_mod_{ticket_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Получаем username пользователя
            user = await context.bot.get_chat(user_id)
            username = f"@{user.username}" if user.username else "Нет username"
            
            # Формируем сообщение для админа
            admin_msg = f"⚖️ Новая апелляция! №{ticket['number']}\n"
            admin_msg += f"Пользователь: {user_id} ({username})\n"
            admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
            admin_msg += f"Причина: {temp.get('reason', 'Не указана')}\n"
            admin_msg += f"Модератор: {temp.get('moderator', 'Не указан')}\n"
            admin_msg += f"Фото: Не предоставлено"
            
            await context.bot.send_message(
                ADMIN_ID,
                admin_msg,
                reply_markup=reply_markup
            )
            
            # Показываем итог и очищаем сообщения
            await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
        
        elif state == WAITING_REJECT_REASON:
            ticket_id = temp.get('ticket_id')
            reason = text
            
            ticket = ticket_system.tickets[ticket_id]
            ticket_system.update_ticket_status(ticket_id, 'rejected', reason)
            
            # Уведомляем пользователя
            try:
                await context.bot.send_message(
                    ticket['user_id'],
                    f"❌ Ваш тикет №{ticket['number']} отклонен!\nПричина: {reason}"
                )
            except:
                pass
            
            await update.message.reply_text(
                f"✅ Тикет №{ticket['number']} отклонен.\nПользователь уведомлен."
            )
            
            del ticket_system.user_states[user_id]
            del ticket_system.temp_data[user_id]
        
        elif state == WAITING_APPEAL_REJECT_REASON:
            ticket_id = temp.get('ticket_id')
            reason = text
            
            ticket = ticket_system.tickets[ticket_id]
            ticket_system.update_ticket_status(ticket_id, 'rejected', reason)
            
            # Уведомляем пользователя
            try:
                await context.bot.send_message(
                    ticket['user_id'],
                    f"❌ Ваша апелляция №{ticket['number']} отклонена!\nПричина: {reason}"
                )
            except:
                pass
            
            await update.message.reply_text(
                f"✅ Апелляция №{ticket['number']} отклонена.\nПользователь уведомлен."
            )
            
            del ticket_system.user_states[user_id]
            del ticket_system.temp_data[user_id]
    
    except Exception as e:
        logging.error(f"Error in handle_message: {e}")
        await update.message.reply_text("❌ Произошла ошибка. Попробуйте снова /start")

# Обработка фото и видео
async def handle_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Сохраняем ID сообщения пользователя
    ticket_system.add_user_message(user_id, update.message.message_id)
    
    # Проверяем состояние
    if user_id not in ticket_system.user_states:
        await update.message.reply_text(
            "Сначала выберите действие через /start",
            reply_markup=get_main_menu()
        )
        return
    
    state = ticket_system.user_states[user_id]
    temp = ticket_system.temp_data.get(user_id, {})
    
    # Обработка видео для бага
    if state == WAITING_BUG_VIDEO:
        if update.message.video:
            temp['video'] = update.message.video.file_id
            ticket_system.temp_data[user_id] = temp
            
            # Создаем тикет
            ticket_id = ticket_system.create_ticket(user_id, 'bug', temp)
            ticket = ticket_system.tickets[ticket_id]
            
            keyboard = [
                [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
                [InlineKeyboardButton("❌ Отказать", callback_data=f"bug_reject_{ticket_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Получаем username пользователя
            user = await context.bot.get_chat(user_id)
            username = f"@{user.username}" if user.username else "Нет username"
            
            # Формируем сообщение для админа
            admin_msg = f"🐛 Новый баг! №{ticket['number']}\n"
            admin_msg += f"Пользователь: {user_id} ({username})\n"
            admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
            admin_msg += f"Описание: {temp.get('description', 'Не указано')}\n"
            admin_msg += f"Видео: Прикреплено"
            
            await context.bot.send_message(
                ADMIN_ID,
                admin_msg,
                reply_markup=reply_markup
            )
            
            # Отправляем видео админу
            await context.bot.send_video(ADMIN_ID, update.message.video.file_id)
            
            # Показываем итог и очищаем сообщения
            await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
            return
    
    # Обработка фото для апелляции
    elif state == WAITING_APPEAL_PHOTO:
        if update.message.photo:
            photo = update.message.photo[-1].file_id
            temp['photo'] = photo
            ticket_system.temp_data[user_id] = temp
            
            # Создаем тикет
            ticket_id = ticket_system.create_ticket(user_id, 'appeal', temp)
            ticket = ticket_system.tickets[ticket_id]
            
            keyboard = [
                [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
                [InlineKeyboardButton("❌ Отказать", callback_data=f"reject_mod_{ticket_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Получаем username пользователя
            user = await context.bot.get_chat(user_id)
            username = f"@{user.username}" if user.username else "Нет username"
            
            # Формируем сообщение для админа
            admin_msg = f"⚖️ Новая апелляция! №{ticket['number']}\n"
            admin_msg += f"Пользователь: {user_id} ({username})\n"
            admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
            admin_msg += f"Причина: {temp.get('reason', 'Не указана')}\n"
            admin_msg += f"Модератор: {temp.get('moderator', 'Не указан')}\n"
            admin_msg += f"Фото: Прикреплено"
            
            await context.bot.send_message(
                ADMIN_ID,
                admin_msg,
                reply_markup=reply_markup
            )
            
            # Отправляем фото админу
            await context.bot.send_photo(ADMIN_ID, photo)
            
            # Показываем итог и очищаем сообщения
            await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
            return
    
    # Если пользователь отправил медиа, но не в нужном состоянии
    else:
        await update.message.reply_text(
            "Сейчас не ожидается прикрепление файлов.\n"
            "Пожалуйста, следуйте инструкциям бота.",
            reply_markup=get_main_menu()
        )

# Обработчик пропуска через кнопку
async def skip_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    
    if user_id not in ticket_system.user_states:
        await query.answer("Нет активного действия")
        return
    
    state = ticket_system.user_states[user_id]
    temp = ticket_system.temp_data.get(user_id, {})
    
    if state == WAITING_BUG_VIDEO:
        temp['video'] = None
        ticket_system.temp_data[user_id] = temp
        
        # Создаем тикет
        ticket_id = ticket_system.create_ticket(user_id, 'bug', temp)
        ticket = ticket_system.tickets[ticket_id]
        
        keyboard = [
            [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
            [InlineKeyboardButton("❌ Отказать", callback_data=f"bug_reject_{ticket_id}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        # Получаем username пользователя
        user = await context.bot.get_chat(user_id)
        username = f"@{user.username}" if user.username else "Нет username"
        
        # Формируем сообщение для админа
        admin_msg = f"🐛 Новый баг! №{ticket['number']}\n"
        admin_msg += f"Пользователь: {user_id} ({username})\n"
        admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
        admin_msg += f"Описание: {temp.get('description', 'Не указано')}\n"
        admin_msg += f"Видео: Не предоставлено"
        
        await context.bot.send_message(
            ADMIN_ID,
            admin_msg,
            reply_markup=reply_markup
        )
        
        # Показываем итог и очищаем сообщения
        await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
        
    elif state == WAITING_APPEAL_PHOTO:
        temp['photo'] = None
        ticket_system.temp_data[user_id] = temp
        
        # Создаем тикет
        ticket_id = ticket_system.create_ticket(user_id, 'appeal', temp)
        ticket = ticket_system.tickets[ticket_id]
        
        keyboard = [
            [InlineKeyboardButton("📥 Взять в работу", callback_data=f"take_{ticket_id}")],
            [InlineKeyboardButton("❌ Отказать", callback_data=f"reject_mod_{ticket_id}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        # Получаем username пользователя
        user = await context.bot.get_chat(user_id)
        username = f"@{user.username}" if user.username else "Нет username"
        
        # Формируем сообщение для админа
        admin_msg = f"⚖️ Новая апелляция! №{ticket['number']}\n"
        admin_msg += f"Пользователь: {user_id} ({username})\n"
        admin_msg += f"Ник: {temp.get('nick', 'Не указан')}\n"
        admin_msg += f"Причина: {temp.get('reason', 'Не указана')}\n"
        admin_msg += f"Модератор: {temp.get('moderator', 'Не указан')}\n"
        admin_msg += f"Фото: Не предоставлено"
        
        await context.bot.send_message(
            ADMIN_ID,
            admin_msg,
            reply_markup=reply_markup
        )
        
        # Показываем итог и очищаем сообщения
        await show_summary_and_clear(update, context, user_id, temp, ticket['number'])
    
    elif state == WAITING_REJECT_REASON:
        ticket_id = temp.get('ticket_id')
        ticket = ticket_system.tickets[ticket_id]
        ticket_system.update_ticket_status(ticket_id, 'rejected', "Причина не указана")
        
        try:
            await context.bot.send_message(
                ticket['user_id'],
                f"❌ Ваш тикет №{ticket['number']} отклонен!\nПричина: Причина не указана"
            )
        except:
            pass
        
        await query.edit_message_text(
            f"✅ Тикет №{ticket['number']} отклонен.\nПользователь уведомлен."
        )
        
        del ticket_system.user_states[user_id]
        del ticket_system.temp_data[user_id]
    
    elif state == WAITING_APPEAL_REJECT_REASON:
        ticket_id = temp.get('ticket_id')
        ticket = ticket_system.tickets[ticket_id]
        ticket_system.update_ticket_status(ticket_id, 'rejected', "Причина не указана")
        
        try:
            await context.bot.send_message(
                ticket['user_id'],
                f"❌ Ваша апелляция №{ticket['number']} отклонена!\nПричина: Причина не указана"
            )
        except:
            pass
        
        await query.edit_message_text(
            f"✅ Апелляция №{ticket['number']} отклонена.\nПользователь уведомлен."
        )
        
        del ticket_system.user_states[user_id]
        del ticket_system.temp_data[user_id]
    
    await query.answer()

# Команда /my_tickets для админа
async def my_tickets_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id != ADMIN_ID:
        await update.message.reply_text("❌ Эта команда только для администрации")
        return
    
    active_tickets = ticket_system.get_admin_active_tickets(user_id)
    
    if not active_tickets:
        await update.message.reply_text("У вас нет активных тикетов")
        return
    
    text = "📋 Ваши активные тикеты:\n\n"
    for ticket_id in active_tickets:
        ticket = ticket_system.tickets[ticket_id]
        text += f"#{ticket['number']}\n"
        text += f"Тип: {ticket['type']}\n"
        text += f"Пользователь: {ticket['user_id']}\n"
        text += f"Статус: {ticket['status']}\n\n"
    
    await update.message.reply_text(text)

# Команда /all_tickets для админа
async def all_tickets_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id != ADMIN_ID:
        await update.message.reply_text("❌ Эта команда только для администрации")
        return
    
    if not ticket_system.tickets:
        await update.message.reply_text("Нет тикетов")
        return
    
    text = "📋 Все тикеты:\n\n"
    for ticket_id, ticket in list(ticket_system.tickets.items())[-10:]:
        text += f"#{ticket['number']}\n"
        text += f"Тип: {ticket['type']}\n"
        text += f"Пользователь: {ticket['user_id']}\n"
        text += f"Статус: {ticket['status']}\n\n"
    
    await update.message.reply_text(text)

def main():
    # Создаем приложение
    application = Application.builder().token(TOKEN).build()
    
    # Регистрируем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("my_tickets", my_tickets_handler))
    application.add_handler(CommandHandler("all_tickets", all_tickets_handler))
    
    application.add_handler(CallbackQueryHandler(button_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_handler(MessageHandler(filters.PHOTO | filters.VIDEO, handle_media))
    
    # Запускаем бота
    print("Бот запущен...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()