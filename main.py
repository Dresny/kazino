import os
import random
import logging
import asyncio
from datetime import datetime, timedelta, time  # Импортируем time отдельно
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes
)
import html

from config import Config
from database import Database
from admin_panel import AdminPanel

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

db = Database()


class CardBot:
    def __init__(self):
        self.config = Config()
        self.app = Application.builder().token(self.config.TOKEN).build()

        # Инициализация админ-панели
        self.admin_panel = AdminPanel(self.app, self.config)

        # Регистрация обработчиков
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("cards", self.show_cards_command))
        self.app.add_handler(CommandHandler("sell", self.sell_card_command))
        self.app.add_handler(CommandHandler("help", self.help_command))
        self.app.add_handler(CommandHandler("balance", self.balance_command))
        self.app.add_handler(CommandHandler("top", self.top_command))
        self.app.add_handler(CommandHandler("referral", self.referral_command))
        self.app.add_handler(CommandHandler("profile", self.profile_command))
        self.app.add_handler(CommandHandler("convert", self.convert_command))
        self.app.add_handler(CallbackQueryHandler(self.button_handler))

        # Обработчик сообщений для админ-панели
        self.app.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            self.admin_panel.handle_admin_message
        ))

        # Обработчик фото для админ-панели (добавление карточек)
        self.app.add_handler(MessageHandler(
            filters.PHOTO,
            self.admin_panel.handle_card_photo
        ))

        # Планировщик для проверки периодов
        self.setup_jobs()

        logger.info("Бот запущен!")

    def setup_jobs(self):
        """Настройка периодических задач"""
        job_queue = self.app.job_queue

        if job_queue:
            # Проверка каждые 3 дня в 00:00
            job_queue.run_daily(
                self.check_period_end,
                time=time(hour=0, minute=0),  # Используем time() из импорта
                days=(0, 1, 2, 3, 4, 5, 6)  # Каждый день, но проверка внутри функции
            )

            # Проверка каждые 10 минут для отправки уведомлений о победителе
            job_queue.run_repeating(
                self.check_period_winner,
                interval=600,  # 10 минут в секундах
                first=10
            )

            # Проверка каждый час для обновления периодов
            job_queue.run_repeating(
                self.check_period_update,
                interval=3600,  # 1 час
                first=60
            )

    async def check_period_update(self, context: ContextTypes.DEFAULT_TYPE):
        """Проверка и обновление периода каждый час"""
        period = db.get_current_period()
        if period:
            end_time = datetime.fromisoformat(period['end_date'])
            if datetime.now() >= end_time:
                await self.end_period(context)

    async def check_period_end(self, context: ContextTypes.DEFAULT_TYPE):
        """Проверка окончания периода (запускается раз в день)"""
        await self.end_period(context)

    async def end_period(self, context: ContextTypes.DEFAULT_TYPE):
        """Завершение периода и отправка результатов"""
        # Получаем топ за период
        top_players = db.get_period_top_faidyucoins(10)

        # Формируем сообщение
        if top_players:
            text = "🏆 <b>Топ 10 игроков за прошедшие 3 дня:</b>\n\n"
            emojis = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]

            for i, player in enumerate(top_players):
                emoji = emojis[i] if i < len(emojis) else f"{i + 1}."
                username = player['username'] or f"User_{player['user_id']}"
                safe_username = html.escape(str(username))
                text += (
                    f"{emoji} @{safe_username}\n"
                    f"   💰 ФайдюКоин: {player['coins_earned']}\n\n"
                )

            # Победитель получает право добавить карточку
            winner = top_players[0] if top_players else None
            if winner:
                text += f"\n🎉 Поздравляем @{html.escape(str(winner['username'] or f'User_{winner['user_id']}'))}!\n"
                text += "Вы выиграли право добавить свою карточку в игру!\n"
                text += "Отправьте изображение карточки с подписью 'Моя карточка'"

                # Сохраняем информацию о победителе в контекст
                context.bot_data['current_winner'] = {
                    'user_id': winner['user_id'],
                    'period_end': datetime.now().isoformat()
                }

            # Отправляем всем пользователям
            users = db.get_all_users()
            for user in users:
                try:
                    await context.bot.send_message(
                        chat_id=user['user_id'],
                        text=text,
                        parse_mode='HTML'
                    )
                except Exception as e:
                    logger.error(f"Не удалось отправить сообщение пользователю {user['user_id']}: {e}")

        # Сбрасываем период
        db.reset_period()

    async def check_period_winner(self, context: ContextTypes.DEFAULT_TYPE):
        """Проверка и уведомление о текущем лидере"""
        period = db.get_current_period()
        if period:
            end_time = datetime.fromisoformat(period['end_date'])
            time_left = end_time - datetime.now()
            hours_left = time_left.total_seconds() / 3600

            # Уведомляем за 24 часа, 6 часов и 1 час до конца
            if 23.5 <= hours_left <= 24.5:  # ~24 часа
                await self.send_period_warning(context, 24)
            elif 5.5 <= hours_left <= 6.5:  # ~6 часов
                await self.send_period_warning(context, 6)
            elif 0.5 <= hours_left <= 1.5:  # ~1 час
                await self.send_period_warning(context, 1)

    async def send_period_warning(self, context: ContextTypes.DEFAULT_TYPE, hours_left):
        """Отправка предупреждения о скором окончании периода"""
        top_players = db.get_period_top_faidyucoins(3)

        if top_players:
            text = f"⏰ <b>До конца периода осталось {hours_left} часа!</b>\n\n"
            text += "🏆 <b>Текущий топ 3:</b>\n\n"

            emojis = ["🥇", "🥈", "🥉"]
            for i, player in enumerate(top_players):
                emoji = emojis[i]
                username = player['username'] or f"User_{player['user_id']}"
                safe_username = html.escape(str(username))
                text += (
                    f"{emoji} @{safe_username}\n"
                    f"   💰 ФайдюКоин: {player['coins_earned']}\n\n"
                )

            text += "💡 Победитель сможет добавить свою карточку в игру!"

            users = db.get_all_users()
            for user in users:
                try:
                    await context.bot.send_message(
                        chat_id=user['user_id'],
                        text=text,
                        parse_mode='HTML'
                    )
                except Exception as e:
                    logger.error(f"Не удалось отправить сообщение пользователю {user['user_id']}: {e}")

    async def check_subscription(self, user_id: int) -> bool:
        """Проверка подписки на канал и блокировки"""
        if db.is_user_blocked(user_id):
            return False

        try:
            member = await self.app.bot.get_chat_member(
                chat_id=self.config.CHANNEL_ID,
                user_id=user_id
            )
            return member.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Ошибка при проверке подписки: {e}")
            return False

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик команды /start"""
        user = update.effective_user
        args = context.args

        # Проверка на реферальный код
        referred_by = None
        if args and args[0]:
            referred_by = db.get_user_by_referral(args[0])

        if db.is_user_blocked(user.id):
            await update.message.reply_text(
                "🚫 Вы заблокированы в этом боте!\n"
                "Обратитесь к администратору для выяснения причин."
            )
            return

        db.add_user(user.id, user.username, referred_by)

        if not await self.check_subscription(user.id):
            keyboard = [
                [InlineKeyboardButton("📢 Подписаться на канал",
                                      url=f"https://t.me/podslusheno2120")],
                [InlineKeyboardButton("✅ Я подписался", callback_data="check_subscription")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                "👋 Привет! Для использования бота нужно подписаться на наш канал.\n"
                "Подпишись и нажми кнопку ниже 👇",
                reply_markup=reply_markup
            )
            return

        # Если пришел по реферальной ссылке, отправляем приветственное сообщение
        if referred_by:
            await update.message.reply_text(
                "🎉 Вы пришли по реферальной ссылке!\n"
                "После открытия первого кейса вы и ваш друг получите по 750 тенге!"
            )

        await self.show_main_menu(update, context)

    async def get_channel_username(self):
        try:
            chat = await self.app.bot.get_chat(self.config.CHANNEL_ID)
            return chat.username
        except:
            return "your_channel"

    async def show_main_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE,
                             message_id: int = None):
        """Показать главное меню"""
        user = update.effective_user
        user_data = db.get_user(user.id)

        period = db.get_current_period()
        time_left = ""
        if period:
            end_time = datetime.fromisoformat(period['end_date'])
            left = end_time - datetime.now()
            days = left.days
            hours = left.seconds // 3600
            time_left = f"\n⏳ До конца периода: {days}д {hours}ч"

        keyboard = [
            [InlineKeyboardButton("🎁 Бесплатный ящик (1 час)", callback_data="open_box_free")],
            [InlineKeyboardButton(f"💰 Платный ящик ({self.config.PAID_OPEN_PRICE} тенге)",
                                  callback_data="open_box_paid")],
            [InlineKeyboardButton("🃏 Мои карточки", callback_data="my_cards")],
            [InlineKeyboardButton("🏆 Топ 10", callback_data="top_players")],
            [InlineKeyboardButton("👥 Рефералы", callback_data="referral_info")],
            [InlineKeyboardButton("💰 Конвертация", callback_data="convert_menu")],
            [InlineKeyboardButton("📊 Профиль", callback_data="profile")]
        ]

        if await self.admin_panel.check_admin(user.id):
            keyboard.append([InlineKeyboardButton("🛠 Админ-панель", callback_data="admin_menu")])

        reply_markup = InlineKeyboardMarkup(keyboard)

        text = (
            f"🎮 <b>Добро пожаловать, {html.escape(user.first_name)}!</b>\n\n"
            f"💰 Баланс: {user_data['balance'] if user_data else 0} тенге\n"
            f"💎 ФайдюКоин: {user_data['faidyucoins'] if user_data else 0}\n"
            f"🃏 Карточек в коллекции: {db.get_card_count(user.id)}"
            f"{time_left}\n\n"
            "<b>Выберите действие:</b>"
        )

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

    async def open_box(self, update: Update, context: ContextTypes.DEFAULT_TYPE, is_free=True):
        """Открытие ящика с карточкой"""
        query = update.callback_query
        await query.answer()

        user_id = query.from_user.id

        if db.is_user_blocked(user_id):
            await query.message.reply_text("🚫 Вы заблокированы в этом боте!")
            return

        if not await self.check_subscription(user_id):
            await query.message.reply_text("❌ Вы отписались от канала! Подпишитесь снова.")
            return

        # Проверка для платного открытия
        if not is_free:
            user_data = db.get_user(user_id)
            if user_data['balance'] < self.config.PAID_OPEN_PRICE:
                await query.message.reply_text(
                    f"❌ Недостаточно средств!\n"
                    f"Требуется: {self.config.PAID_OPEN_PRICE} тенге\n"
                    f"Ваш баланс: {user_data['balance']} тенге"
                )
                return
            # Списываем тенге
            db.update_balance(user_id, -self.config.PAID_OPEN_PRICE)

        # Проверка времени для бесплатного открытия
        if is_free and not db.can_open_box(user_id, is_free=True):
            user_data = db.get_user(user_id)
            last_opened = datetime.fromisoformat(user_data['last_free_opened'])
            next_time = last_opened + timedelta(hours=1)
            time_left = next_time - datetime.now()

            minutes = int(time_left.total_seconds() // 60)
            seconds = int(time_left.total_seconds() % 60)

            await query.message.reply_text(
                f"⏳ Бесплатное открытие через: {minutes} мин {seconds} сек\n"
                f"💎 Можете открыть платный ящик за {self.config.PAID_OPEN_PRICE} тенге"
            )
            return

        # Получение случайной карточки с учетом весов
        card_info = self.get_random_card()
        if not card_info:
            await query.message.reply_text("❌ Ошибка: карточки не найдены!")
            return

        # Сохранение карточки в БД
        db.add_card_to_user(user_id, card_info['name'], card_info['rarity'], card_info['path'])
        db.update_last_opened(user_id, is_free)

        # Начисление файдюкоина
        db.add_faidyucoins(user_id, 1)

        # Проверка на выполнение реферального задания
        if is_free:  # Только первый бесплатный кейс считается за выполнение
            referrer_id = db.complete_referral_first_case(user_id)
            if referrer_id:
                await context.bot.send_message(
                    chat_id=referrer_id,
                    text=f"🎉 Ваш реферал @{query.from_user.username or 'пользователь'} открыл первый кейс!\n"
                         f"💰 Вам начислено 750 тенге и 10 ФайдюКоин!"
                )

        price = db.get_rarity_price(card_info['rarity'])

        with open(card_info['path'], 'rb') as photo:
            await query.message.reply_photo(
                photo=photo,
                caption=(
                    f"🎉 Вы получили карточку!\n\n"
                    f"🏷 Название: {card_info['name']}\n"
                    f"⭐ Редкость: {card_info['rarity']}\n"
                    f"💰 Цена продажи: {price} тенге\n"
                    f"💎 +1 ФайдюКоин\n"
                    f"{'💎 Платное открытие' if not is_free else '🎁 Бесплатное открытие'}\n\n"
                    f"🆔 Карта №: {db.get_user_cards(user_id)[0]['id']}"
                )
            )

        await self.show_main_menu(update, context, query.message.message_id)

    def get_random_card(self):
        """Получение случайной карточки из папок с учетом весов"""
        try:
            rarities = db.get_all_rarities()
            weights = [r['weight'] for r in rarities]
            names = [r['name'] for r in rarities]

            chosen_rarity = random.choices(names, weights=weights, k=1)[0]
            rarity_path = os.path.join(self.config.CARDS_PATH, chosen_rarity)

            cards = [f for f in os.listdir(rarity_path)
                     if f.lower().endswith(('.png', '.jpg', '.jpeg', '.gif'))]

            if not cards:
                return None

            chosen_card = random.choice(cards)
            card_path = os.path.join(rarity_path, chosen_card)
            card_name = os.path.splitext(chosen_card)[0]

            return {
                'name': card_name,
                'rarity': chosen_rarity,
                'path': card_path
            }
        except Exception as e:
            logger.error(f"Ошибка при получении карточки: {e}")
            return None

    async def show_cards_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        await self.show_cards(user.id, update.message.chat.id, context)

    async def show_cards(self, user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE,
                         message_id: int = None):
        cards = db.get_user_cards(user_id)

        if not cards:
            text = "📭 У вас пока нет карточек!"
            keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
        else:
            text = "🃏 <b>Ваши карточки:</b>\n\n"
            total_price = 0
            for i, card in enumerate(cards, 1):
                price = db.get_rarity_price(card['rarity'])
                total_price += price
                text += f"{i}. {html.escape(card['card_name'])}\n"
                text += f"   ⭐ Редкость: {card['rarity']}\n"
                text += f"   💰 Цена: {price} тенге\n"
                text += f"   🆔 Карта №: {card['id']}\n\n"

            text += f"💰 Общая стоимость: {total_price} тенге\n\n"
            text += "Для продажи карточки используйте команду: /sell &lt;id&gt;"

            keyboard = [
                [InlineKeyboardButton("💰 Продать все", callback_data="sell_all")],
                [InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]
            ]

        reply_markup = InlineKeyboardMarkup(keyboard)

        if message_id:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

    async def sell_card_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text("Использование: /sell <id_карточки>")
            return

        try:
            card_id = int(context.args[0])
            user_id = update.effective_user.id

            if db.is_user_blocked(user_id):
                await update.message.reply_text("🚫 Вы заблокированы и не можете продавать карточки!")
                return

            rarity, price = db.sell_card(card_id, user_id)

            if rarity:
                db.update_balance(user_id, price)
                user_data = db.get_user(user_id)

                await update.message.reply_text(
                    f"✅ Карточка продана за {price} тенге!\n"
                    f"💰 Новый баланс: {user_data['balance']} тенге\n"
                    f"🃏 Осталось карточек: {db.get_card_count(user_id)}"
                )
            else:
                await update.message.reply_text("❌ Карточка не найдена или уже продана!")

        except ValueError:
            await update.message.reply_text("❌ Неверный ID карточки! Используйте число.")
        except Exception as e:
            logger.error(f"Ошибка при продаже: {e}")
            await update.message.reply_text("❌ Произошла ошибка при продаже!")

    async def show_top_players(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        if query:
            await query.answer()

        top_players = db.get_top_players(10)

        if not top_players:
            text = "🏆 Топ игроков пока пуст!"
        else:
            text = "🏆 <b>Топ 10 игроков:</b>\n\n"
            emojis = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]

            for i, player in enumerate(top_players):
                emoji = emojis[i] if i < len(emojis) else f"{i + 1}."
                username = player['username'] or f"User_{player['user_id']}"
                safe_username = html.escape(str(username))
                text += (
                    f"{emoji} @{safe_username}\n"
                    f"   💰 Баланс: {player['balance']} тенге\n"
                    f"   💎 ФайдюКоин: {player['faidyucoins']}\n"
                    f"   🃏 Карточек: {player['card_count']}\n\n"
                )

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        if query:
            await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')
        else:
            await update.message.reply_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        user_id = query.from_user.id
        user_data = db.get_user(user_id)

        text = (
            f"💰 <b>Ваш баланс:</b> {user_data['balance']} тенге\n"
            f"💎 <b>ФайдюКоин:</b> {user_data['faidyucoins']}\n"
            f"🃏 <b>Карточек в коллекции:</b> {db.get_card_count(user_id)}\n\n"
            f"💱 1 ФайдюКоин = {self.config.FAIDYUCOIN_VALUE} тенге"
        )

        keyboard = [
            [InlineKeyboardButton("💱 Конвертировать", callback_data="convert_menu")],
            [InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def balance_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        user_data = db.get_user(user_id)

        text = (
            f"💰 <b>Ваш баланс:</b> {user_data['balance']} тенге\n"
            f"💎 <b>ФайдюКоин:</b> {user_data['faidyucoins']}\n"
            f"🃏 <b>Карточек в коллекции:</b> {db.get_card_count(user_id)}"
        )

        await update.message.reply_text(text, parse_mode='HTML')

    async def top_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.show_top_players(update, context)

    async def referral_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда для получения реферальной информации"""
        user_id = update.effective_user.id
        user_data = db.get_user(user_id)

        if not user_data['referral_code']:
            code = db.generate_referral_code(user_id)
        else:
            code = user_data['referral_code']

        stats = db.get_referral_stats(user_id)

        text = (
            "👥 <b>Реферальная программа</b>\n\n"
            f"🔗 Ваша ссылка: https://t.me/{self.app.bot.username}?start={code}\n\n"
            f"📊 Статистика:\n"
            f"• Всего рефералов: {stats['total']}\n"
            f"• Выполнили задание: {stats['completed']}\n\n"
            "🎁 Бонусы:\n"
            "• Пригласи друга → он получает 750 тенге\n"
            "• Друг открыл первый кейс → вы получаете 750 тенге и 10 ФайдюКоин\n"
            "• Чем больше рефералов, тем больше шанс выиграть в топе!"
        )

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def profile_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда для просмотра профиля"""
        user_id = update.effective_user.id
        await self.show_profile(user_id, update.message.chat.id, context)

    async def show_profile(self, user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE,
                           message_id: int = None):
        user_data = db.get_user(user_id)
        stats = db.get_user_stats(user_id)
        referral_stats = db.get_referral_stats(user_id)

        period_top = db.get_period_top_faidyucoins(1)
        is_leader = period_top and period_top[0]['user_id'] == user_id if period_top else False

        text = (
            f"📊 <b>Профиль игрока</b>\n\n"
            f"👤 Имя: {html.escape(user_data['username'] or 'Не указано')}\n"
            f"🆔 ID: {user_id}\n"
            f"📅 В игре с: {user_data['created_at'][:10]}\n\n"
            f"💰 Баланс: {user_data['balance']} тенге\n"
            f"💎 ФайдюКоин: {user_data['faidyucoins']}\n"
            f"🃏 Всего карточек: {stats['total_cards']}\n"
            f"🎴 Активных: {stats['active_cards']}\n"
            f"📦 Продано: {stats['sold_cards']}\n\n"
            f"👥 Рефералов: {referral_stats['total']}\n"
            f"✅ Выполнили: {referral_stats['completed']}\n"
        )

        if is_leader:
            text += "\n👑 Вы лидер текущего периода!"

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        if message_id:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

    async def convert_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда для конвертации файдюкоинов"""
        user_id = update.effective_user.id
        await self.show_convert_menu(user_id, update.message.chat.id, context)

    async def show_convert_menu(self, user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE,
                                message_id: int = None):
        user_data = db.get_user(user_id)

        text = (
            "💱 <b>Конвертация ФайдюКоин</b>\n\n"
            f"Ваш баланс: {user_data['faidyucoins']} ФайдюКоин\n"
            f"1 ФайдюКоин = {self.config.FAIDYUCOIN_VALUE} тенге\n\n"
            "Выберите сумму для конвертации:"
        )

        keyboard = [
            [InlineKeyboardButton("💎 1 ФК → 75₸", callback_data="convert_1")],
            [InlineKeyboardButton("💎💎 5 ФК → 375₸", callback_data="convert_5")],
            [InlineKeyboardButton("💎💎💎 10 ФК → 750₸", callback_data="convert_10")],
            [InlineKeyboardButton("💎💎💎💎 25 ФК → 1875₸", callback_data="convert_25")],
            [InlineKeyboardButton("💎💎💎💎💎 50 ФК → 3750₸", callback_data="convert_50")],
            [InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        if message_id:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

    async def convert_faidyucoins(self, update: Update, context: ContextTypes.DEFAULT_TYPE, amount):
        """Конвертация файдюкоинов в тенге"""
        query = update.callback_query
        await query.answer()

        user_id = query.from_user.id
        user_data = db.get_user(user_id)

        if user_data['faidyucoins'] < amount:
            await query.message.reply_text(
                f"❌ У вас недостаточно ФайдюКоин!\n"
                f"Есть: {user_data['faidyucoins']}, нужно: {amount}"
            )
            return

        # Списываем файдюкоины и начисляем тенге
        db.add_faidyucoins(user_id, -amount)
        reward = amount * self.config.FAIDYUCOIN_VALUE
        db.update_balance(user_id, reward)

        await query.message.reply_text(
            f"✅ Конвертация выполнена!\n"
            f"Списано: {amount} ФайдюКоин\n"
            f"Начислено: {reward} тенге"
        )

        await self.show_main_menu(update, context, query.message.message_id)

    async def show_referral_info(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать информацию о рефералах"""
        query = update.callback_query
        await query.answer()

        user_id = query.from_user.id
        user_data = db.get_user(user_id)

        if not user_data['referral_code']:
            code = db.generate_referral_code(user_id)
        else:
            code = user_data['referral_code']

        stats = db.get_referral_stats(user_id)

        text = (
            "👥 <b>Реферальная программа</b>\n\n"
            f"🔗 Ваша ссылка:\n"
            f"https://t.me/{self.app.bot.username}?start={code}\n\n"
            f"📊 Статистика:\n"
            f"• Всего рефералов: {stats['total']}\n"
            f"• Выполнили задание: {stats['completed']}\n\n"
            "🎁 Бонусы:\n"
            "• Пригласи друга → он получает 750 тенге\n"
            "• Друг открыл первый кейс → вы получаете 750 тенге и 10 ФайдюКоин\n"
            "• Чем больше рефералов, тем больше шанс выиграть в топе!"
        )

        keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="main_menu")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.message.edit_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик нажатий на кнопки"""
        query = update.callback_query
        data = query.data

        await query.answer()

        if data == "check_subscription":
            if await self.check_subscription(query.from_user.id):
                await self.show_main_menu(update, context, query.message.message_id)
            else:
                await query.answer("Вы ещё не подписались!", show_alert=True)

        elif data == "open_box_free":
            await self.open_box(update, context, is_free=True)

        elif data == "open_box_paid":
            await self.open_box(update, context, is_free=False)

        elif data == "my_cards":
            await self.show_cards(query.from_user.id, query.message.chat.id, context,
                                  query.message.message_id)

        elif data == "top_players":
            await self.show_top_players(update, context)

        elif data == "show_balance":
            await self.show_balance(update, context)

        elif data == "referral_info":
            await self.show_referral_info(update, context)

        elif data == "convert_menu":
            await self.show_convert_menu(query.from_user.id, query.message.chat.id, context,
                                         query.message.message_id)

        elif data == "profile":
            await self.show_profile(query.from_user.id, query.message.chat.id, context,
                                    query.message.message_id)

        elif data == "convert_1":
            await self.convert_faidyucoins(update, context, 1)
        elif data == "convert_5":
            await self.convert_faidyucoins(update, context, 5)
        elif data == "convert_10":
            await self.convert_faidyucoins(update, context, 10)
        elif data == "convert_25":
            await self.convert_faidyucoins(update, context, 25)
        elif data == "convert_50":
            await self.convert_faidyucoins(update, context, 50)

        elif data == "admin_menu":
            await self.admin_panel.show_admin_menu(update, context, query.message.message_id)

        elif data == "main_menu":
            await self.show_main_menu(update, context, query.message.message_id)

        elif data == "sell_all":
            user_id = query.from_user.id

            if db.is_user_blocked(user_id):
                await query.answer("Вы заблокированы!", show_alert=True)
                return

            cards = db.get_user_cards(user_id)

            if not cards:
                await query.answer("У вас нет карточек для продажи!", show_alert=True)
                return

            total_price = 0
            sold_count = 0

            for card in cards:
                price = db.get_rarity_price(card['rarity'])
                db.sell_card(card['id'], user_id)
                db.update_balance(user_id, price)
                total_price += price
                sold_count += 1

            user_data = db.get_user(user_id)
            await query.message.edit_text(
                f"💰 Продано {sold_count} карточек за {total_price} тенге!\n"
                f"💵 Новый баланс: {user_data['balance']} тенге"
            )

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        rarities = db.get_all_rarities()
        prices_text = ""
        for r in rarities:
            prices_text += f"{r['name']}: {r['price']} тенге (шанс {r['weight']}%)\n"

        help_text = (
            "🎮 <b>Помощь по боту</b>\n\n"
            "📌 <b>Основные команды:</b>\n"
            "/start - Начать работу с ботом\n"
            "/cards - Показать ваши карточки\n"
            "/sell <id> - Продать карточку по ID\n"
            "/balance - Показать баланс\n"
            "/top - Топ 10 игроков\n"
            "/referral - Реферальная программа\n"
            "/profile - Ваш профиль\n"
            "/convert - Конвертировать ФайдюКоин\n"
            "/help - Показать это сообщение\n\n"
            "📋 <b>Как работает бот:</b>\n"
            "1️⃣ Подпишитесь на канал\n"
            "2️⃣ Каждый час можно открыть бесплатный ящик\n"
            f"3️⃣ Можно открыть платный ящик за {self.config.PAID_OPEN_PRICE} тенге\n"
            "4️⃣ Получайте карточки разной редкости\n"
            "5️⃣ Продавайте карточки или собирайте коллекцию\n"
            "6️⃣ Соревнуйтесь с другими в топе\n\n"
            "💎 <b>ФайдюКоин:</b>\n"
            "• 1 ФК начисляется за каждое открытие кейса\n"
            f"• 1 ФК = {self.config.FAIDYUCOIN_VALUE} тенге\n"
            f"• Каждые {self.config.PERIOD_DAYS} дня топ-1 по ФК может добавить свою карточку\n"
            "• При продаже вашей карточки вы получаете 100% её стоимости\n\n"
            "👥 <b>Реферальная система:</b>\n"
            "• Пригласи друга → он получает 750 тенге\n"
            "• Друг открыл первый кейс → вы получаете 750 тенге и 10 ФК\n\n"
            "💰 <b>Цены карточек:</b>\n"
            f"{prices_text}"
        )

        await update.message.reply_text(help_text, parse_mode='HTML')

    def run(self):
        self.app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    bot = CardBot()
    bot.run()