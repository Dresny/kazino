import os
import logging
import shutil
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CallbackQueryHandler, MessageHandler, filters, CommandHandler
from database import Database
import html

logger = logging.getLogger(__name__)
db = Database()


class AdminPanel:
    def __init__(self, app, config):
        self.app = app
        self.config = config

        # Регистрация админских команд
        self.app.add_handler(CommandHandler("admin", self.admin_command))
        self.app.add_handler(CallbackQueryHandler(self.admin_button_handler, pattern="^admin_"))
        self.app.add_handler(MessageHandler(filters.PHOTO, self.handle_card_photo))

        # Добавляем админов из конфига в БД
        admin_ids = getattr(self.config, 'ADMIN_IDS', [])
        if isinstance(admin_ids, list):
            for admin_id in admin_ids:
                try:
                    db.add_admin(admin_id, f"admin_{admin_id}")
                except Exception as e:
                    logger.error(f"Ошибка при добавлении админа {admin_id}: {e}")
        elif admin_ids:
            try:
                db.add_admin(admin_ids, f"admin_{admin_ids}")
            except Exception as e:
                logger.error(f"Ошибка при добавлении админа {admin_ids}: {e}")

    async def check_admin(self, user_id: int) -> bool:
        """Проверка прав админа"""
        admin_ids = getattr(self.config, 'ADMIN_IDS', [])
        if isinstance(admin_ids, list) and user_id in admin_ids:
            return True
        elif admin_ids == user_id:
            return True
        return db.is_admin(user_id)

    async def admin_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /admin для доступа к панели"""
        user_id = update.effective_user.id

        if context.args and self.config.ADMIN_PASSWORD:
            if context.args[0] == self.config.ADMIN_PASSWORD:
                db.add_admin(user_id, update.effective_user.username)
                await update.message.reply_text("✅ Вы получили права администратора!")
                return await self.show_admin_menu(update, context)
            else:
                await update.message.reply_text("❌ Неверный пароль!")
                return

        if not await self.check_admin(user_id):
            await update.message.reply_text("❌ У вас нет прав администратора!")
            return

        await self.show_admin_menu(update, context)

    async def show_admin_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE,
                              message_id: int = None):
        """Показать меню админ-панели"""
        user = update.effective_user

        keyboard = [
            [InlineKeyboardButton("🃏 Управление карточками", callback_data="admin_cards")],
            [InlineKeyboardButton("🔄 Модерация карточек", callback_data="admin_pending_cards")],
            [InlineKeyboardButton("👤 Управление пользователями", callback_data="admin_users")],
            [InlineKeyboardButton("💰 Управление балансом", callback_data="admin_balance")],
            [InlineKeyboardButton("📢 Рассылка", callback_data="admin_mailing")],
            [InlineKeyboardButton("🚫 Заблокированные", callback_data="admin_blocked")],
            [InlineKeyboardButton("📊 Статистика", callback_data="admin_stats")],
            [InlineKeyboardButton("⚙️ Админы", callback_data="admin_admins")],
            [InlineKeyboardButton("🔙 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        text = f"🛠 <b>Админ-панель</b>\n\nПривет, {html.escape(user.first_name)}!\nВыберите раздел:"

        if message_id:
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            if update.callback_query:
                await update.callback_query.message.reply_text(text, reply_markup=reply_markup,
                                                               parse_mode='HTML')
            else:
                await update.message.reply_text(text, reply_markup=reply_markup,
                                                parse_mode='HTML')

    # === УПРАВЛЕНИЕ КАРТОЧКАМИ ===

    async def show_cards_management(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Меню управления карточками"""
        query = update.callback_query
        await query.answer()

        rarities = db.get_all_rarities()

        text = "🃏 <b>Управление карточками</b>\n\n"
        text += "<b>Существующие редкости:</b>\n"

        for rarity in rarities:
            emoji = "👤" if rarity['is_custom'] else "⭐"
            text += f"{emoji} {rarity['name']} - {rarity['price']} тенге (вес: {rarity['weight']}%)\n"

        keyboard = [
            [InlineKeyboardButton("➕ Добавить карточку", callback_data="admin_add_card")],
            [InlineKeyboardButton("➕ Добавить редкость", callback_data="admin_add_rarity")],
            [InlineKeyboardButton("✏️ Изменить цену", callback_data="admin_edit_price")],
            [InlineKeyboardButton("🗑 Удалить редкость", callback_data="admin_delete_rarity")],
            [InlineKeyboardButton("📁 Просмотреть карточки", callback_data="admin_view_cards")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    # === МОДЕРАЦИЯ КАРТОЧЕК ===

    async def show_pending_cards(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать карточки на модерации"""
        query = update.callback_query
        await query.answer()

        pending_cards = db.get_pending_cards()

        text = "🔄 <b>Карточки на модерации:</b>\n\n"

        if not pending_cards:
            text += "Нет карточек на модерации."
        else:
            for i, card in enumerate(pending_cards, 1):
                text += f"{i}. <b>{html.escape(card['card_name'])}</b>\n"
                text += f"   👤 От: {card['user_id']}\n"
                text += f"   🕐 {card['submitted_at'][:16]}\n"
                text += f"   🆔 ID: {card['id']}\n\n"

        keyboard = [
            [InlineKeyboardButton("✅ Одобрить карточку", callback_data="admin_approve_card")],
            [InlineKeyboardButton("❌ Отклонить карточку", callback_data="admin_reject_card")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_cards")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def approve_card_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на одобрение карточки"""
        query = update.callback_query
        await query.answer()

        pending_cards = db.get_pending_cards()

        if not pending_cards:
            await query.message.edit_text(
                "❌ Нет карточек на модерации!",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("🔙 Назад", callback_data="admin_pending_cards")
                ]]),
                parse_mode='HTML'
            )
            return

        text = "✅ <b>Одобрение карточки</b>\n\nОтправьте ID карточки для одобрения:\n\n"
        for card in pending_cards:
            text += f"• ID {card['id']}: {html.escape(card['card_name'])}\n"

        text += "\nДля отмены отправьте /cancel"

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_approve_card'] = True

    async def reject_card_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на отклонение карточки"""
        query = update.callback_query
        await query.answer()

        pending_cards = db.get_pending_cards()

        if not pending_cards:
            await query.message.edit_text(
                "❌ Нет карточек на модерации!",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("🔙 Назад", callback_data="admin_pending_cards")
                ]]),
                parse_mode='HTML'
            )
            return

        text = "❌ <b>Отклонение карточки</b>\n\nОтправьте ID карточки для отклонения:\n\n"
        for card in pending_cards:
            text += f"• ID {card['id']}: {html.escape(card['card_name'])}\n"

        text += "\nДля отмены отправьте /cancel"

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_reject_card'] = True

    async def add_card_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на добавление карточки"""
        query = update.callback_query
        await query.answer()

        rarities = db.get_all_rarities()

        keyboard = []
        for rarity in rarities:
            keyboard.append([InlineKeyboardButton(
                f"{rarity['name']} ({rarity['price']} тенге)",
                callback_data=f"admin_select_rarity_{rarity['name']}"
            )])
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="admin_cards")])

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = (
            "🖼 <b>Добавление карточки</b>\n\n"
            "Выберите редкость карточки, затем отправьте изображение.\n"
            "Название файла станет названием карточки."
        )

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def add_rarity_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на добавление новой редкости"""
        query = update.callback_query
        await query.answer()

        text = (
            "➕ <b>Добавление новой редкости</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>Название,Цена,Вес</code>\n\n"
            "Пример: <code>Эпический,200,5</code>\n\n"
            "Вес - это шанс выпадения в %\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_rarity_add'] = True

    async def edit_price_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на изменение цены редкости"""
        query = update.callback_query
        await query.answer()

        text = (
            "✏️ <b>Изменение цены редкости</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>Название редкости,Новая цена</code>\n\n"
            "Пример: <code>Обычный,20</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_price_edit'] = True

    async def delete_rarity_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на удаление редкости"""
        query = update.callback_query
        await query.answer()

        rarities = db.get_all_rarities()

        text = "🗑 <b>Удаление редкости</b>\n\nВыберите редкость для удаления:\n\n"

        keyboard = []
        for rarity in rarities:
            if rarity['is_custom']:  # Только пользовательские редкости можно удалять
                keyboard.append([InlineKeyboardButton(
                    f"{rarity['name']} ({rarity['price']} тенге)",
                    callback_data=f"admin_delete_rarity_conf_{rarity['name']}"
                )])

        if not keyboard:
            text += "Нет пользовательских редкостей для удаления."
            keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="admin_cards")])
        else:
            keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="admin_cards")])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def view_cards(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Просмотр карточек в папках"""
        query = update.callback_query
        await query.answer()

        rarities = db.get_all_rarities()

        text = "📁 <b>Карточки в базе:</b>\n\n"

        for rarity in rarities:
            rarity_path = os.path.join(self.config.CARDS_PATH, rarity['name'])
            if os.path.exists(rarity_path):
                cards = [f for f in os.listdir(rarity_path)
                         if f.lower().endswith(('.png', '.jpg', '.jpeg', '.gif'))]
                emoji = "👤" if rarity['is_custom'] else "⭐"
                text += f"{emoji} <b>{rarity['name']}:</b> {len(cards)} карточек\n"
                if cards:
                    for card in cards[:3]:  # Показываем первые 3
                        text += f"  • {html.escape(card)}\n"
                    if len(cards) > 3:
                        text += f"  ... и еще {len(cards) - 3}\n"
                text += "\n"

        keyboard = [
            [InlineKeyboardButton("🗑 Удалить карточку", callback_data="admin_delete_card")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_cards")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def delete_card_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на удаление карточки"""
        query = update.callback_query
        await query.answer()

        text = (
            "🗑 <b>Удаление карточки</b>\n\n"
            "Отправьте путь к карточке в формате:\n"
            "<code>Редкость/Название файла</code>\n\n"
            "Пример: <code>Обычный/card1.jpg</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_card_delete'] = True

    async def handle_card_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработка загруженной карточки"""
        user_id = update.effective_user.id

        if not await self.check_admin(user_id):
            return

        if not context.user_data.get('awaiting_card_rarity'):
            return

        rarity = context.user_data['awaiting_card_rarity']
        photo = update.message.photo[-1]
        file = await photo.get_file()

        # Создаем папку если её нет
        rarity_path = os.path.join(self.config.CARDS_PATH, rarity)
        os.makedirs(rarity_path, exist_ok=True)

        # Получаем имя файла
        if update.message.caption:
            file_name = update.message.caption.strip()
            if not file_name.lower().endswith(('.png', '.jpg', '.jpeg', '.gif')):
                file_name += '.jpg'
        else:
            file_name = f"card_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"

        file_path = os.path.join(rarity_path, file_name)

        # Скачиваем файл
        await file.download_to_drive(file_path)

        await update.message.reply_text(
            f"✅ Карточка успешно добавлена!\n"
            f"Редкость: {rarity}\n"
            f"Файл: {file_name}"
        )

        context.user_data.pop('awaiting_card_rarity', None)

    # === УПРАВЛЕНИЕ БАЛАНСОМ ===

    async def show_balance_management(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Меню управления балансом"""
        query = update.callback_query
        await query.answer()

        text = (
            "💰 <b>Управление балансом</b>\n\n"
            "Выберите действие:"
        )

        keyboard = [
            [InlineKeyboardButton("➕ Начислить тенге", callback_data="admin_add_balance")],
            [InlineKeyboardButton("➖ Снять тенге", callback_data="admin_remove_balance")],
            [InlineKeyboardButton("✏️ Установить баланс", callback_data="admin_set_balance")],
            [InlineKeyboardButton("💎 Начислить ФайдюКоин", callback_data="admin_add_faidyu")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def add_balance_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на добавление баланса"""
        query = update.callback_query
        await query.answer()

        text = (
            "➕ <b>Начисление тенге</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>ID пользователя,Сумма</code>\n\n"
            "Пример: <code>123456789,100</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_add_balance'] = True

    async def remove_balance_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на снятие баланса"""
        query = update.callback_query
        await query.answer()

        text = (
            "➖ <b>Снятие тенге</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>ID пользователя,Сумма</code>\n\n"
            "Пример: <code>123456789,50</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_remove_balance'] = True

    async def set_balance_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на установку баланса"""
        query = update.callback_query
        await query.answer()

        text = (
            "✏️ <b>Установка баланса</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>ID пользователя,Новый баланс</code>\n\n"
            "Пример: <code>123456789,1000</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_set_balance'] = True

    async def add_faidyu_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на начисление ФайдюКоин"""
        query = update.callback_query
        await query.answer()

        text = (
            "💎 <b>Начисление ФайдюКоин</b>\n\n"
            "Отправьте данные в формате:\n"
            "<code>ID пользователя,Количество</code>\n\n"
            "Пример: <code>123456789,10</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_add_faidyu'] = True

    # === РАССЫЛКА ===

    async def show_mailing_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Меню рассылки"""
        query = update.callback_query
        await query.answer()

        text = (
            "📢 <b>Рассылка сообщений</b>\n\n"
            "Выберите тип рассылки:"
        )

        keyboard = [
            [InlineKeyboardButton("✏️ Создать рассылку", callback_data="admin_create_mailing")],
            [InlineKeyboardButton("📋 История рассылок", callback_data="admin_mailing_history")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def create_mailing_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Запрос на создание рассылки"""
        query = update.callback_query
        await query.answer()

        text = (
            "✏️ <b>Создание рассылки</b>\n\n"
            "Отправьте текст сообщения для рассылки.\n"
            "Можно использовать HTML-теги:\n"
            "<code>&lt;b&gt;жирный&lt;/b&gt;</code>\n"
            "<code>&lt;i&gt;курсив&lt;/i&gt;</code>\n"
            "<code>&lt;code&gt;код&lt;/code&gt;</code>\n\n"
            "Для отмены отправьте /cancel"
        )

        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_mailing_text'] = True

    async def confirm_mailing(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Подтверждение рассылки"""
        message_text = update.message.text
        context.user_data['mailing_text'] = message_text

        # Получаем количество получателей
        users = db.get_all_users()
        recipients_count = len(users)

        text = (
            "📢 <b>Подтверждение рассылки</b>\n\n"
            f"Текст сообщения:\n<code>{html.escape(message_text[:200])}</code>\n"
            f"{'...' if len(message_text) > 200 else ''}\n\n"
            f"👥 Получателей: {recipients_count}\n\n"
            "Отправить рассылку?"
        )

        keyboard = [
            [InlineKeyboardButton("✅ Отправить", callback_data="admin_send_mailing")],
            [InlineKeyboardButton("❌ Отмена", callback_data="admin_mailing")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode='HTML')
        context.user_data.pop('awaiting_mailing_text', None)

    async def send_mailing(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Отправка рассылки"""
        query = update.callback_query
        await query.answer()

        admin_id = query.from_user.id
        message_text = context.user_data.get('mailing_text')

        if not message_text:
            await query.message.edit_text("❌ Ошибка: текст рассылки не найден!")
            return

        users = db.get_all_users()
        success_count = 0
        fail_count = 0

        await query.message.edit_text("📢 Идет отправка рассылки...")

        for user in users:
            try:
                await self.app.bot.send_message(
                    chat_id=user['user_id'],
                    text=message_text,
                    parse_mode='HTML'
                )
                success_count += 1
                await asyncio.sleep(0.05)  # Небольшая задержка чтобы не флудить
            except Exception as e:
                logger.error(f"Ошибка отправки пользователю {user['user_id']}: {e}")
                fail_count += 1

        # Сохраняем в историю
        db.add_mailing_history(admin_id, message_text[:100], success_count)

        result_text = (
            "✅ <b>Рассылка завершена!</b>\n\n"
            f"📨 Успешно отправлено: {success_count}\n"
            f"❌ Не удалось отправить: {fail_count}"
        )

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="admin_mailing")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(result_text, reply_markup=reply_markup, parse_mode='HTML')
        context.user_data.pop('mailing_text', None)

    async def show_mailing_history(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать историю рассылок"""
        query = update.callback_query
        await query.answer()

        history = db.get_mailing_history()

        text = "📋 <b>История рассылок:</b>\n\n"

        if not history:
            text += "Рассылок пока не было."
        else:
            for item in history:
                text += f"🕐 {item['sent_at'][:16]}\n"
                text += f"👤 Админ: {item['admin_id']}\n"
                text += f"📨 Получателей: {item['recipients_count']}\n"
                text += f"💬 Текст: {html.escape(item['message_text'])}\n\n"

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="admin_mailing")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    # === УПРАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯМИ ===

    async def show_users_management(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Управление пользователями"""
        query = update.callback_query
        await query.answer()

        top_players = db.get_top_players(10)

        text = "👤 <b>Последние 10 пользователей:</b>\n\n"

        if not top_players:
            text += "Пользователей нет."
        else:
            for i, player in enumerate(top_players, 1):
                username = player['username'] or f"ID: {player['user_id']}"
                safe_username = html.escape(str(username))
                text += f"{i}. @{safe_username}\n"
                text += f"   💰 {player['balance']} тенге\n"
                text += f"   💎 {player['faidyucoins']} ФК\n"
                text += f"   🃏 {player['card_count']} карт\n"
                text += f"   🆔 Пользователь: {player['user_id']}\n\n"

        keyboard = [
            [InlineKeyboardButton("🚫 Заблокировать", callback_data="admin_block_user")],
            [InlineKeyboardButton("✅ Разблокировать", callback_data="admin_unblock_user")],
            [InlineKeyboardButton("🔍 Поиск", callback_data="admin_search")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_blocked_users(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать заблокированных пользователей"""
        query = update.callback_query
        await query.answer()

        blocked_users = db.get_blocked_users()

        text = "🚫 <b>Заблокированные пользователи:</b>\n\n"

        if not blocked_users:
            text += "Нет заблокированных пользователей."
        else:
            for i, user in enumerate(blocked_users, 1):
                username = user['username'] or f"ID: {user['user_id']}"
                safe_username = html.escape(str(username))
                safe_blocked_by = html.escape(str(user['blocked_by']))
                safe_reason = html.escape(str(user['reason']))

                text += f"{i}. @{safe_username}\n"
                text += f"   👤 Заблокировал: {safe_blocked_by}\n"
                text += f"   📝 Причина: {safe_reason}\n"
                text += f"   🕐 {user['blocked_at'][:16]}\n"
                text += f"   🆔 Пользователь: {user['user_id']}\n\n"

        keyboard = [
            [InlineKeyboardButton("✅ Разблокировать всех", callback_data="admin_unblock_all")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать статистику"""
        query = update.callback_query
        await query.answer()

        stats = db.get_user_stats()
        period = db.get_current_period()

        time_left = ""
        if period:
            end_time = datetime.fromisoformat(period['end_date'])
            left = end_time - datetime.now()
            days = left.days
            hours = left.seconds // 3600
            time_left = f"{days}д {hours}ч"

        text = (
            "📊 <b>Статистика бота:</b>\n\n"
            f"👥 Всего пользователей: {stats['total_users']}\n"
            f"🚫 Заблокированных: {stats['blocked_users']}\n"
            f"💰 Общий баланс: {stats['total_balance']} тенге\n"
            f"💎 Всего ФайдюКоин: {stats['total_faidyucoins']}\n"
            f"🃏 Всего карточек: {stats['total_cards']}\n"
            f"🎴 Активных карточек: {stats['active_cards']}\n"
            f"🎲 Редкостей карточек: {stats['rarities_count']}\n"
            f"🔄 На модерации: {stats['pending_cards']}\n\n"
            f"⏳ До конца периода: {time_left}"
        )

        keyboard = [
            [InlineKeyboardButton("🔄 Обновить", callback_data="admin_stats")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_admins(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать список админов"""
        query = update.callback_query
        await query.answer()

        admins = db.get_admins()
        config_admins = getattr(self.config, 'ADMIN_IDS', [])

        text = "⚙️ <b>Администраторы:</b>\n\n"

        if config_admins:
            text += "<b>Из конфига:</b>\n"
            for admin_id in config_admins:
                text += f"• {admin_id} (главный)\n"
            text += "\n"

        if admins:
            text += "<b>Из базы данных:</b>\n"
            for i, admin in enumerate(admins, 1):
                username = admin['username'] or f"ID: {admin['user_id']}"
                safe_username = html.escape(str(username))
                text += f"{i}. @{safe_username}\n"
                text += f"   🆔 ID: {admin['user_id']}\n"
                text += f"   📅 Добавлен: {admin['added_at'][:16]}\n\n"

        if not admins and not config_admins:
            text += "Нет администраторов."

        keyboard = [
            [InlineKeyboardButton("➕ Добавить админа", callback_data="admin_add_admin")],
            [InlineKeyboardButton("➖ Удалить админа", callback_data="admin_remove_admin")],
            [InlineKeyboardButton("🔙 Назад", callback_data="admin_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    # === ОБРАБОТЧИКИ КНОПОК ===

    async def admin_button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик кнопок админ-панели"""
        query = update.callback_query
        data = query.data

        await query.answer()

        if not await self.check_admin(query.from_user.id):
            await query.message.edit_text("❌ У вас нет прав администратора!")
            return

        # Главное меню
        if data == "admin_menu":
            await self.show_admin_menu(update, context, query.message.message_id)

        # Управление карточками
        elif data == "admin_cards":
            await self.show_cards_management(update, context)
        elif data == "admin_pending_cards":
            await self.show_pending_cards(update, context)
        elif data == "admin_approve_card":
            await self.approve_card_prompt(update, context)
        elif data == "admin_reject_card":
            await self.reject_card_prompt(update, context)
        elif data == "admin_add_card":
            await self.add_card_prompt(update, context)
        elif data == "admin_add_rarity":
            await self.add_rarity_prompt(update, context)
        elif data == "admin_edit_price":
            await self.edit_price_prompt(update, context)
        elif data == "admin_delete_rarity":
            await self.delete_rarity_prompt(update, context)
        elif data == "admin_view_cards":
            await self.view_cards(update, context)
        elif data == "admin_delete_card":
            await self.delete_card_prompt(update, context)
        elif data.startswith("admin_select_rarity_"):
            rarity = data.replace("admin_select_rarity_", "")
            context.user_data['awaiting_card_rarity'] = rarity
            await query.message.edit_text(
                f"📤 Отправьте изображение для редкости <b>{rarity}</b>\n"
                f"В подписи к фото можно указать название файла.\n\n"
                f"Для отмены отправьте /cancel",
                parse_mode='HTML'
            )
        elif data.startswith("admin_delete_rarity_conf_"):
            rarity = data.replace("admin_delete_rarity_conf_", "")
            if db.delete_rarity(rarity):
                # Удаляем папку с карточками
                rarity_path = os.path.join(self.config.CARDS_PATH, rarity)
                if os.path.exists(rarity_path):
                    shutil.rmtree(rarity_path)
                await query.message.edit_text(f"✅ Редкость '{rarity}' удалена!")
            else:
                await query.message.edit_text("❌ Не удалось удалить редкость!")

        # Управление балансом
        elif data == "admin_balance":
            await self.show_balance_management(update, context)
        elif data == "admin_add_balance":
            await self.add_balance_prompt(update, context)
        elif data == "admin_remove_balance":
            await self.remove_balance_prompt(update, context)
        elif data == "admin_set_balance":
            await self.set_balance_prompt(update, context)
        elif data == "admin_add_faidyu":
            await self.add_faidyu_prompt(update, context)

        # Рассылка
        elif data == "admin_mailing":
            await self.show_mailing_menu(update, context)
        elif data == "admin_create_mailing":
            await self.create_mailing_prompt(update, context)
        elif data == "admin_mailing_history":
            await self.show_mailing_history(update, context)
        elif data == "admin_send_mailing":
            await self.send_mailing(update, context)

        # Управление пользователями
        elif data == "admin_users":
            await self.show_users_management(update, context)
        elif data == "admin_blocked":
            await self.show_blocked_users(update, context)
        elif data == "admin_stats":
            await self.show_stats(update, context)
        elif data == "admin_admins":
            await self.show_admins(update, context)
        elif data == "admin_search":
            await self.search_user_prompt(update, context)
        elif data == "admin_block_user":
            await self.block_user_prompt(update, context)
        elif data == "admin_unblock_user":
            await self.unblock_user_prompt(update, context)
        elif data == "admin_unblock_all":
            blocked_users = db.get_blocked_users()
            for user in blocked_users:
                db.unblock_user(user['user_id'])
            await query.message.edit_text(f"✅ Все пользователи ({len(blocked_users)}) разблокированы!")
        elif data == "admin_add_admin":
            await self.add_admin_prompt(update, context)
        elif data == "admin_remove_admin":
            await self.remove_admin_prompt(update, context)

    # === ОБРАБОТЧИК СООБЩЕНИЙ ===

    async def handle_admin_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработка сообщений для админ-панели"""
        user_id = update.effective_user.id

        if not await self.check_admin(user_id):
            return

        message_text = update.message.text

        # Обработка отмены
        if message_text.lower() == '/cancel':
            context.user_data.clear()
            await update.message.reply_text("❌ Действие отменено.")
            await self.show_admin_menu(update, context)
            return

        # Одобрение карточки
        if context.user_data.get('awaiting_approve_card'):
            try:
                card_id = int(message_text)
                card = db.approve_card(card_id, update.effective_user.id)

                if card:
                    await update.message.reply_text(
                        f"✅ Карточка '{card['card_name']}' одобрена!\n"
                        f"Она добавлена в редкость 'Потужная'"
                    )

                    # Уведомляем создателя
                    try:
                        await context.bot.send_message(
                            chat_id=card['user_id'],
                            text=f"🎉 Ваша карточка '{card['card_name']}' одобрена!\n"
                                 f"Теперь её могут получить другие игроки!"
                        )
                    except:
                        pass
                else:
                    await update.message.reply_text("❌ Карточка не найдена!")
            except ValueError:
                await update.message.reply_text("❌ Неверный ID!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Отклонение карточки
        elif context.user_data.get('awaiting_reject_card'):
            try:
                card_id = int(message_text)
                pending_cards = db.get_pending_cards()
                card_info = next((c for c in pending_cards if c['id'] == card_id), None)

                if card_info and db.reject_card(card_id, update.effective_user.id):
                    await update.message.reply_text(f"❌ Карточка отклонена!")

                    # Уведомляем создателя
                    try:
                        await context.bot.send_message(
                            chat_id=card_info['user_id'],
                            text=f"❌ Ваша карточка '{card_info['card_name']}' отклонена.\n"
                                 f"Попробуйте отправить другую карточку в следующем периоде!"
                        )
                    except:
                        pass
                else:
                    await update.message.reply_text("❌ Карточка не найдена!")
            except ValueError:
                await update.message.reply_text("❌ Неверный ID!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Добавление редкости
        elif context.user_data.get('awaiting_rarity_add'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    name = parts[0].strip()
                    price = int(parts[1].strip())
                    weight = int(parts[2].strip()) if len(parts) > 2 else 10

                    if db.add_rarity(name, price, weight, is_custom=True):
                        # Создаем папку для новой редкости
                        rarity_path = os.path.join(self.config.CARDS_PATH, name)
                        os.makedirs(rarity_path, exist_ok=True)

                        await update.message.reply_text(
                            f"✅ Редкость '{name}' добавлена!\n"
                            f"Цена: {price} тенге\n"
                            f"Вес: {weight}%"
                        )
                    else:
                        await update.message.reply_text("❌ Такая редкость уже существует!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: Название,Цена,Вес")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Изменение цены
        elif context.user_data.get('awaiting_price_edit'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    name = parts[0].strip()
                    price = int(parts[1].strip())

                    if db.update_rarity_price(name, price):
                        await update.message.reply_text(
                            f"✅ Цена редкости '{name}' изменена на {price} тенге!"
                        )
                    else:
                        await update.message.reply_text("❌ Редкость не найдена!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: Название,Цена")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Удаление карточки
        elif context.user_data.get('awaiting_card_delete'):
            try:
                path_parts = message_text.split('/')
                if len(path_parts) == 2:
                    rarity = path_parts[0].strip()
                    card_name = path_parts[1].strip()

                    file_path = os.path.join(self.config.CARDS_PATH, rarity, card_name)
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        await update.message.reply_text(f"✅ Карточка '{card_name}' удалена!")
                    else:
                        await update.message.reply_text("❌ Карточка не найдена!")
                else:
                    await update.message.reply_text("❌ Неверный формат! Используйте: Редкость/Название")
            except Exception as e:
                await update.message.reply_text(f"❌ Ошибка: {e}")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Добавление баланса
        elif context.user_data.get('awaiting_add_balance'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    target_id = int(parts[0].strip())
                    amount = int(parts[1].strip())

                    if db.update_balance(target_id, amount):
                        await update.message.reply_text(
                            f"✅ Пользователю (ID: {target_id}) начислено {amount} тенге!"
                        )
                    else:
                        await update.message.reply_text("❌ Пользователь не найден!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: ID,Сумма")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Снятие баланса
        elif context.user_data.get('awaiting_remove_balance'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    target_id = int(parts[0].strip())
                    amount = int(parts[1].strip())

                    if db.update_balance(target_id, -amount):
                        await update.message.reply_text(
                            f"✅ У пользователя (ID: {target_id}) снято {amount} тенге!"
                        )
                    else:
                        await update.message.reply_text("❌ Пользователь не найден!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: ID,Сумма")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Установка баланса
        elif context.user_data.get('awaiting_set_balance'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    target_id = int(parts[0].strip())
                    amount = int(parts[1].strip())

                    if db.set_balance(target_id, amount):
                        await update.message.reply_text(
                            f"✅ Баланс пользователя (ID: {target_id}) установлен на {amount} тенге!"
                        )
                    else:
                        await update.message.reply_text("❌ Пользователь не найден!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: ID,Новый баланс")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Начисление ФайдюКоин
        elif context.user_data.get('awaiting_add_faidyu'):
            try:
                parts = message_text.split(',')
                if len(parts) >= 2:
                    target_id = int(parts[0].strip())
                    amount = int(parts[1].strip())

                    if db.add_faidyucoins(target_id, amount):
                        await update.message.reply_text(
                            f"✅ Пользователю (ID: {target_id}) начислено {amount} ФайдюКоин!"
                        )
                    else:
                        await update.message.reply_text("❌ Пользователь не найден!")
            except ValueError:
                await update.message.reply_text("❌ Неверный формат! Используйте: ID,Количество")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Создание рассылки
        elif context.user_data.get('awaiting_mailing_text'):
            await self.confirm_mailing(update, context)

        # Блокировка пользователя
        elif context.user_data.get('awaiting_block'):
            parts = message_text.split(' ', 1)
            if len(parts) >= 1:
                try:
                    target_id = int(parts[0])
                    reason = parts[1] if len(parts) > 1 else "Не указана"
                    try:
                        user = await self.app.bot.get_chat(target_id)
                        username = user.username or user.first_name
                    except:
                        username = "Unknown"

                    db.block_user(target_id, username, update.effective_user.username, reason)
                    await update.message.reply_text(
                        f"✅ Пользователь @{username} (ID: {target_id}) заблокирован!\n"
                        f"Причина: {reason}"
                    )

                    try:
                        await self.app.bot.send_message(
                            chat_id=target_id,
                            text=f"🚫 Вы были заблокированы в боте!\nПричина: {reason}"
                        )
                    except:
                        pass
                except ValueError:
                    await update.message.reply_text("❌ Неверный ID пользователя!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Разблокировка пользователя
        elif context.user_data.get('awaiting_unblock'):
            try:
                target_id = int(message_text)
                db.unblock_user(target_id)
                await update.message.reply_text(f"✅ Пользователь (ID: {target_id}) разблокирован!")
            except ValueError:
                await update.message.reply_text("❌ Неверный ID пользователя!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Поиск пользователя
        elif context.user_data.get('awaiting_search'):
            users = db.search_users(message_text)
            if not users:
                await update.message.reply_text("❌ Пользователи не найдены!")
            else:
                text = "🔍 <b>Результаты поиска:</b>\n\n"
                for i, user in enumerate(users, 1):
                    username = user['username'] or f"ID: {user['user_id']}"
                    safe_username = html.escape(str(username))
                    text += f"{i}. @{safe_username}\n"
                    text += f"   💰 Баланс: {user['balance']} тенге\n"
                    text += f"   💎 ФайдюКоин: {user['faidyucoins']}\n"
                    text += f"   📅 Регистрация: {user['created_at'][:16]}\n"
                    text += f"   🆔 Пользователь: {user['user_id']}\n\n"
                await update.message.reply_text(text, parse_mode='HTML')

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Добавление админа
        elif context.user_data.get('awaiting_add_admin'):
            try:
                target_id = int(message_text)
                try:
                    user = await self.app.bot.get_chat(target_id)
                    username = user.username or user.first_name
                except:
                    username = "Unknown"

                db.add_admin(target_id, username)
                await update.message.reply_text(
                    f"✅ Пользователь @{username} (ID: {target_id}) добавлен в админы!"
                )
            except ValueError:
                await update.message.reply_text("❌ Неверный ID пользователя!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

        # Удаление админа
        elif context.user_data.get('awaiting_remove_admin'):
            try:
                target_id = int(message_text)
                db.remove_admin(target_id)
                await update.message.reply_text(f"✅ Админ (ID: {target_id}) удален!")
            except ValueError:
                await update.message.reply_text("❌ Неверный ID пользователя!")

            context.user_data.clear()
            await self.show_admin_menu(update, context)

    # === ВСПОМОГАТЕЛЬНЫЕ МЕТОДЫ ===

    async def block_user_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        text = (
            "🚫 <b>Блокировка пользователя</b>\n\n"
            "Отправьте ID пользователя для блокировки.\n"
            "Формат: <code>123456789 Причина блокировки</code>\n\n"
            "Для отмены отправьте /cancel"
        )
        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_block'] = True

    async def unblock_user_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        text = (
            "✅ <b>Разблокировка пользователя</b>\n\n"
            "Отправьте ID пользователя для разблокировки.\n"
            "Формат: <code>123456789</code>\n\n"
            "Для отмены отправьте /cancel"
        )
        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_unblock'] = True

    async def search_user_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        text = (
            "🔍 <b>Поиск пользователя</b>\n\n"
            "Отправьте ID или имя пользователя для поиска.\n\n"
            "Для отмены отправьте /cancel"
        )
        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_search'] = True

    async def add_admin_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        text = (
            "➕ <b>Добавление администратора</b>\n\n"
            "Отправьте ID пользователя для добавления в админы.\n\n"
            "Для отмены отправьте /cancel"
        )
        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_add_admin'] = True

    async def remove_admin_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        text = (
            "➖ <b>Удаление администратора</b>\n\n"
            "Отправьте ID пользователя для удаления из админов.\n\n"
            "Для отмены отправьте /cancel"
        )
        await query.message.edit_text(text, parse_mode='HTML')
        context.user_data['awaiting_remove_admin'] = True