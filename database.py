import sqlite3
import logging
import random
import string
import time
from datetime import datetime, timedelta
from contextlib import contextmanager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_name="bot_database.db"):
        self.db_name = db_name
        self.init_db()

    @contextmanager
    def get_connection(self, timeout=30):
        conn = None
        try:
            conn = sqlite3.connect(self.db_name, timeout=timeout)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
            conn.commit()
        except sqlite3.OperationalError as e:
            logger.error(f"Database operational error: {e}")
            if conn:
                conn.rollback()
            raise
        except Exception as e:
            logger.error(f"Database error: {e}")
            if conn:
                conn.rollback()
            raise
        finally:
            if conn:
                conn.close()

    def init_db(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Таблица пользователей
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    balance INTEGER DEFAULT 0,
                    faidyucoins INTEGER DEFAULT 0,
                    referral_code TEXT UNIQUE,
                    referred_by INTEGER,
                    last_opened TIMESTAMP,
                    last_free_opened TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (referred_by) REFERENCES users (user_id)
                )
            ''')

            # Таблица для статистики по периодам
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS period_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    period_start TIMESTAMP,
                    period_end TIMESTAMP,
                    coins_earned INTEGER DEFAULT 0,
                    cards_opened INTEGER DEFAULT 0,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')

            # Таблица карточек пользователей
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_cards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    card_name TEXT,
                    rarity TEXT,
                    file_path TEXT,
                    added_by INTEGER,
                    obtained_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_sold BOOLEAN DEFAULT FALSE,
                    sold_at TIMESTAMP,
                    sold_price INTEGER DEFAULT 0,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')

            # Таблица пользовательских карточек
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS player_cards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    card_name TEXT,
                    rarity TEXT DEFAULT 'Потужная',
                    file_path TEXT,
                    status TEXT DEFAULT 'pending',
                    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    approved_at TIMESTAMP,
                    approved_by INTEGER,
                    price INTEGER DEFAULT 50,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')

            # Таблица рефералов
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS referrals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    referrer_id INTEGER,
                    referred_id INTEGER,
                    completed_first_case BOOLEAN DEFAULT FALSE,
                    reward_given BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMP,
                    FOREIGN KEY (referrer_id) REFERENCES users (user_id),
                    FOREIGN KEY (referred_id) REFERENCES users (user_id)
                )
            ''')

            # Таблица редкостей карточек
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS rarities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE,
                    price INTEGER DEFAULT 0,
                    weight INTEGER DEFAULT 10,
                    is_custom BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Таблица для отслеживания периодов
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS periods (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    start_date TIMESTAMP,
                    end_date TIMESTAMP,
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Таблица заблокированных пользователей
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS blocked_users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    blocked_by TEXT,
                    reason TEXT,
                    blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Таблица админов
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS admins (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Таблица для рассылок
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS mailing_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER,
                    message_text TEXT,
                    recipients_count INTEGER,
                    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Инициализация стандартных редкостей
            default_rarities = [
                ("Обычный", 10, 35, False),
                ("Редкий", 15, 25, False),
                ("Мифик", 30, 15, False),
                ("Легендарный", 50, 10, False),
                ("Секрет", 100, 8, False),
                ("Потужная", 50, 7, True)
            ]

            for name, price, weight, is_custom in default_rarities:
                cursor.execute('''
                    INSERT OR IGNORE INTO rarities (name, price, weight, is_custom)
                    VALUES (?, ?, ?, ?)
                ''', (name, price, weight, is_custom))

            # Создаем текущий период если его нет
            cursor.execute('SELECT * FROM periods WHERE is_active = 1')
            if not cursor.fetchone():
                now = datetime.now()
                start = now.replace(hour=0, minute=0, second=0, microsecond=0)
                end = start + timedelta(days=3)
                cursor.execute('''
                    INSERT INTO periods (start_date, end_date)
                    VALUES (?, ?)
                ''', (start, end))

    # === МЕТОДЫ ДЛЯ РАБОТЫ С ФАЙДЮКОИНАМИ ===

    def add_faidyucoins(self, user_id, amount):
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        UPDATE users 
                        SET faidyucoins = faidyucoins + ? 
                        WHERE user_id = ?
                    ''', (amount, user_id))

                    period = self.get_current_period()
                    if period and cursor.rowcount > 0:
                        cursor.execute('''
                            INSERT INTO period_stats (user_id, period_start, period_end, coins_earned)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(user_id, period_start) DO UPDATE SET
                            coins_earned = coins_earned + ?
                        ''', (user_id, period['start_date'], period['end_date'], amount, amount))

                    return cursor.rowcount > 0
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    logger.warning(f"Database locked, retry {attempt + 1}/{max_retries}")
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    logger.error(f"Error adding faidyucoins: {e}")
                    raise
            except Exception as e:
                logger.error(f"Unexpected error adding faidyucoins: {e}")
                raise
        return False

    def get_faidyucoins(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT faidyucoins FROM users WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result['faidyucoins'] if result else 0

    def get_top_faidyucoins(self, limit=10):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT user_id, username, faidyucoins 
                FROM users 
                WHERE faidyucoins > 0
                ORDER BY faidyucoins DESC
                LIMIT ?
            ''', (limit,))
            return cursor.fetchall()

    def get_period_top_faidyucoins(self, limit=10):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            period = self.get_current_period()
            if period:
                cursor.execute('''
                    SELECT u.user_id, u.username, ps.coins_earned
                    FROM period_stats ps
                    JOIN users u ON u.user_id = ps.user_id
                    WHERE ps.period_start = ?
                    ORDER BY ps.coins_earned DESC
                    LIMIT ?
                ''', (period['start_date'], limit))
                return cursor.fetchall()
            return []

    def get_current_period(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM periods WHERE is_active = 1')
            return cursor.fetchone()

    def reset_period(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE periods SET is_active = 0 WHERE is_active = 1')

            now = datetime.now()
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end = start + timedelta(days=3)
            cursor.execute('''
                INSERT INTO periods (start_date, end_date)
                VALUES (?, ?)
            ''', (start, end))

    # === МЕТОДЫ ДЛЯ РАБОТЫ С РЕФЕРАЛАМИ ===

    def generate_referral_code(self, user_id):
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('UPDATE users SET referral_code = ? WHERE user_id = ?', (code, user_id))
                return code
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise
        return code

    def get_user_by_referral(self, code):
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT user_id FROM users WHERE referral_code = ?', (code,))
                    result = cursor.fetchone()
                    return result['user_id'] if result else None
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise
        return None

    def add_referral(self, referrer_id, referred_id):
        max_retries = 3
        retry_delay = 0.5

        if referrer_id == referred_id:
            logger.warning(f"Self-referral attempt: {referrer_id}")
            return False

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()

                    cursor.execute('''
                        SELECT id FROM referrals 
                        WHERE referrer_id = ? AND referred_id = ?
                    ''', (referrer_id, referred_id))

                    if not cursor.fetchone():
                        cursor.execute('''
                            INSERT INTO referrals (referrer_id, referred_id, created_at)
                            VALUES (?, ?, ?)
                        ''', (referrer_id, referred_id, datetime.now()))
                        logger.info(f"Referral added: {referrer_id} -> {referred_id}")
                    return True
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    logger.warning(f"Database locked, retry {attempt + 1}/{max_retries}")
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    logger.error(f"Error adding referral: {e}")
                    raise
            except Exception as e:
                logger.error(f"Unexpected error adding referral: {e}")
                raise
        return False

    def complete_referral_first_case(self, referred_id):
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()

                    cursor.execute('''
                        SELECT id, referrer_id FROM referrals 
                        WHERE referred_id = ? AND completed_first_case = FALSE
                    ''', (referred_id,))

                    referral = cursor.fetchone()

                    if referral:
                        cursor.execute('''
                            UPDATE referrals 
                            SET completed_first_case = TRUE, completed_at = ?
                            WHERE id = ?
                        ''', (datetime.now(), referral['id']))

                        cursor.execute('''
                            SELECT reward_given FROM referrals WHERE id = ?
                        ''', (referral['id'],))

                        if not cursor.fetchone()['reward_given']:
                            self.update_balance(referral['referrer_id'], 750)
                            self.update_balance(referred_id, 750)
                            self.add_faidyucoins(referral['referrer_id'], 10)
                            self.add_faidyucoins(referred_id, 10)

                            cursor.execute('''
                                UPDATE referrals SET reward_given = TRUE WHERE id = ?
                            ''', (referral['id'],))

                            logger.info(f"Referral reward given: {referral['referrer_id']} -> {referred_id}")
                            return referral['referrer_id']

                    return None
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise
        return None

    def get_referral_stats(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN completed_first_case = TRUE THEN 1 ELSE 0 END) as completed
                FROM referrals 
                WHERE referrer_id = ?
            ''', (user_id,))
            result = cursor.fetchone()
            return {'total': result['total'] or 0, 'completed': result['completed'] or 0}

    # === МЕТОДЫ ДЛЯ РАБОТЫ С ПОЛЬЗОВАТЕЛЬСКИМИ КАРТОЧКАМИ ===

    def add_player_card(self, user_id, card_name, file_path):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO player_cards (user_id, card_name, file_path)
                VALUES (?, ?, ?)
            ''', (user_id, card_name, file_path))
            return cursor.lastrowid

    def get_pending_cards(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM player_cards 
                WHERE status = 'pending' 
                ORDER BY submitted_at ASC
            ''')
            return cursor.fetchall()

    def approve_card(self, card_id, admin_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE player_cards 
                SET status = 'approved', approved_at = ?, approved_by = ?
                WHERE id = ? AND status = 'pending'
            ''', (datetime.now(), admin_id, card_id))

            if cursor.rowcount > 0:
                cursor.execute('SELECT * FROM player_cards WHERE id = ?', (card_id,))
                return cursor.fetchone()
            return None

    def reject_card(self, card_id, admin_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE player_cards 
                SET status = 'rejected', approved_by = ?
                WHERE id = ? AND status = 'pending'
            ''', (admin_id, card_id))
            return cursor.rowcount > 0

    def get_top_player_for_period(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            period = self.get_current_period()
            if period:
                cursor.execute('''
                    SELECT user_id, SUM(coins_earned) as total_coins
                    FROM period_stats
                    WHERE period_start = ?
                    GROUP BY user_id
                    ORDER BY total_coins DESC
                    LIMIT 1
                ''', (period['start_date'],))
                return cursor.fetchone()
            return None

    def get_card_creator(self, card_name):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT user_id FROM player_cards 
                WHERE card_name = ? AND status = 'approved'
            ''', (card_name,))
            result = cursor.fetchone()
            return result['user_id'] if result else None

    # === МЕТОДЫ ДЛЯ РАБОТЫ С ПОЛЬЗОВАТЕЛЯМИ ===

    def add_user(self, user_id, username, referred_by=None):
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self.get_connection() as conn:
                    cursor = conn.cursor()

                    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
                    existing = cursor.fetchone()

                    if not existing:
                        referral_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))

                        cursor.execute('''
                            INSERT INTO users (user_id, username, referral_code, referred_by) 
                            VALUES (?, ?, ?, ?)
                        ''', (user_id, username, referral_code, referred_by))

                        logger.info(f"New user added: {user_id}")

                        if referred_by and referred_by != user_id:
                            self.add_referral(referred_by, user_id)
                    else:
                        if existing['username'] != username:
                            cursor.execute('''
                                UPDATE users SET username = ? WHERE user_id = ?
                            ''', (username, user_id))

                    return True
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and attempt < max_retries - 1:
                    logger.warning(f"Database locked, retry {attempt + 1}/{max_retries}")
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    logger.error(f"Error adding user: {e}")
                    raise
            except Exception as e:
                logger.error(f"Unexpected error adding user: {e}")
                raise
        return False

    def get_user(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
            return cursor.fetchone()

    def update_balance(self, user_id, amount):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE users 
                SET balance = balance + ? 
                WHERE user_id = ?
            ''', (amount, user_id))
            return cursor.rowcount > 0

    def set_balance(self, user_id, amount):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE users 
                SET balance = ? 
                WHERE user_id = ?
            ''', (amount, user_id))
            return cursor.rowcount > 0

    def update_last_opened(self, user_id, is_free=True):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            now = datetime.now()
            if is_free:
                cursor.execute('''
                    UPDATE users 
                    SET last_free_opened = ? 
                    WHERE user_id = ?
                ''', (now, user_id))
            cursor.execute('''
                UPDATE users 
                SET last_opened = ? 
                WHERE user_id = ?
            ''', (now, user_id))

            period = self.get_current_period()
            if period:
                cursor.execute('''
                    INSERT INTO period_stats (user_id, period_start, period_end, cards_opened)
                    VALUES (?, ?, ?, 1)
                    ON CONFLICT(user_id, period_start) DO UPDATE SET
                    cards_opened = cards_opened + 1
                ''', (user_id, period['start_date'], period['end_date']))

    def can_open_box(self, user_id, is_free=True):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if is_free:
                cursor.execute('SELECT last_free_opened FROM users WHERE user_id = ?', (user_id,))
            else:
                cursor.execute('SELECT last_opened FROM users WHERE user_id = ?', (user_id,))
            user = cursor.fetchone()

            if not user or not user[0]:
                return True

            last_opened = datetime.fromisoformat(user[0])
            time_passed = (datetime.now() - last_opened).total_seconds()
            return time_passed >= 3600

    def get_all_rarities(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM rarities ORDER BY weight DESC')
            return cursor.fetchall()

    def add_rarity(self, name, price, weight=10, is_custom=False):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    INSERT INTO rarities (name, price, weight, is_custom)
                    VALUES (?, ?, ?, ?)
                ''', (name, price, weight, is_custom))
                return True
            except sqlite3.IntegrityError:
                return False

    def delete_rarity(self, name):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM rarities WHERE name = ? AND is_custom = 1', (name,))
            return cursor.rowcount > 0

    def update_rarity_price(self, name, price):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE rarities SET price = ? WHERE name = ?
            ''', (price, name))
            return cursor.rowcount > 0

    def get_rarity_price(self, rarity_name):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT price FROM rarities WHERE name = ?', (rarity_name,))
            result = cursor.fetchone()
            return result['price'] if result else 0

    def add_card_to_user(self, user_id, card_name, rarity, file_path):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO user_cards (user_id, card_name, rarity, file_path)
                VALUES (?, ?, ?, ?)
            ''', (user_id, card_name, rarity, file_path))
            return cursor.lastrowid

    def get_user_cards(self, user_id, unsold_only=True):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if unsold_only:
                cursor.execute('''
                    SELECT * FROM user_cards 
                    WHERE user_id = ? AND is_sold = 0 
                    ORDER BY obtained_at DESC
                ''', (user_id,))
            else:
                cursor.execute('''
                    SELECT * FROM user_cards 
                    WHERE user_id = ? 
                    ORDER BY obtained_at DESC
                ''', (user_id,))
            return cursor.fetchall()

    def sell_card(self, card_id, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT rarity, card_name FROM user_cards 
                WHERE id = ? AND user_id = ? AND is_sold = 0
            ''', (card_id, user_id))
            card = cursor.fetchone()

            if card:
                price = self.get_rarity_price(card['rarity'])

                creator_id = self.get_card_creator(card['card_name'])
                if creator_id and creator_id != user_id:
                    self.update_balance(creator_id, price)

                cursor.execute('''
                    UPDATE user_cards 
                    SET is_sold = 1, sold_at = ?, sold_price = ?
                    WHERE id = ? AND user_id = ?
                ''', (datetime.now(), price, card_id, user_id))

                return card['rarity'], price
            return None, 0

    def get_card_count(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) as count 
                FROM user_cards 
                WHERE user_id = ? AND is_sold = 0
            ''', (user_id,))
            return cursor.fetchone()['count']

    def get_top_players(self, limit=10):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT 
                    u.user_id,
                    u.username,
                    u.balance,
                    u.faidyucoins,
                    COUNT(uc.id) as card_count
                FROM users u
                LEFT JOIN user_cards uc ON u.user_id = uc.user_id AND uc.is_sold = 0
                GROUP BY u.user_id
                ORDER BY u.balance DESC, u.faidyucoins DESC, card_count DESC
                LIMIT ?
            ''', (limit,))
            return cursor.fetchall()

    def get_all_users(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT user_id FROM users')
            return cursor.fetchall()

    # === МЕТОДЫ ДЛЯ БЛОКИРОВОК ===

    def is_user_blocked(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM blocked_users WHERE user_id = ?', (user_id,))
            return cursor.fetchone() is not None

    def block_user(self, user_id, username, blocked_by, reason="Не указана"):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO blocked_users (user_id, username, blocked_by, reason)
                VALUES (?, ?, ?, ?)
            ''', (user_id, username, blocked_by, reason))

    def unblock_user(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM blocked_users WHERE user_id = ?', (user_id,))

    def get_blocked_users(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM blocked_users ORDER BY blocked_at DESC')
            return cursor.fetchall()

    # === МЕТОДЫ ДЛЯ АДМИНОВ ===

    def add_admin(self, user_id, username):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('INSERT OR IGNORE INTO admins (user_id, username) VALUES (?, ?)',
                           (user_id, username))

    def remove_admin(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM admins WHERE user_id = ?', (user_id,))

    def is_admin(self, user_id):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM admins WHERE user_id = ?', (user_id,))
            return cursor.fetchone() is not None

    def get_admins(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM admins')
            return cursor.fetchall()

    # === МЕТОДЫ ДЛЯ СТАТИСТИКИ ===

    def get_user_stats(self, user_id=None):
        with self.get_connection() as conn:
            cursor = conn.cursor()

            if user_id:
                cursor.execute('''
                    SELECT 
                        u.user_id,
                        u.username,
                        u.balance,
                        u.faidyucoins,
                        COUNT(uc.id) as total_cards,
                        SUM(CASE WHEN uc.is_sold = 1 THEN 1 ELSE 0 END) as sold_cards,
                        SUM(CASE WHEN uc.is_sold = 0 THEN 1 ELSE 0 END) as active_cards,
                        u.created_at
                    FROM users u
                    LEFT JOIN user_cards uc ON u.user_id = uc.user_id
                    WHERE u.user_id = ?
                    GROUP BY u.user_id
                ''', (user_id,))
                return cursor.fetchone()
            else:
                cursor.execute('SELECT COUNT(*) as total_users FROM users')
                total_users = cursor.fetchone()['total_users']

                cursor.execute('SELECT COUNT(*) as blocked_users FROM blocked_users')
                blocked_users = cursor.fetchone()['blocked_users']

                cursor.execute('SELECT SUM(balance) as total_balance FROM users')
                result = cursor.fetchone()
                total_balance = result['total_balance'] if result['total_balance'] else 0

                cursor.execute('SELECT SUM(faidyucoins) as total_faidyucoins FROM users')
                result = cursor.fetchone()
                total_faidyucoins = result['total_faidyucoins'] if result['total_faidyucoins'] else 0

                cursor.execute('SELECT COUNT(*) as total_cards FROM user_cards')
                total_cards = cursor.fetchone()['total_cards']

                cursor.execute('SELECT COUNT(*) as active_cards FROM user_cards WHERE is_sold = 0')
                active_cards = cursor.fetchone()['active_cards']

                cursor.execute('SELECT COUNT(*) as rarities_count FROM rarities')
                rarities_count = cursor.fetchone()['rarities_count']

                cursor.execute('SELECT COUNT(*) as pending_cards FROM player_cards WHERE status = "pending"')
                pending_cards = cursor.fetchone()['pending_cards']

                return {
                    'total_users': total_users,
                    'blocked_users': blocked_users,
                    'total_balance': total_balance,
                    'total_faidyucoins': total_faidyucoins,
                    'total_cards': total_cards,
                    'active_cards': active_cards,
                    'rarities_count': rarities_count,
                    'pending_cards': pending_cards
                }

    def search_users(self, search_term):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT user_id, username, balance, faidyucoins, created_at 
                FROM users 
                WHERE username LIKE ? OR user_id LIKE ?
                LIMIT 20
            ''', (f'%{search_term}%', f'%{search_term}%'))
            return cursor.fetchall()

    # === МЕТОДЫ ДЛЯ РАССЫЛОК ===

    def add_mailing_history(self, admin_id, message_text, recipients_count):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO mailing_history (admin_id, message_text, recipients_count)
                VALUES (?, ?, ?)
            ''', (admin_id, message_text, recipients_count))

    def get_mailing_history(self, limit=10):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM mailing_history 
                ORDER BY sent_at DESC 
                LIMIT ?
            ''', (limit,))
            return cursor.fetchall()