<p align="center">
  <a id="top"></a>
  <picture>
    <source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/readme/compact-light.svg">
    <source media="(max-width: 576px)" srcset="docs/readme/compact.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/cover-light.svg">
    <img src="docs/readme/cover.svg" alt="Hood · Магазин наград — Награды для зрителей" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#start"><img src="docs/readme/start-violet.svg" alt="Запуск" width="112"></a> &nbsp;
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/archive/refs/heads/main.zip"><img src="docs/readme/zip.svg" alt="Скачать ZIP" width="147"></a> &nbsp;
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/"><img src="docs/showcase/site.svg" alt="Обзор" width="115"></a>
</p>

<p align="center"><strong>Кабинет зрителя Hood: награды, экономика и выплаты, работает с телефона через Termux</strong></p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/actions/workflows/tests.yml"><img src="https://github.com/rnsnwk-afk/hood-viewer-bot/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiohttp-2C5BB4?logo=aiohttp&logoColor=white" alt="aiohttp">
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-View_and_Reference-lightgrey" alt="View and Reference License"></a>
</p>

<p align="center">
  <a href="#stats">Статистика</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/discussions">Обсуждения</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/releases">Релизы</a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/#flow"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/demo-light.svg"><img src="docs/showcase/demo.svg" alt="Кабинет → Награды → Выплата" width="100%"></picture></a>
</p>

## <a><img src="docs/readme/chest.svg" width="35" alt="" align="absmiddle"></a>О проекте

[Бот HoodhqApp](https://t.me/HoodhqApp) открывает [production Mini App](https://kick-puce.vercel.app). Внешний браузер показывает приглашение в Telegram. Для доступа к кабинету требуется подписанный Telegram `initData`. Kick нужен для наград за эфир, фоллоу и обмена баллов. Telegram-задания, запуск партнёра и магазин привязки Kick не требуют.

<a id="start"></a>

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Работа с телефона через Termux

На этом устройстве проект находится в Ubuntu по адресу `/root/kick`. Из Termux войдите в установленный дистрибутив. Если терминал уже показывает приглашение Ubuntu, начните с `cd`.

```sh
proot-distro login ubuntu
cd /root/kick
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest -v
```

В чистой Ubuntu перед созданием окружения установите `python3-venv` через `apt install python3-venv`. Используйте Python 3.11 или новее. Для отдельного тестового запуска скопируйте образец настроек один раз и заполните его из терминала.

```sh
cp -n .env.example .env
chmod 600 .env
nano .env
.venv/bin/python main.py
```

По умолчанию сервер слушает `127.0.0.1:8080`. Откройте этот адрес в браузере для проверки загрузки. Для проверки под Telegram укажите публичный HTTPS-адрес тестового сервера в `PUBLIC_URL`, отдельного тестового бота и отдельную базу. При пустом `DATABASE_URL` локальный режим использует SQLite, путь меняется через `DATABASE_PATH`. Второй сеанс Ubuntu нужен для обработки очередей:

```sh
cd /root/kick
.venv/bin/python jobs.py
```

Локальный сервер с токеном запускает Telegram polling. Для основного бота уже работает webhook на Vercel. Используйте для polling отдельный токен. Изменения схемы добавляются при запуске. Привязки остаются в `links`, денежная история принадлежит Telegram ID. Удаление SQLite-файла или сброс Neon уничтожит данные.

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Production

Vercel обслуживает интерфейс и HTTP-обработчики, Neon PostgreSQL хранит данные. После изменения переменных выполните `vercel deploy --prod --yes` из каталога проекта. Проверка доступности без токенов:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://kick-puce.vercel.app/
curl -s -X POST -o /dev/null -w '%{http_code}\n' https://kick-puce.vercel.app/api/app
```

Для главной ожидается 200, для запроса без Telegram-подписи — 401. Telegram webhook регистрирует команда `.venv/bin/python configure_webhook.py` при заданных `BOT_TOKEN`, `PUBLIC_URL` и том же `TELEGRAM_WEBHOOK_SECRET`, что в Vercel. Запуск нужен при первичной настройке или смене бота, секрета либо типов обновлений. Перед тестом Stars разрешите обновления `message` и `pre_checkout_query`.

Планировщик `remote_worker.py` обращается к защищённому `POST /api/jobs` с интервалом 45 секунд между проходами. Он проверяет очереди выплат и сообщений и примерно раз в две минуты сверяет эфиры и подписки Kick. На текущем телефоне он запущен, PID и журнал находятся в `~/.config/hood-miniapp/` внутри Ubuntu. Проверка процесса:

```sh
cd /root/kick
ps -p "$(cat ~/.config/hood-miniapp/worker.pid)" -o pid,etime,comm
tail -20 ~/.config/hood-miniapp/worker.log
```

После перезагрузки телефона, если процесс отсутствует:

```sh
cd /root/kick
export PUBLIC_URL=https://kick-puce.vercel.app
export JOBS_SECRET="$(cat ~/.config/hood-miniapp/jobs.key)"
nohup python3 -u remote_worker.py >> ~/.config/hood-miniapp/worker.log 2>&1 &
echo $! > ~/.config/hood-miniapp/worker.pid
unset JOBS_SECRET
```

Если Android приостанавливает Termux, обработка очереди задерживается. Вместо телефона можно запустить этот же процесс на постоянном хосте. Для него достаточно `python-dotenv`, `PUBLIC_URL` и `JOBS_SECRET`. Уведомление об эфире получает уникальный ключ «канал + начало + зритель» до отправки. При потере ответа Telegram доставка получает неопределённый статус, её можно проверить в админке. Повторная автоматическая отправка в такой ситуации могла бы дать дубль.

## <a><img src="docs/readme/gear.svg" width="35" alt="" align="absmiddle"></a>Настройки

| Настройка | Назначение |
| --- | --- |
| `BOT_TOKEN`, `BOT_USERNAME`, `PUBLIC_URL` | Токен, имя бота без @, корневой HTTPS-адрес Mini App |
| `KICK_CLIENT_ID`, `KICK_CLIENT_SECRET` | OAuth Kick, подписки на события и сверка эфиров. Redirect URI заканчивается на `/oauth/kick/callback`, адрес вебхука Kick — `/api/kick/events` |
| `DATABASE_URL`, `TELEGRAM_WEBHOOK_SECRET`, `JOBS_SECRET` | PostgreSQL с TLS, секрет входящих запросов Telegram и отдельный ключ планировщика |
| `SUPPORT_USERNAMES` | Юзернеймы поддержки через запятую, например `@fxl1d,@MUNETMHE`. Показываются победителю денежного кейса и розыгрыша. Пусто — «Мы свяжемся с вами» и кнопка «Сообщить о проблеме» |
| `OWNER_IDS` | Telegram ID через запятую с полным доступом, как у Hood: задания, цены, каналы, проверки, баны, уведомления |
| `HOOD_ID=6865197106`, `TECH_ID` | Telegram ID владельца и техадмина. Техадмин видит настройки, может отвечать на обращения. Решения по скриншотам и выдаче NFT принимает Hood |
| `PRICE_IDS=123456789` | Telegram ID через запятую, которые могут менять только цены магазина. В админке видят одну форму с ценами, без заявок, аудита и банов. Каждое изменение пишется в историю действий |
| `PREMIUM_EMOJI` | Необязательно. JSON `{"эмодзи":"ID"}` поверх встроенных премиум-эмодзи приветствия `/start` (пакет Telegram iOS Icons). Премиум-эмодзи видны, если у владельца бота есть Telegram Premium (Bot API 9.4). Если Telegram откажет, бот сам отправит обычные эмодзи |
| `PARTNER_KEYS` | JSON-объект вида `{"ID_задания":"секрет_этого_партнёра"}`. Каждому заданию партнёра нужен свой секрет |
| `ENABLE_STARS`, `TELEGRAM_TEST` | Для тестовой покупки — оба значения 1 и бот из тестового окружения Telegram. Для включения реальных Stars требуется отдельное `MONEY_LIVE_APPROVED=1` |
| `ENABLE_USDT`, `XROCKET_TOKEN`, `XROCKET_MODE` | Для теста — 1, ключ приложения xRocket Pay Testnet и `testnet`. Для реального режима нужны `live`, соответствующий токен и `MONEY_LIVE_APPROVED=1`. Используется текущий Pay API с Bearer-токеном |
| `TEST_ECONOMY`, `ENABLE_REGISTRATION_TASKS`, `ENABLE_CASHCASE`, `ENABLE_BONUS` | Для испытаний в отдельной базе и с тестовым ботом задайте `TEST_ECONOMY=1` и включите только нужные функции. Денежный кейс зачисляет выигрыш в отдельный тестовый баланс. Для бонуски Hood фиксирует выдачу вручную |

По умолчанию денежные функции выключены. Курсы, суммы и цены задаёт Hood в Mini App. Ноль у цены скрывает товар. Для USDT суммы вводятся в сотых долях, для Stars независимо задаются цена пакета и число монет. До перехода к реальным операциям владелец проверяет условия запуска, возраст и доступность функций для аудитории.

## <a><img src="docs/readme/gear.svg" width="35" alt="" align="absmiddle"></a>Настройка заданий и эфиров

1. Откройте «Профиль → Админка». Создайте задание, задайте инструкцию, способ проверки, периодичность, ссылку и монеты. Для проверки подписок в Telegram добавьте бота администратором целевого канала. Отписка сохраняет ранее начисленные монеты.
2. Для партнёрского задания укажите HTTPS-ссылку на бота. Mini App выдаст ссылку с одноразовым кодом. После получения своего `/start КОД` сервер партнёра отправляет `POST /api/partner` с `Authorization: Bearer СЕКРЕТ` и JSON `{"code":"КОД","telegram_id":123}`. ID берётся из Telegram Update партнёра. Повторное подтверждение той же заявки не меняет баланс.
3. Для ручной проверки необходим скриншот с датой. Черновики UP-X, MoneyX и BZGame подготовлены и отключены. Доступность этих заданий также зависит от флага тестовой среды.
4. В «Каналы Kick» укажите числовой ID владельца канала, slug, награду за чат, ID награды Kick и число монет за обмен. Для Hood до указания ID поддерживается точное название «Монеты в приложении». Курс первого настроенного обмена применяется к сохранённым обменам без курса. Баллы могли быть накоплены до подключения бота.
5. Один эфир определяется по каналу и времени старта. Награда за чат начисляется за каждую минуту эфира, в которую зритель написал хотя бы одно сообщение. Окна отсчитываются от старта эфира, поэтому полночь их не делит. Чат требует события Kick и привязанного на момент обработки аккаунта. Для фоллоу публичный API даёт событие `channel.followed`; историческую подписку до подключения событий подтвердить не удалось. Зритель может обратиться за наградой офлайн. В ежедневном варианте требуется зарегистрированное событие за текущий день МСК.

## <a><img src="docs/readme/check.svg" width="35" alt="" align="absmiddle"></a>Приёмка на телефоне

**Hood и зритель**

1. В тестовом окружении добавьте Telegram-задание с наградой и назначьте цену NFT. Откройте тестового бота с аккаунта зрителя, нажмите «Старт», откройте приложение и проверьте подписку дважды. Нажмите на баланс и сверьте единственное начисление.
2. Перейдите в магазин, оформите NFT. В истории проверьте резерв и откройте карточку. Отмените первый заказ. Второй возьмите в работу из аккаунта Hood, затем подтвердите выдачу. Сверьте баланс и резерв после каждого шага.
3. Начните ручное задание, отправьте скриншот. Hood запрашивает скриншот с датой, зритель отправляет повторно, Hood принимает. Результат приходит в чат и остаётся в карточке.
4. Для реального теста обмена свяжите Kick с Telegram, настройте ненулевую награду, обменяйте баллы на соответствующую награду и подтвердите её в Kick. До первой проверки в админке указан статус «не проверен на живом канале». Приложение сохраняет один подписанный запрос для проверки. После начисления планировщик повторяет его и сверяет единственную запись начисления для того же владельца и суммы. После успеха подпись и тело образца очищаются, результат появляется в админке.
5. Для проверки друзей зайдите новым зрителем по ссылке из «Друзья». Проверьте оба порядка — сначала задание и затем Kick, а на другом аккаунте наоборот. Награды можно сверить в истории обоих участников.

**Техадмин**

1. После установки `TECH_ID` и повторного deployment отправьте боту `/start`, чтобы он мог присылать уведомления. Зритель открывает карточку → «Сообщить о проблеме», отправляет текст или скриншот.
2. Откройте карточку из сообщения, найдите её по номеру, ответьте через приложение или кнопку «Написать через бота». Закройте обращение. Следующее сообщение зрителя открывает его снова, статус заказа сохраняется.
3. Проверьте доступ только на чтение к контенту и отсутствие действий одобрения и выдачи. Тесты проверяют отказ и при прямом запросе к серверу.

**Платежи и внешние сервисы**

Для xRocket используйте отдельный тестовый кошелёк и тестовую базу. Сначала проведите выплату, затем проверьте отказ. У каждой заявки свой `clientPayoutId`. При потере ответа состояние сверяется через GET до следующего POST. Локальный тест имитирует принятую выплату с потерянным ответом. Для Stars тестовый Telegram-бот должен получить `pre_checkout_query`, затем `successful_payment`. Монеты появляются после второго события. Повтор подтверждения с тем же `telegram_payment_charge_id` проверяется локально.

Документация платформ: [события Kick](https://docs.kick.com/events/event-types.md), [Telegram Stars](https://core.telegram.org/bots/payments-stars), [xRocket Pay](https://docs.xrocket.exchange/api/pay/reference/pay-rest-api).

Для повторения мобильного сценария на компьютере или в Ubuntu с Chromium установите модуль Playwright и его браузер. Скрипт запускает локальный сервер с временной базой, подставляет ответы Telegram, выполняет действия зрителя и техадмина в окне 390×844.

```sh
.venv/bin/pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python checks/mobile.py
```

В тестовом денежном кейсе результат равномерно выбирается от одного цента до заданного максимума. Такая модель служит для проверки интерфейса и учёта. Вероятности и реальные условия выдачи владелец определяет до запуска.

<details>
<summary>Баннер проекта</summary>

<p align="center"><img src="assets/banners/start/neon-1280x720.png" width="720" alt="Hood · Магазин наград"></p>

</details>

---

<p align="center">
  <a href="https://t.me/cunemu"><img src="docs/readme/dm-violet.svg" alt="Написать в Telegram" width="222"></a>
</p>

<p align="center">
  <img src="docs/showcase/line.svg" alt="" width="100%">
</p>

<a id="stats"></a>

<details>
<summary><strong>Статистика проекта · языки, коммиты и календарь</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/hood-viewer-bot?style=flat&amp;label=%D0%B7%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&amp;labelColor=202E3D&amp;color=bd99ff" alt="Звёзды GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/hood-viewer-bot?style=flat&amp;label=%D1%84%D0%BE%D1%80%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Форки GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/commits/main/"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/hood-viewer-bot/main?style=flat&amp;label=%D0%BA%D0%BE%D0%BC%D0%BC%D0%B8%D1%82&amp;labelColor=202E3D&amp;color=bd99ff" alt="Последнее изменение в main"></a>
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/tree/main"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/hood-viewer-bot?style=flat&amp;label=%D1%80%D0%B0%D0%B7%D0%BC%D0%B5%D1%80&amp;labelColor=202E3D&amp;color=bd99ff" alt="Размер репозитория"></a>
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/releases"><img src="https://img.shields.io/github/downloads/rnsnwk-afk/hood-viewer-bot/total?style=flat&amp;label=%D0%B7%D0%B0%D0%B3%D1%80%D1%83%D0%B7%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Загрузки вложений релизов"></a>
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/actions"><img src="https://github.com/rnsnwk-afk/hood-viewer-bot/actions/workflows/pages/pages-build-deployment/badge.svg" alt="Публикация сайта"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="8 коммитов в main. Языки проекта — Python, JavaScript, CSS, HTML" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь активности. Активных дней — 2, рекорд подряд — 1" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за последние 30 дней — 8" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/tree/main"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/terminal-light.svg"><img src="docs/showcase/terminal.svg" alt="Клонировать hood-viewer-bot через Git" width="100%"></picture></a>
</p>

Данные на 19 декабря 2026 г. Учтены коммиты в [основной ветке](https://github.com/rnsnwk-afk/hood-viewer-bot/commits/main/). Доли языков рассчитаны по объёму кода в GitHub Linguist.

<p align="center">
  <a href="https://rnsnwk-afk.github.io/hood-viewer-bot/#stats">Статистика на сайте</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/activity">Активность</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/actions">Сборки</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/releases">Релизы</a>
</p>

</details>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chase-light.svg"><img src="docs/showcase/chase.svg" alt="Все проекты severom" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/discussions"><img src="docs/showcase/discuss.svg" alt="Обсудить" width="133"></a> &nbsp; <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/releases/tag/showcase-2026.12"><img src="docs/showcase/assets.svg" alt="Оформление" width="161"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/">Портфолио</a> · <a href="https://github.com/rnsnwk-afk/hood-viewer-bot/releases">Релизы</a> · <a href="LICENSE">Лицензия</a> · <a href="docs/showcase/README.md">Об оформлении</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/footer-light.svg"><img src="docs/showcase/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
