# 🍽 Telegram-бот бронирования столиков

## Структура
```
booking_bot/
├── main.py               # точка входа
├── config.py             # настройки (.env)
├── scheduler.py          # напоминания и автозавершение броней
├── requirements.txt
├── .env.example
├── bot/
│   ├── handlers/         # common, user, admin, booking_flow (общие шаги)
│   ├── keyboards/        # common, user, admin, callbacks
│   ├── middlewares/      # access (личные чаты и права админа)
│   ├── states.py         # FSM
│   ├── texts.py          # форматирование сообщений
│   └── utils.py
├── database/             # models.py, db.py
├── services/             # booking.py (логика), rules.py (правила и валидация)
├── media/plan.png        # план зала
└── tests/test_booking.py
```

## Запуск

### 1. Что понадобится
* Python 3.11 или новее (`python --version`). В Windows при установке отметьте «Add Python to PATH».
* Токен бота: напишите [@BotFather](https://t.me/BotFather), команда `/newbot`.
* Ваш Telegram ID: напишите [@userinfobot](https://t.me/userinfobot).

### 2. Установка
Распакуйте архив и откройте терминал в папке `booking_bot`.

**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
```

**Linux / macOS:**
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
cp .env.example .env
nano .env
```

### 3. Настройка `.env`
```
BOT_TOKEN=ваш_токен
ADMIN_IDS=123456789,987654321
TIMEZONE=Asia/Yekaterinburg
```
### 4. Запуск
Windows: `.\venv\Scripts\python main.py`
Linux / macOS: `./venv/bin/python main.py`

При первом запуске создадутся база `bookings.db` и 10 столов.
**Каждый администратор должен нажать /start в боте**, иначе Telegram не даст присылать ему уведомления.

### 5. План зала
Замените `media/plan.png` своей картинкой (имя то же). Сейчас там схематичная заглушка.

### 6. Тесты
`python -m unittest -v` (из активированного окружения).

## Постоянная работа на сервере (Linux, systemd)
Файл `/etc/systemd/system/booking-bot.service` (пути и пользователя замените):
```ini
[Unit]
Description=Booking Telegram bot
After=network-online.target

[Service]
User=botuser
WorkingDirectory=/opt/booking_bot
ExecStart=/opt/booking_bot/venv/bin/python main.py
Restart=always

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now booking-bot
journalctl -u booking-bot -f
```

## Как пользоваться
* Гость: `/start` → забронировать, посмотреть и отменить брони, открыть план зала.
* Администратор: `/admin` или кнопка «Админ-панель» в меню.

## Принятые решения
* Заведение работает круглосуточно: начать можно в любой час, бронь может переходить через полночь.
* «7 дней вперёд» — по календарным датам: сегодня и ещё 7 дней.
* Длительность — от 1 до 5 часов с шагом 15 минут, начало — по целым часам.
* В модели добавлены поля `Reservation.end_time` (проверка пересечений) и `Table.closed_from`
  (чтобы стол можно было закрыть заранее, например под банкет). У стола одно закрытие одновременно:
  новое заменяет прежнее.
* «Стол освободился» для ещё не начавшейся брони отменяет её.
* Загрузка = занятые часы / (24 часа × число столов × дней); бронь через полночь делится между днями.
* От двойной брони защищают `asyncio.Lock` и триггер в SQLite.
* Незаконченные диалоги хранятся в памяти и сбрасываются при перезапуске; брони сохраняются.
* Номера телефонов лежат в `bookings.db` — не выкладывайте этот файл и `.env` в открытый доступ.

## Частые проблемы
| Проблема | Решение |
|---|---|
| `Unauthorized` | Неверный `BOT_TOKEN` |
| `Conflict: terminated by other getUpdates` | Бот уже запущен в другом месте |
| Не приходят уведомления | Админ не нажал /start или неверный ID |
| Ошибка валидации настроек | Проверьте, что файл называется именно `.env` и лежит рядом с `main.py` |
