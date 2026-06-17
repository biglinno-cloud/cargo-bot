import asyncio
import logging
import threading
import sys
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram import F
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
import aiosqlite

# ================= НАСТРОЙКИ =================
TOKEN = '8788820253:AAGdJoIvPlbxkPcODfDIsjW_r8o2kr1YdYY'
ADMIN_ID = 1452301468
# ============================================

bot = Bot(token=TOKEN)
dp = Dispatcher()
user_data = {}

# ====================== БАЗА ДАННЫХ ======================
async def init_db():
    async with aiosqlite.connect('cargo.db') as db:
        await db.execute('''CREATE TABLE IF NOT EXISTS users (
            client_id INTEGER PRIMARY KEY,
            code TEXT UNIQUE,
            full_name TEXT,
            whatsapp TEXT,
            address TEXT
        )''')
        await db.execute('''CREATE TABLE IF NOT EXISTS parcels (
            id INTEGER PRIMARY KEY,
            client_id INTEGER,
            personal_number TEXT,
            weight REAL DEFAULT 0,
            price REAL DEFAULT 0,
            arrived_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')
        await db.commit()

async def generate_code():
    async with aiosqlite.connect('cargo.db') as db:
        async with db.execute("SELECT COUNT(*) FROM users") as cursor:
            count = (await cursor.fetchone())[0]
    code_number = 1000 + count + 1
    return f"R{code_number}"

def get_keyboard(registered=False):
    kb = [
        [KeyboardButton(text="📦 Мои посылки")],
        [KeyboardButton(text="👤 Ваш профиль")],
        [KeyboardButton(text="📍 Адреса")]
    ]
    if not registered:
        kb.append([KeyboardButton(text="🔑 Регистрация")])
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

# ====================== ДОБАВЛЕНИЕ ПОСЫЛКИ ======================
async def add_parcel_to_client(client_code: str, base_number: str, weight: float, price: float):
    try:
        async with aiosqlite.connect('cargo.db') as db:
            async with db.execute("SELECT client_id, whatsapp, full_name FROM users WHERE code = ?", (client_code,)) as cursor:
                row = await cursor.fetchone()
            if not row:
                return f"❌ Клиент {client_code} не найден"
            
            client_id, whatsapp, full_name = row

            personal_number = base_number
            i = 1
            while True:
                async with db.execute("SELECT 1 FROM parcels WHERE personal_number = ?", (personal_number,)) as cursor:
                    if not await cursor.fetchone():
                        break
                personal_number = f"{base_number}-{i}"
                i += 1

            await db.execute(
                "INSERT INTO parcels (client_id, personal_number, weight, price) VALUES (?, ?, ?, ?)",
                (client_id, personal_number, weight, price)
            )
            await db.commit()

        text = f"""
🎉 <b>Ваша посылка прибыла на ПВЗ!</b>

🔢 Номер: <b>{personal_number}</b>
👤 {full_name}
⚖️ {weight} кг
💰 {price:,} сом
        """.strip()

        await bot.send_message(client_id, text, parse_mode="HTML")
        return f"✅ {client_code} ← {personal_number}"
    except Exception as e:
        return f"❌ Ошибка {client_code}: {e}"

# ====================== КОНСОЛЬ (для Render) ======================
def console_input():
    print("\n🟢 Консоль активна! Вставляй данные из Excel:")
    print("Формат: R1001 ABC123 3.7 1450")
    print("Можно вставлять несколько строк сразу\n")
    
    while True:
        try:
            line = sys.stdin.readline().strip()
            if not line:
                continue
            lines = [l.strip() for l in line.split('\n') if l.strip()]
            
            for raw in lines:
                parts = raw.split()
                if len(parts) < 4:
                    print(f"❌ Пропущено: {raw}")
                    continue
                
                if parts[0].lower() == "add":
                    client_code = parts[1]
                    base_number = parts[2]
                    weight = float(parts[3])
                    price = float(parts[4])
                else:
                    client_code = parts[0]
                    base_number = parts[1]
                    weight = float(parts[2])
                    price = float(parts[3])
                
                asyncio.run_coroutine_threadsafe(
                    add_parcel_to_client(client_code, base_number, weight, price), 
                    asyncio.get_event_loop()
                ).add_done_callback(lambda f: print(f.result() if not f.exception() else f.exception()))
                
        except Exception as e:
            print(f"Ошибка консоли: {e}")

# ====================== TELEGRAM ======================
@dp.message(F.text == "📦 Мои посылки")
async def my_parcels(message: types.Message):
    client_id = message.from_user.id
    async with aiosqlite.connect('cargo.db') as db:
        async with db.execute("""
            SELECT personal_number, weight, price, arrived_at 
            FROM parcels WHERE client_id = ? 
            ORDER BY arrived_at DESC
        """, (client_id,)) as cursor:
            rows = await cursor.fetchall()
    
    if not rows:
        return await message.answer("У вас пока нет посылок.", reply_markup=get_keyboard(True))

    total_weight = sum(row[1] for row in rows)
    total_price = sum(row[2] for row in rows)

    text = "🛍 <b>Ваши посылки</b> ✅ <b>В офисе</b> 🛍\n\n"

    for row in rows:
        num, w, p, date = row
        date_str = date[:10] if date else "—"
        text += f"📦 <b>{num}</b> - В офисе\n"
        text += f"📅 Дата приезда: {date_str}\n"
        text += f"📍 Вес: {w} кг\n"
        text += f"💰 Оплата: {p:,} с\n\n"

    text += f"📊 <b>Итого:</b>\nКол. посылок: <b>{len(rows)} шт</b>\n"
    text += f"Итого вес: <b>{total_weight:.2f} кг</b>\n"
    text += f"Итого к оплате: <b>{total_price:,} с</b>"

    await message.answer(text, parse_mode="HTML", reply_markup=get_keyboard(True))

@dp.message(Command("start"))
async def start(message: types.Message):
    client_id = message.from_user.id
    async with aiosqlite.connect('cargo.db') as db:
        async with db.execute("SELECT code FROM users WHERE client_id = ?", (client_id,)) as cursor:
            registered = await cursor.fetchone() is not None
    await message.answer("👋 Добро пожаловать в бот Карго Шопоков!", reply_markup=get_keyboard(registered))

@dp.message(F.text == "👤 Ваш профиль")
async def show_profile(message: types.Message):
    client_id = message.from_user.id
    async with aiosqlite.connect('cargo.db') as db:
        async with db.execute("SELECT code, full_name, whatsapp, address FROM users WHERE client_id = ?", (client_id,)) as cursor:
            row = await cursor.fetchone()
    if not row:
        return await message.answer("Вы ещё не зарегистрированы.", reply_markup=get_keyboard(False))
    code, full_name, whatsapp, address = row
    text = f"👤 **Ваш профиль**\n\n🔑 Код: <b>{code}</b>\n👤 {full_name}\n📱 {whatsapp}\n🏠 {address}"
    await message.answer(text, parse_mode="HTML", reply_markup=get_keyboard(True))

@dp.message(F.text == "📍 Адреса")
async def show_addresses(message: types.Message):
    text = "📍 <b>Адрес на склад:</b>\n广东省佛山市南海区里水镇和顺鹤峰1号仓315库\n石先生 13250150777"
    await message.answer(text, parse_mode="HTML", reply_markup=get_keyboard(True))

@dp.message(F.text == "🔑 Регистрация")
async def start_registration(message: types.Message):
    user_id = message.from_user.id
    user_data[user_id] = {"step": 1}
    await message.answer("Напишите ваше **ФИО** полностью:")

@dp.message()
async def registration_handler(message: types.Message):
    user_id = message.from_user.id
    if user_id not in user_data:
        return
    data = user_data[user_id]
    text = message.text.strip()

    if data.get("step") == 1:
        data["full_name"] = text
        data["step"] = 2
        await message.answer("Теперь отправьте номер WhatsApp:")
    elif data.get("step") == 2:
        data["whatsapp"] = text
        data["step"] = 3
        await message.answer("Укажите место жительства:")
    elif data.get("step") == 3:
        data["address"] = text
        code = await generate_code()
        async with aiosqlite.connect('cargo.db') as db:
            await db.execute(
                "INSERT OR REPLACE INTO users (client_id, code, full_name, whatsapp, address) VALUES (?, ?, ?, ?, ?)",
                (user_id, code, data["full_name"], data["whatsapp"], data["address"])
            )
            await db.commit()
        await message.answer(f"✅ Регистрация завершена!\nВаш код: <b>{code}</b>", parse_mode="HTML")
        user_data.pop(user_id)

# ====================== ЗАПУСК ======================
async def main():
    await init_db()
    logging.basicConfig(level=logging.INFO)
    print("✅ Бот Карго Шопоков запущен!")

    # Запуск консоли в отдельном потоке
    console_thread = threading.Thread(target=console_input, daemon=True)
    console_thread.start()

    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен вручную")
    except Exception as e:
        print(f"Ошибка: {e}")