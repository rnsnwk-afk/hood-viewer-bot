"use strict";
window.hoodGuard?.(); // the bridge may appear after the inline guard ran
const tg = window.Telegram?.WebApp;
const me = tg?.initDataUnsafe?.user || {};
const view = document.querySelector("#view");
const feedback = document.querySelector("#feedback");
const urlCase = new URLSearchParams(location.search).get("case");
// Bot buttons open straight to a screen: ?screen=tasks, ?screen=daily.
const urlScreen = new URLSearchParams(location.search).get("screen");
let state,
  screen = urlCase ? "card" : urlScreen === "daily" ? "product" : ["tasks", "shop", "friends", "inventory"].includes(urlScreen) ? urlScreen : "home",
  current = urlCase || (urlScreen === "daily" ? "daily" : undefined),
  busy = false,
  lastShown,
  timer;

/* ---------- Vocabulary ---------- */
const stat = {
  started: "Начато",
  review: "На проверке",
  rejected: "Нужен новый скриншот",
  done: "Завершено",
  waiting: "Ожидает обработки",
  working: "В работе",
  cancelled: "Отменено",
  inventory: "В инвентаре",
};
const products = {
  nft: "Случайный NFT",
  usdt: "Фиксированная выплата USDT",
  stars: "Монеты за Stars",
  bonus: "Бонуска на стриме",
  cashcase: "Денежный кейс",
  tgprem: "Telegram Premium",
  prefix: "Префикс в чате ТГ",
  unban: "Разбан в чате",
  vip: "Випка в чате Kick",
  bear: "Мишка с росписью",
  secretnft: "Секретный NFT",
  tgcase: "Кейс Телеграма",
  depcase: "Кейс к депозиту",
  promocase: "Промо-кейс",
  daily: "Ежедневный кейс",
  donate: "Донат на стрим",
};
// Rewards a moderator hands out by hand.
const MANUAL = ["nft", "tgprem", "prefix", "unban", "vip", "bear", "secretnft"];
const LOOT = ["tgcase", "depcase", "daily", "promo"];
const PAID_LOOT = ["tgcase", "depcase"];
const productIcon = {
  nft: "gift",
  usdt: "wallet",
  stars: "star",
  bonus: "ticket",
  cashcase: "package-open",
  tgprem: "zap",
  prefix: "message",
  unban: "shield",
  vip: "star",
  bear: "gift",
  secretnft: "gift",
  tgcase: "package-open",
  depcase: "package-open",
  daily: "clock",
  donate: "message",
};
const kinds = {
  telegram: "Подписка на Telegram",
  follow: "Фоллоу Kick",
  partner: "Запуск бота",
  screen: "Скриншот",
};
const kindIcon = {
  telegram: "send",
  follow: "heart",
  partner: "bot",
  screen: "camera",
};
const caseIcon = (kind) => (kind === "deposit" ? "wallet" : kindIcon[kind] || productIcon[kind] || "ticket");
const numbers = {
  case_min: "Бонус за друга: минимум (равен максимуму — фиксированные монеты)",
  case_max: "Бонус за друга: максимум",
  friend_bonus: "Бонус за первое задание друга",
  nft_price: "Цена NFT",
  usdt_price: "Цена выплаты USDT",
  usdt_cents: "Выплата, центы USDT",
  stars_price: "Цена пакета, Stars",
  stars_coins: "Монет в пакете",
  cashcase_price: "Цена денежного кейса",
  coins_per_usd: "Сколько баллов = 1 $ (например 1000). Из этого считается стоимость кейса",
  cashcase_rtp: "Денежный кейс: RTP, % — какую долю стоимости в среднем возвращает (например 70)",
  cashcase_min_cents: "Денежный кейс: минимальный выигрыш в центах (100 = 1 $)",
  cashcase_max_cents: "Денежный кейс: максимальный выигрыш в центах (10000 = 100 $, выпадает редко)",
  cashcase_cost_cents: "Запасное: стоимость кейса в центах, если «баллов за 1 $» = 0",
  bonus_price: "Цена бонуски 1 600 ₽",
  bonus3200_price: "Цена бонуски 3 200 ₽ (0 — вдвое дороже 1 600)",
  bonus4800_price: "Цена бонуски 4 800 ₽ (0 — втрое дороже 1 600)",
  friend_goal: "Цель друга: сколько монет он должен заработать",
  friend_goal_bonus: "Бонус пригласившему за цель друга (монеты)",
  goal_case_min: "Кейс за цель друга: от (дешёвый)",
  goal_case_max: "Кейс за цель друга: до (дорогой)",
  cashcase_bonus_chance: "Шанс бонуски 1 600 ₽ в денежном кейсе, %",
  cashcase_bonus3200_chance: "Шанс бонуски 3 200 ₽ в денежном кейсе, %",
  cashcase_bonus4800_chance: "Шанс бонуски 4 800 ₽ в денежном кейсе, %",
  tgprem3_price: "Цена Telegram Premium 3 мес. (0 — не продаётся)",
  tgprem6_price: "Цена Telegram Premium 6 мес.",
  tgprem12_price: "Цена Telegram Premium 12 мес.",
  prefix_price: "Цена префикса в чате ТГ",
  unban_price: "Цена разбана в чате",
  vip_price: "Цена випки в чате Kick",
  bear_price: "Цена мишки с росписью",
  secretnft_price: "Цена секретного NFT",
  tgcase_price: "Цена кейса Телеграма",
  depcase_price: "Цена кейса к депозиту (0 — не продаётся)",
  donate_price: "Донат на стрим: минимум монет (0 — выключен)",
  donate_auto: "Донаты без проверки: 1 — сразу на стрим, 0 — сначала одобряет модератор",
  donate_voice: "Озвучка доната голосом: 1 — да, 0 — только текст",
};
const TOP = ["home", "tasks", "shop", "friends"];
const roleName = { hood: "Hood", admin: "Модератор", tech: "Техадмин", prices: "Цены" };

/* ---------- Small helpers ---------- */
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (n) => Number(n || 0).toLocaleString("ru-RU");
const plural = (n, [one, few, many]) => {
  const a = Math.abs(n) % 100,
    b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b === 1) return one;
  return b > 1 && b < 5 ? few : many;
};
const coinsWord = (n) => plural(n, ["монета", "монеты", "монет"]);
const mskDay = (n) =>
  new Date(n * 1000).toLocaleDateString("en-CA", { timeZone: "Europe/Moscow" });
const date = (n) =>
  new Date(n * 1000).toLocaleString("ru-RU", {
    timeZone: "Europe/Moscow",
    dateStyle: "short",
    timeStyle: "short",
  }) + " МСК";
const time = (n) =>
  new Date(n * 1000).toLocaleTimeString("ru-RU", {
    timeZone: "Europe/Moscow",
    hour: "2-digit",
    minute: "2-digit",
  });
const dayLabel = (n) => {
  const d = mskDay(n),
    now = Date.now() / 1000;
  if (d === mskDay(now)) return "Сегодня";
  if (d === mskDay(now - 86400)) return "Вчера";
  return new Date(n * 1000).toLocaleDateString("ru-RU", {
    timeZone: "Europe/Moscow",
    day: "numeric",
    month: "long",
  });
};
const haptic = (kind) => {
  try {
    const h = tg?.HapticFeedback;
    if (!h) return;
    if (kind === "tap") h.selectionChanged();
    else h.notificationOccurred(kind);
  } catch {
    /* Haptics are optional. */
  }
};

/* ---------- Markup atoms ---------- */
const icon = (name, cls = "") =>
  '<svg aria-hidden="true" class="icon ' +
  cls +
  '" focusable="false"><use href="/art/icons.svg#' +
  name +
  '"></use></svg>';
const btn = (label, cmd, id = "", cls = "", ico = "") =>
  '<button class="' +
  cls +
  '" data-cmd="' +
  cmd +
  '" data-id="' +
  esc(id) +
  '">' +
  (ico ? icon(ico) : "") +
  esc(label) +
  "</button>";
const coin = '<img class="coin" src="/art/hood-coin.webp" alt="" width="20" height="20">';
const reward = (n, cls = "") =>
  '<span class="reward ' + cls + '">+' + fmt(n) + coin + "</span>";
const clubCoin =
  '<img class="club-coin" src="/art/hood-coin.webp" alt="" width="460" height="460">';
const coinArtwork =
  '<span class="coin-art" aria-hidden="true"><i></i>' + clubCoin + "</span>";
const shortStat = {
  started: "Начато",
  review: "Проверка",
  rejected: "Переснять",
  done: "Готово",
  waiting: "Ожидает",
  working: "В работе",
  cancelled: "Отменено",
  inventory: "В инвентаре",
};
const chip = (status, full = false) =>
  '<span class="chip s-' +
  esc(status) +
  '">' +
  esc((full ? stat : shortStat)[status] || status) +
  "</span>";
const routeIcons = {
  home: "house",
  tasks: "list-checks",
  shop: "shopping-bag",
  friends: "users-round",
  profile: "circle-user-round",
};
const badge = (name, cls = "") =>
  '<span class="badge ' + cls + '">' + icon(name) + "</span>";
const anchor = (label, url, cls = "quiet", ico = "external") =>
  '<a class="button ' +
  cls +
  '" href="' +
  esc(url) +
  '" target="_blank" rel="noopener noreferrer">' +
  esc(label) +
  icon(ico) +
  "</a>";
const field = (key, label, value = "", type = "text") =>
  "<label>" +
  esc(label) +
  '<input type="' +
  type +
  '" name="' +
  key +
  '" value="' +
  esc(value) +
  '"></label>';
const area = (key, label, value = "") =>
  "<label>" + esc(label) + '<textarea name="' + key + '" rows="6">' + esc(value) + "</textarea></label>";
// Shown in the admin until Hood saves his own tables; the server has the same defaults.
const itemsText = (rows) => (rows || []).map((r) => r.label + " | " + String(r.chance).replace(/\.0+$/, "")).join("\n");
const defaultItems = {
  get tgcase() {
    return itemsText(state.loot?.tgcase);
  },
  get daily() {
    return itemsText(state.loot?.daily);
  },
  get depcase() {
    return itemsText(state.loot?.depcase);
  },
  get promocase() {
    return itemsText(state.loot?.promocase);
  },
};
const check = (key, label, on) =>
  '<label class="check"><input type="checkbox" name="' +
  key +
  '" ' +
  (on ? "checked" : "") +
  ">" +
  esc(label) +
  "</label>";
const choice = (key, options, value) =>
  '<select name="' +
  key +
  '">' +
  Object.entries(options)
    .map(
      ([k, v]) =>
        '<option value="' +
        k +
        '" ' +
        (k === value ? "selected" : "") +
        ">" +
        esc(v) +
        "</option>",
    )
    .join("") +
  "</select>";
const form = (name, body, label = "Сохранить", cls = "") =>
  '<form data-form="' +
  name +
  '">' +
  body +
  '<button class="' +
  cls +
  '">' +
  esc(label) +
  "</button></form>";
const upload = (key) =>
  '<label class="upload">' +
  icon("image") +
  '<span>Изображение<small>JPG, PNG или WebP</small></span><input type="file" accept="image/png,image/jpeg,image/webp" name="' +
  key +
  '"></label>';
const group = (title, body, open = false) =>
  "<details" + (open ? " open" : "") + "><summary>" + esc(title) + "</summary>" + body + "</details>";
const nativeBack = () => !window.tgBroken && !!tg?.BackButton && tg.isVersionAtLeast?.("6.1");
const head = (title, sub = "") =>
  (TOP.includes(screen) || nativeBack()
    ? ""
    : '<button class="back" data-cmd="back" data-id="">' + icon("arrow-left") + "Назад</button>") +
  '<div class="page-head"><h1>' +
  esc(title) +
  "</h1>" +
  (sub ? "<p>" + esc(sub) + "</p>" : "") +
  "</div>";
const empty = (txt) => '<p class="notice">' + esc(txt) + "</p>";
const blank = (ico, title, txt) =>
  '<div class="blank">' + badge(ico) + "<strong>" + esc(title) + "</strong><p>" + esc(txt) + "</p></div>";
const heading = (title, link = "", target = "") =>
  '<div class="section-head"><h2>' +
  esc(title) +
  "</h2>" +
  (link
    ? '<button class="link" data-go="' + target + '">' + esc(link) + icon("chevron-right") + "</button>"
    : "") +
  "</div>";
const preview = (src) =>
  src ? '<figure><img alt="Изображение" src="' + esc(src) + '"></figure>' : "";

/* ---------- Rows ---------- */
const caseRow = (c) =>
  '<button class="row" data-cmd="card" data-id="' +
  esc(c.id) +
  '">' +
  badge(caseIcon(c.kind), "k-" + esc(c.kind)) +
  '<span class="row-text"><strong>' +
  esc(c.title) +
  "</strong><small>№ " +
  esc(c.id) +
  (c.created ? " · " + esc(date(c.created)) : "") +
  (c.tg && state.admin ? " · TG " + esc(c.tg) : "") +
  "</small></span>" +
  chip(c.status) +
  "</button>";
const cases = (list) => list.map(caseRow).join("");
const taskRow = (t) => {
  const done = t.state === "done";
  const tail = done
    ? '<span class="done-mark">' + icon("check") + (t.period === "daily" ? "Сегодня" : "Готово") + "</span>"
    : t.state && t.state !== "started"
      ? chip(t.state)
      : reward(t.reward);
  return (
    '<button class="row task' +
    (done ? " is-done" : "") +
    '" data-cmd="task" data-id="' +
    esc(t.id) +
    '">' +
    badge(kindIcon[t.kind] || "list-checks", "k-" + esc(t.kind)) +
    '<span class="row-text"><strong>' +
    esc(t.title) +
    "</strong><small>" +
    (t.left != null ? "Осталось " + fmt(t.left) + " · " : "") +
    esc(kinds[t.kind] || "") +
    " · " +
    (t.period === "daily" ? "каждый день" : "один раз") +
    "</small></span>" +
    tail +
    "</button>"
  );
};
const liveCard = (l, compact = false) =>
  '<section class="live"><div class="live-top"><span class="live-badge"><i></i>LIVE</span><span class="live-slug">' +
  esc(l.slug) +
  "</span>" +
  (l.chat ? reward(l.chat, "on-live") : "") +
  "</div><h3>" +
  esc(l.title || "Эфир идёт") +
  "</h3>" +
  (l.chat
    ? "<p>Пишите в чат — +" + fmt(l.chat) + " " + coinsWord(l.chat) + " за каждые 10 минут эфира, в которые было ваше сообщение.</p>"
    : compact
      ? ""
      : "<p>Hood сейчас в эфире на Kick.</p>") +
  anchor(compact ? "Открыть эфир" : "Смотреть на Kick", "https://kick.com/" + l.slug, "primary kick-btn", "play") +
  "</section>";
// Deposit ladder: each deposit is scored alone, by the biggest tier it reaches (max 50 000 ₽).
const DEP_TIERS = [100, 500, 1000, 2000, 4000, 8000, 16000, 32000, 50000];
const depOn = (t) => !!(t && t.gated && t.dep_tiers && Object.values(t.dep_tiers).some((v) => v > 0));
const depCoins = (t, amount) => {
  const hit = DEP_TIERS.filter((x) => x <= amount).pop();
  return hit ? t.dep_tiers[hit] || 0 : 0;
};
const depTier = (amount) => DEP_TIERS.filter((x) => x <= amount).pop();
const depTask = (id) => (state.admin?.tasks || state.tasks).find((t) => t.id === id);
// A project is the headline task: bigger card, promo and deposit ladder up front.
const projectCard = (t) => {
  const reg = t.state === "done";
  return (
    '<button class="project" data-cmd="task" data-id="' +
    esc(t.id) +
    '">' +
    '<span class="project-top">' +
    badge("zap", "k-screen") +
    '<span class="row-text"><strong>' +
    esc(t.title) +
    "</strong><small>" +
    (reg ? "Регистрация засчитана" : t.state ? esc(stat[t.state]) : "Регистрация · скриншот и ID") +
    "</small></span>" +
    (reg ? '<span class="done-mark">' + icon("check") + "Готово</span>" : reward(t.reward)) +
    "</span>" +
    (t.promo || depOn(t)
      ? '<span class="project-meta">' +
        (t.promo ? "<span>Промокод <b>" + esc(t.promo) + "</b></span>" : "") +
        (depOn(t)
          ? "<span>Депозиты: до <b>" + fmt(Math.max(...Object.values(t.dep_tiers))) + "</b> монет</span>"
          : "") +
        "</span>"
      : "") +
    "</button>"
  );
};
// Deposits open once Hood has accepted the registration on this project.
const depositBlock = (t) => {
  if (!depOn(t)) return "";
  const mine = state.cases.filter((c) => c.kind === "deposit" && c.task === t.id);
  const ladder = DEP_TIERS.filter((x) => t.dep_tiers[x] > 0)
    .map((x) => "<tr><td>от " + fmt(x) + " ₽</td><td>+" + fmt(t.dep_tiers[x]) + coin + "</td></tr>")
    .join("");
  const head =
    '<section class="block deposit"><h2 class="label">Монеты за депозиты · 18+</h2>' +
    "<p>Каждый депозит — отдельная заявка. Чем больше депозит, тем больше монет. Пришлите скриншот пополнения, Hood проверит сумму и начислит монеты.</p>" +
    '<table class="ladder"><tbody>' + ladder + "</tbody></table>" +
    '<p class="hint">Депозит больше 50 000 ₽ считается как 50 000 ₽.</p>';
  if (t.state !== "done")
    return head + '<p class="hint">Станет доступно после того, как Hood примет регистрацию.</p></section>';
  return (
    head +
    form(
      "deposit",
      field("amount", "Сумма депозита, ₽", "", "number") +
        '<p class="dep-preview" data-task="' + esc(t.id) + '">Введите сумму, чтобы увидеть награду</p>' +
        upload("image"),
      "Отправить депозит на проверку",
      "primary",
    ) +
    "</section>" +
    (mine.length ? heading("Мои депозиты") + cases(mine) : "")
  );
};
let bonusNominal = 1600,
  justOpened = "";
const bonusPrice = (cfg, n) => (n !== 1600 && cfg["bonus" + n + "_price"]) || Math.floor(((cfg.bonus_price || 0) * n) / 1600);
const usd = (cents) => (Number(cents || 0) / 100).toFixed(2).replace(/\.00$/, "");
/* ---------- Money case: roulette ---------- */
// Pictures go here once they exist (e.g. "/art/case/case.webp"); until then CSS art is used.
const CASE_ART = { box: "/art/case/case.webp", bonus: "/art/case/bonus.webp", coins: "/art/case/coins.webp", usdt: "/art/case/usdt.webp",
  tiers: Array(5).fill("/art/case/usdt.webp") };
// Shop pictures; products without one keep their icon.
// Each item case has its own box.
const BOX = { daily: "/art/case/daily.webp", tgcase: "/art/case/tgcase.webp", depcase: "/art/case/depcase.webp", promocase: "/art/case/promocase.webp" };
const ITEM_ART = { percent: "/art/case/percent.webp", stars: "/art/case/stars.webp", premium: "/art/case/premium.webp", bear: "/art/case/bear.webp" };
const shopArt = { cashcase: CASE_ART.box, bonus: CASE_ART.bonus, usdt: CASE_ART.usdt, nft: "/art/case/nft.webp",
  secretnft: "/art/case/nft.webp", bear: ITEM_ART.bear, tgprem: ITEM_ART.premium, stars: ITEM_ART.stars, ...BOX };
const RARITY = ["Обычный", "Необычный", "Редкий", "Эпический", "Легендарный", "Особый"];
// Rarity by value: the cheapest prize is grey, the most expensive is red, the bonus is gold.
function rarity(o, odds) {
  if (o.bonus) return 5;
  if ("coins" in o) {
    // Item cases: the rarer the prize, the brighter; the rarest one is gold.
    const order = [...new Set(odds.map((x) => x.chance))].sort((a, b) => b - a);
    const i = order.indexOf(o.chance);
    return order.length < 2 ? 2 : Math.round((i / (order.length - 1)) * 5);
  }
  const money = odds.filter((x) => !x.bonus).map((x) => x.cents).sort((a, b) => a - b);
  const i = money.indexOf(o.cents);
  return money.length < 2 ? 2 : Math.round((Math.max(0, i) / (money.length - 1)) * 4);
}
// "+50% к депозиту" -> 50
const pctOf = (label) => Number((/^\+?(\d{1,3})\s*%/.exec(String(label || "")) || [])[1] || 0);
const itemArt = (label) =>
  /мишк/i.test(label) ? ITEM_ART.bear
  : /nft|подар/i.test(label) ? "/art/case/nft.webp"
  : /stars|звезд/i.test(label) ? ITEM_ART.stars
  : /прем|premium/i.test(label) ? ITEM_ART.premium
  : "";
const lootArt = (o, r) => {
  if ("coins" in o) {
    if (o.coins) return '<img src="' + CASE_ART.coins + '" alt="" loading="eager">';
    if (/usdt/i.test(o.label)) return '<img src="' + CASE_ART.usdt + '" alt="" loading="eager">';
    if (pctOf(o.label)) return '<img src="' + ITEM_ART.percent + '" alt="" loading="eager">';
    if (/бонуск/i.test(o.label)) return '<img src="' + CASE_ART.bonus + '" alt="" loading="eager">';
    const pic = itemArt(o.label);
    if (pic) return '<img src="' + pic + '" alt="" loading="eager">';
    return '<span class="loot-glyph">' + icon(/stars|звезд/i.test(o.label) ? "star" : /прем/i.test(o.label) ? "zap" : /usdt/i.test(o.label) ? "wallet" : "gift") + "</span>";
  }
  const src = o.bonus ? CASE_ART.bonus : CASE_ART.tiers[r];
  if (src) return '<img src="' + esc(src) + '" alt="" loading="eager">';
  return o.bonus ? '<span class="loot-glyph">' + icon("ticket") + "</span>" : clubCoin;
};
const lootValue = (o) => (o.bonus ? fmt(o.bonus === true ? 1600 : o.bonus) + " ₽" : usd(o.cents) + " $");
// Case detail: cents for money, "bonus3200" for a bonus ("" is an old 1 600 ₽ drop).
const dropBonus = (detail) => (detail === "" ? 1600 : /^bonus\d+$/.test(detail) ? Number(detail.slice(5)) : 0);
const findDrop = (odds, detail) => {
  const b = dropBonus(detail);
  return b ? odds.find((o) => o.bonus === b || (o.bonus === true && b === 1600)) : odds.find((o) => !o.bonus && String(o.cents) === String(detail));
};
const itemShort = (label) => label.replace(/\s+в\s+(Telegram|ТГ)$/i, "").replace(/^Telegram\s+/i, "").replace(/\s*Telegram\s*/i, " ").trim();
const loot = (o, odds, extra = "") =>
  "coins" in o
    ? '<div class="loot item r' + rarity(o, odds) + extra + '">' +
      '<span class="loot-art">' + lootArt(o, rarity(o, odds)) + "</span>" +
      (o.coins
        ? "<b>" + fmt(o.coins) + "</b><small>монет</small>"
        : pctOf(o.label)
          ? "<b>+" + pctOf(o.label) + "%</b><small>к депозиту</small>"
          : '<b class="label">' + esc(itemShort(o.label)) + "</b>") +
      "</div>"
    : '<div class="loot r' + rarity(o, odds) + extra + '">' +
      '<span class="loot-art">' + lootArt(o, rarity(o, odds)) + "</span>" +
      "<b>" + esc(lootValue(o)) + "</b>" +
      "<small>" + esc(o.bonus ? "Бонуска" : "USDT") + "</small></div>";
const caseBox = (cls = "", src = CASE_ART.box) =>
  '<span class="case-box ' + cls + '" aria-hidden="true">' +
  (src
    ? '<img src="' + esc(src) + '" alt="">'
    : '<span class="case-lid"></span><span class="case-body"><span class="case-lock">' + clubCoin + "</span></span>") +
  "</span>";
// What the money case can drop, with chances.
const caseContents = (odds) =>
  !odds.length
    ? ""
    : '<section class="contents"><h3>Содержимое кейса</h3><div class="loot-grid">' +
      [...odds]
        .sort((a, b) => rarity(b, odds) - rarity(a, odds) || (b.cents || b.coins || pctOf(b.label) || 0) - (a.cents || a.coins || pctOf(a.label) || 0))
        .map(
          (o) =>
            '<div class="loot-cell">' + loot(o, odds) + '<span class="chance">' +
            (o.chance < 0.1 ? "<0,1" : String(o.chance).replace(".", ",")) + "%</span></div>",
        )
        .join("") +
      "</div></section>";
const caseMax = (cfg) => Math.max(0, ...(state.cashcase_odds || []).map((o) => o.cents || 0)) || cfg.cashcase_max_cents;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
// Roll the strip and stop on the prize the server has already drawn.
async function spin(prize) {
  const odds = state.cashcase_odds || [];
  return roll(odds, findDrop(odds, prize), "Денежный кейс");
}
async function roll(odds, won, title) {
  if (!won) return;
  // Filler drawn by sqrt of the chance, so rare prizes flash past more often than they drop.
  const weights = odds.map((o) => Math.sqrt(Math.max(o.chance, 0.05)));
  const total = weights.reduce((a, b) => a + b, 0);
  const pick = () => {
    let x = Math.random() * total;
    for (let i = 0; i < odds.length; i++) if ((x -= weights[i]) <= 0) return odds[i];
    return odds[odds.length - 1];
  };
  const STOP = 46,
    items = Array.from({ length: STOP + 6 }, (_, i) => (i === STOP ? won : pick()));
  view.removeAttribute("aria-busy");
  view.innerHTML =
    '<section class="roll-screen"><h1>' + esc(title) + "</h1>" +
    '<div class="roll" aria-hidden="true"><div class="roll-strip">' +
    items.map((o, i) => loot(o, odds, i === STOP ? " target" : "")).join("") +
    '</div><i class="roll-mark"></i></div>' +
    '<p class="roll-hint" aria-live="polite">Крутим…</p>' +
    '<div class="actions"><button class="quiet roll-skip">Пропустить</button></div></section>';
  const roll = view.querySelector(".roll"),
    strip = view.querySelector(".roll-strip"),
    tiles = strip.children,
    step = tiles[1].offsetLeft - tiles[0].offsetLeft,
    w = tiles[0].offsetWidth,
    // Land somewhere inside the tile, not dead centre, like a real wheel.
    jitter = (Math.random() - 0.5) * w * 0.7,
    end = -(tiles[STOP].offsetLeft + w / 2 - roll.clientWidth / 2 + jitter),
    calm = matchMedia("(prefers-reduced-motion: reduce)").matches,
    time = calm ? 900 : 6200;
  let last = -1,
    live = true;
  const tick = () => {
    if (!live) return;
    const x = new DOMMatrixReadOnly(getComputedStyle(strip).transform).m41;
    const at = Math.floor((-x + roll.clientWidth / 2) / step);
    if (at !== last) {
      last = at;
      haptic("tap");
    }
    requestAnimationFrame(tick);
  };
  await new Promise((done) => {
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      live = false;
      done();
    };
    strip.addEventListener("transitionend", finish, { once: true });
    view.querySelector(".roll-skip").addEventListener("click", () => {
      strip.style.transition = "transform 0.35s ease-out";
      setTimeout(finish, 400);
    });
    setTimeout(finish, time + 600);
    requestAnimationFrame(() => {
      strip.style.transition = "transform " + time + "ms cubic-bezier(0.08, 0.6, 0.12, 1)";
      strip.style.transform = "translateX(" + end + "px)";
      requestAnimationFrame(tick);
    });
  });
  tiles[STOP].classList.add("won");
  roll.classList.add("done");
  view.querySelector(".roll-hint").textContent = RARITY[rarity(won, odds)];
  view.querySelector(".roll-skip").remove();
  haptic("success");
  await wait(1300);
}
// The money case result: just the prize.
function winBlock(c) {
  const odds = state.cashcase_odds || [];
  const bonus = dropBonus(c.detail);
  const o = findDrop(odds, c.detail) || (bonus ? { bonus, cents: 0, chance: 0 } : { cents: Number(c.detail), chance: 0 });
  const r = rarity(o, odds.length ? odds : [o]);
  return (
    '<section class="win r' + r + '">' +
    '<span class="win-rays" aria-hidden="true"></span>' +
    '<span class="loot-art big">' + lootArt(o, r) + "</span>" +
    "<small>" + esc(RARITY[r]) + " · вы выиграли</small>" +
    (bonus
      ? '<p class="win-sum"><b>' + fmt(bonus) + '</b> <span>₽ бонуска</span></p><p class="win-note">Бонуску выдадут на стриме, мы свяжемся с вами</p>'
      : '<p class="win-sum"><b>' + usd(c.detail) + "</b> <span>USDT</span></p>" +
        (c.status === "done" ? '<p class="win-note">Выдано</p>' : "")) +
    "</section>"
  );
}
// Shop tiles: short names, the full one is on the product screen.
const tileName = { nft: "NFT-подарок", usdt: "Выплата USDT", cashcase: "Денежный кейс", bonus: "Бонуска", stars: "Монеты за Stars",
  tgprem: "Telegram Premium", prefix: "Префикс в ТГ", unban: "Разбан", vip: "Випка Kick", bear: "Мишка", secretnft: "Секретный NFT",
  tgcase: "Кейс Телеграма", depcase: "Кейс к депозиту", daily: "Ежедневный", donate: "Донат на стрим" };
const PREMIUM_MONTHS = [3, 6, 12];
function productPrice(cfg, k) {
  if (k === "daily") return 0;
  if (k !== "tgprem") return cfg[k + "_price"] || 0;
  const all = PREMIUM_MONTHS.map((m) => cfg["tgprem" + m + "_price"]).filter(Boolean);
  return all.length ? Math.min(...all) : 0;
}
const waitText = (sec) => {
  const h = Math.floor(sec / 3600),
    m = Math.floor((sec % 3600) / 60);
  return h ? h + " ч " + m + " мин" : Math.max(1, m) + " мин";
};
let premMonths = 0;
const productCard = (k) => {
  const cfg = state.settings,
    price = productPrice(cfg, k),
    stars = k === "stars",
    have = state.balance[0],
    free = k === "daily",
    code = k === "promocase",
    enough = stars || free || code || have >= price;
  let sub = "";
  if (k === "usdt") sub = usd(cfg.usdt_cents) + " USDT · xRocket";
  if (k === "stars") sub = "+" + fmt(cfg.stars_coins) + " " + coinsWord(cfg.stars_coins);
  if (k === "nft") sub = "Подарок в Telegram";
  if (k === "bonus") sub = "1 600 – 4 800 ₽";
  if (k === "cashcase") sub = "до " + usd(caseMax(cfg)) + " USDT";
  if (k === "tgprem") sub = PREMIUM_MONTHS.filter((m) => cfg["tgprem" + m + "_price"]).join(" / ") + " мес.";
  if (k === "prefix") sub = "Свой префикс в чате";
  if (k === "unban") sub = "Kick или Telegram";
  if (k === "vip") sub = "VIP в чате стрима";
  if (k === "bear") sub = "Подарок в Telegram";
  if (k === "secretnft") sub = "Сюрприз в Telegram";
  if (k === "tgcase") sub = "Stars, Premium, мишка";
  if (k === "depcase") sub = "+20–100% к депозиту";
  if (k === "promocase") sub = "Монеты, USDT, бонуска";
  if (k === "donate") sub = "Сообщение на стриме";
  if (k === "daily") sub = state.daily_left ? "через " + waitText(state.daily_left) : "Бесплатно раз в сутки";
  return (
    '<button class="product p-' + k + (enough ? "" : " short") + '" data-cmd="product" data-id="' + k +
    '" aria-label="' + esc(products[k] + " · " + fmt(price) + (stars ? " Stars" : " монет")) + '">' +
    (shopArt[k]
      ? '<span class="product-art pic tint-' + k + '"><img src="' + shopArt[k] + '" alt=""></span>'
      : '<span class="product-art">' + icon(productIcon[k]) + "</span>") +
    '<span class="product-body"><strong>' + esc(tileName[k] || products[k]) + "</strong><small>" + esc(sub) + "</small></span>" +
    '<span class="product-foot"><span class="price">' +
    (code ? icon("ticket") + " Промокод" : free ? (state.daily_left ? icon("clock") + " " + waitText(state.daily_left) : "Открыть") : (k === "tgprem" || k === "donate" ? "от " : "") + fmt(price) + (stars ? '<span class="star">★</span>' : coin)) +
    "</span>" +
    (enough || !price
      ? ""
      : '<span class="meter" aria-label="Не хватает ' + fmt(price - have) + '"><i style="width:' +
        Math.min(100, Math.round((have / price) * 100)) + '%"></i></span>') +
    "</span></button>"
  );
};

/* ---------- Network ---------- */
async function api(path, data = {}) {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 20000);
  let r;
  try {
    r = await fetch("/api/" + path, {
    signal: abort.signal,
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      // Headers must be Latin-1; Telegram Desktop can hand over raw Cyrillic.
      "X-Telegram-Init-Data": /^[\x20-\x7e]*$/.test(tg.initData) ? tg.initData : "enc:" + encodeURIComponent(tg.initData),
    },
    body: JSON.stringify(data),
  });
  } catch (err) {
    window.hoodLog?.("fetch", path + ": " + err);
    throw Error(err.name === "AbortError" ? "Сервер не ответил. Попробуйте ещё раз." : "Нет связи с сервером: " + err.message);
  } finally {
    clearTimeout(timer);
  }
  if (!r.ok) {
    const msg = await r.text();
    throw Error(
      r.status >= 500
        ? "Сервис временно недоступен. Попробуйте ещё раз."
        : msg.slice(0, 220),
    );
  }
  return r.json();
}
const act = (action, data = {}) => api("app", { action, data });
function say(s, kind = "ok") {
  feedback.textContent = s;
  feedback.className = kind === "error" ? "error" : "";
  feedback.hidden = false;
  haptic(kind === "error" ? "error" : "success");
  clearTimeout(timer);
  timer = setTimeout(() => (feedback.hidden = true), 4500);
}
let cardFrom = "";
async function go(where, id) {
  if (where !== screen) haptic("tap");
  if (where === "card" && screen !== "card") cardFrom = screen;
  screen = where;
  current = id;
  await refresh();
  window.scrollTo(0, 0);
}
// Twink hints: a random ID kept in the phone's storage (shared by every account in this
// Telegram app) and a fingerprint of the phone. Sent once per launch.
function deviceInfo() {
  let dev = "";
  try {
    dev = localStorage.getItem("hood_dev") || "";
    if (!/^[A-Za-z0-9_-]{8,64}$/.test(dev)) {
      dev = crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36);
      localStorage.setItem("hood_dev", dev);
    }
  } catch (_) {
    dev = "";
  }
  let gpu = "",
    paint = "";
  try {
    const gl = document.createElement("canvas").getContext("webgl"),
      ext = gl && gl.getExtension("WEBGL_debug_renderer_info");
    gpu = ext ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)) : "";
  } catch (_) {}
  try {
    const c = document.createElement("canvas");
    c.width = 220;
    c.height = 30;
    const x = c.getContext("2d");
    x.textBaseline = "top";
    x.font = "16px Arial";
    x.fillStyle = "#f60";
    x.fillRect(100, 1, 62, 20);
    x.fillStyle = "#069";
    x.fillText("Hood 🎁 твинк?", 2, 4);
    const url = c.toDataURL();
    let h = 0;
    for (let i = 0; i < url.length; i++) h = (h * 31 + url.charCodeAt(i)) | 0;
    paint = String(h);
  } catch (_) {}
  const sc = window.screen || {},
    ua = navigator.userAgent || "",
    model = (ua.match(/Android [\d.]+; ([^;)]+)/) || [])[1] || (/iPhone|iPad/.exec(ua) || [])[0] || "",
    tz = (() => {
      try {
        return Intl.DateTimeFormat().resolvedOptions().timeZone || "";
      } catch (_) {
        return "";
      }
    })();
  const parts = [ua, sc.width + "x" + sc.height, window.devicePixelRatio, tz, navigator.language, navigator.hardwareConcurrency, navigator.deviceMemory, tg && tg.platform, gpu, paint];
  return {
    dev: dev,
    fp: parts.join("|"),
    label: [tg && tg.platform, model.trim(), sc.width + "×" + sc.height].filter(Boolean).join(" · "),
  };
}
let deviceSent = false;
async function refresh() {
  state = await act("state", deviceSent ? {} : { device: deviceInfo() });
  deviceSent = true;
  await render();
}

/* ---------- Chrome ---------- */
// Tubelight: slide one lamp under the active tab instead of repainting each button.
function moveLamp() {
  const nav = document.querySelector("nav"),
    lamp = nav.querySelector(".lamp"),
    on = nav.querySelector("button.active");
  nav.classList.toggle("lit", !!on);
  if (!on) return;
  lamp.style.width = on.offsetWidth + "px";
  lamp.style.height = on.offsetHeight + "px";
  lamp.style.transform = "translate(" + on.offsetLeft + "px," + on.offsetTop + "px)";
  // Enable the glide only after the first placement, so the lamp doesn't fly in on load.
  if (!nav.classList.contains("ready")) requestAnimationFrame(() => nav.classList.add("ready"));
}
function chrome() {
  document.querySelectorAll("nav button").forEach((b) => {
    const on =
      b.dataset.go === screen ||
      (b.dataset.go === "tasks" && screen === "task") ||
      (b.dataset.go === "shop" && screen === "product");
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  moveLamp();
  view.dataset.screen = screen;
  view.removeAttribute("aria-busy");
  document.querySelector(".profile").classList.toggle("selected", screen === "profile");
  const top = document.querySelector(".top-balance");
  top.hidden = false;
  top.classList.toggle("selected", screen === "history");
  top.innerHTML = coin + "<span>" + esc(fmt(state.balance[0])) + "</span>";
  if (nativeBack()) {
    try {
      if (TOP.includes(screen)) tg.BackButton.hide();
      else tg.BackButton.show();
    } catch {
      /* Broken Telegram Desktop bridge: the in-page back button still works. */
    }
  }
}

/* ---------- Screens ---------- */
function home() {
  const cfg = state.settings;
  const open = state.tasks
    .filter((t) => t.state !== "done" || depOn(t))
    .sort((a, b) => (b.gated || 0) - (a.gated || 0));
  const potential = open.reduce((s, t) => s + t.reward, 0);
  return (
    '<section class="hello"><p class="eyebrow">Кабинет зрителя</p><h1>' +
    (me.first_name ? "Привет, " + esc(me.first_name) : "Привет!") +
    "</h1></section>" +
    '<button class="balance" data-go="history"><span class="balance-name">' +
    icon("coins") +
    "Доступно монет</span><strong>" +
    esc(fmt(state.balance[0])) +
    "</strong>" +
    coinArtwork +
    '<span class="ticket-foot"><span class="balance-history">' +
    icon("history") +
    "История баланса " +
    icon("chevron-right") +
    '</span><span class="reserve">В резерве · ' +
    esc(fmt(state.balance[1])) +
    "</span></span></button>" +
    (state.name
      ? ""
      : '<button class="kick-connect" data-cmd="connect">' +
        badge("link-2") +
        "<span><strong>Подключите Kick</strong><small>Монеты за чат, фоллоу и обмен баллов</small></span>" +
        icon("chevron-right", "row-arrow") +
        "</button>") +
    state.live.map((l) => liveCard(l)).join("") +
    (cfg.banner
      ? cfg.banner_link
        ? '<a class="banner" href="' +
          esc(cfg.banner_link) +
          '" target="_blank" rel="noopener">' +
          preview(cfg.banner) +
          "</a>"
        : '<div class="banner">' + preview(cfg.banner) + "</div>"
      : "") +
    '<div class="shortcuts">' +
    '<button class="tile" data-go="tasks"><span class="tile-symbol">' +
    icon("list-checks") +
    "</span>" +
    icon("arrow-up-right", "tile-arrow") +
    "<strong>Задания</strong><small>" +
    (open.length
      ? esc(open.length + " " + plural(open.length, ["доступно", "доступно", "доступно"]) + " · до " + fmt(potential))
      : "Все выполнены") +
    '</small></button><button class="tile" data-go="shop"><span class="tile-symbol">' +
    icon("shopping-bag") +
    "</span>" +
    icon("arrow-up-right", "tile-arrow") +
    "<strong>Магазин</strong><small>" +
    (state.products.length
      ? esc(state.products.length + " " + plural(state.products.length, ["награда", "награды", "наград"]))
      : "Скоро откроется") +
    "</small></button></div>" +
    (open.length
      ? heading("Начните отсюда", "Все", "tasks") + open.slice(0, 3).map(taskRow).join("")
      : "") +
    '<button class="friend-shortcut" data-go="friends">' +
    badge("user-plus") +
    "<span><strong>Друзья</strong><small>Зовите друзей — кейсы обоим</small></span>" +
    icon("chevron-right", "row-arrow") +
    "</button>"
  );
}
function tasks() {
  // Partner platforms ("projects") get their own block, apart from everyday tasks.
  const regular = state.tasks.filter((t) => !t.gated),
    projects = state.tasks.filter((t) => t.gated),
    open = regular.filter((t) => t.state !== "done"),
    done = regular.filter((t) => t.state === "done"),
    mine = state.cases.filter((c) => c.kind in kinds);
  return (
    head("Задания", "Выполняйте и получайте монеты") +
    state.live.filter((l) => l.chat).map((l) => liveCard(l, true)).join("") +
    (state.tasks.length
      ? (projects.length
          ? '<div class="projects">' + heading("Проекты") + projects.map(projectCard).join("") + "</div>"
          : "") +
        (open.length ? heading("Доступно") + open.map(taskRow).join("") : "") +
        (done.length ? heading("Выполнено") + done.map(taskRow).join("") : "")
      : blank("list-checks", "Заданий пока нет", "Hood скоро опубликует новые задания.")) +
    (mine.length ? group("Мои заявки · " + mine.length, cases(mine)) : "")
  );
}
function task() {
  const t = state.tasks.find((t) => t.id === current);
  if (!t) return null;
  const done = t.state === "done";
  const label = done
    ? "Открыть заявку"
    : t.kind === "telegram" || t.kind === "follow"
      ? "Проверить"
      : "Начать";
  return (
    head(t.title) +
    '<section class="hero k-' +
    esc(t.kind) +
    '">' +
    badge(kindIcon[t.kind] || "list-checks", "k-" + esc(t.kind) + " big") +
    "<div><small>" +
    esc(kinds[t.kind] || "") +
    " · " +
    (t.period === "daily" ? "каждый день, МСК" : "один раз") +
    '</small><p class="money">' +
    reward(t.reward, "big") +
    "</p></div>" +
    (t.state ? chip(t.state) : "") +
    "</section>" +
    '<section class="block"><h2 class="label">Что сделать</h2><p>' +
    esc(t.instruction) +
    "</p></section>" +
    (t.left != null
      ? '<p class="notice">Осталось мест: <b>' + fmt(t.left) + " из " + fmt(t.cap) + "</b>. Когда места кончатся, задание закроется.</p>"
      : "") +
    (t.kind === "follow"
      ? empty("Kick сообщает о фоллоу только в момент подписки. Уже подписаны? Отпишитесь от канала, подпишитесь снова и нажмите «Проверить».")
      : "") +
    (t.promo
      ? '<section class="promo"><div><small>Промокод</small><strong>' +
        esc(t.promo) +
        "</strong></div>" +
        btn("Скопировать", "copy", t.promo, "quiet small", "copy") +
        "</section>"
      : "") +
    (t.ask_id
      ? empty("Для проверки понадобятся скриншот и ID вашего аккаунта на площадке. Пароль не нужен. Проверяет Hood.")
      : "") +
    depositBlock(t) +
    '<div class="actions">' +
    (t.url && t.kind !== "partner"
      ? anchor(t.gated ? "Перейти на " + t.title : "Открыть ссылку", t.url)
      : "") +
    btn(label, "begin", t.id, done ? "quiet" : "primary") +
    "</div>"
  );
}
function shop() {
  // Opened money cases are prizes, not orders: they don't clutter "My orders".
  // Case prizes show only while a moderator still has to hand them out.
  const mine = state.cases.filter(
    (c) =>
      (c.kind in products && !["cashcase", "tgcase", "depcase", "daily"].includes(c.kind)) ||
      (LOOT.includes(c.kind) && !["done", "cancelled", "inventory"].includes(c.status)),
  );
  const tiles = (state.loot?.promocase?.length ? ["promocase"] : [])
    .concat(state.loot?.daily?.length ? ["daily"] : [])
    .concat(state.products);
  return (
    head("Магазин", "Обменивайте монеты на награды") +
    form("promo", '<label>Промокод<input type="text" name="code" maxlength="24" autocomplete="off" placeholder="Например, STREAM1"></label>', "Активировать", "quiet promo-form") +
    (tiles.length
      ? '<div class="shop-grid">' + tiles.map(productCard).join("") + "</div>"
      : blank("shopping-bag", "Витрина пуста", "Hood пока не добавил товары.")) +
    (mine.length ? heading("Мои заказы") + cases(mine) : "")
  );
}
// The Telegram case and the free daily case: hero, contents, open button.
function lootCase(k, price) {
  const odds = state.loot?.[k] || [],
    have = state.balance[0],
    left = k === "daily" ? state.daily_left : 0,
    can = k === "daily" ? !left : have >= price;
  return (
    head(products[k]) +
    '<section class="case-hero tint-' + k + '">' + caseBox("float", BOX[k]) +
    (k === "daily"
      ? '<p class="price big">Бесплатно</p><small>' + (left ? "Следующий через " + waitText(left) : "Раз в 24 часа · нужен подключённый Kick") + "</small>"
      : '<p class="price big">' + fmt(price) + coin + "</p><small>" +
        (k === "depcase" ? "Бонус от 20 до 100% к депозиту · приз попадает в инвентарь" : "Stars, Premium и подарки") + "</small>") +
    "</section>" +
    (k === "daily"
      ? ""
      : '<dl class="facts"><div><dt>Ваш баланс</dt><dd>' + fmt(have) + "</dd></div><div><dt>После открытия</dt><dd>" +
        (have >= price ? fmt(have - price) : "не хватает " + fmt(price - have)) + "</dd></div></dl>") +
    '<div class="actions">' +
    (can
      ? btn(k === "daily" ? "Открыть бесплатно" : "Открыть кейс за " + fmt(price), "loot", k, "primary", "package-open")
      : '<button class="primary" disabled>' + (k === "daily" ? "Через " + waitText(left) : "Не хватает монет") + "</button>") +
    "</div>" +
    caseContents(odds)
  );
}
// Opened only with a code from a partner channel: the code box sits right on the case.
function promoCase() {
  return (
    head(products.promocase) +
    '<section class="case-hero tint-promocase">' + caseBox("float", BOX.promocase) +
    '<p class="price big">По промокоду</p><small>Код дают в Telegram-каналах партнёров</small></section>' +
    form(
      "promo",
      '<label>Введите промокод<input type="text" name="code" maxlength="24" autocomplete="off" autocapitalize="characters" placeholder="Например, HOOD"></label>',
      "Открыть кейс",
      "primary promo-form",
    ) +
    caseContents(state.loot?.promocase || [])
  );
}
function product() {
  const k = current,
    cfg = state.settings,
    months = premMonths || PREMIUM_MONTHS.find((m) => cfg["tgprem" + m + "_price"]),
    price = k === "bonus" ? bonusPrice(cfg, bonusNominal) : k === "tgprem" ? cfg["tgprem" + months + "_price"] || 0 : productPrice(cfg, k),
    stars = k === "stars",
    have = state.balance[0];
  if (!products[k]) return null;
  if (k === "promocase") return promoCase();
  if (k === "tgcase" || k === "depcase" || k === "daily") return lootCase(k, price);
  const facts = stars
    ? [["Цена", fmt(price) + " Stars"], ["Получите", fmt(cfg.stars_coins) + " " + coinsWord(cfg.stars_coins)]]
    : [
        ["Цена", fmt(price) + " " + coinsWord(price)],
        ["Ваш баланс", fmt(have)],
        [k === "cashcase" ? "После открытия" : "После заказа", have >= price ? fmt(have - price) : "не хватает " + fmt(price - have)],
      ];
  if (k === "cashcase")
    return (
      head(products[k]) +
      '<section class="case-hero">' + caseBox("float") +
      '<p class="price big">' + fmt(price) + coin + "</p>" +
      '<small>до ' + usd(caseMax(cfg)) + " USDT за открытие</small></section>" +
      '<dl class="facts">' +
      facts.slice(1).map(([a, b]) => "<div><dt>" + esc(a) + "</dt><dd>" + esc(b) + "</dd></div>").join("") +
      "</dl>" +
      '<div class="actions">' + btn("Открыть кейс за " + fmt(price), "order", k, "primary", "package-open") + "</div>" +
      caseContents(state.cashcase_odds || [])
    );
  return (
    head(products[k]) +
    '<section class="hero p-' +
    k +
    '">' +
    (shopArt[k] ? '<img class="hero-pic" src="' + shopArt[k] + '" alt="">' : badge(productIcon[k], "p-" + k + " big")) +
    "<div><small>" + (k === "donate" ? "Минимум" : "Стоимость") + '</small><p class="price big">' +
    fmt(price) +
    (stars ? '<span class="star">★</span>' : coin) +
    "</p></div></section>" +
    '<dl class="facts">' +
    facts.map(([a, b]) => "<div><dt>" + esc(a) + "</dt><dd>" + esc(b) + "</dd></div>").join("") +
    "</dl>" +
    (k === "nft" ? empty("Подарок придёт на ваш аккаунт Telegram после ручной выдачи Hood.") : "") +
    (k === "usdt"
      ? empty("К получению " + cfg.usdt_cents / 100 + " USDT на ваш xRocket после одобрения Hood.")
      : "") +
    (k === "bonus"
      ? "<label>Номинал" +
        choice(
          "nominal",
          Object.fromEntries([1600, 3200, 4800].map((n) => [n, fmt(n) + " ₽ · " + fmt(bonusPrice(cfg, n)) + " монет"])),
          String(bonusNominal),
        ) +
        "</label>" +
        empty("Доля зрителя — 50% плюса после вычета номинала. Выплачиваем в USDT по курсу Rapira — мы свяжемся с вами в Telegram.")
      : "") +
    (k === "cashcase"
      ? caseContents(state.cashcase_odds || [])
      : "") +
    (k === "tgprem"
      ? "<label>Срок" +
        choice(
          "nominal",
          Object.fromEntries(PREMIUM_MONTHS.filter((m) => cfg["tgprem" + m + "_price"]).map((m) => [m, m + " мес. · " + fmt(cfg["tgprem" + m + "_price"]) + " монет"])),
          String(months),
        ) +
        "</label>" + empty("Premium подарим на ваш аккаунт Telegram после ручной выдачи.")
      : "") +
    (k === "prefix"
      ? '<label>Ваш префикс<input type="text" name="option" maxlength="16" autocomplete="off" placeholder="До 16 символов"></label>' +
        empty("Префикс поставят в чате Telegram после проверки модератором.")
      : "") +
    (k === "unban"
      ? "<label>Где разбанить" + choice("option", { kick: "Чат Kick", tg: "Чат Telegram" }, "kick") + "</label>" +
        empty("Модератор проверит бан и снимет его. Если бан за серьёзное нарушение, монеты вернутся.")
      : "") +
    (k === "donate"
      ? '<label>Сколько монет<input type="number" name="nominal" min="' + price + '" step="1" value="' + price + '" inputmode="numeric"></label>' +
        area("option", "Сообщение на стриме (до 150 символов)", "") +
        empty(cfg.donate_auto ? "Сообщение сразу появится на стриме." : "Модератор проверит сообщение, и оно появится на стриме. Если не одобрят — монеты вернутся.")
      : "") +
    (k === "vip" ? empty("Випку выдадут в чате Kick на ваш подключённый аккаунт.") : "") +
    (k === "bear" ? empty("Мишку с росписью подарим на ваш аккаунт Telegram.") : "") +
    (k === "secretnft" ? empty("Что внутри — сюрприз. NFT придёт на ваш аккаунт Telegram.") : "") +
    '<div class="actions">' +
    btn(
      stars ? "Купить за Stars" : k === "cashcase" ? "Открыть кейс за " + fmt(price) : k === "donate" ? "Отправить донат" : "Оформить заказ",
      "order",
      k,
      "primary",
      k === "cashcase" ? "package-open" : undefined,
    ) +
    "</div>"
  );
}
const goalCase = (cfg) => cfg.goal_case_max > 0 && cfg.goal_case_min > 0;
const goalOn = (cfg) => cfg.friend_goal > 0 && (cfg.friend_goal_bonus > 0 || goalCase(cfg));
function goalPrize(cfg) {
  const parts = [];
  if (cfg.friend_goal_bonus > 0) parts.push("+" + fmt(cfg.friend_goal_bonus) + " монет");
  if (goalCase(cfg)) parts.push("кейс на " + fmt(cfg.goal_case_min) + "–" + fmt(cfg.goal_case_max) + " монет");
  return parts.join(" и ");
}
function friends() {
  const cfg = state.settings,
    earned = state.peers.reduce((s, p) => s + p.earned, 0);
  const caseText =
    cfg.case_max > 0
      ? cfg.case_min === cfg.case_max
        ? "вы оба получаете по " + fmt(cfg.case_max) + " монет"
        : "вы оба получаете кейс на " + fmt(cfg.case_min) + "–" + fmt(cfg.case_max) + " монет"
      : "вы оба получаете бонус";
  return (
    head("Друзья", "Приглашайте друзей и получайте монеты") +
    '<section class="invite"><div class="invite-stats"><div><strong>' +
    fmt(state.peers.length) +
    "</strong><span>" +
    plural(state.peers.length, ["друг", "друга", "друзей"]) +
    "</span></div><div><strong>" +
    fmt(earned) +
    coin +
    "</strong><span>получено</span></div></div>" +
    '<ol class="steps"><li>Друг открывает бота по вашей ссылке</li><li>Подключает Kick — ' +
    esc(caseText) +
    "</li><li>Выполняет первое задание — " +
    (cfg.friend_bonus ? "вам +" + esc(fmt(cfg.friend_bonus)) + " монет" : "вам бонус") +
    "</li>" +
    (goalOn(cfg)
      ? "<li>Зарабатывает " + esc(fmt(cfg.friend_goal)) + " монет — вам " + esc(goalPrize(cfg)) + "</li>"
      : "") +
    '</ol><p class="invite-url">' +
    esc(state.invite) +
    '</p><div class="actions">' +
    btn("Поделиться", "share", state.invite, "primary", "share") +
    btn("Скопировать приглашение", "copy", state.invite, "quiet", "copy") +
    "</div></section>" +
    heading("Приглашённые") +
    (state.peers
      .map(
        (p) =>
          '<div class="row peer">' +
          badge("circle-user-round") +
          '<span class="row-text"><strong>Telegram ' +
          esc(p.tg) +
          '</strong><span class="steps-mini"><span class="' +
          (p.ever_linked ? "on" : "") +
          '">Kick</span><span class="' +
          (p.qualified ? "on" : "") +
          '">Задание</span>' +
          (goalOn(cfg)
            ? '<span class="' + (p.total >= cfg.friend_goal ? "on" : "") + '">' +
              fmt(Math.min(p.total, cfg.friend_goal)) + " / " + fmt(cfg.friend_goal) + "</span>"
            : "") +
          "</span></span>" +
          (p.earned ? reward(p.earned) : '<span class="muted">0</span>') +
          "</div>",
      )
      .join("") || blank("users-round", "Пока никого", "Отправьте ссылку другу — его прогресс появится здесь."))
  );
}
function profile() {
  const cfg = state.settings;
  const initial = esc((me.first_name || "Я").slice(0, 1).toUpperCase());
  return (
    head("Профиль") +
    '<section class="me">' +
    (me.photo_url
      ? '<img class="avatar" src="' + esc(me.photo_url) + '" alt="">'
      : '<span class="avatar">' + initial + "</span>") +
    "<div><strong>" +
    esc([me.first_name, me.last_name].filter(Boolean).join(" ") || "Зритель") +
    "</strong><small>" +
    (me.username ? "@" + esc(me.username) : "Telegram") +
    (state.role !== "viewer" ? " · " + roleName[state.role] : "") +
    "</small></div></section>" +
    heading("Аккаунты") +
    '<section class="account">' +
    badge("link-2", "kick") +
    '<span class="row-text"><strong>Kick</strong><small>' +
    (state.name ? esc(state.name) : "Не подключён") +
    "</small></span>" +
    (state.name ? btn("Отвязать Kick", "unlink", "", "quiet small") : btn("Подключить Kick", "connect", "", "primary small")) +
    "</section>" +
    heading("Ещё") +
    navRow("inventory", "gift", "Инвентарь", inventorySummary()) +
    navRow("achievements", "zap", "Достижения", achieveSummary()) +
    navRow("notifications", "bell", "Уведомления", "Что присылать в Telegram") +
    navRow("faq", "message", "Вопросы и ответы", "Монеты, эфиры, Kick, призы") +
    (cfg.contact ? heading("Связь") + anchor("По рекламе", cfg.contact) : "") +
    (state.admin
      ? heading("Управление") +
        '<button class="row" data-cmd="go" data-id="admin">' +
        badge("sliders") +
        '<span class="row-text"><strong>Админка</strong><small>' +
        (state.admin.prices_only ? "Цены магазина" : "Задания, каналы, заявки") +
        "</small></span>" +
        icon("chevron-right", "row-arrow") +
        "</button>"
      : "")
  );
}
/* ---------- Inventory: case prizes the viewer takes out when they like ---------- */
const lootCoins = (c) => (state.loot?.[c.kind === "promo" ? c.period : c.kind] || []).find((x) => x.label === c.detail)?.coins || 0;
const isPrize = (c) => LOOT.includes(c.kind) && !lootCoins(c);
function inventorySummary() {
  const n = state.cases.filter((c) => isPrize(c) && c.status === "inventory").length;
  return n ? n + " " + plural(n, ["приз ждёт", "приза ждут", "призов ждут"]) + " вывода" : "Призы из кейсов";
}
function inventory() {
  const items = state.cases.filter((c) => isPrize(c) && ["inventory", "waiting", "working"].includes(c.status)),
    done = state.cases.filter((c) => isPrize(c) && c.status === "done").slice(0, 20);
  const cell = (c) => {
    const odds = state.loot?.[c.kind === "promo" ? c.period : c.kind] || [],
      o = odds.find((x) => x.label === c.detail) || { label: c.detail, chance: 0, coins: 0 },
      r = rarity(o, odds.length ? odds : [o]);
    return (
      '<div class="inv-item r' + r + '">' +
      '<span class="loot-art">' + lootArt(o, r) + "</span>" +
      '<span class="row-text"><strong>' + esc(c.detail) + "</strong><small>" + esc(c.title) + " · " + esc(date(c.created)) + "</small></span>" +
      (c.status === "inventory" ? btn("Вывести", "use_item", c.id, "primary small") : btn(shortStat[c.status] || c.status, "card", c.id, "quiet small")) +
      "</div>"
    );
  };
  return (
    head("Инвентарь", "Призы из кейсов. Выведите, когда захотите — модератор свяжется и выдаст") +
    (items.length ? '<div class="inv-list">' + items.map(cell).join("") + "</div>" : blank("gift", "Пока пусто", "Здесь появятся призы, которые выпадут из кейсов.")) +
    (done.length ? heading("Выдано") + cases(done) : "")
  );
}
let twinsData = {};
const twinName = (p) => (p.username ? "@" + p.username : "ID " + p.tg);
function twinsScreen(data) {
  twinsData = data;
  const groups = data.groups || [];
  const tone = (pct) => (pct >= 80 ? "high" : pct >= 50 ? "mid" : "low");
  const person = (p) =>
    '<div class="twin-person' + (p.banned ? " is-banned" : "") + '">' +
    '<span class="row-text"><strong>' + esc(twinName(p)) + "</strong><small>ID " + esc(p.tg) +
    (p.kick ? " · Kick " + esc(p.kick) : " · без Kick") +
    " · баланс " + fmt(p.balance) + " · заработал " + fmt(p.earned) + "</small></span>" +
    (p.banned ? '<span class="chip s-rejected">бан</span>' + btn("Снять", "unban", p.tg, "quiet small") : btn("Забанить", "twin_ban", p.tg, "danger small")) +
    "</div>";
  const names = {};
  const card = (g) => {
    for (const p of g.people) names[p.tg] = twinName(p);
    return (
      '<section class="block twin-group">' +
      '<div class="twin-head"><span class="twin-pct ' + tone(g.pct) + '">' + g.pct + "%</span>" +
      "<span><strong>" + g.people.length + " " + plural(g.people.length, ["аккаунт", "аккаунта", "аккаунтов"]) + "</strong><small>вероятность, что это один человек</small></span></div>" +
      g.people.map(person).join("") +
      '<h3 class="label">Что совпадает</h3>' +
      g.pairs
        .map((p) => '<p class="match"><b>' + esc(names[p.a]) + " и " + esc(names[p.b]) + "</b> · " + p.pct + "% — " + esc(p.why.join(", ")) + "</p>")
        .join("") +
      btn("Это не твинки, скрыть", "twins_ok", g.key, "quiet small") +
      "</section>"
    );
  };
  return (
    head("Твинки", "Совпадения по телефону, сети, ID на площадке и кошельку. Решение за модератором") +
    (groups.length
      ? groups.map(card).join("")
      : blank("shield", "Совпадений нет", "Метки телефонов собираются, когда люди открывают приложение. Группы появятся здесь.")) +
    '<p class="hint">Один и тот же телефон — самый надёжный признак. Один IP или одинаковая модель телефона бывают у разных людей (мобильный интернет, общий Wi-Fi), поэтому дают небольшой процент.</p>'
  );
}
const navRow = (where, ico, title, sub) =>
  '<button class="row" data-cmd="go" data-id="' + where + '">' + badge(ico) +
  '<span class="row-text"><strong>' + esc(title) + "</strong><small>" + esc(sub) + "</small></span>" +
  icon("chevron-right", "row-arrow") + "</button>";
function achieveSummary() {
  const list = state.achievements || [];
  const ready = list.filter((a) => !a.claimed && a.have >= a.target).length;
  return ready ? "Можно забрать: " + ready : "Выполнено " + list.filter((a) => a.claimed).length + " из " + list.length;
}
function achievements() {
  return (
    head("Достижения", "Награда — монеты, забрать можно один раз") +
    (state.achievements || [])
      .map((a) => {
        const done = a.have >= a.target,
          pct = Math.min(100, Math.round((a.have / a.target) * 100));
        return (
          '<section class="achieve' + (a.claimed ? " claimed" : done ? " ready" : "") + '">' +
          '<div class="achieve-head"><strong>' + esc(a.title) + "</strong>" + reward(a.reward) + "</div>" +
          '<div class="achieve-bar"><i style="width:' + pct + '%"></i></div>' +
          '<div class="achieve-foot"><small>' + fmt(a.have) + " / " + fmt(a.target) + (a.unit ? " " + a.unit : "") + "</small>" +
          (a.claimed
            ? '<span class="chip ok">' + icon("check") + "Получено</span>"
            : done
              ? btn("Забрать", "claim", a.id, "primary small")
              : "") +
          "</div></section>"
        );
      })
      .join("") +
    empty("Часы на эфирах считаются по минутам, в которые вы писали в чат с подключённого Kick. Друг засчитывается после его первого задания.")
  );
}
function notifications() {
  const off = new Set(state.muted || []);
  return (
    head("Уведомления", "Приходят от бота в Telegram") +
    '<div class="setting-toggle locked">' + badge("radio") +
    '<span class="row-text"><strong>Начало эфира</strong><small>Приходит всегда — ради этого и нужен бот</small></span>' +
    icon("check", "row-arrow") + "</div>" +
    Object.entries(state.notice_types || {})
      .map(
        ([k, label]) =>
          '<button class="setting-toggle" role="switch" aria-checked="' + !off.has(k) + '" data-cmd="mute" data-id="' + k + '">' +
          badge("bell") + '<span class="row-text"><strong>' + esc(label) + "</strong></span><i aria-hidden=\"true\"></i></button>",
      )
      .join("")
  );
}
const FAQ = [
  ["Монеты", [
    ["Что такое монеты и на что их тратить?", "Монеты — валюта бота Hood. В магазине их меняют на Telegram Premium, NFT, бонуски на стриме, кейсы, донаты на стрим и другие призы."],
    ["Как заработать быстрее всего?", "Пишите в чат на эфирах — монеты идут за каждые 10 минут, в которые вы писали. Добавьте задания, ежедневный кейс, приглашения друзей и обмен баллов канала Kick."],
    ["Почему баланс не изменился после задания?", "Подписки проверяются сразу. Скриншоты смотрит модератор — монеты придут после проверки. Статус видно в задании и в истории монет."],
  ]],
  ["Эфиры", [
    ["Как считается время на эфире?", "По минутам, в которые вы писали в чат эфира с подключённого Kick. Просто смотреть недостаточно — Kick не сообщает, кто смотрит."],
    ["Почему за эфир не дали монет?", "Проверьте, что Kick подключён и вы писали именно с него, и что эфир шёл на канале Hood. Каждое начисление видно в истории монет."],
  ]],
  ["Kick", [
    ["Зачем привязывать Kick?", "Так бот видит ваши сообщения в чате, баллы канала и фоллоу. Без Kick не работают монеты за эфир, ежедневный кейс и промокоды."],
    ["Можно привязать два аккаунта?", "Нет: один Kick — один Telegram. Это защита от накрутки твинками."],
    ["Фоллоу не засчитался", "Kick сообщает о фоллоу только в момент подписки. Отпишитесь от канала, подпишитесь снова и нажмите «Проверить»."],
  ]],
  ["Кейсы и призы", [
    ["Как получить приз из кейса?", "Монеты зачисляются сразу. Остальные призы выдаёт модератор — на экране приза есть кнопка поддержки и номер заявки."],
    ["Когда снова открыть ежедневный кейс?", "Через 24 часа после прошлого открытия. Бот напомнит, если это уведомление включено."],
    ["Когда придёт бонус за друга?", "Когда друг впервые зайдёт по вашей ссылке и выполнит первое задание."],
  ]],
];
function faq() {
  return (
    head("Вопросы и ответы") +
    FAQ.map(([title, items]) => heading(title) + items.map(([q, a]) => group(q, "<p>" + esc(a) + "</p>")).join("")).join("") +
    ((state.support_contacts || []).length
      ? heading("Не нашли ответ?") + '<div class="support-links">' +
        state.support_contacts.map((u) => btn("Написать @" + u, "link", "https://t.me/" + u, "support-link", "send")).join("") + "</div>"
      : "")
  );
}
function history() {
  let last = "",
    list = "";
  for (const h of state.history) {
    const sum = h.amount || h.hold;
    const label = dayLabel(h.created);
    if (label !== last) {
      list += '<h3 class="day">' + esc(label) + "</h3>";
      last = label;
    }
    const inner =
      '<span class="tx-icon ' +
      (sum > 0 ? "in" : "out") +
      '">' +
      icon(sum > 0 ? "plus" : "minus") +
      '</span><span class="row-text"><strong>' +
      esc(h.reason) +
      "</strong><small>" +
      esc(h.status) +
      " · " +
      esc(time(h.created)) +
      '</small></span><span class="amount ' +
      (sum > 0 ? "in" : "") +
      '">' +
      (sum > 0 ? "+" : "") +
      esc(fmt(sum)) +
      "</span>";
    list += h.ref
      ? '<button class="row tx" data-cmd="card" data-id="' + esc(h.ref) + '">' + inner + "</button>"
      : '<div class="row tx">' + inner + "</div>";
  }
  return (
    head("История монет") +
    '<section class="wallet-summary"><div><span>Доступно</span><strong>' +
    esc(fmt(state.balance[0])) +
    "</strong></div><div><span>В резерве</span><strong>" +
    esc(fmt(state.balance[1])) +
    "</strong></div></section>" +
    (list || blank("history", "Операций пока нет", "Выполните задание — первые монеты появятся здесь."))
  );
}
// Where a winner tracks a prize a moderator still has to hand out.
const supportBlock = (c) =>
  (state.support_contacts || []).length
    ? '<section class="support-box"><p>Чтобы отследить приз, напишите в поддержку и пришлите номер <b>' + esc(c.id) + "</b></p>" +
      '<div class="support-links">' + btn("Скопировать номер", "copy", c.id, "quiet small", "copy") +
      state.support_contacts.map((u) => btn("@" + u, "link", "https://t.me/" + u, "support-link", "send")).join("") +
      "</div></section>"
    : "";
// An item case result: the prize picture and what happens next.
function itemWin(c) {
  const odds = state.loot?.[c.kind === "promo" ? c.period : c.kind] || [];
  const o = odds.find((x) => x.label === c.detail) || { label: c.detail, chance: 0, coins: 0 };
  const r = rarity(o, odds.length ? odds : [o]);
  return (
    '<section class="win r' + r + '">' +
    '<span class="win-rays" aria-hidden="true"></span>' +
    '<span class="loot-art big">' + lootArt(o, r) + "</span>" +
    "<small>" + esc(RARITY[r]) + " · вы выиграли</small>" +
    (o.coins
      ? '<p class="win-sum"><b>' + fmt(o.coins) + "</b> <span>" + coinsWord(o.coins) + "</span></p><p class=\"win-note\">Уже на балансе</p>"
      : '<p class="win-sum item">' + esc(c.detail) + '</p><p class="win-note">' +
        (c.status === "done"
          ? "Выдано"
          : c.status === "inventory"
            ? "Приз лежит в инвентаре — выведите его, когда захотите"
            : c.status === "cancelled"
              ? "Отменено"
              : "Модератор свяжется с вами в Telegram и выдаст приз") + "</p>") +
    "</section>"
  );
}
function card(c) {
  // Moderators (Hood and admins) check claims and orders; content stays with Hood.
  const hood = ["hood", "admin"].includes(state.role),
    tech = state.role === "tech" || !!state.support;
  const mine = state.cases.some((x) => x.id === c.id);
  // The viewer sees an opened money case as a prize, not as a claim.
  // Right after the roll moderators see the prize too; from the admin queue they get the claim.
  if (c.kind === "cashcase" && mine && (!hood || justOpened === c.id) && /^(\d*|bonus\d+)$/.test(c.detail))
    return (
      head("Денежный кейс") +
      winBlock(c) +
      (dropBonus(c.detail) || c.status !== "done" ? supportBlock(c) : "") +
      '<div class="actions stack">' +
      btn("Открыть ещё", "product", "cashcase", "primary", "package-open") +
      '<button class="quiet" data-go="shop">В магазин</button>' +
      "</div>"
    );
  if (LOOT.includes(c.kind) && mine && (!hood || justOpened === c.id)) {
    const stored = c.status === "inventory",
      paid = PAID_LOOT.includes(c.kind);
    return head(c.title) + itemWin(c) +
      (!lootCoins(c) && ["waiting", "working"].includes(c.status) ? supportBlock(c) : "") +
      '<div class="actions stack">' +
      (stored ? btn("Вывести приз", "use_item", c.id, "primary", "gift") + '<button class="quiet" data-go="inventory">Инвентарь</button>' : "") +
      (paid ? btn("Открыть ещё", "product", c.kind, stored ? "quiet" : "primary", "package-open") : "") +
      '<button class="' + (paid || stored ? "quiet" : "primary") + '" data-go="shop">В магазин</button></div>';
  }
  const facts = [
    ["Номер", c.id],
    ["Создана", date(c.created)],
  ];
  if (LOOT.includes(c.kind)) facts.push(["Выигрыш", c.detail]);
  if (c.kind === "donate") facts.push(["Сообщение", c.detail]);
  if (MANUAL.includes(c.kind) && c.kind !== "nft" && c.detail) facts.push(["Детали", c.kind === "unban" ? { kick: "Kick", tg: "Telegram" }[c.detail] || c.detail : c.kind === "tgprem" ? c.detail + " мес." : c.detail]);
  if (c.kind === "bonus") facts.push(["Номинал", c.detail + " ₽"]);
  if (c.kind === "usdt") facts.push(["К получению", (Number(c.detail) / 100).toFixed(2) + " USDT"]);
  if (c.kind === "stars") facts.push(["Пакет", c.price + " Stars · " + c.detail + " монет"]);
  if (c.kind in products && c.kind !== "stars") facts.push(["Стоимость", fmt(c.price) + " монет"]);
  if (c.kind in kinds) facts.push(["Награда", "+" + fmt(c.price) + " монет"]);
  if (c.account) facts.push(["ID аккаунта", c.account]);
  if (c.kind === "deposit") {
    facts.push([c.status === "done" ? "Засчитано" : "Сумма депозита", fmt(c.detail) + " ₽"]);
    const dt = depTask(c.task);
    if (c.status === "review" && dt && depOn(dt))
      facts.push(["По уровню от " + fmt(depTier(+c.detail) || 0) + " ₽", "+" + fmt(depCoins(dt, +c.detail)) + " монет"]);
    if (c.status === "done") facts.push(["Начислено", "+" + fmt(c.price) + " монет"]);
  }
  if (c.kind in products) facts.push(["Получатель", "Telegram " + c.tg]);
  if (c.kind === "cashcase" && /^\d+$/.test(c.detail)) facts.push(["Выигрыш", usd(c.detail) + " USDT"]);
  if (c.kind === "cashcase" && /^bonus\d+$/.test(c.detail)) facts.push(["Выигрыш", "Бонуска " + fmt(dropBonus(c.detail)) + " ₽"]);
  if (c.owner_name) facts.push(["Пользователь", c.owner_name]);
  const actions =
    (c.kind === "usdt" && mine && c.status === "waiting" ? btn("Отменить заказ", "cancel", "", "quiet") : "") +
    (c.kind === "usdt" && hood && c.status === "waiting"
      ? btn("Одобрить выплату", "work", "", "primary") +
        group("Отклонить", form("fail", field("reason", "Причина"), "Отклонить и вернуть резерв", "danger"))
      : "") +
    (["bonus", "cashcase", "donate", ...MANUAL, ...LOOT].includes(c.kind)
      ? (mine && c.status === "inventory" ? btn("Вывести приз", "use_item", c.id, "primary", "gift") : "") +
        (mine && c.status === "waiting" && !["cashcase", ...LOOT].includes(c.kind) ? btn("Отменить заказ", "cancel", "", "quiet") : "") +
        (hood && c.status === "waiting" ? btn("Взять в работу", "work", "", "primary") : "") +
        (hood && c.status === "working"
          ? (c.kind === "bonus"
              ? form(
                  "deliver",
                  field("result", "Итог бонуски на площадке, ₽", "", "number") +
                    field("rate", "Курс USDT, ₽ (Rapira)", state.settings.usdt_rub || "", "text") +
                    '<p class="dep-preview payout" data-nominal="' + esc(c.detail) + '"></p>',
                  "Подтвердить выдачу",
                  "primary",
                )
              : btn("Подтвердить выдачу", "deliver", "", "primary")) +
            group("Отменить", form("fail", field("reason", "Причина"), "Отменить и вернуть резерв", "danger"))
          : "")
      : "") +
    (c.kind === "screen" && mine && ["started", "rejected"].includes(c.status)
      ? form(
          "submit",
          (c.ask_id
            ? '<label>ID аккаунта на площадке<input type="text" name="account" maxlength="64" autocomplete="off" inputmode="text" placeholder="Например, 1234567" value="' +
              esc(c.account) +
              '"></label><p class="hint">Только ID из профиля. Пароль и коды не присылайте.</p>'
            : "") + upload("image"),
          c.ask_id ? "Отправить на проверку" : "Отправить скриншот",
          "primary",
        )
      : "") +
    (c.kind === "deposit" && hood && c.status === "review"
      ? form(
          "review_deposit",
          field("amount", "Засчитать сумму, ₽ (по скриншоту)", c.detail, "number") +
            '<p class="dep-preview" data-task="' + esc(c.task) + '"></p>',
          "Засчитать депозит",
          "primary",
        ) +
        group("Отклонить", form("reject_deposit", field("reason", "Причина"), "Отклонить депозит", "danger"))
      : "") +
    (c.kind === "screen" && hood && c.status === "review"
      ? btn("Принять", "approve", "", "primary") +
        form("reject", field("reason", "Причина или что нужно переснять"), "Запросить новый скриншот", "quiet")
      : "");
  const staffSide = (m) => m.sender !== c.tg;
  const iAmStaff = !mine;
  return (
    head(c.title) +
    '<section class="hero">' +
    badge(caseIcon(c.kind), "k-" + esc(c.kind) + " p-" + esc(c.kind) + " big") +
    "<div><small>" +
    esc(kinds[c.kind] || (c.kind === "deposit" ? "Депозит на проекте" : c.kind === "cashcase" ? "Открытый кейс" : c.kind in products ? "Заказ в магазине" : "Заявка")) +
    "</small><p>" +
    chip(c.status, true) +
    "</p></div></section>" +
    (c.kind === "cashcase" && /^(\d+|bonus\d+)$/.test(c.detail) ? winBlock(c) : "") +
    (c.reason ? '<p class="notice reason">' + esc(c.reason) + "</p>" : "") +
    (mine && !hood && (c.kind in products || LOOT.includes(c.kind)) && ["waiting", "working"].includes(c.status) ? supportBlock(c) : "") +
    '<dl class="facts">' +
    facts.map(([a, b]) => "<div><dt>" + esc(a) + "</dt><dd>" + esc(b) + "</dd></div>").join("") +
    "</dl>" +
    btn("Скопировать номер", "copy", c.id, "quiet small", "copy") +
    preview(c.proof) +
    (actions ? '<div class="actions stack">' + actions + "</div>" : "") +
    (hood && c.matches
      ? '<section class="block twinks"><h2 class="label">Проверка на твинки · Telegram ' + esc(c.tg) + "</h2>" +
        (c.owner_banned ? '<p class="notice reason">Заблокирован: ' + esc(c.owner_banned) + "</p>" : "") +
        (c.matches.length
          ? c.matches
              .map((m) => '<p class="match"><b>Telegram ' + esc(m.tg) + "</b> — " + esc(m.why) + (m.banned ? ' <span class="chip s-rejected">бан</span>' : "") + "</p>")
              .join("")
          : '<p class="hint">Совпадений по ID аккаунта, адресу и приглашению нет.</p>') +
        (c.owner_banned
          ? btn("Снять бан", "unban", c.tg, "quiet small")
          : group("Забанить этого пользователя", form("ban_owner", field("reason", "Причина, например: твинк аккаунта 123"), "Забанить и закрыть его заявки", "danger"))) +
        "</section>"
      : "") +
    '<div class="section-head"><h2>Поддержка</h2>' +
    (c.ticket === null
      ? ""
      : '<span class="chip ' + (c.ticket ? "s-cancelled" : "s-working") + '">' +
        (c.ticket ? "Обращение закрыто" : "Обращение открыто") +
        "</span>") +
    "</div>" +
    (c.messages.length
      ? '<div class="chat">' +
        c.messages
          .map(
            (m) =>
              '<article class="bubble' +
              (staffSide(m) === iAmStaff ? " mine" : "") +
              '"><small>' +
              (m.sender === c.tg ? "Зритель" : "Поддержка") +
              " · " +
              esc(date(m.created)) +
              "</small>" +
              (m.body ? "<p>" + esc(m.body) + "</p>" : "") +
              (m.image ? btn("Посмотреть скриншот", "message_image", m.image, "quiet small", "image") : "") +
              "</article>",
          )
          .join("") +
        "</div>"
      : "") +
    (mine || tech
      ? group(
          "Сообщить о проблеме",
          form(
            "message",
            '<label>Сообщение<textarea name="body" placeholder="Опишите, что случилось"></textarea></label>' +
              upload("image"),
            "Отправить",
            "primary",
          ) + btn("Написать через бота", "bot_reply", "", "quiet", "message"),
        )
      : "") +
    (tech && c.ticket === false ? btn("Закрыть обращение", "close", "", "quiet") : "")
  );
}
function taskForm(t = {}) {
  return (
    form(
      "save_task",
      '<input type="hidden" name="id" value="' +
        esc(t.id) +
        '">' +
        field("title", "Название", t.title) +
        field("instruction", "Инструкция", t.instruction) +
        field("url", "Ссылка HTTPS", t.url) +
        field("promo", "Промокод для проекта, если есть", t.promo) +
        group(
          "Монеты за депозит по уровням (для проектов)",
          '<p class="hint">0 везде — депозиты выключены. Депозит получает монеты самого большого уровня, до которого дотянулся.</p>' +
            DEP_TIERS.map((x) => field("dep_" + x, "Депозит от " + fmt(x) + " ₽", (t.dep_tiers || {})[x] || 0, "number")).join(""),
        ) +
        "<label>Тип" +
        choice("kind", kinds, t.kind) +
        "</label>" +
        field("target", "@канал Telegram или числовой ID Kick", t.target) +
        field("reward", "Награда в монетах", t.reward, "number") +
        field("cap", "Лимит выполнений (0 — без лимита)", t.cap ?? 0, "number") +
        "<label>Период" +
        choice("period", { once: "Разовое", daily: "Ежедневное · МСК" }, t.period) +
        "</label>" +
        check("enabled", "Опубликовано", t.enabled) +
        check("gated", "Регистрация на площадке", t.gated) +
        check("ask_id", "Запросить ID аккаунта (только для скриншота)", t.ask_id),
      "Сохранить",
      "primary",
    ) +
    (t.kind === "partner" ? btn("Скопировать ID задания", "copy", t.id, "quiet small", "copy") : "") +
    (t.id ? btn("Удалить задание", "delete_task", t.id, "danger small") : "")
  );
}
function channelForm(c = {}) {
  return form(
    "channel",
    field("id", "ID владельца Kick", c.id, "number") +
      field("slug", "Имя канала Kick", c.slug) +
      field("reward_id", "ID награды Kick", c.reward_id) +
      field("chat", "Монет за чат", c.chat, "number") +
      field("exchange", "Монет за обмен", c.exchange, "number") +
      check("enabled", "Включён", c.enabled),
    "Сохранить",
    "primary",
  );
}
const gwStatus = { new: "Публикуется", posting: "Публикуется", live: "Идёт", drawing: "Подводим итоги", done: "Завершён", cancelling: "Отменяется", cancelled: "Отменён", error: "Ошибка публикации" };
function donationsBlock(a, hood) {
  const link = a.overlay_key ? location.origin + "/overlay.html?k=" + a.overlay_key : "";
  return group(
    "Донаты на стрим" + (a.donations.length ? " · ждут " + a.donations.length : ""),
    (hood
      ? link
        ? empty("Ссылка для OBS: Источник → Браузер → вставьте ссылку, ширина 1920, высота 1080. Никому её не показывайте.") +
          '<p class="hint" style="word-break:break-all">' + esc(link) + "</p>" +
          '<div class="actions">' + btn("Скопировать ссылку", "copy", link, "quiet small", "copy") +
          btn("Новая ссылка", "overlay_new", "", "quiet small") + "</div>"
        : '<div class="actions">' + btn("Создать ссылку для OBS", "overlay_new", "", "primary") + "</div>"
      : "") +
      '<div class="actions">' + btn("Тестовый донат на стрим", "donate_test", "", "quiet small") + "</div>" +
      a.donations
        .map(
          (d) =>
            '<div class="row giveaway"><span class="row-text"><strong>' + esc(d.username ? "@" + d.username : "ID " + d.tg) + " · " + fmt(d.price) + " монет</strong>" +
            "<small>" + esc(d.detail) + "</small></span>" +
            '<span class="gw-actions">' + btn("Показать", "donate_ok", d.id, "primary small") +
            '<button class="quiet small" data-go="card" data-id="' + esc(d.id) + '">Отклонить…</button></span></div>',
        )
        .join(""),
    a.donations.length > 0,
  );
}
function grantBlock(list) {
  return group(
    "Начислить монеты",
    form(
      "grant",
      field("who", "Кому: @юзернейм в Telegram или ID") +
        field("amount", "Сколько монет", 2000, "number") +
        field("reason", "За что", "Баллы канала Kick"),
      "Начислить",
      "primary",
    ) +
      (list.length ? heading("Последние начисления") : "") +
      list
        .map(
          (g) =>
            '<div class="row"><span class="row-text"><strong>' + esc(g.username ? "@" + g.username : "ID " + g.tg) + " · +" + fmt(g.amount) + "</strong><small>" +
            esc(g.reason + " · " + date(g.created)) + "</small></span></div>",
        )
        .join(""),
  );
}
// Many codes across many channels: each code carries a channel label; stats roll up per label.
let lastCodes = [];
function promosBlock(list) {
  const groups = {};
  for (const p of list) {
    const k = p.note || "Без метки";
    (groups[k] = groups[k] || []).push(p);
  }
  const used = list.reduce((n, p) => n + p.used, 0),
    total = list.reduce((n, p) => n + p.uses, 0);
  const row = (p) =>
    '<div class="row"><span class="row-text"><strong>' + esc(p.code) + "</strong><small>" +
    esc((p.kind === "coins" ? fmt(p.amount) + " " + coinsWord(p.amount) : products[p.kind] || "Ежедневный кейс") + " · " + p.used + " из " + p.uses) +
    "</small></span>" + btn("Копия", "copy", p.code, "quiet small", "copy") + btn("Удалить", "promo_delete", p.code, "quiet small") + "</div>";
  return group(
    "Промокоды на кейс · " + list.length + " · активировали " + fmt(used) + " из " + fmt(total),
    (lastCodes.length > 1
      ? '<div class="promo-made"><strong>Готово: ' + lastCodes.length + " кодов</strong><p>" + esc(lastCodes.join(" ")) + "</p>" +
        btn("Скопировать все", "copy", lastCodes.join("\n"), "primary small", "copy") + "</div>"
      : "") +
      group(
        "Новые промокоды",
        form(
          "promo_create",
          field("note", "Канал или где размещён (для статистики)") +
            "<label>Какой кейс открывает" + choice("kind", { promocase: "Промо-кейс (только по коду)", coins: "Просто монеты, без кейса", daily: "Ежедневный (монеты)", tgcase: "Кейс Телеграма", depcase: "Кейс к депозиту" }, "promocase") + "</label>" +
            field("amount", "Сколько монет — только для «Просто монеты»", 0, "number") +
            field("uses", "Активаций: сколько человек смогут ввести код (без ограничения)", 100, "number") +
            field("count", "Сколько разных кодов создать — обычно 1 (до 1000)", 1, "number") +
            field("code", "Код (для пачки — начало кода, пусто — придумаем сами)"),
          "Создать",
          "primary",
        ),
        true,
      ) +
      Object.entries(groups)
        .map(([note, codes]) =>
          group(
            note + " · " + codes.length + " " + plural(codes.length, ["код", "кода", "кодов"]) + " · " +
              fmt(codes.reduce((n, p) => n + p.used, 0)) + " из " + fmt(codes.reduce((n, p) => n + p.uses, 0)),
            btn("Скопировать коды", "copy", codes.map((p) => p.code).join("\n"), "quiet small", "copy") + codes.map(row).join(""),
          ),
        )
        .join(""),
  );
}
function giveawaysBlock(list, hood) {
  const rows = list
    .map((g) => {
      const info = [
        gwStatus[g.status] || g.status,
        fmt(g.entries) + " " + plural(g.entries, ["участник", "участника", "участников"]),
        g.status === "live" ? "итоги " + date(g.ends) : "",
      ].filter(Boolean).join(" · ");
      const extra =
        g.status === "error" ? '<p class="hint">Бот не смог опубликовать пост: ' + esc(g.result) + ". Сделайте бота админом канала " + esc(g.channel) + ".</p>" :
        g.status === "done" ? '<p class="hint">Победители: ' + esc((g.winner_names || []).join(", ") || "нет") + "</p>" : "";
      return (
        '<div class="row giveaway"><span class="row-text"><strong>' + esc(g.title) + "</strong><small>" + esc(info) + "</small>" +
        "<small>Приз: " + esc([g.prize, g.coins ? fmt(g.coins) + " монет" : ""].filter(Boolean).join(" + ")) + " · " + esc(g.winners) + " " + plural(g.winners, ["победитель", "победителя", "победителей"]) + " · " + esc(g.channel) + "</small>" +
        extra + "</span>" +
        (hood && ["new", "live"].includes(g.status)
          ? '<span class="gw-actions">' +
            (g.status === "live" ? btn("Итоги сейчас", "gw_finish", g.id, "quiet small") : "") +
            btn("Отменить", "gw_cancel", g.id, "quiet small") +
            "</span>"
          : "") +
        "</div>"
      );
    })
    .join("");
  return group(
    "Розыгрыши · " + list.length,
    (hood
      ? group(
          "Новый розыгрыш",
          form(
            "giveaway_create",
            field("title", "Название, например: Розыгрыш 50 USDT") +
              field("prize", "Приз, например: 50 USDT") +
              field("coins", "Монеты каждому победителю (0 — без монет)", 0, "number") +
              field("winners", "Сколько победителей", 1, "number") +
              field("minutes", "Сколько минут идёт (60 = час, 1440 = сутки)", 60, "number") +
              field("channel", "Канал или группа: @имя или ID (бот должен быть там админом)", "@hoodhqm") +
              check("need_kick", "Только с подключённым Kick", false) +
              '<p class="hint">Бот опубликует пост с кнопкой «Участвовать» в течение минуты. Участвовать могут только подписчики канала, бот должен быть админом канала. Победителей бот выберет сам в назначенное время.</p>',
            "Запустить и отправить в канал",
            "primary",
          ),
          true,
        )
      : "") + (rows || '<p class="hint">Розыгрышей пока не было.</p>'),
  );
}
function admin() {
  if (!state.admin) return head("Нет доступа");
  if (state.admin.prices_only)
    return (
      head("Админка", "Цены магазина") +
      group(
        "Цены",
        form(
          "settings",
          Object.entries(numbers)
            .filter(([k]) => k.endsWith("_price"))
            .map(([k, v]) => field(k, v, state.settings[k] ?? 0, "number"))
            .join(""),
          "Сохранить",
          "primary",
        ),
      )
    );
  const a = state.admin,
    cfg = state.settings,
    hood = state.role === "hood",
    mod = ["hood", "admin"].includes(state.role);
  const counts = {};
  for (const c of a.cases) counts[c.status] = (counts[c.status] || 0) + 1;
  return (
    head("Админка", { hood: "Hood · полный доступ", admin: state.support ? "Модератор и техадмин" : "Модератор · проверки и баны", tech: "Техадмин · поддержка" }[state.role]) +
    (state.staff ? pauseBlock() : "") +
    '<div class="stats">' +
    [
      ["Ждут", (counts.waiting || 0) + (counts.review || 0)],
      ["В работе", counts.working || 0],
      ["Всего", a.cases.length],
    ]
      .map(([k, v]) => "<div><strong>" + fmt(v) + "</strong><span>" + k + "</span></div>")
      .join("") +
    "</div>" +
    group(
      "Контент и курсы",
      hood
        ? form(
            "settings",
            Object.entries(numbers)
              .map(([k, v]) => field(k, v, cfg[k] ?? 0, "number"))
              .join("") +
              area("tgcase_items", "Кейс Телеграма: призы, строка «Название | шанс». «500 монет» начисляется сам, остальное выдаёт модератор", cfg.tgcase_items ?? defaultItems.tgcase) +
              area("depcase_items", "Кейс к депозиту: призы, строка «+50% к депозиту | шанс». Приз попадает в инвентарь, выдаёт модератор", cfg.depcase_items ?? defaultItems.depcase) +
              area("promocase_items", "Промо-кейс (открывается только по промокоду): призы, строка «Название | шанс»", cfg.promocase_items ?? defaultItems.promocase) +
              area("daily_items", "Ежедневный кейс: призы, строка «Название | шанс»", cfg.daily_items ?? defaultItems.daily) +
              field("cashcase_prizes", "Денежный кейс: выигрыши в USDT через пробел (пусто — от минимального до максимального)", cfg.cashcase_prizes || "") +
              field("contact", "Контакт по рекламе · HTTPS", cfg.contact) +
              field("banner_link", "Ссылка баннера", cfg.banner_link) +
              '<div id="banner-preview">' +
              preview(cfg.banner) +
              "</div>" +
              upload("banner") +
              check("remove", "Снять баннер", false),
            "Сохранить",
            "primary",
          )
        : Object.entries(numbers)
            .map(([k, v]) => empty(v + " · " + (cfg[k] ?? 0)))
            .join("") +
            preview(cfg.banner) +
            empty(cfg.contact || ""),
    ) +
    group(
      "Задания · " + a.tasks.length,
      a.tasks
        .map((t) => group(t.title, hood ? taskForm(t) : empty(t.instruction + " · " + t.reward)))
        .join("") + (hood ? group("Новое задание", taskForm()) : ""),
    ) +
    group(
      "Каналы Kick · " + a.channels.length,
      empty(
        a.exchange_verified
          ? "Получение и повтор обмена проверены на живом канале."
          : "Обмен баллов пока не проверен на живом канале.",
      ) +
        a.channels
          .map((c) => group(c.slug, hood ? channelForm(c) : empty(c.chat + " за чат · " + c.exchange + " за обмен")))
          .join("") +
        (hood ? group("Добавить канал", channelForm()) : ""),
    ) +
    giveawaysBlock(a.giveaways || [], hood) +
    (hood ? group("Новость всем", form("news", area("text", "Текст новости — придёт всем в бота, кто не выключил «Новости»", ""), "Отправить всем", "primary")) : "") +
    (mod ? navRow("twins", "shield", "Твинки", "Аккаунты с одного телефона, сети или кошелька") : "") +
    (mod ? grantBlock(a.grants || []) : "") +
    (mod ? promosBlock(a.promos || []) : "") +
    (mod ? donationsBlock(a, hood) : "") +
    (mod
      ? group(
          "Баны · " + a.bans.length,
          form(
            "ban",
            field("tg", "Telegram ID", "", "number") + field("reason", "Причина, например: твинк аккаунта 123"),
            "Забанить",
            "danger",
          ) +
            (a.bans
              .map(
                (b) =>
                  '<div class="row ban"><span class="row-text"><strong>Telegram ' + esc(b.tg) + "</strong><small>" + esc(b.banned) + "</small></span>" +
                  btn("Снять", "unban", b.tg, "quiet small") + "</div>",
              )
              .join("") || '<p class="hint">Заблокированных нет.</p>'),
        )
      : "") +
    heading("Заявки") +
    '<label class="search">' +
    icon("list-checks") +
    '<input type="search" name="search" placeholder="Номер, статус или Telegram ID" aria-label="Поиск по номеру, статусу или Telegram ID"></label>' +
    '<div id="queue">' +
    queue(a.cases, "") +
    "</div>" +
    group(
      "История действий",
      a.audit
        .map((v) => empty(date(v.created) + " · " + v.actor + " · " + v.action + " " + v.ref))
        .join(""),
    ) +
    group("Ошибки доставки · " + a.errors.length, a.errors.map((v) => empty(v.key + " · " + v.error)).join(""))
  );
}
const queue = (items, s) =>
  cases(
    items.filter((c) =>
      [c.id, c.tg, c.title, stat[c.status]].join(" ").toLowerCase().includes(s.toLowerCase()),
    ),
  ) || empty("Ничего не найдено.");

async function render() {
  const shown = screen + ":" + (current ?? "");
  if (shown !== lastShown) {
    lastShown = shown;
    view.style.animation = "none";
    view.offsetHeight;
    view.style.animation = "";
  }
  chrome();
  let html;
  switch (screen) {
    case "home": html = home(); break;
    case "tasks": html = tasks(); break;
    case "task": html = task(); if (html === null) return go("tasks"); break;
    case "shop": html = shop(); break;
    case "product": html = product(); if (html === null) return go("shop"); break;
    case "friends": html = friends(); break;
    case "profile": html = profile(); break;
    case "inventory": html = inventory(); break;
    case "history": html = history(); break;
    case "achievements": html = achievements(); break;
    case "notifications": html = notifications(); break;
    case "faq": html = faq(); break;
    case "card": html = card(await act("card", { id: current })); break;
    case "admin": html = admin(); break;
    case "twins": html = twinsScreen(await act("twins")); break;
    default: html = home();
  }
  const banned = !!(state.banned && !state.admin),
    stopped = !!(state.paused && !state.staff);
  document.body.classList.toggle("locked", banned || stopped);
  view.innerHTML = banned ? bannedScreen() : stopped ? pausedScreen() : (state.paused && state.staff ? pausedBar() : "") + html;
}
// A banned viewer sees only this: the reason and a way to the support.
function bannedScreen() {
  const id = tg?.initDataUnsafe?.user?.id || "";
  return (
    '<section class="ban-screen">' +
    '<span class="ban-icon">' + icon("x") + "</span>" +
    "<h1>Вы заблокированы</h1>" +
    '<div class="ban-reason"><small>Причина</small><p>' + esc(state.banned) + "</p></div>" +
    "<p class=\"ban-note\">Монеты, задания и магазин недоступны. Если считаете, что это ошибка, напишите в поддержку и пришлите свой ID.</p>" +
    (id ? '<div class="ban-id"><span>Ваш ID <b>' + esc(id) + "</b></span>" + btn("Скопировать", "copy", String(id), "quiet small", "copy") + "</div>" : "") +
    '<div class="ban-links">' +
    (state.support_contacts || []).map((u) => btn("Написать @" + u, "link", "https://t.me/" + u, "primary", "send")).join("") +
    "</div></section>"
  );
}

// Emergency stop: viewers wait behind this screen; staff keep working and see a bar.
function pausedScreen() {
  return (
    '<section class="ban-screen paused">' +
    '<span class="ban-icon">' + icon("clock") + "</span>" +
    "<h1>Технические работы</h1>" +
    '<div class="ban-reason"><small>Что происходит</small><p>' + esc(state.paused) + "</p></div>" +
    '<p class="ban-note">Ваши монеты и призы в сохранности. Скоро вернёмся — загляните чуть позже.</p>' +
    '<div class="ban-links">' +
    (state.support_contacts || []).map((u) => btn("Поддержка @" + u, "link", "https://t.me/" + u, "quiet", "send")).join("") +
    "</div></section>"
  );
}
const pausedBar = () =>
  '<div class="paused-bar"><span>' + icon("clock") + "Бот остановлен для зрителей: " + esc(state.paused) + "</span>" +
  btn("Запустить", "resume", "", "primary small", "play") + "</div>";
function pauseBlock() {
  return state.paused
    ? ""
    : group(
        "Аварийная остановка бота",
        '<p class="hint">Если что-то пошло не так: зрители увидят экран техработ, монеты за чат и фоллоу, выплаты USDT и покупки остановятся. ' +
          "Hood, админы и техадмин продолжат видеть всё как обычно. В боте то же самое: /off причина и /on.</p>" +
          form("pause_on", field("reason", "Причина для зрителей", "Технические работы"), "Остановить бот", "danger"),
      );
}

/* ---------- Actions ---------- */
async function picture(file) {
  if (!file?.size) return "";
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1150 / Math.max(bitmap.width, bitmap.height)),
    canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.78);
}
function confirmed(text) {
  if (tg?.showConfirm && tg.isVersionAtLeast?.("6.2"))
    // With a broken bridge Telegram never answers, so ask in the page instead.
    if (window.tgBroken) return Promise.resolve(confirm(text));
    return new Promise((ok) => tg.showConfirm(text, ok));
  return Promise.resolve(window.confirm(text));
}
function back() {
  return go(
    {
      card: cardFrom === "inventory" ? "inventory" : state.admin ? "admin" : "history",
      task: "tasks",
      product: "shop",
      admin: "profile",
      twins: "admin",
      inventory: "profile",
    }[screen] || "home",
  );
}
async function command(cmd, id) {
  if (["card", "task", "product"].includes(cmd)) return go(cmd, id);
  if (cmd === "message_image") {
    const result = await act(cmd, { id: current, image: id });
    const button = view.querySelector('[data-cmd="message_image"][data-id="' + CSS.escape(id) + '"]');
    if (button) button.outerHTML = preview(result.src);
    return;
  }
  if (cmd === "go") return go(id);
  if (cmd === "back") return back();
  if (cmd === "copy") {
    await navigator.clipboard.writeText(id);
    return say("Скопировано");
  }
  if (cmd === "share") {
    const link =
      "https://t.me/share/url?url=" +
      encodeURIComponent(id) +
      "&text=" +
      encodeURIComponent("Забирай монеты Hood за задания и обменивай на награды");
    if (tg?.openTelegramLink) tg.openTelegramLink(link);
    else {
      await navigator.clipboard.writeText(id);
      say("Ссылка скопирована");
    }
    return;
  }
  if (cmd === "link") {
    tg.openTelegramLink(id);
    return;
  }
  if (cmd === "partnerlink") {
    tg.openTelegramLink(id);
    return;
  }
  if (cmd === "kicklink") {
    tg.openLink(id);
    return;
  }
  if (cmd === "connect") {
    const { url } = await api("kick/connect");
    view.innerHTML =
      head("Вход через Kick") +
      '<section class="hero">' +
      badge("link-2", "kick big") +
      "<div><small>Kick</small><p><strong>Подтвердите вход на Kick</strong></p></div></section>" +
      '<ol class="steps"><li>Войдите на Kick и разрешите доступ</li><li>Вернитесь в бот по кнопке на странице</li><li>Нажмите «Старт» — аккаунт подключится</li></ol>' +
      '<div class="actions">' +
      btn("Перейти на Kick", "kicklink", url, "primary kick-btn", "external") +
      "</div>";
    return;
  }
  if (cmd === "unlink" && !(await confirmed("Отвязать Kick? Баланс сохранится."))) return;
  if (cmd === "resume") {
    await act("pause", { on: false });
    say("Бот снова работает для всех");
    return refresh();
  }
  if (cmd === "use_item") {
    if (!(await confirmed("Вывести приз? Модератор свяжется с вами в Telegram и выдаст его."))) return;
    await act("use_item", { id });
    haptic("success");
    say("Заявка на вывод отправлена — модератор свяжется с вами");
    return refresh();
  }
  if (cmd === "loot") {
    const k = "loot:" + id;
    const key = sessionStorage.getItem(k) || crypto.randomUUID();
    sessionStorage.setItem(k, key);
    const result = await act("open_case", { kind: id, key });
    sessionStorage.removeItem(k);
    await roll(state.loot[id], state.loot[id][result.prize], products[id]);
    justOpened = result.id;
    return go("card", result.id);
  }
  if (cmd === "order") {
    const k = "buy:" + id;
    let key = sessionStorage.getItem(k) || crypto.randomUUID();
    sessionStorage.setItem(k, key);
    const result = await act("order", {
      kind: id,
      key,
      nominal: Number(view.querySelector("[name=nominal]")?.value),
      option: view.querySelector("[name=option]")?.value,
    });
    sessionStorage.removeItem(k);
    if (id === "cashcase" && "prize" in result) {
      await spin(result.prize);
      justOpened = result.id;
    }
    haptic("success");
    if (result.url) tg.openInvoice(result.url, () => go("card", result.id));
    return go("card", result.id);
  }
  if (cmd === "begin") {
    let t = state.tasks.find((t) => t.id === id);
    const r = await act(t.kind === "telegram" ? "verify_tg" : "begin", { task: id });
    if (r.url) {
      view.innerHTML =
        head(t.title) +
        '<ol class="steps"><li>Откройте бота партнёра</li><li>Нажмите «Старт»</li><li>Монеты придут автоматически</li></ol>' +
        '<div class="actions">' +
        btn("Запустить партнёрского бота", "partnerlink", r.url, "primary", "bot") +
        "</div>";
      return;
    }
    return go("card", r.id);
  }
  if (cmd === "delete_task" && !(await confirmed("Удалить задание из списка?"))) return;
  if (cmd === "bot_reply") {
    await act(cmd, { id: current });
    say("Отправьте текст или скриншот в чат бота.");
    tg.close();
    return;
  }
  if (cmd === "donate_ok" || cmd === "donate_test") {
    await act(cmd, { id });
    say(cmd === "donate_ok" ? "Донат появится на стриме" : "Тестовый донат отправлен на оверлей");
    return refresh();
  }
  if (cmd === "overlay_new") {
    if (state.admin.overlay_key && !(await confirmed("Сделать новую ссылку? Старая в OBS перестанет работать."))) return;
    await act("overlay_key", { fresh: true });
    say("Ссылка готова — скопируйте её в OBS");
    return refresh();
  }
  if (cmd === "mute") {
    await act("mute", { kind: id, on: (state.muted || []).includes(id) });
    haptic("tap");
    return refresh();
  }
  if (cmd === "claim") {
    await act("claim", { id });
    say("Награда зачислена");
    return refresh();
  }
  if (cmd === "promo_delete") {
    if (!(await confirmed("Удалить промокод " + id + "?"))) return;
    await act("promo_delete", { id });
    say("Промокод удалён");
    return refresh();
  }
  if (cmd === "gw_finish" || cmd === "gw_cancel") {
    if (cmd === "gw_cancel" && !(await confirmed("Отменить розыгрыш? Пост в канале изменится."))) return;
    await act(cmd === "gw_finish" ? "giveaway_finish" : "giveaway_cancel", { id });
    say(cmd === "gw_finish" ? "Итоги подведём в течение минуты" : "Розыгрыш отменён");
    return refresh();
  }
  if (cmd === "twin_ban") {
    const g = (twinsData.groups || []).find((x) => x.people.some((p) => String(p.tg) === id)),
      p = g && g.people.find((x) => String(x.tg) === id),
      others = g ? g.people.filter((x) => String(x.tg) !== id).map(twinName).join(", ") : "";
    if (!(await confirmed("Забанить " + (p ? twinName(p) : id) + "? Его заявки закроются без приза."))) return;
    await act("ban", { tg: Number(id), reason: ("Твинк: совпадает с " + others).slice(0, 290) });
    say("Забанен");
    return refresh();
  }
  if (cmd === "twins_ok") {
    if (!(await confirmed("Убрать группу из списка? Если появится новое совпадение, она вернётся."))) return;
    await act("twins_ok", { key: id });
    return refresh();
  }
  if (cmd === "unban") {
    await act("unban", { tg: Number(id) });
    return refresh();
  }
  if (cmd === "approve") await act("review", { id: current, accept: true });
  else await act(cmd, { id: id || current, on: !state.notify });
  if (cmd === "notify") haptic("tap");
  await refresh();
}
async function run(fn) {
  if (busy) return;
  busy = true;
  document.body.classList.add("busy");
  try {
    await fn();
  } catch (err) {
    say(err.message, "error");
  } finally {
    busy = false;
    document.body.classList.remove("busy");
  }
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-go],button[data-cmd]");
  if (b) run(() => (b.dataset.go ? go(b.dataset.go, b.dataset.id || undefined) : command(b.dataset.cmd, b.dataset.id)));
});
view.addEventListener("change", async (ev) => {
  const input = ev.target;
  if (input.name === "nominal" && screen === "product" && (current === "bonus" || current === "tgprem")) {
    if (current === "tgprem") premMonths = Number(input.value);
    else bonusNominal = Number(input.value);
    return render();
  }
  if (input.type === "file" && input.files?.length) {
    const label = input.closest(".upload");
    if (label) label.querySelector("small").textContent = input.files[0].name;
  }
  if (input.name === "banner" && input.files?.length) {
    try {
      document.querySelector("#banner-preview").innerHTML = preview(await picture(input.files[0]));
    } catch {
      say("Не удалось открыть изображение", "error");
    }
  }
});
view.addEventListener("input", (ev) => {
  const payout = ev.target.form?.querySelector(".payout");
  if (payout && ["result", "rate"].includes(ev.target.name)) {
    const result = Number(ev.target.form.result.value),
      rate = Number(String(ev.target.form.rate.value).replace(",", ".")),
      plus = Math.max(0, result - Number(payout.dataset.nominal)),
      rub = plus / 2;
    payout.innerHTML = !result
      ? ""
      : rub
        ? "Плюс " + fmt(plus) + " ₽ · зрителю <b>" + fmt(rub) + " ₽</b>" +
          (rate >= 1 ? " ≈ <b>" + (rub / rate).toFixed(2) + " USDT</b>" : "")
        : "Плюса нет · выплаты не будет";
  }
  if (ev.target.name === "amount") {
    const out = ev.target.form?.querySelector(".dep-preview"),
      t = out && depTask(out.dataset.task),
      amount = Number(ev.target.value);
    if (out && t)
      out.innerHTML =
        amount >= DEP_TIERS[0]
          ? "За этот депозит: <b>+" + fmt(depCoins(t, amount)) + " монет</b> · уровень от " + fmt(depTier(amount)) + " ₽"
          : "Минимальный депозит — " + fmt(DEP_TIERS[0]) + " ₽";
  }
  if (ev.target.name === "search")
    document.querySelector("#queue").innerHTML = queue(state.admin.cases, ev.target.value);
});
view.addEventListener("submit", (ev) => {
  ev.preventDefault();
  const f = ev.target;
  run(async () => {
    const d = {};
    for (const el of f.elements) {
      if (!el.name) continue;
      d[el.name] =
        el.type === "file"
          ? await picture(el.files[0])
          : el.type === "number"
            ? Number(el.value)
            : el.type === "checkbox"
              ? el.checked
              : el.value;
    }
    let a = f.dataset.form;
    if (a === "promo") {
      const k = "promo:" + d.code.trim().toUpperCase();
      d.key = sessionStorage.getItem(k) || crypto.randomUUID();
      sessionStorage.setItem(k, d.key);
      const result = await act("promo", d);
      sessionStorage.removeItem(k);
      await refresh();
      if (result.kind === "coins") {
        haptic("success");
        return say("+" + fmt(result.coins) + " " + coinsWord(result.coins) + " на балансе");
      }
      await roll(state.loot[result.kind], state.loot[result.kind][result.prize], "Кейс по промокоду");
      justOpened = result.id;
      return go("card", result.id);
    }
    if (a === "deposit") {
      const k = "deposit:" + current;
      d.task = current;
      d.key = sessionStorage.getItem(k) || crypto.randomUUID();
      sessionStorage.setItem(k, d.key);
      const result = await act("deposit", d);
      sessionStorage.removeItem(k);
      haptic("success");
      return go("card", result.id);
    }
    if (a === "ban_owner") {
      a = "ban";
      d.tg = (await act("card", { id: current })).tg;
    }
    if (a === "wallet") {
      d.wallet = d.address ? d.net + ":" + d.address.trim() : "";
      delete d.net;
      delete d.address;
    }
    if (a === "save_task") {
      d.dep_tiers = {};
      for (const x of DEP_TIERS) {
        d.dep_tiers[x] = d["dep_" + x] || 0;
        delete d["dep_" + x];
      }
    }
    if (a === "review_deposit") d.accept = true;
    if (a === "reject_deposit") {
      a = "review_deposit";
      d.accept = false;
    }
    if (a === "pause_on") {
      if (!(await confirmed("Остановить бот для всех зрителей?"))) return;
      a = "pause";
      d.on = true;
    }
    if (a === "settings") {
      if (!d.banner && !d.remove) delete d.banner;
      if (d.remove) d.banner = "";
      delete d.remove;
    }
    if (["submit", "message", "reject", "fail", "deliver", "review_deposit", "wallet"].includes(a)) d.id = current;
    if (a === "reject") {
      a = "review";
      d.accept = false;
    }
    const res = await act(a, d);
    if (a === "promo_create") {
      lastCodes = res.codes || [];
      if (lastCodes.length === 1) await navigator.clipboard?.writeText(lastCodes[0]).catch(() => {});
    }
    await refresh();
    say(a === "promo_create" ? (lastCodes.length === 1 ? "Код " + lastCodes[0] + " создан и скопирован" : "Создано кодов: " + lastCodes.length) : "Сохранено");
  });
});
async function updateActivity() {
  if (document.hidden || busy || !state || !["home", "tasks"].includes(screen)) return;
  const previous = state;
  try {
    const next = await act("activity");
    if (previous !== state || busy || !["home", "tasks"].includes(screen)) return;
    if (
      JSON.stringify(next.live) !== JSON.stringify(state.live) ||
      next.balance[0] !== state.balance[0] ||
      next.balance[1] !== state.balance[1]
    ) {
      Object.assign(state, next);
      await render();
    }
  } catch {
    /* The next visible poll retries without interrupting the viewer. */
  }
}

/* ---------- Boot ---------- */
document
  .querySelectorAll("nav button")
  .forEach((b) => b.insertAdjacentHTML("afterbegin", icon(routeIcons[b.dataset.go])));
document.querySelector("nav").insertAdjacentHTML("afterbegin", '<span class="lamp" aria-hidden="true"><i></i></span>');
window.addEventListener("resize", moveLamp);
document.querySelector(".profile").innerHTML = me.photo_url
  ? '<img src="' + esc(me.photo_url) + '" alt="">'
  : icon("circle-user-round");
if (tg?.initData) {
  const safely = (f) => {
    try {
      f();
    } catch (err) {
      window.hoodLog?.("tg", err.message);
    }
  };
  safely(() => tg.ready());
  safely(() => tg.expand?.());
  // Match Telegram's own top/bottom bars to the page so there is no grey seam.
  for (const m of ["setHeaderColor", "setBackgroundColor", "setBottomBarColor"]) {
    try {
      tg[m]?.("#090c0f");
    } catch {
      /* Older Telegram clients lack these methods. */
    }
  }
  if (nativeBack()) safely(() => tg.BackButton.onClick(() => run(back)));
  window.setInterval(updateActivity, 30000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && ["home", "profile"].includes(screen)) run(refresh);
    else updateActivity();
  });
  run(async () => {
    try {
      await refresh();
    } catch (err) {
      window.hoodLog?.("boot", err.message);
      view.removeAttribute("aria-busy");
      view.innerHTML =
        '<section class="entrance"><h1>Не удалось загрузить</h1><p>' + esc(err.message) + "</p>" +
        '<div class="actions"><button class="primary" onclick="location.reload()">Повторить</button></div></section>';
      throw err;
    }
  });
} else {
  view.removeAttribute("aria-busy");
  view.innerHTML =
    '<section class="entrance"><div class="entrance-art">' +
    '<span class="poster-word" aria-hidden="true">HOOD</span>' +
    coinArtwork +
    "</div><h1>Кабинет зрителя Hood</h1><p>Выполняйте задания, копите монеты и выбирайте награды в Telegram.</p>" +
    '<ul class="perks"><li>' +
    badge("list-checks") +
    "Задания за монеты</li><li>" +
    badge("radio") +
    "Награды за эфиры Kick</li><li>" +
    badge("gift") +
    "NFT и призы в магазине</li></ul>" +
    anchor("Открыть в Telegram", "https://t.me/HoodhqAppBot", "primary", "send") +
    "</section>";
  document.body.classList.add("guest");
  document.querySelector("nav").hidden = true;
  document.querySelector(".profile").hidden = true;
  document.querySelector(".brand").disabled = true;
}
