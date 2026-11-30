import asyncio, html, json, os, random, re, time, urllib.request
from datetime import datetime, timezone, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ChatType
from aiogram.exceptions import (
    TelegramBadRequest, TelegramRetryAfter, TelegramForbiddenError,
    TelegramUnauthorizedError, TelegramAPIError
)
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    FSInputFile, BufferedInputFile, ChatJoinRequest, ChatMemberUpdated, MessageEntity, User as AiogramUser
)
try:
    from aiogram.types import KeyboardButtonRequestUsers
except ImportError:
    KeyboardButtonRequestUsers = None
try:
    from aiogram.types import KeyboardButtonRequestUser
except ImportError:
    KeyboardButtonRequestUser = None
try:
    from aiogram.types import KeyboardButtonRequestChat
except ImportError:
    KeyboardButtonRequestChat = None
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import (SessionPasswordNeededError, PhoneCodeInvalidError,
    PhoneCodeExpiredError, PasswordHashInvalidError, FloodWaitError,
    AuthKeyUnregisteredError, AuthKeyDuplicatedError, UserDeactivatedError,
    UserDeactivatedBanError, PhoneNumberInvalidError, PhoneNumberBannedError)
try:
    from telethon.errors import SessionRevokedError
except ImportError:
    SessionRevokedError = AuthKeyUnregisteredError
try:
    from telethon.errors import AuthRestartError
except ImportError:
    AuthRestartError = Exception
from telethon.tl.functions.channels import (
    GetFullChannelRequest, DeleteMessagesRequest, GetParticipantRequest, GetAdminLogRequest,
    LeaveChannelRequest, JoinChannelRequest
)
from telethon.tl.functions.contacts import ResolveUsernameRequest
from telethon.tl.functions.users import GetFullUserRequest
from telethon.tl.functions.account import GetPasswordRequest, GetAuthorizationsRequest
from telethon.tl.functions.messages import (
    CheckChatInviteRequest, GetChatInviteImportersRequest,
    HideChatJoinRequestRequest, HideAllChatJoinRequestsRequest,
    DeleteHistoryRequest, ImportChatInviteRequest)
from telethon.tl.types import (
    ChatInviteAlready, ChatInvite, ChatInvitePeek, Channel, Chat, PeerChannel, PeerChat,
    InputUserEmpty, InputPeerUser, InputPeerChannel, User as TeleUser,
    ChannelParticipantAdmin, ChannelParticipantCreator, ChannelAdminLogEventsFilter,
    MessageEntityCustomEmoji, MessageEntityBold, MessageEntityItalic,
    MessageEntityCode, MessageEntityPre, MessageEntityUnderline,
    MessageEntityStrike, MessageEntitySpoiler, MessageEntityTextUrl,
    MessageEntityUrl, MessageEntityMention, MessageEntityHashtag,
    MessageEntityCashtag, MessageEntityEmail, MessageEntityPhone,
    MessageEntityBotCommand
)
try:
    from telethon.errors import SlowModeWaitError, UserAlreadyParticipantError
except ImportError:
    SlowModeWaitError = tuple()
    UserAlreadyParticipantError = tuple()
try:
    from telethon.tl.types import MessageEntityBlockquote
except ImportError:
    MessageEntityBlockquote = None
try:
    from telethon.tl.types import MessageService
except ImportError:
    MessageService = tuple()

# ── CONFIG ──
BOT_TOKEN = "9258626494:AAGUyTUkMQVoMyjXSoJ5BAvfoSABmIvkcQ8"
BOT_USERNAME = "tdxlybot"
DATA_FILE = "users.json"
SETTINGS_FILE = "settings.json"
BOT_CHATS_FILE = "bot_chats.json"
NOTIFICATIONS_FILE = "notifications.json"
FSUB_VERIFIED_FILE = "fsub_verified.json"
BOT_MTPROTO_SESSION_FILE = "bot_mtproto_session.txt"
# ── TELEGRAM MTProto API CREDENTIALS ──────────────────────────────────────
# The old hard-coded pair (36035817 / bc844f2ada4cd0d5a432a10fecdde072) is DEAD.
# Telegram answers "The api_id/api_hash combination is invalid" for it, which is
# exactly the "❌ Error sending code" you saw.
#
# Fix it once (free, 2 minutes):
#   1. open  https://my.telegram.org  and log in with your Telegram account
#   2. "API development tools"  ->  create an app (any name / app title)
#   3. copy the  API ID  and  API hash
#   4. paste them below  (or set env vars TELEGRAM_API_ID / TELEGRAM_API_HASH)
#   5. restart the bot
#
# Never borrow somebody else's api_id/api_hash: Telegram bans the account.
API_ID = int(os.environ.get("TELEGRAM_API_ID") or 0) or 36035817
API_HASH = os.environ.get("TELEGRAM_API_HASH") or "bc844f2ada4cd0d5a432a10fecdde072"

API_CRED_HELP = (
    "<b>Telegram rejected the API credentials.</b>\n"
    "<code>api_id/api_hash combination is invalid</code>\n\n"
    "<b>Fix it once (free, 2 minutes):</b>\n"
    "1. Open <code>https://my.telegram.org</code> and log in.\n"
    "2. Tap <b>API development tools</b> → create an app (any name).\n"
    "3. Copy <b>API ID</b> and <b>API hash</b>.\n"
    "4. Paste them into <code>API_ID</code> / <code>API_HASH</code> at the top of the file "
    "(or set <code>TELEGRAM_API_ID</code> / <code>TELEGRAM_API_HASH</code>).\n"
    "5. Restart the bot.\n\n"
    "<b>Do NOT use someone else's api_id — Telegram bans the account.</b>"
)
ADMIN_ID = 8532267847

# ══════════════════════════════════════════════════════════════════════════
#  ANTI-BAN / ANTI-LOGOUT SAFETY CONFIG
#
#  These settings exist because the two failures you reported
#  ("bot banned" + "account logged out on all devices") are almost never
#  caused by one bad line of code. They are caused by:
#    1. Two copies of the bot (or an old copy + a new one) using the SAME
#       user StringSession from two different IPs. Telegram then kills the
#       authorization on every device. -> INSTANCE_LOCK below.
#    2. Re-using a *user account's* API_ID/API_HASH together with a BOT_TOKEN.
#       Telegram forbids that and bans both the bot and the account.
#       -> put YOUR OWN api id/hash (my.telegram.org) in BOT_API_ID/BOT_API_HASH.
#    3. Sending too fast (1 msg / 1.5s to hundreds of users, or 1 ad / 1s to
#       a thousand groups). That is textbook spam and gets the *account*
#       restricted, not just the bot. -> MIN_DM_DELAY / MIN_GROUP_DELAY +
#       the per-day counters below.
#    4. Cold-messaging people who never pressed /start on the bot.
#       -> COLD_DM_MAX_PER_DAY below.
# ══════════════════════════════════════════════════════════════════════════

# Create your own app at https://my.telegram.org and paste it here.
# Leave as 0 to disable Bot-API MTProto lookups (Get ID falls back to Bot API).
BOT_API_ID = 0
BOT_API_HASH = ""

# Single-instance guard. NEVER run two copies of this bot at the same time.
INSTANCE_LOCK_FILE = "bot_instance.lock"
INSTANCE_LOCK_TTL = 90

# Per connected user account, per UTC day.
MAX_DAILY_COLD_DMS = 40        # ON-REQ-DM / Join-Request DM campaigns
MAX_DAILY_GROUP_POSTS = 400    # Group Ads posts
MIN_DM_DELAY = 4.0             # seconds between two cold DMs (jitter added)
MIN_GROUP_DELAY = 4.0          # seconds between two group posts (jitter added)
MAX_AUTO_REPLY_RESTORE = 40    # how many user sessions to reconnect on boot

dp = Dispatcher()
PRO_PLAN = "Pro Plan"
FREE_PLAN = "Free Plan"

PRO_MEDIA_DIR = "pro_media"
CM_MEDIA_DIR = "cm_media"
MK_MEDIA_DIR = "mk_media"
CHANNEL_WAITING: dict = {}
LOGIN_STATE: dict = {}
ACCEPT_STATE: dict = {}
JRDM_STATE: dict = {}
CLEANER_STATE: dict = {}
PRO_SETUP_STATE: dict = {}
UH_STATE: dict = {}
UH_PICKER_OPEN: set = set()
ADMIN_STATE: dict = {}
CM_STATE: dict = {}
MC_STATE: dict = {}
MK_STATE: dict = {}
PRO_TASKS: dict = {}
VERIFYING_USERS: set = set()
_BOT_MTPROTO = None
_BOT_MTPROTO_LOCK = asyncio.Lock()
_USER_CLIENTS: dict = {}
_USER_CLIENT_LOCKS: dict = {}
_USER_CLIENT_LEASES: dict = {}      # uid -> (_ManagedClient, monotonic_ts)
_USER_SESSIONS_WARNED: set = set()
_INSTANCE_LOCK_FH = None
_MT_CFG_WARNED = False
_AUTO_REPLY_HANDLERS: dict = {}
_AUTO_REPLY_SEEN: dict = {}
CM_MS_STOP: set = set()
MC_FWD_STOP: set = set()
MK_GA_STOP: set = set()
MK_GA_RUNNING: set = set()
IST_TZ = timezone(timedelta(hours=5, minutes=30))
MK_GA_TASKS: dict = {}
MK_GA_WAKE: dict = {}
_BOT_RESUME_EVENT = None
_SUPERVISOR_TASK = None

_DEVICE_PROFILES = [
    {"device_model": "Desktop", "system_version": "Windows 11", "app_version": "5.10.3 x64", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "Desktop", "system_version": "Windows 10", "app_version": "5.10.1 x64", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "MacBook Pro", "system_version": "macOS 15.2", "app_version": "5.10.3", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "MacBook Air", "system_version": "macOS 14.7", "app_version": "5.9.0", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "Samsung Galaxy S24", "system_version": "SDK 34", "app_version": "11.5.2 (54869)", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "Google Pixel 9", "system_version": "SDK 35", "app_version": "11.5.2 (54869)", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "OnePlus 12", "system_version": "SDK 34", "app_version": "11.4.2 (54109)", "lang_code": "en", "system_lang_code": "en-US"},
    {"device_model": "Xiaomi 14", "system_version": "SDK 34", "app_version": "11.5.0 (54621)", "lang_code": "en", "system_lang_code": "en-US"},
]

# ── PREMIUM EMOJIS ──
E = {"star":5350511055804065416,"check":5352819875603570726,"glow":5352913235307685588,
     "user":5472223058808841708,"gear":5350725709679584478,"rocket":5472053858572214150,
     "fire":5372917041193828849,"chart":5472408652935635019,"gem":5350333514740951883,
     "new":5350613306090482956,"wave":5350468986599402237,"globe":5350431598909089381,
     "check2":5352801244035444565,"premium":5350511055804065416,
     "profile":5472223058808841708,"id":5350725709679584478,"active":5352913235307685588}
EA = {"v1":5352848733488834757,"v2":5353079798434394021,"v3":5352788599651722415,
      "v4":5350725709679584478,"v5":5350771274987626740,"v6":5353010572151515384}
EP = {"briefcase":5893255507380014983,"fire1":5472403722313179495,"check":5352819875603570726,
      "swirl":5350823372940926774,"fire2":5350468986599402237,"wine":5350502787992024521,
      "gear":5350666288807046023,"card":5350312748574076353}
EF = {"title":5352627027277014598,"step":5350427449970679463,
      "sound":5350809912513424561,"party":5350614392717208053}
EV = {"title":5350614392717208053,"diamond":5350649117527795168}
ES = {"title":5350733517930130544,"check":5352543253939910669,"star":5350783038903051493,
      "gear":5350725709679584478,"gem":5353066161913230103,"zzz":5350727693954475281,
      "fire":5350468986599402237,"red":5350818970599450752}

CC_ICON = {"fetch":"5350733517930130544","accept":"5352543253939910669",
           "joindm":"5350312748574076353","cleaner":"5352848733488834757",
           "newdm":"5350381992036820471"}
BTN = {"channel":"5348136664738839786","user_hub":"5350356823528455446",
       "marketing":"5350830335082905598","chat_monitor":"5893255507380014983",
       "master":"5893161718179173515","access":"5350391024353042802"}
ACC = {"login":5350511055804065416,"cancel":5372917041193828849,"remove":5352848733488834757,
       "back":5350427449970679463,"stop":5350818970599450752,"trash":5352848733488834757,
       "gear":5350666288807046023,"diamond":5350649117527795168,
       "refresh":5350823372940926774,"user":5472223058808841708,"success":5352819875603570726,
       "new":5350613306090482956,"check2":5352801244035444565,"globe":5350431598909089381,
       "gem":5350333514740951883,"star":5350511055804065416,"rocket":5472053858572214150}

# ── HELPERS ──
SEP = "━" * 18
FEATURES = {"channel":"Channel Control","user_hub":"User Hub","marketing":"Marketing Hub",
            "chat_monitor":"Chat Monitor","master_control":"Master Control",
            "access_sub":"Access & Subscription"}
CC_NAMES = {"joindm":"Join Request DM","cleaner":"Channel Cleaner","newdm":"Pro Setup"}
VERIFY_STEPS = ["Resolving channel with your account...",
    "Verifying membership &amp; permissions...",
    "Fetching full channel info...",
    "Reading join requests &amp; statistics..."]
PRO_VERIFY_STEPS = ["Resolving channel via Bot API...",
    "Verifying bot admin status &amp; permissions...",
    "Fetching channel members &amp; details...",
    "Finalizing Bot-powered Pro Channel Setup..."]

def _e(m, k, c):
    eid = m.get(k)
    return f'<tg-emoji emoji-id="{eid}">{c}</tg-emoji>' if eid else c
def emo(k,c):  return _e(E,k,c)
def emoA(k,c): return _e(EA,k,c)
def emoP(k,c): return _e(EP,k,c)
def emoF(k,c): return _e(EF,k,c)
def emoV(k,c): return _e(EV,k,c)
def emoS(k,c): return _e(ES,k,c)

def _q(b): return f"<blockquote>{b}</blockquote>"
def _err(t, m):  return _q(f"{emo('fire','❌')} <b>{t}</b>\n\n{m}")
def _ok(t, m):   return _q(f"{emo('check','✅')} <b>{t}</b>\n\n{m}")
def _warn(t, m): return _q(f"{emo('fire','⚠️')} <b>{t}</b>\n\n{m}")
def _exc(t, e):  return _q(f"{emo('fire','❌')} <b>{t}:</b>\n<code>{html.escape(str(e)[:200])}</code>")

def _is_api_cred_error(ex) -> bool:
    """Telegram raises this when api_id/api_hash do not belong together
    (deleted app, typo, or a borrowed pair)."""
    s = str(ex).lower()
    return ("api_id/api_hash" in s) or ("api_id/api_hash combination is invalid" in s)

_BTN_FIELDS = None

def _btn_supported_fields():
    global _BTN_FIELDS
    if _BTN_FIELDS is None:
        try:
            _BTN_FIELDS = set(InlineKeyboardButton.model_fields.keys())
        except Exception:
            _BTN_FIELDS = set()
    return _BTN_FIELDS

def ibtn(t, callback_data=None, url=None, style="primary", icon=None):
    """Build an inline button. Unknown kwargs are dropped so the bot keeps working
    on every aiogram / Bot-API version (button styles & custom emoji icons are new)."""
    if style not in ("primary", "danger", "success"):
        style = "primary"
    kw = {"text": t, "style": style}
    if callback_data:
        kw["callback_data"] = callback_data
    if url:
        kw["url"] = url
    if icon:
        kw["icon_custom_emoji_id"] = str(icon)
    fields = _btn_supported_fields()
    if fields:
        kw = {k: v for k, v in kw.items() if k == "text" or k in fields}
    try:
        return InlineKeyboardButton(**kw)
    except Exception:
        kw.pop("style", None)
        kw.pop("icon_custom_emoji_id", None)
        return InlineKeyboardButton(**kw)

def _kb(*rows): return InlineKeyboardMarkup(inline_keyboard=list(rows))
def _stagger_rows(btns: list) -> list:
    """Arrange buttons in alternating 2, 1, 2, 1 rows (e.g. [1,2], [3], [4,5], [6])."""
    rows, i, n, take_two = [], 0, len(btns), True
    while i < n:
        if take_two and i + 1 < n:
            rows.append([btns[i], btns[i + 1]])
            i += 2
        else:
            rows.append([btns[i]])
            i += 1
        take_two = not take_two
    return rows
def _back_main(): return _kb([ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])])
def _back_cc():   return _kb([ibtn("Back to Channel Control", callback_data="channel", icon=ACC["back"])])

# ── SAFE RENDER ──
_RE = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>')
def _strip(t): return _RE.sub(r'\1', t)
def _is_entity_error(s): return "ENTITY_TEXT_INVALID" in s or "can't parse entities" in s

async def safe_edit(cb, text, kb=None):
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as ex:
        s = str(ex)
        if "message is not modified" in s: return
        if _is_entity_error(s):
            try:
                await cb.message.edit_text(_strip(text), reply_markup=kb)
                return
            except TelegramBadRequest:
                pass
        raise

async def safe_answer(msg, text, **kw):
    kw.setdefault("protect_content", is_protected())
    try:
        return await msg.answer(text, **kw)
    except TelegramBadRequest as ex:
        if _is_entity_error(str(ex)):
            return await msg.answer(_strip(text), **kw)
        raise

# ── STORAGE (ATOMIC & CRASH-SAFE SERVER PERSISTENCE) ──
def _atomic_save_json(path: str, data):
    tmp_path = f"{path}.tmp"
    bak_path = f"{path}.bak"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except Exception:
                pass
        if os.path.exists(path):
            try:
                with open(path, "rb") as src_f, open(bak_path, "wb") as dst_f:
                    dst_f.write(src_f.read())
            except Exception:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)

def _load(f, default=None):
    for candidate in (f, f"{f}.bak"):
        if not os.path.exists(candidate):
            continue
        try:
            with open(candidate, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            continue
    return default

def load_users(): return _load(DATA_FILE, {}) or {}
def save_users(d): _atomic_save_json(DATA_FILE, d)

def load_settings():
    d = _load(SETTINGS_FILE, {}) or {}
    return {
        "security": bool(d.get("security")),
        "paused": bool(d.get("paused")),
        "protect_forward": bool(d.get("protect_forward")),
        "protect_copy": bool(d.get("protect_copy")),
        "protect_download": bool(d.get("protect_download")),
        "fsub_enabled": bool(d.get("fsub_enabled", False)),
        "fsub_channel_id": d.get("fsub_channel_id"),
        "fsub_channel_title": d.get("fsub_channel_title") or "",
        "fsub_channel_link": d.get("fsub_channel_link") or "",
        "fsub_channel_username": d.get("fsub_channel_username") or "",
    }
def save_settings(s): _atomic_save_json(SETTINGS_FILE, s)

def load_fsub_verified():
    d = _load(FSUB_VERIFIED_FILE, {})
    return d if isinstance(d, dict) else {}

def save_fsub_verified(d): _atomic_save_json(FSUB_VERIFIED_FILE, d)

def is_fsub_verified(cid, uid) -> bool:
    if not cid:
        return False
    d = load_fsub_verified()
    vals = d.get(str(int(cid)), [])
    return int(uid) in vals or str(uid) in vals

def mark_fsub_verified(cid, uid):
    if not cid:
        return
    d = load_fsub_verified()
    key = str(int(cid))
    vals = list(d.get(key) or [])
    uid_int = int(uid)
    if uid_int not in vals:
        vals.append(uid_int)
        d[key] = vals
        save_fsub_verified(d)

def clear_fsub_verified(cid=None):
    if cid is None:
        save_fsub_verified({})
        return
    d = load_fsub_verified()
    d.pop(str(int(cid)), None)
    save_fsub_verified(d)

def get_fsub_verified_count(cid) -> int:
    if not cid:
        return 0
    return len(load_fsub_verified().get(str(int(cid)), []))

def register_user(user):
    users = load_users()
    uid = str(user.id)
    now = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M")
    if uid not in users:
        users[uid] = {
            "first_name": user.first_name or "User",
            "username": user.username,
            "join_date": datetime.now(timezone.utc).strftime("%d %b %Y"),
            "access": False,
            "plan": FREE_PLAN,
            "banned": False,
            "paused": False,
            "terms_accepted": False,
        }
    else:
        if getattr(user, "first_name", None):
            users[uid]["first_name"] = user.first_name
        users[uid]["username"] = getattr(user, "username", None)
    users[uid].setdefault("access", False)
    users[uid].setdefault("plan", FREE_PLAN)
    users[uid].setdefault("banned", False)
    users[uid].setdefault("paused", False)
    users[uid].setdefault("terms_accepted", False)
    users[uid]["last_seen"] = now
    save_users(users)
    return users[uid]

def get_user(i): return load_users().get(str(i), {})
def is_user_banned(i) -> bool: return int(i) != int(ADMIN_ID) and bool(get_user(i).get("banned", False))
def is_user_paused(i) -> bool: return int(i) != int(ADMIN_ID) and bool(get_user(i).get("paused", False))
def is_terms_accepted(i) -> bool: return int(i) == int(ADMIN_ID) or bool(get_user(i).get("terms_accepted", False))
def mark_terms_accepted(i):
    users = load_users()
    k = str(i)
    users.setdefault(k, {})["terms_accepted"] = True
    save_users(users)
def has_access(i): return int(i) == int(ADMIN_ID) or (not is_user_banned(i) and not is_user_paused(i) and bool(get_user(i).get("access", False)))
def is_pro(i): return int(i) == int(ADMIN_ID) or get_user(i).get("plan", FREE_PLAN) == PRO_PLAN
def has_pro_access(i): return int(i) == int(ADMIN_ID) or (has_access(i) and is_pro(i))

def search_bot_users(query: str, users: dict = None) -> list:
    """Search registered bot users by @username, username, numeric user ID, or first name.
    Returns [(uid_str, info_dict), ...] with exact matches first."""
    q = (query or "").strip()
    if not q:
        return []
    if users is None:
        users = load_users()
    q_clean = re.sub(r"^(?:https?://)?(?:t\.me|telegram\.me)/", "", q, flags=re.I).strip().lstrip("@").strip()
    q_low = q_clean.lower()
    if not q_low:
        return []
    exact = []
    partial = []
    for uid_str, info in users.items():
        if not isinstance(info, dict):
            continue
        uname = (info.get("username") or "").strip().lstrip("@").lower()
        fname = (info.get("first_name") or "").strip().lower()
        if uid_str == q_clean or (uname and uname == q_low):
            exact.append((uid_str, info))
        elif q_low in uname or q_low in fname or q_clean in uid_str:
            partial.append((uid_str, info))
    return exact + partial

# ── DAILY ANTI-SPAM COUNTERS (survive restarts) ──
COUNTERS_FILE = "daily_counters.json"

def _today_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

def _load_counters() -> dict:
    d = _load(COUNTERS_FILE, {}) or {}
    if not isinstance(d, dict) or d.get("date") != _today_key():
        return {"date": _today_key(), "counts": {}}
    if not isinstance(d.get("counts"), dict):
        d["counts"] = {}
    return d

def _save_counters(d): _atomic_save_json(COUNTERS_FILE, d)

def bump_counter(uid: int, kind: str, amount: int = 1) -> int:
    d = _load_counters()
    key = f"{int(uid)}:{kind}"
    d["counts"][key] = int(d["counts"].get(key, 0)) + amount
    _save_counters(d)
    return d["counts"][key]

def get_counter(uid: int, kind: str) -> int:
    d = _load_counters()
    return int(d["counts"].get(f"{int(uid)}:{kind}", 0))

def reset_counters():
    _save_counters({"date": _today_key(), "counts": {}})

async def _human_pause(min_s: float, max_s: float):
    """Randomised pause: fixed intervals look machine-made and are what gets
    user accounts flagged as spam bots."""
    lo = max(0.05, float(min_s))
    hi = max(lo + 0.05, float(max_s))
    await asyncio.sleep(random.uniform(lo, hi))

# ── SINGLE-INSTANCE GUARD ──
def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False

def acquire_instance_lock() -> bool:
    """Refuse to start when another live copy of this bot already owns the lock.
    Two processes sharing one user StringSession = Telegram logs that account out
    on EVERY device. This check is the single most important anti-logout fix."""
    global _INSTANCE_LOCK_FH
    try:
        if os.path.exists(INSTANCE_LOCK_FILE):
            try:
                with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as fh:
                    prev = json.load(fh) or {}
                pid = int(prev.get("pid") or 0)
                ts = float(prev.get("ts") or 0)
                if pid and pid != os.getpid() and _pid_alive(pid) and (time.time() - ts) < INSTANCE_LOCK_TTL:
                    print("\n" + "=" * 66)
                    print("🛑 ANOTHER BOT INSTANCE IS ALREADY RUNNING (pid=%s)" % pid)
                    print("   Two copies of this bot on the same user sessions make Telegram")
                    print("   terminate the account session on ALL devices.")
                    print("   Stop the old process (or reboot the old host) and start again.")
                    print("=" * 66 + "\n")
                    return False
            except Exception:
                pass
        _INSTANCE_LOCK_FH = open(INSTANCE_LOCK_FILE, "w", encoding="utf-8")
        _INSTANCE_LOCK_FH.write(json.dumps({"pid": os.getpid(), "ts": time.time()}))
        _INSTANCE_LOCK_FH.flush()
        return True
    except Exception:
        return True

def heartbeat_instance_lock():
    try:
        if _INSTANCE_LOCK_FH is not None:
            _INSTANCE_LOCK_FH.seek(0)
            _INSTANCE_LOCK_FH.truncate(0)
            _INSTANCE_LOCK_FH.write(json.dumps({"pid": os.getpid(), "ts": time.time()}))
            _INSTANCE_LOCK_FH.flush()
    except Exception:
        pass

def release_instance_lock():
    global _INSTANCE_LOCK_FH
    try:
        if _INSTANCE_LOCK_FH is not None:
            _INSTANCE_LOCK_FH.close()
    except Exception:
        pass
    _INSTANCE_LOCK_FH = None
    try:
        if os.path.exists(INSTANCE_LOCK_FILE):
            with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as fh:
                prev = json.load(fh) or {}
            if int(prev.get("pid") or 0) == os.getpid():
                os.remove(INSTANCE_LOCK_FILE)
    except Exception:
        pass

def _instance_lock_pid():
    try:
        if os.path.exists(INSTANCE_LOCK_FILE):
            with open(INSTANCE_LOCK_FILE, "r", encoding="utf-8") as fh:
                return (json.load(fh) or {}).get("pid")
    except Exception:
        pass
    return None

def load_bot_chats():
    return _load(BOT_CHATS_FILE, {}) or {}

def save_bot_chats(d): _atomic_save_json(BOT_CHATS_FILE, d)

def _now_ist():
    ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    return ist.strftime("%d-%m-%Y %H:%M") + " IST"

def load_notifications():
    d = _load(NOTIFICATIONS_FILE, [])
    return d if isinstance(d, list) else []

def save_notifications(items): _atomic_save_json(NOTIFICATIONS_FILE, items[:100])

def add_notification(mode, owner_uid, user, chat, ch_name, dm_status, ok):
    items = load_notifications()
    items.insert(0, {
        "mode": mode,
        "owner_uid": int(owner_uid),
        "user_id": int(user.id),
        "first_name": user.first_name or "User",
        "username": getattr(user, "username", None),
        "channel_id": str(chat.id),
        "channel_name": getattr(chat, "title", None) or ch_name or "Channel",
        "status": dm_status,
        "ok": bool(ok),
        "time": _now_ist(),
        "read": False,
    })
    save_notifications(items[:100])

def get_unread_notif_count():
    return sum(1 for n in load_notifications() if not n.get("read"))

def mark_notifications_read():
    items = load_notifications()
    changed = False
    for n in items:
        if not n.get("read"):
            n["read"] = True
            changed = True
    if changed:
        save_notifications(items)

def clear_notifications():
    save_notifications([])

def _default_pro_mode(mode):
    return {
        "enabled": False,
        "msg_type": None,
        "text": "",
        "entities": [],
        "photo_file_id": None,
        "photo_path": None,
        "sent": 0,
        "failed": 0,
        "last_error": None,
        "alerts": True,
    }

def _normalize_pro_channel(cid_str, raw_ch):
    ch = dict(raw_ch or {})
    bot_cid = ch.get("bot_chat_id")
    if bot_cid is None:
        try:
            bot_cid = int(cid_str)
        except Exception:
            bot_cid = cid_str
    ch["bot_chat_id"] = int(bot_cid)
    ch.setdefault("name", "Channel")
    ch.setdefault("id", str(abs(ch["bot_chat_id"]))[3:] if str(ch["bot_chat_id"]).startswith("-100") else ch["bot_chat_id"])
    ch.setdefault("username", None)
    ch.setdefault("link", f"https://t.me/{ch['username']}" if ch.get("username") else f"https://t.me/c/{ch['id']}")
    ch.setdefault("members", None)
    ch["bot_is_admin"] = True
    ch.setdefault("can_invite_users", True)
    ch.setdefault("is_public", bool(ch.get("username")))
    ch["req_dm"] = {**_default_pro_mode("req_dm"), **(ch.get("req_dm") or {})}
    ch["left_dm"] = {**_default_pro_mode("left_dm"), **(ch.get("left_dm") or {})}
    return ch

def get_pro_channels(uid):
    users = load_users()
    key = str(uid)
    u = users.get(key) or {}
    raw_map = dict(u.get("pro_channels") or {})
    migrated = False
    # Migrate legacy single pro_setup entry if present
    legacy = u.get("pro_setup") or {}
    if legacy.get("verified") and isinstance(legacy.get("channel"), dict):
        lch = legacy["channel"]
        bcid = lch.get("bot_chat_id")
        if bcid:
            bcid_str = str(int(bcid))
            if bcid_str not in raw_map:
                merged = dict(lch)
                merged["req_dm"] = legacy.get("req_dm") or {}
                merged["left_dm"] = legacy.get("left_dm") or {}
                raw_map[bcid_str] = merged
                migrated = True
    out = {}
    for cid_str, raw_ch in raw_map.items():
        if not isinstance(raw_ch, dict):
            continue
        norm = _normalize_pro_channel(cid_str, raw_ch)
        out[str(norm["bot_chat_id"])] = norm
    if migrated and key in users:
        users[key]["pro_channels"] = out
        save_users(users)
    return out

def save_pro_channels(uid, channels):
    users = load_users()
    key = str(uid)
    if key in users:
        users[key]["pro_channels"] = channels
        save_users(users)

def get_pro_channel(uid, cid):
    return get_pro_channels(uid).get(str(cid))

def save_pro_channel(uid, cid, ch_data):
    channels = get_pro_channels(uid)
    cid_str = str(cid)
    channels[cid_str] = _normalize_pro_channel(cid_str, ch_data)
    save_pro_channels(uid, channels)

def delete_pro_channel(uid, cid):
    channels = get_pro_channels(uid)
    if str(cid) in channels:
        del channels[str(cid)]
        save_pro_channels(uid, channels)
        return True
    return False

def is_pro_task_running(uid, cid, mode):
    if load_settings()["paused"] or not has_pro_access(uid):
        return False
    ch = get_pro_channel(uid, cid)
    if not ch:
        return False
    cfg = ch.get(mode) or {}
    return bool(ch.get("bot_chat_id") and cfg.get("enabled") and cfg.get("msg_type"))

def stop_pro_task(uid, cid, mode):
    t = PRO_TASKS.pop((uid, str(cid), mode), None)
    if t and not t.done():
        t.cancel()
    ch = get_pro_channel(uid, cid)
    if ch and ch[mode].get("enabled"):
        ch[mode]["enabled"] = False
        save_pro_channel(uid, cid, ch)

def stop_all_pro_tasks(uid, disable_flag: bool = True):
    channels = get_pro_channels(uid)
    changed = False
    for cid_str, ch in channels.items():
        for mode in ("req_dm", "left_dm"):
            t = PRO_TASKS.pop((uid, cid_str, mode), None)
            if t and not t.done():
                t.cancel()
            if disable_flag and ch[mode].get("enabled"):
                ch[mode]["enabled"] = False
                changed = True
    if changed:
        save_pro_channels(uid, channels)

def is_protected():
    s = load_settings()
    return s["security"] or s["protect_forward"] or s["protect_copy"] or s["protect_download"]

def set_channel(uid, d):
    users = load_users()
    if str(uid) in users:
        users[str(uid)]["channel"] = d
        save_users(users)

def get_channel(uid): return load_users().get(str(uid), {}).get("channel", {})
def get_session(uid): return load_users().get(str(uid), {}).get("session")

def get_or_create_device_profile(uid, force_new=False):
    users = load_users()
    key = str(uid)
    u = users.get(key)
    if not force_new and isinstance(u, dict) and isinstance(u.get("device_profile"), dict):
        dp_saved = u["device_profile"]
        if dp_saved.get("device_model") and dp_saved.get("system_version") and dp_saved.get("app_version"):
            return dict(dp_saved)
    prof = dict(random.choice(_DEVICE_PROFILES))
    if isinstance(u, dict):
        u["device_profile"] = prof
        save_users(users)
    return prof

def save_session(uid, s, device_profile=None):
    users = load_users()
    key = str(uid)
    if key in users:
        users[key]["session"] = s
        if isinstance(device_profile, dict):
            users[key]["device_profile"] = dict(device_profile)
        save_users(users)

def clear_session(uid):
    users = load_users()
    key = str(uid)
    if key in users:
        changed = False
        if "session" in users[key]:
            del users[key]["session"]
            changed = True
        if changed:
            save_users(users)

def has_account(uid): return bool(get_session(uid))

def _get_user_lock(uid: int) -> asyncio.Lock:
    lock = _USER_CLIENT_LOCKS.get(int(uid))
    if lock is None:
        lock = asyncio.Lock()
        _USER_CLIENT_LOCKS[int(uid)] = lock
    return lock

def _build_telethon_client(session_str: str, device_profile: dict, receive_updates: bool = True):
    kw = {
        "device_model": device_profile.get("device_model", "Desktop"),
        "system_version": device_profile.get("system_version", "Windows 11"),
        "app_version": device_profile.get("app_version", "5.10.3 x64"),
        "lang_code": device_profile.get("lang_code", "en"),
        "system_lang_code": device_profile.get("system_lang_code", "en-US"),
        "connection_retries": 5,
        "retry_delay": 2,
        "auto_reconnect": True,
        "flood_sleep_threshold": 30,
    }
    try:
        return TelegramClient(StringSession(session_str or ""), API_ID, API_HASH, receive_updates=receive_updates, **kw)
    except TypeError:
        return TelegramClient(StringSession(session_str or ""), API_ID, API_HASH, **kw)

class _ManagedClient:
    """Lease-based wrapper around a pooled Telethon client.

    The per-user asyncio.Lock is held only while a caller actually uses the
    client, and is ALWAYS returned - even if the caller forgets to call
    disconnect(). A leaked lock used to make every later call for that user
    fail with "Session expired", which made users log in again and again ...
    which is exactly how accounts end up logged out everywhere.
    """
    def __init__(self, client: TelegramClient, uid: int, lock: asyncio.Lock):
        self._client = client
        self._uid = int(uid)
        self._lock = lock
        self._released = False

    def __getattr__(self, name):
        return getattr(self._client, name)

    def __call__(self, *args, **kwargs):
        return self._client(*args, **kwargs)

    async def disconnect(self):
        """Release the per-user lock and persist the session WITHOUT tearing down
        the warm TCP connection (no connect/disconnect storms)."""
        if self._released:
            return
        self._released = True
        try:
            if self._client.is_connected() and get_session(self._uid):
                new_s = self._client.session.save()
                if new_s and new_s != get_session(self._uid):
                    save_session(self._uid, new_s)
        except Exception:
            pass
        finally:
            _USER_CLIENT_LEASES.pop(self._uid, None)
            try:
                if self._lock.locked():
                    self._lock.release()
            except Exception:
                pass

async def _force_release_lease(uid: int):
    item = _USER_CLIENT_LEASES.pop(int(uid), None)
    if item is not None:
        managed, _ts = item
        try:
            await managed.disconnect()
        except Exception:
            pass

async def _reap_stale_leases(max_age: float = 900.0):
    """Safety net: never let a forgotten disconnect() block a user forever."""
    now = time.monotonic()
    for uid, (managed, ts) in list(_USER_CLIENT_LEASES.items()):
        try:
            if now - float(ts) > max_age:
                print(f"[guard] releasing stale client lease for uid={uid}")
                await _force_release_lease(uid)
        except Exception:
            pass

async def close_user_client(uid: int, logout: bool = False):
    """Explicitly disconnect (and optionally log out) a user's pooled Telethon client."""
    uid = int(uid)
    reg = _AUTO_REPLY_HANDLERS.pop(uid, None)
    if reg is not None:
        try:
            old_c, old_h = reg
            old_c.remove_event_handler(old_h)
        except Exception:
            pass
    _USER_CLIENT_LEASES.pop(uid, None)
    lock = _get_user_lock(uid)
    try:
        await asyncio.wait_for(lock.acquire(), timeout=15)
    except asyncio.TimeoutError:
        print(f"[guard] lock busy for uid={uid}, forcing release")
        await _force_release_lease(uid)
        try:
            await asyncio.wait_for(lock.acquire(), timeout=15)
        except asyncio.TimeoutError:
            print(f"[guard] could not acquire lock for uid={uid}; skipping")
            return
    try:
        c = _USER_CLIENTS.pop(uid, None)
        if c is not None:
            if logout:
                try:
                    if not c.is_connected():
                        await c.connect()
                    await c.log_out()
                except Exception:
                    pass
            try:
                await c.disconnect()
            except Exception:
                pass
    finally:
        try:
            lock.release()
        except Exception:
            pass

async def close_all_user_clients():
    for uid in list(_USER_CLIENTS.keys()):
        try:
            await close_user_client(uid, logout=False)
        except Exception:
            pass

_FATAL_AUTH_ERRORS = (
    AuthKeyUnregisteredError,
    AuthKeyDuplicatedError,
    SessionRevokedError,
    UserDeactivatedError,
    UserDeactivatedBanError,
)

async def get_client(uid):
    """Return a leased, already-authorized Telethon client for this user.

    Contract: the caller MUST `await client.disconnect()` when finished.
    If it forgets, _reap_stale_leases() releases the lease automatically,
    so the account can never get stuck behind a dead lock again.
    """
    uid = int(uid)
    s = get_session(uid)
    if not s:
        return None
    lock = _get_user_lock(uid)
    try:
        await asyncio.wait_for(lock.acquire(), timeout=20)
    except asyncio.TimeoutError:
        print(f"[guard] get_client timeout for uid={uid}; forcing lease release")
        await _force_release_lease(uid)
        try:
            await asyncio.wait_for(lock.acquire(), timeout=15)
        except asyncio.TimeoutError:
            return None

    async def _fail(clear: bool):
        c = _USER_CLIENTS.pop(uid, None)
        if c is not None:
            try:
                if c.is_connected():
                    await c.disconnect()
            except Exception:
                pass
        if clear:
            clear_session(uid)
        try:
            lock.release()
        except Exception:
            pass
        return None

    try:
        c = _USER_CLIENTS.get(uid)
        if c is None:
            prof = get_or_create_device_profile(uid)
            c = _build_telethon_client(s, prof)
            _USER_CLIENTS[uid] = c
        if not c.is_connected():
            await c.connect()
        if not await c.is_user_authorized():
            print(f"[guard] stored session for uid={uid} is no longer authorized")
            return await _fail(clear=True)
        managed = _ManagedClient(c, uid, lock)
        _USER_CLIENT_LEASES[uid] = (managed, time.monotonic())
        return managed
    except _FATAL_AUTH_ERRORS:
        print(f"[guard] fatal auth error for uid={uid}; clearing dead session")
        return await _fail(clear=True)
    except Exception as ex:
        # Transient network problem - NEVER delete the saved session here!
        print(f"[guard] transient client error for uid={uid}: {str(ex)[:120]}")
        return await _fail(clear=False)

async def cleanup_login(uid, disconnect_client=True):
    st = LOGIN_STATE.pop(uid, None)
    if st and disconnect_client and st.get("client") is not None:
        try:
            await st["client"].disconnect()
        except Exception:
            pass

def reset_flows(uid):
    CHANNEL_WAITING.pop(uid, None)
    ACCEPT_STATE.pop(uid, None)
    JRDM_STATE.pop(uid, None)
    CLEANER_STATE.pop(uid, None)
    PRO_SETUP_STATE.pop(uid, None)
    UH_STATE.pop(uid, None)
    ADMIN_STATE.pop(uid, None)
    CM_STATE.pop(uid, None)
    MC_STATE.pop(uid, None)
    MK_STATE.pop(uid, None)

# ── Convert aiogram entities → Telethon (Premium Emoji & Full Formatting Support) ──
def convert_entities(aiogram_entities):
    if not aiogram_entities:
        return None
    result = []
    for e in aiogram_entities:
        try:
            etype = str(getattr(e.type, "value", e.type))
            if etype == "custom_emoji":
                result.append(MessageEntityCustomEmoji(
                    offset=e.offset,
                    length=e.length,
                    document_id=int(e.custom_emoji_id)
                ))
            elif etype == "bold":
                result.append(MessageEntityBold(offset=e.offset, length=e.length))
            elif etype == "italic":
                result.append(MessageEntityItalic(offset=e.offset, length=e.length))
            elif etype == "code":
                result.append(MessageEntityCode(offset=e.offset, length=e.length))
            elif etype == "pre":
                result.append(MessageEntityPre(
                    offset=e.offset,
                    length=e.length,
                    language=getattr(e, "language", None) or ""
                ))
            elif etype == "underline":
                result.append(MessageEntityUnderline(offset=e.offset, length=e.length))
            elif etype == "strikethrough":
                result.append(MessageEntityStrike(offset=e.offset, length=e.length))
            elif etype == "spoiler":
                result.append(MessageEntitySpoiler(offset=e.offset, length=e.length))
            elif etype == "text_link" and getattr(e, "url", None):
                result.append(MessageEntityTextUrl(offset=e.offset, length=e.length, url=e.url))
            elif etype == "text_mention" and getattr(e, "user", None):
                result.append(MessageEntityTextUrl(
                    offset=e.offset,
                    length=e.length,
                    url=f"tg://user?id={e.user.id}"
                ))
            elif etype == "url":
                result.append(MessageEntityUrl(offset=e.offset, length=e.length))
            elif etype == "mention":
                result.append(MessageEntityMention(offset=e.offset, length=e.length))
            elif etype == "hashtag":
                result.append(MessageEntityHashtag(offset=e.offset, length=e.length))
            elif etype == "cashtag":
                result.append(MessageEntityCashtag(offset=e.offset, length=e.length))
            elif etype == "email":
                result.append(MessageEntityEmail(offset=e.offset, length=e.length))
            elif etype == "phone_number":
                result.append(MessageEntityPhone(offset=e.offset, length=e.length))
            elif etype == "bot_command":
                result.append(MessageEntityBotCommand(offset=e.offset, length=e.length))
            elif etype in ("blockquote", "expandable_blockquote") and MessageEntityBlockquote is not None:
                if etype == "expandable_blockquote":
                    try:
                        result.append(MessageEntityBlockquote(
                            offset=e.offset, length=e.length, collapsed=True
                        ))
                    except TypeError:
                        result.append(MessageEntityBlockquote(offset=e.offset, length=e.length))
                else:
                    result.append(MessageEntityBlockquote(offset=e.offset, length=e.length))
        except Exception:
            continue
    return result if result else None

def serialize_entities(aiogram_entities):
    if not aiogram_entities:
        return []
    out = []
    for e in aiogram_entities:
        try:
            etype = str(getattr(e.type, "value", e.type))
            item = {"type": etype, "offset": int(e.offset), "length": int(e.length)}
            if getattr(e, "custom_emoji_id", None):
                item["custom_emoji_id"] = str(e.custom_emoji_id)
            if getattr(e, "url", None):
                item["url"] = str(e.url)
            if getattr(e, "language", None):
                item["language"] = str(e.language)
            if getattr(e, "user", None):
                item["user_id"] = int(e.user.id)
            out.append(item)
        except Exception:
            continue
    return out

def deserialize_telethon_entities(raw_entities):
    if not raw_entities:
        return None
    result = []
    for e in raw_entities:
        try:
            etype = e.get("type")
            off = int(e.get("offset", 0))
            ln = int(e.get("length", 0))
            if etype == "custom_emoji" and e.get("custom_emoji_id"):
                result.append(MessageEntityCustomEmoji(offset=off, length=ln, document_id=int(e["custom_emoji_id"])))
            elif etype == "bold":
                result.append(MessageEntityBold(offset=off, length=ln))
            elif etype == "italic":
                result.append(MessageEntityItalic(offset=off, length=ln))
            elif etype == "code":
                result.append(MessageEntityCode(offset=off, length=ln))
            elif etype == "pre":
                result.append(MessageEntityPre(offset=off, length=ln, language=e.get("language") or ""))
            elif etype == "underline":
                result.append(MessageEntityUnderline(offset=off, length=ln))
            elif etype == "strikethrough":
                result.append(MessageEntityStrike(offset=off, length=ln))
            elif etype == "spoiler":
                result.append(MessageEntitySpoiler(offset=off, length=ln))
            elif etype == "text_link" and e.get("url"):
                result.append(MessageEntityTextUrl(offset=off, length=ln, url=e["url"]))
            elif etype == "text_mention" and e.get("user_id"):
                result.append(MessageEntityTextUrl(offset=off, length=ln, url=f"tg://user?id={e['user_id']}"))
            elif etype == "url":
                result.append(MessageEntityUrl(offset=off, length=ln))
            elif etype == "mention":
                result.append(MessageEntityMention(offset=off, length=ln))
            elif etype == "hashtag":
                result.append(MessageEntityHashtag(offset=off, length=ln))
            elif etype == "cashtag":
                result.append(MessageEntityCashtag(offset=off, length=ln))
            elif etype == "email":
                result.append(MessageEntityEmail(offset=off, length=ln))
            elif etype == "phone_number":
                result.append(MessageEntityPhone(offset=off, length=ln))
            elif etype == "bot_command":
                result.append(MessageEntityBotCommand(offset=off, length=ln))
            elif etype in ("blockquote", "expandable_blockquote") and MessageEntityBlockquote is not None:
                if etype == "expandable_blockquote":
                    try:
                        result.append(MessageEntityBlockquote(offset=off, length=ln, collapsed=True))
                    except TypeError:
                        result.append(MessageEntityBlockquote(offset=off, length=ln))
                else:
                    result.append(MessageEntityBlockquote(offset=off, length=ln))
        except Exception:
            continue
    return result if result else None

def deserialize_aiogram_entities(raw_entities, strip_custom_emoji=False):
    if not raw_entities:
        return None
    result = []
    for e in raw_entities:
        try:
            etype = e.get("type")
            if strip_custom_emoji and etype == "custom_emoji":
                continue
            kw = {
                "type": etype,
                "offset": int(e.get("offset", 0)),
                "length": int(e.get("length", 0)),
            }
            if e.get("custom_emoji_id"):
                kw["custom_emoji_id"] = str(e["custom_emoji_id"])
            if e.get("url"):
                kw["url"] = str(e["url"])
            if e.get("language"):
                kw["language"] = str(e["language"])
            if e.get("user_id"):
                kw["user"] = AiogramUser(id=int(e["user_id"]), is_bot=False, first_name="User")
            result.append(MessageEntity(**kw))
        except Exception:
            continue
    return result if result else None

# ── UTF-16 SAFE MESSAGE HELPERS (No Unnecessary Splitting + Premium Emoji Safe) ──
MAX_TEXT_LEN = 4096
MAX_CAPTION_LEN = 1024

def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2 if s else 0

def _py_to_utf16_map(s: str) -> list[int]:
    m = [0] * (len(s) + 1)
    u = 0
    for idx, ch in enumerate(s):
        u += 2 if ord(ch) > 0xFFFF else 1
        m[idx + 1] = u
    return m

def _clone_entity(e, new_offset, new_length):
    try:
        if isinstance(e, MessageEntityCustomEmoji):
            return MessageEntityCustomEmoji(new_offset, new_length, e.document_id)
        if isinstance(e, MessageEntityTextUrl):
            return MessageEntityTextUrl(new_offset, new_length, e.url)
        if isinstance(e, MessageEntityPre):
            return MessageEntityPre(new_offset, new_length, e.language)
        if MessageEntityBlockquote is not None and isinstance(e, MessageEntityBlockquote):
            try:
                return MessageEntityBlockquote(
                    new_offset, new_length, collapsed=getattr(e, "collapsed", False)
                )
            except TypeError:
                return MessageEntityBlockquote(new_offset, new_length)
        return type(e)(new_offset, new_length)
    except Exception:
        return None

def _clone_entities(entities, strip_custom_emoji=False):
    if not entities:
        return None
    out = []
    for e in entities:
        if strip_custom_emoji and isinstance(e, MessageEntityCustomEmoji):
            continue
        ce = _clone_entity(e, e.offset, e.length)
        if ce:
            out.append(ce)
    return out if out else None

def split_message(text, entities, max_len):
    if not text:
        return [("", None)]
    if utf16_len(text) <= max_len:
        return [(text, _clone_entities(entities))]

    u_map = _py_to_utf16_map(text)
    parts = []
    pos = 0
    n = len(text)
    while pos < n:
        start_u = u_map[pos]
        target_u = start_u + max_len
        if u_map[-1] <= target_u:
            end = n
        else:
            lo, hi = pos + 1, n
            best = pos + 1
            while lo <= hi:
                mid = (lo + hi) // 2
                if u_map[mid] <= target_u:
                    best = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best > pos + 1:
                nl = text.rfind("\n", pos, best)
                if nl > pos:
                    end = nl + 1
                else:
                    sp = text.rfind(" ", pos, best)
                    end = (sp + 1) if sp > pos else best
            else:
                end = best
            if entities:
                cand_u = u_map[end]
                for e in entities:
                    if isinstance(e, MessageEntityCustomEmoji):
                        es, ee = e.offset, e.offset + e.length
                        if es < cand_u < ee and es > start_u:
                            while end > pos + 1 and u_map[end] > es:
                                end -= 1
                            cand_u = u_map[end]
            end = max(end, pos + 1)

        end_u = u_map[end]
        chunk = text[pos:end]
        chunk_ents = []
        if entities:
            for e in entities:
                s = e.offset
                e_end = e.offset + e.length
                if e_end <= start_u or s >= end_u:
                    continue
                if isinstance(e, MessageEntityCustomEmoji) and (s < start_u or e_end > end_u):
                    continue
                ns = max(s, start_u) - start_u
                ne = min(e_end, end_u) - start_u
                if ne <= ns:
                    continue
                ce = _clone_entity(e, ns, ne - ns)
                if ce:
                    chunk_ents.append(ce)
        parts.append((chunk, chunk_ents if chunk_ents else None))
        pos = end
    return parts

def split_raw_message(text: str, raw_entities: list, max_len: int):
    if not text:
        return [("", [])]
    if utf16_len(text) <= max_len:
        return [(text, [dict(e) for e in (raw_entities or [])])]

    u_map = _py_to_utf16_map(text)
    ents_in = [dict(e) for e in (raw_entities or [])]
    parts = []
    pos = 0
    n = len(text)
    while pos < n:
        start_u = u_map[pos]
        target_u = start_u + max_len
        if u_map[-1] <= target_u:
            end = n
        else:
            lo, hi = pos + 1, n
            best = pos + 1
            while lo <= hi:
                mid = (lo + hi) // 2
                if u_map[mid] <= target_u:
                    best = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best > pos + 1:
                nl = text.rfind("\n", pos, best)
                if nl > pos:
                    end = nl + 1
                else:
                    sp = text.rfind(" ", pos, best)
                    end = (sp + 1) if sp > pos else best
            else:
                end = best
            if ents_in:
                cand_u = u_map[end]
                for e in ents_in:
                    if e.get("type") == "custom_emoji":
                        es = int(e.get("offset", 0))
                        ee = es + int(e.get("length", 0))
                        if es < cand_u < ee and es > start_u:
                            while end > pos + 1 and u_map[end] > es:
                                end -= 1
                            cand_u = u_map[end]
            end = max(end, pos + 1)

        end_u = u_map[end]
        chunk = text[pos:end]
        chunk_ents = []
        for e in ents_in:
            s = int(e.get("offset", 0))
            e_end = s + int(e.get("length", 0))
            if e_end <= start_u or s >= end_u:
                continue
            if e.get("type") == "custom_emoji" and (s < start_u or e_end > end_u):
                continue
            ns = max(s, start_u) - start_u
            ne = min(e_end, end_u) - start_u
            if ne <= ns:
                continue
            ne_ent = dict(e)
            ne_ent["offset"] = ns
            ne_ent["length"] = ne - ns
            chunk_ents.append(ne_ent)
        parts.append((chunk, chunk_ents))
        pos = end
    return parts

# ── KEYBOARDS ──
def kb_start():
    return _kb(
        [ibtn("Channel Control", callback_data="channel", icon=BTN["channel"]),
         ibtn("User Hub", callback_data="user_hub", icon=BTN["user_hub"])],
        [ibtn("Marketing Hub", callback_data="marketing", style="success", icon=BTN["marketing"])],
        [ibtn("Chat Monitor", callback_data="chat_monitor", icon=BTN["chat_monitor"]),
         ibtn("Master Control", callback_data="master_control", icon=BTN["master"])],
        [ibtn("Access & Subscription", callback_data="access_sub", style="success", icon=BTN["access"])]
    )

def kb_cc(uid):
    rows = [
        [ibtn("Channel Fetch", callback_data="cc:fetch", icon=CC_ICON["fetch"]),
         ibtn("Requests Accept", callback_data="cc:accept", icon=CC_ICON["accept"])],
        [ibtn("Join Request DM", callback_data="cc:joindm", icon=CC_ICON["joindm"])],
        [ibtn("Channel Cleaner", callback_data="cc:cleaner", icon=CC_ICON["cleaner"]),
         ibtn("Pro Setup", callback_data="cc:newdm", icon=CC_ICON["newdm"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])]
    ]
    return _kb(*rows)

def kb_fetch_final():
    return _kb([ibtn("Back to Channel Control", callback_data="channel", icon=ACC["back"])])

def kb_login_start():
    return _kb(
        [ibtn("Login Telegram Account (Safe Numpad)", callback_data="acc:login", style="success", icon=ACC["login"])],
        [ibtn("Login with Session String (Zero-Risk)", callback_data="acc:login_session", style="primary", icon=ACC["check2"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])]
    )

def kb_otp_pad(entered: str = ""):
    can_submit = len(entered) >= 5
    return _kb(
        [ibtn("1", callback_data="otp:d:1"), ibtn("2", callback_data="otp:d:2"), ibtn("3", callback_data="otp:d:3")],
        [ibtn("4", callback_data="otp:d:4"), ibtn("5", callback_data="otp:d:5"), ibtn("6", callback_data="otp:d:6")],
        [ibtn("7", callback_data="otp:d:7"), ibtn("8", callback_data="otp:d:8"), ibtn("9", callback_data="otp:d:9")],
        [ibtn("Clear", callback_data="otp:clear", style="danger"), ibtn("0", callback_data="otp:d:0"), ibtn("⌫", callback_data="otp:back", style="primary")],
        [ibtn("Verify Code" if can_submit else "Enter 5+ Digits Above", callback_data="otp:submit",
              style="success" if can_submit else "primary", icon=ACC["success"] if can_submit else ACC["gear"])],
        [ibtn("Resend Code", callback_data="otp:resend", style="primary", icon=ACC["refresh"]),
         ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["stop"])]
    )

def kb_account():
    return _kb(
        [ibtn("Refresh Status", callback_data="access_sub", icon=ACC["refresh"])],
        [ibtn("Remove Account", callback_data="acc:remove", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])]
    )

def kb_account_required():
    return _kb(
        [ibtn("Login Now (Safe Numpad)", callback_data="acc:login", style="success", icon=ACC["login"])],
        [ibtn("Login with Session String", callback_data="acc:login_session", style="primary", icon=ACC["check2"])],
        [ibtn("Access & Subscription", callback_data="access_sub", icon=BTN["access"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])]
    )

def kb_accept_cancel():
    return _kb([ibtn("Cancel", callback_data="channel", style="danger", icon=ACC["stop"])])

def kb_jrdm_cancel():
    return _kb([ibtn("Cancel", callback_data="channel", style="danger", icon=ACC["stop"])])

def kb_cleaner_confirm():
    return _kb(
        [ibtn("CONFIRM & CLEAN", callback_data="clean:confirm", style="danger", icon=ACC["trash"])],
        [ibtn("Cancel", callback_data="channel", style="primary", icon=ACC["stop"])]
    )

def kb_cleaner_cancel():
    return _kb([ibtn("Cancel", callback_data="channel", style="danger", icon=ACC["stop"])])

def kb_pro_setup(uid):
    channels = get_pro_channels(uid)
    has_ch = bool(channels)
    rows = [
        [ibtn("Channel Verify & Setup", callback_data="pro:verify",
              style="success" if has_ch else "primary",
              icon=ACC["success"] if has_ch else ACC["globe"])]
    ]
    for cid_str, ch in channels.items():
        req_on = is_pro_task_running(uid, cid_str, "req_dm")
        left_on = is_pro_task_running(uid, cid_str, "left_dm")
        active = req_on or left_on
        cname = (ch.get("name") or "Channel")[:28]
        tags = []
        if req_on:
            tags.append("REQ")
        if left_on:
            tags.append("LEFT")
        suffix = f" [{'+'.join(tags)}]" if tags else ""
        rows.append([
            ibtn(f"{cname}{suffix}",
                 callback_data=f"pro:ch:{cid_str}",
                 style="success" if active else "primary",
                 icon=ACC["success"] if active else CC_ICON["newdm"])
        ])
    rows.append([ibtn("Back to Channel Control", callback_data="channel",
                      style="primary", icon=ACC["back"])])
    return _kb(*rows)

def kb_pro_channel_panel(uid, cid):
    cid_str = str(cid)
    req_on = is_pro_task_running(uid, cid_str, "req_dm")
    left_on = is_pro_task_running(uid, cid_str, "left_dm")
    return _kb(
        [ibtn("Re-Verify Channel", callback_data=f"pro:reverify:{cid_str}",
              style="success", icon=ACC["success"])],
        [ibtn("ON-REQ-DM", callback_data=f"pro:mode:{cid_str}:req_dm",
              style="success" if req_on else "primary",
              icon=CC_ICON["joindm"]),
         ibtn("ON-LEFT-DM", callback_data=f"pro:mode:{cid_str}:left_dm",
              style="success" if left_on else "primary",
              icon=ACC["rocket"])],
        [ibtn("Remove Channel", callback_data=f"pro:del:{cid_str}",
              style="danger", icon=ACC["trash"]),
         ibtn("Back to Pro Setup", callback_data="pro:home",
              style="primary", icon=ACC["back"])]
    )

def kb_pro_verify_prompt(uid=None):
    rows = []
    if uid is not None:
        existing = get_pro_channels(uid)
        bot_chats = load_bot_chats()
        for cid_str, bc in list(bot_chats.items())[-5:]:
            if cid_str not in existing and bc.get("added_by") == uid:
                title = (bc.get("title") or "Channel")[:28]
                rows.append([ibtn(f"Bot Admin: {title}", callback_data=f"pro:pick:{cid_str}",
                                  style="success", icon=ACC["success"])])
    rows.append([ibtn("Cancel", callback_data="pro:home", style="danger", icon=ACC["stop"])])
    return _kb(*rows)

def kb_pro_verify_done(cid):
    cid_str = str(cid)
    return _kb(
        [ibtn("ON-REQ-DM", callback_data=f"pro:mode:{cid_str}:req_dm", style="primary", icon=CC_ICON["joindm"]),
         ibtn("ON-LEFT-DM", callback_data=f"pro:mode:{cid_str}:left_dm", style="primary", icon=ACC["rocket"])],
        [ibtn("Open Channel", callback_data=f"pro:ch:{cid_str}", style="success", icon=CC_ICON["newdm"]),
         ibtn("All Channels", callback_data="pro:home", style="primary", icon=ACC["globe"])]
    )

def kb_pro_dm_panel(uid, cid, mode):
    cid_str = str(cid)
    running = is_pro_task_running(uid, cid_str, mode)
    ch = get_pro_channel(uid, cid_str) or {}
    cfg = ch.get(mode) or _default_pro_mode(mode)
    has_msg = bool(cfg.get("msg_type"))
    alerts_on = bool(cfg.get("alerts", True))
    label = "ON-REQ-DM" if mode == "req_dm" else "ON-LEFT-DM"
    toggle_btn = (
        ibtn(f"Stop {label}", callback_data=f"pro:stop:{cid_str}:{mode}", style="danger", icon=ACC["stop"])
        if running else
        ibtn(f"Start {label}", callback_data=f"pro:start:{cid_str}:{mode}", style="success", icon=ACC["rocket"])
    )
    msg_btn = ibtn("Edit DM Message" if has_msg else "Set DM Message",
                   callback_data=f"pro:setmsg:{cid_str}:{mode}", style="primary", icon=CC_ICON["newdm"])
    return _kb(
        [toggle_btn],
        [msg_btn, ibtn("Refresh", callback_data=f"pro:mode:{cid_str}:{mode}", style="primary", icon=ACC["refresh"])],
        [ibtn(f"Alerts: {'ON' if alerts_on else 'OFF'}",
              callback_data=f"pro:alerts:{cid_str}:{mode}",
              style="success" if alerts_on else "danger",
              icon=ACC["star"]),
         ibtn("Reset Stats", callback_data=f"pro:reset:{cid_str}:{mode}", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Channel", callback_data=f"pro:ch:{cid_str}", style="primary", icon=ACC["back"])]
    )

def kb_pro_cancel(back_cb="pro:home"):
    return _kb([ibtn("Cancel", callback_data=back_cb, style="danger", icon=ACC["stop"])])

def kb_admin():
    s = load_settings()
    users = load_users()
    unread = get_unread_notif_count()
    restricted_cnt = sum(1 for u in users.values() if isinstance(u, dict) and (u.get("banned") or u.get("paused")))
    sec = ibtn("Security: ON", callback_data="adm:sec", style="success", icon=ACC["check2"]) if s["security"] \
        else ibtn("Security: OFF", callback_data="adm:sec", style="danger", icon=ACC["stop"])
    pse = ibtn("Resume Bot", callback_data="adm:pause", style="success", icon=ACC["rocket"]) if s["paused"] \
        else ibtn("Pause Bot", callback_data="adm:pause", style="danger", icon=ACC["stop"])
    fwd = ibtn("Forward: ON", callback_data="adm:fwd", style="success", icon=ACC["success"]) if s["protect_forward"] \
        else ibtn("Forward: OFF", callback_data="adm:fwd", style="danger", icon=ACC["gear"])
    cpy = ibtn("Copy: ON", callback_data="adm:cpy", style="success", icon=ACC["success"]) if s["protect_copy"] \
        else ibtn("Copy: OFF", callback_data="adm:cpy", style="danger", icon=ACC["gear"])
    dwn = ibtn("Download: ON", callback_data="adm:dwn", style="success", icon=ACC["success"]) if s["protect_download"] \
        else ibtn("Download: OFF", callback_data="adm:dwn", style="danger", icon=ACC["gear"])
    fsub_on = bool(s.get("fsub_enabled"))
    fsub_btn = ibtn(
        f"Force Channel Join: {'ON' if fsub_on else 'OFF'}",
        callback_data="adm:fsub",
        style="success" if fsub_on else "primary",
        icon=BTN["channel"],
    )
    notif_lbl = f"Notifications ({unread} new)" if unread else "Notifications"
    rest_lbl = f"Banned & Paused ({restricted_cnt})" if restricted_cnt else "Banned & Paused Users"
    return _kb(
        [sec, pse],
        [fwd, cpy, dwn],
        [fsub_btn],
        [ibtn("Broadcast to Users", callback_data="adm:broadcast", style="success", icon=ACC["rocket"])],
        [ibtn(notif_lbl, callback_data="adm:notifs:0",
              style="success" if unread else "primary", icon=ACC["new"])],
        [ibtn("View & Manage Users", callback_data="adm:users:0", style="primary", icon=ACC["user"]),
         ibtn("Search User", callback_data="adm:search_user", style="primary", icon=ACC["globe"])],
        [ibtn(rest_lbl, callback_data="adm:restricted:0",
              style="danger" if restricted_cnt else "primary", icon=ACC["stop"])],
        [ibtn("Refresh", callback_data="adm:home", style="primary", icon=ACC["refresh"])])

def kb_admin_bc_cancel():
    return _kb([ibtn("Cancel", callback_data="adm:home", style="danger", icon=ACC["stop"])])

def kb_admin_bc_confirm():
    return _kb(
        [ibtn("CONFIRM & SEND TO ALL", callback_data="adm:bc_go", style="success", icon=ACC["rocket"])],
        [ibtn("Cancel", callback_data="adm:home", style="danger", icon=ACC["stop"])]
    )

def kb_admin_notifications(page, total_pages, has_items):
    rows = []
    nav = []
    if page > 0:
        nav.append(ibtn("Prev", callback_data=f"adm:notifs:{page - 1}", style="primary"))
    if page + 1 < total_pages:
        nav.append(ibtn("Next", callback_data=f"adm:notifs:{page + 1}", style="primary"))
    if nav:
        rows.append(nav)
    act = [ibtn("Refresh", callback_data=f"adm:notifs:{page}", style="primary", icon=ACC["refresh"])]
    if has_items:
        act.append(ibtn("Clear All", callback_data="adm:clear_notifs", style="danger", icon=ACC["trash"]))
    rows.append(act)
    rows.append([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])])
    return _kb(*rows)

# ── USER HUB KEYBOARDS ──
def kb_user_hub():
    return _kb(
        [ibtn("Get ID", callback_data="uh:getid", style="primary", icon=ACC["globe"]),
         ibtn("Find Emoji ID", callback_data="uh:emoji", style="primary", icon=ACC["gem"])],
        [ibtn("Account Analyse", callback_data="uh:analyse", style="success", icon=ACC["user"]),
         ibtn("Clean Data", callback_data="uh:clean", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", style="primary", icon=ACC["back"])]
    )

def kb_uh_getid():
    return _kb(
        [ibtn("Bot Channels", callback_data="uh:pickch:0", style="primary", icon=BTN["channel"])],
        [ibtn("Back to User Hub", callback_data="user_hub", style="primary", icon=ACC["back"])]
    )

def kb_uh_emoji(extra_packs=None):
    rows = []
    for pname in (extra_packs or [])[:4]:
        short = str(pname)[:40]
        rows.append([ibtn(f"Full Pack: {short[:22]}", callback_data=f"uh:emojipack:{short}", style="success", icon=ACC["gem"])])
    rows.append([ibtn("Back to User Hub", callback_data="user_hub", style="primary", icon=ACC["back"])])
    return _kb(*rows)

def kb_uh_native_picker():
    def _req_users_btn(label, req_id, is_bot):
        if KeyboardButtonRequestUsers is not None:
            for kw in (
                {"request_id": req_id, "user_is_bot": is_bot, "max_quantity": 1, "request_name": True, "request_username": True},
                {"request_id": req_id, "user_is_bot": is_bot, "max_quantity": 1},
            ):
                try:
                    return KeyboardButton(text=label, request_users=KeyboardButtonRequestUsers(**kw))
                except Exception:
                    continue
        if KeyboardButtonRequestUser is not None:
            try:
                return KeyboardButton(text=label, request_user=KeyboardButtonRequestUser(request_id=req_id, user_is_bot=is_bot))
            except Exception:
                pass
        return None

    def _req_chat_btn(label, req_id, is_channel):
        if KeyboardButtonRequestChat is not None:
            for kw in (
                {"request_id": req_id, "chat_is_channel": is_channel, "request_title": True, "request_username": True},
                {"request_id": req_id, "chat_is_channel": is_channel},
            ):
                try:
                    return KeyboardButton(text=label, request_chat=KeyboardButtonRequestChat(**kw))
                except Exception:
                    continue
        return None

    rows = []
    r1 = [b for b in (_req_users_btn("👤 Select User", 101, False), _req_users_btn("🤖 Select Bot", 102, True)) if b]
    r2 = [b for b in (_req_chat_btn("📢 Select Channel", 103, True), _req_chat_btn("👥 Select Group", 104, False)) if b]
    if r1:
        rows.append(r1)
    if r2:
        rows.append(r2)
    rows.append([KeyboardButton(text="❌ Close Picker")])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="Send @username, link, ID, or forward a post..."
    )

def kb_uh_pick_channel(items, page=0, per_page=8):
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = items[page * per_page:(page + 1) * per_page]
    rows = []
    for it in chunk:
        title = (it.get("title") or "Channel")[:28]
        rows.append([ibtn(title, callback_data=f"uh:showch:{it['cid']}",
                          style="primary", icon=BTN["channel"])])
    nav = []
    if page > 0:
        nav.append(ibtn("Prev", callback_data=f"uh:pickch:{page - 1}", style="primary"))
    if page + 1 < total_pages:
        nav.append(ibtn("Next", callback_data=f"uh:pickch:{page + 1}", style="primary"))
    if nav:
        rows.append(nav)
    rows.append([ibtn("Back to Get ID", callback_data="uh:getid", style="primary", icon=ACC["back"])])
    return _kb(*rows)

def kb_uh_analyse_done():
    return _kb(
        [ibtn("Refresh Analysis", callback_data="uh:analyse", style="success", icon=ACC["refresh"])],
        [ibtn("Back to User Hub", callback_data="user_hub", style="primary", icon=ACC["back"])]
    )

def kb_uh_clean_confirm():
    return _kb(
        [ibtn("CONFIRM & CLEAN ALL", callback_data="uh:clean_go:all", style="danger", icon=ACC["trash"])],
        [ibtn("Chats & Bots Only", callback_data="uh:clean_go:chats", style="primary", icon=ACC["user"]),
         ibtn("Groups & Channels", callback_data="uh:clean_go:gc", style="primary", icon=BTN["channel"])],
        [ibtn("Cancel", callback_data="user_hub", style="success", icon=ACC["stop"])]
    )

def kb_uh_back():
    return _kb([ibtn("Back to User Hub", callback_data="user_hub", style="primary", icon=ACC["back"])])

# ── MESSAGES ──
def build_start(user, info):
    fn = html.escape(info.get("first_name") or user.first_name or "User")
    un = f"@{info['username']}" if info.get("username") else "Not Set"
    sub = html.escape(info.get("plan", FREE_PLAN))
    acc_status = f"{emo('check','✅')} Granted" if has_pro_access(user.id) else f"{emo('fire','🔒')} Not Granted"
    return _q(
        f"<b>Welcome, {fn}!</b> {emo('glow','🌟')}\n\n"
        f"{emo('user','👤')} <b>Name:</b> {fn}\n"
        f"{emo('gear','⚙️')} <b>User ID:</b> <code>{user.id}</code>\n"
        f"{emo('check2','✅')} <b>Username:</b> {un}\n"
        f"{emo('rocket','🚀')} <b>Joined:</b> {info.get('join_date','—')}\n"
        f"{emo('gem','💎')} <b>Subscription:</b> {sub}\n"
        f"{emo('check2','🔐')} <b>Access:</b> {acc_status}\n\n"
        f"{emo('fire','🔥')} <b>Platform:</b> Telegram Management &amp; Automation\n"
        f"{emo('gem','💎')} <b>Services:</b> Channel Management, User Management, Marketing, Chat Monitoring &amp; More.\n\n"
        f"{emo('new','🆕')} <b>Thank you for choosing our platform!</b>\n\n"
        f"{emo('wave','👋')} <b>We appreciate your support. Enjoy managing and growing your Telegram network with us.</b>\n"
        f"{SEP}\n{emo('globe','🌍')} <b>THANKS FOR USING OUR BOT!</b>\n"
        f"{emo('rocket','🚀')} <b>Stay Connected. Stay Ahead.</b>")

def build_verify(state, fn="", uid="", pct=0, status_line="Verifying your access permissions..."):
    if state == "progress":
        f = int(10 * pct / 100)
        bar = "█" * f + "░" * (10 - f)
        return _q(
            f"{emoA('v1','✔️')} <b>CHANNEL SYSTEM – ACCESS VERIFICATION</b>\n{SEP}\n"
            f"{emoA('v2','✈️')} <b>User:</b> {fn}\n"
            f"{emoA('v3','💕')} <b>User ID:</b> <code>{uid}</code>\n"
            f"{emoA('v4','⚙️')} <b>{status_line}</b>\n"
            f"                   [{bar}] <b>{pct}%</b>\n"
            f"{emoA('v5','⏺️')} <b>Fetching live authorization &amp; Pro Plan status...</b>\n"
            f"{SEP}\n{emoA('v6','⚪️')} <b>Powered by TELEGRAM MARKETING BOT</b>")
    if state == "granted":
        return _q(
            f"{emoA('v1','✅')} <b>ACCESS GRANTED</b>\n{SEP}\n"
            f"{emoA('v2','🎉')} <b>Your Access &amp; Pro Plan have been successfully verified!</b>\n"
            f"{emoA('v3','🔓')} <b>All authorized channel management features are now available.</b>\n"
            f"{emoA('v4','📢')} <b>Select an option below to continue.</b>\n"
            f"{SEP}\n{emoA('v5','⚡️')} <b>Enjoy your premium experience!</b>")
    return _q(
        f"{emoA('v1','🔒')} <b>ACCESS DENIED</b>\n{SEP}\n"
        f"{emoA('v2','❌')} <b>You don't have Access &amp; Pro Plan to open this tool.</b>\n"
        f"{emoA('v3','⚠️')} <b>Only admin-authorized users with an active Pro Plan can use tools.</b>\n"
        f"{emo('gear','⚙️')} <b>Step 1:</b> Open <b>Access &amp; Subscription</b> and log in your Telegram account.\n"
        f"{emo('rocket','🚀')} <b>Step 2:</b> Contact the administrator to grant <b>Access + PRO Plan</b>.\n"
        f"{emo('fire','🔥')} <b>Once both Access &amp; PRO Plan are active, all tools unlock.</b>\n"
        f"{SEP}\n{emoA('v5','🔐')} <b>Access is controlled by the administrator.</b>")

async def run_verification(cb):
    u = cb.from_user
    if u.id in VERIFYING_USERS:
        return
    VERIFYING_USERS.add(u.id)
    try:
        fn = html.escape(u.first_name or "User")
        steps = [
            (10, "Connecting to live authorization server..."),
            (25, "Fetching user access permissions..."),
            (45, "Checking Pro Plan subscription status..."),
            (65, "Validating account &amp; security clearance..."),
            (85, "Syncing live profile permissions..."),
        ]
        for pct, msg_txt in steps:
            try:
                await safe_edit(cb, build_verify("progress", fn, u.id, pct, msg_txt))
            except Exception:
                pass
            await asyncio.sleep(0.35)
        try:
            await safe_edit(cb, build_verify("progress", fn, u.id, 100, "Verification complete!"))
        except Exception:
            pass
        await asyncio.sleep(0.4)
        try:
            await safe_edit(cb, build_verify("granted" if has_pro_access(u.id) else "denied"))
        except Exception:
            pass
        await asyncio.sleep(2)
        info = register_user(u)
        try:
            await safe_edit(cb, build_start(u, info), kb_start())
        except Exception:
            pass
    finally:
        VERIFYING_USERS.discard(u.id)

def build_cc(uid):
    d = get_channel(uid)
    st = (f"{emoP('check','✅')} <b>Connected:</b> {html.escape(str(d.get('name','—')))} "
          f"<b>(<code>{d.get('id','—')}</code>)</b>") if d else \
         f"{emoP('fire2','🔥')} <b>No channel connected — use Channel Fetch first</b>"
    return _q(
        f"{emoP('briefcase','💼')} <b>PRO CHANNEL CONTROL</b> {emoP('fire1','🔥')}\n{SEP}\n"
        f"{emoP('check','✅')} <b>Access:</b> ACTIVE\n"
        f"{emoP('swirl','🌀')} <b>Plan:</b> PRO\n"
        f"{emoP('wine','🍷')} <b>Permissions:</b> FULL ACCESS\n"
        f"{st}\n{SEP}\n"
        f"{emoP('card','💳')} <b>CHANNEL MANAGEMENT FEATURES</b>\n"
        f"<b>Select a feature to continue:</b>")

def build_feature(name):
    return _q(
        f"{emoA('v1','✅')} <b>{name.upper()}</b>\n{SEP}\n"
        f"{emoA('v3','🔓')} <b>Access verified — you are inside this module.</b>\n"
        f"{emoA('v4','📢')} <b>This module is being set up.</b>\n"
        f"{SEP}\n{emoA('v5','⚡️')} <b>Enjoy your premium experience!</b>")

def build_fetch_help():
    return _q(
        f"{emoF('title','💎')} <b>CHANNEL FETCH &amp; ANALYSIS</b>\n{SEP}\n"
        f"<b>Connect your Telegram channel to access detailed info, member statistics, "
        f"join request data and channel analytics.</b>\n"
        f"{emoF('step','✈️')} <b>Step 1:</b> Ensure your linked account is member/admin of the channel.\n"
        f"{emoF('step','✈️')} <b>Step 2:</b> Send any of these formats:\n"
        f"• <code>@channelusername</code> <b>(Public)</b>\n"
        f"• <code>https://t.me/channelusername</code>\n"
        f"• <code>-1001234567890</code> <b>(Private numeric ID)</b>\n"
        f"• <code>https://t.me/+invite</code> <b>(Private invite — must be joined)</b>\n\n"
        f"{emoF('sound','🔊')} <b>Your channel will be fully analyzed with your own account.</b>\n"
        f"{SEP}\n{emoF('party','🎊')} <b>Send your Telegram Channel Link to continue.</b>")

def build_verifying(step):
    lines = [f"{emoV('diamond','💠')} <b>{s}</b>" if i < step else f"⚪️ <b>{s}</b>"
             for i, s in enumerate(VERIFY_STEPS)]
    return _q(f"{emoV('title','🎊')} <b>ANALYZING CHANNEL</b>\n{SEP}\n" +
              "\n".join(lines) + "\n<b>Please wait while we analyze your channel.</b>\n" + SEP)

def _fmt(v, fb="N/A"):
    return f"{v:,}" if isinstance(v, int) and v >= 0 else fb

def _pending(v):
    if v is None: return "<b>Requires admin rights</b>"
    if isinstance(v, int): return f"<b>{v:,}</b>"
    return f"<b>{html.escape(str(v))}</b>"

def build_success(d):
    return _q(
        f"{emoS('title','✈️')} <b>CHANNEL CONNECTED &amp; ANALYZED</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{d.get('id','—')}</code>\n"
        f"{emoS('gear','⚙️')} <b>Link:</b> {html.escape(str(d.get('link','—')))}\n"
        f"{emoS('gem','💎')} <b>Members:</b> {_fmt(d.get('members'))}\n"
        f"{emoS('fire','🔥')} <b>Pending Requests:</b> {_pending(d.get('pending_requests'))}\n"
        f"{SEP}\n{emoS('red','🔴')} <b>Channel fully analyzed with your account.</b>")

# ── ACCEPT MESSAGES ──
def build_accept_link():
    return _q(
        f"{emoA('v1','✅')} <b>REQUESTS ACCEPT — STEP 1</b>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send your channel link to fetch pending join requests:</b>\n"
        f"• <code>@channelusername</code> <b>(Public)</b>\n"
        f"• <code>https://t.me/channelusername</code>\n"
        f"• <code>-1001234567890</code> <b>(Private)</b>\n"
        f"• <code>https://t.me/+invite</code> <b>(must be joined)</b>\n\n"
        f"{emo('fire','⚠️')} <b>You must be admin of the channel with 'Add Users' permission.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel anytime to abort.</b>")

def build_accept_count(d, pending):
    return _q(
        f"{emoA('v1','✅')} <b>CHANNEL RESOLVED</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{d.get('id','—')}</code>\n"
        f"{emoS('gem','💎')} <b>Members:</b> {_fmt(d.get('members'))}\n"
        f"{emoS('fire','🔥')} <b>Pending Requests:</b> <b>{pending:,}</b>\n"
        f"{SEP}\n"
        f"{emoF('step','✈️')} <b>STEP 2 — HOW MANY TO ACCEPT?</b>\n"
        f"• <b>Send a number</b> (e.g. <code>50</code>) — accepts that many, newest first\n"
        f"• <b>Send <code>all</code></b> — accepts every pending request (fast)\n\n"
        f"{emo('fire','⚠️')} <b>Accepted users are immediately added to the channel.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel to abort.</b>")

def build_accept_processing(count):
    return _q(
        f"{emoV('title','🎊')} <b>ACCEPTING REQUESTS</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Processing {count:,} request(s)...</b>\n"
        f"{emo('gear','⚙️')} <b>Please wait — this may take a few seconds.</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Powered by your own Telegram account.</b>")

def build_accept_progress(done, total, approved, failed):
    return _q(
        f"{emoV('title','🎊')} <b>ACCEPTING REQUESTS</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Progress:</b> {done:,}/{total:,}\n"
        f"{emo('check','✅')} <b>Approved:</b> {approved:,}\n"
        f"{emo('fire','❌')} <b>Failed:</b> {failed:,}\n"
        f"{SEP}\n{emo('gear','⚙️')} <b>Please wait...</b>")

def build_accept_done(d, approved, failed, remaining):
    rem_str = f"<b>{remaining:,}</b>" if isinstance(remaining, int) else f"<b>{remaining}</b>"
    return _q(
        f"{emoF('party','🎉')} <b>REQUESTS ACCEPTED</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emo('check','✅')} <b>Approved:</b> <b>{approved:,}</b>\n"
        f"{emo('fire','❌')} <b>Failed:</b> <b>{failed:,}</b>\n"
        f"{emo('new','📨')} <b>Remaining Pending:</b> {rem_str}\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>All approved users have been added to the channel.</b>")

# ── JOIN REQUEST DM MESSAGES ──
def build_jrdm_link():
    return _q(
        f"{emoA('v1','✅')} <b>JOIN REQUEST DM — STEP 1</b>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send the channel / group link that has pending join requests:</b>\n"
        f"• <code>@channelusername</code>\n"
        f"• <code>https://t.me/channelusername</code>\n"
        f"• <code>-1001234567890</code>\n"
        f"• <code>https://t.me/+invite</code> <b>(must be joined)</b>\n\n"
        f"{emo('fire','⚠️')} <b>Your linked account must be Admin with 'Add Users' permission.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel anytime to abort.</b>")

def build_jrdm_channel_ok(d, pending):
    return _q(
        f"{emoA('v1','✅')} <b>CHANNEL VERIFIED</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{d.get('id','—')}</code>\n"
        f"{emoS('gem','💎')} <b>Members:</b> {_fmt(d.get('members'))}\n"
        f"{emoS('fire','🔥')} <b>Pending Join Requests:</b> <b>{pending:,}</b>\n"
        f"{SEP}\n"
        f"{emoF('step','✈️')} <b>STEP 2 — SEND YOUR MESSAGE</b>\n"
        f"• Send <b>text</b> (Premium Emojis fully supported)\n"
        f"• Or send a <b>photo with caption</b> (Premium Emojis supported)\n"
        f"• <b>Long messages &amp; captions sent in ONE single DM</b> (no split)\n\n"
        f"{emo('fire','⚠️')} <b>This message will be sent as DM to every pending request user.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel to abort.</b>")

def build_jrdm_limit(pending):
    return _q(
        f"{emoA('v1','✅')} <b>MESSAGE SAVED</b>\n{SEP}\n"
        f"{emoF('step','✈️')} <b>STEP 3 — HOW MANY DMs?</b>\n"
        f"• Send a number (e.g. <code>500</code>)\n"
        f"• Or send <code>all</code> to target every pending request\n\n"
        f"{emo('fire','🔥')} <b>Available requests:</b> <b>{pending:,}</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel to abort.</b>")

def build_jrdm_processing(count):
    return _q(
        f"{emoV('title','🎊')} <b>JOIN REQUEST DM CAMPAIGN</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Preparing to send {count:,} DMs...</b>\n"
        f"{emo('gear','⚙️')} <b>Please wait — fetching users &amp; starting delivery.</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Powered by your own Telegram account.</b>")

def build_jrdm_progress(done, total, ok, failed):
    return _q(
        f"{emoV('title','🎊')} <b>JOIN REQUEST DM — LIVE</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Progress:</b> {done:,}/{total:,}\n"
        f"{emo('check','✅')} <b>Delivered:</b> {ok:,}\n"
        f"{emo('fire','❌')} <b>Failed (Privacy/Blocked):</b> {failed:,}\n"
        f"{SEP}\n{emo('gear','⚙️')} <b>Sending...</b>")

def build_jrdm_done(d, ok, failed, total, note=""):
    extra = f"\n\n{note}" if note else ""
    return _q(
        f"{emoF('party','🎉')} <b>JOIN REQUEST DM COMPLETED</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emo('check','✅')} <b>Successfully Delivered:</b> <b>{ok:,}</b>\n"
        f"{emo('fire','❌')} <b>Failed:</b> <b>{failed:,}</b>\n"
        f"{emo('new','📨')} <b>Total Processed:</b> <b>{(ok + failed):,} / {total:,}</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Campaign finished safely without spam penalty.</b>{extra}")

# ── CHANNEL CLEANER MESSAGES ──
def build_cleaner_link():
    return _q(
        f"{emoA('v1','✅')} <b>CHANNEL CLEANER — STEP 1</b>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send the channel link you want to clean:</b>\n"
        f"• <code>@channelusername</code>\n"
        f"• <code>https://t.me/channelusername</code>\n"
        f"• <code>-1001234567890</code>\n"
        f"• <code>https://t.me/+invite</code> <b>(must be joined)</b>\n\n"
        f"{emo('fire','⚠️')} <b>You must be Admin with 'Delete Messages' permission.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel anytime to abort.</b>")

def build_cleaner_details(d, total_msgs):
    kind = "Broadcast Channel" if d.get("is_public") else "Private Channel / Group"
    return _q(
        f"{emoA('v1','✅')} <b>CHANNEL CLEANER — CONFIRM</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{d.get('id','—')}</code>\n"
        f"{emoS('gear','⚙️')} <b>Link:</b> {html.escape(str(d.get('link','—')))}\n"
        f"{emoS('gem','💎')} <b>Type:</b> {kind}\n"
        f"{emo('user','👥')} <b>Total Members:</b> {_fmt(d.get('members'))}\n"
        f"{emo('fire','📨')} <b>Total Posts (approx):</b> <b>{total_msgs:,}</b>\n"
        f"{emo('new','📥')} <b>Pending Requests:</b> {_pending(d.get('pending_requests'))}\n"
        f"{SEP}\n"
        f"{emo('fire','🚨')} <b>WARNING — DESTRUCTIVE ACTION</b>\n"
        f"<b>This will PERMANENTLY delete ALL messages in this channel.</b>\n"
        f"{emo('gear','⚙️')} <b>Members and join requests are NOT affected.</b>\n"
        f"{emo('fire','⚠️')} <b>This action CANNOT be undone.</b>\n"
        f"{SEP}\n"
        f"{emo('check','✅')} <b>Click CONFIRM below to proceed, or CANCEL to abort.</b>")

def build_cleaner_fast_start():
    return _q(
        f"{emoV('title','🎊')} <b>CHANNEL CLEANER</b>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Attempting fast bulk deletion...</b>\n"
        f"{emo('rocket','🚀')} <b>Please wait while we clear the channel.</b>\n"
        f"{SEP}\n{emo('star','⭐️')} <b>Do not close this chat.</b>")

def build_cleaner_progress(processed, total, deleted, failed, elapsed):
    pct = int(processed / total * 100) if total > 0 else 100
    filled = int(12 * pct / 100)
    bar = "█" * filled + "░" * (12 - filled)
    mins = int(elapsed // 60)
    secs = int(elapsed % 60)
    return _q(
        f"{emoV('title','🎊')} <b>CHANNEL CLEANER — RUNNING</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Batches:</b> {processed:,}/{total:,} <i>({pct}%)</i>\n"
        f"                  [{bar}]\n"
        f"{emo('check','✅')} <b>Deleted:</b> {deleted:,}\n"
        f"{emo('fire','❌')} <b>Failed/Skipped:</b> {failed:,}\n"
        f"{emo('gear','⚙️')} <b>Elapsed:</b> {mins}m {secs}s\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Cleaning in progress — please wait...</b>")

def build_cleaner_done_fast(initial_max):
    return _q(
        f"{emoF('party','🎉')} <b>CHANNEL CLEANER COMPLETE</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Method:</b> Fast bulk deletion\n"
        f"{emo('rocket','🚀')} <b>Result:</b> <b>Channel is now empty</b>\n"
        f"{emo('gear','⚙️')} <b>Message range cleared:</b> 1 – {initial_max:,}\n"
        f"{SEP}\n"
        f"{emo('star','⭐️')} <b>All messages removed via admin bulk delete.</b>\n"
        f"{emo('check','✅')} <b>Members and join requests remain untouched.</b>")

def build_cleaner_done(deleted, failed, remaining):
    rem_str = f"<b>{remaining:,}</b>" if isinstance(remaining, int) else f"<b>{remaining}</b>"
    if remaining == 0:
        status = f"{emo('check','✅')} <b>Status:</b> <b>Channel fully cleaned</b>"
    else:
        status = f"{emo('fire','⚠️')} <b>Status:</b> <b>Partial — run cleaner again to finish</b>"
    return _q(
        f"{emoF('party','🎉')} <b>CHANNEL CLEANER COMPLETE</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Deleted:</b> <b>{deleted:,}</b>\n"
        f"{emo('fire','❌')} <b>Failed/Skipped:</b> <b>{failed:,}</b>\n"
        f"{emo('gear','⚙️')} <b>Remaining (max ID):</b> {rem_str}\n"
        f"{SEP}\n{status}\n"
        f"{emo('rocket','🚀')} <b>Members and join requests remain untouched.</b>")

# ── PRO SETUP MESSAGES ──
def build_pro_setup(uid):
    channels = get_pro_channels(uid)
    if channels:
        total_req_sent = sum((ch.get("req_dm") or {}).get("sent", 0) for ch in channels.values())
        total_left_sent = sum((ch.get("left_dm") or {}).get("sent", 0) for ch in channels.values())
        active_req = sum(1 for cid in channels if is_pro_task_running(uid, cid, "req_dm"))
        active_left = sum(1 for cid in channels if is_pro_task_running(uid, cid, "left_dm"))
        lines = []
        for cid, ch in list(channels.items())[:10]:
            r_on = is_pro_task_running(uid, cid, "req_dm")
            l_on = is_pro_task_running(uid, cid, "left_dm")
            r_dot = "🟢" if r_on else "⚪️"
            l_dot = "🟢" if l_on else "⚪️"
            lines.append(
                f"• <b>{html.escape(str(ch.get('name','Channel'))[:28])}</b> "
                f"<i>(REQ {r_dot} · LEFT {l_dot})</i>"
            )
        ch_block = (
            f"{emo('check','✅')} <b>Verified Channels:</b> <b>{len(channels)}</b>\n"
            + "\n".join(lines) + "\n"
            f"{SEP}\n"
            f"{emo('new','📨')} <b>ON-REQ-DM Active:</b> <b>{active_req}/{len(channels)}</b> "
            f"<i>(Total Sent: {total_req_sent:,})</i>\n"
            f"{emo('wave','👋')} <b>ON-LEFT-DM Active:</b> <b>{active_left}/{len(channels)}</b> "
            f"<i>(Total Sent: {total_left_sent:,})</i>"
        )
    else:
        ch_block = (
            f"{emo('fire','⚠️')} <b>Channels:</b> <b>No Channel Verified Yet</b>\n"
            f"{emo('gear','⚙️')} <b>Step 1:</b> Add @{BOT_USERNAME} as <b>Admin</b> in your channel(s) &amp; "
            f"click <b>Channel Verify &amp; Setup</b>.\n"
            f"{emo('check2','🤖')} <b>100% Bot-Powered:</b> <i>No personal Telegram account needed!</i>"
        )

    return _q(
        f"{emoP('briefcase','💼')} <b>PRO CHANNEL SETUP</b> {emoP('fire1','🔥')}\n{SEP}\n"
        f"{emoP('wine','🍷')} <b>Mode:</b> <b>MULTI-CHANNEL BOT AUTOMATION</b>\n"
        f"{ch_block}\n{SEP}\n"
        f"{emoP('card','💳')} <b>Select a channel button below to set custom ON-REQ-DM &amp; ON-LEFT-DM messages, "
        f"or add another channel:</b>")

def build_pro_channel_panel(uid, cid):
    ch = get_pro_channel(uid, cid)
    if not ch:
        return build_pro_setup(uid)
    req_cfg = ch.get("req_dm") or _default_pro_mode("req_dm")
    left_cfg = ch.get("left_dm") or _default_pro_mode("left_dm")
    req_run = is_pro_task_running(uid, cid, "req_dm")
    left_run = is_pro_task_running(uid, cid, "left_dm")

    req_state = (f"{emo('glow','🟢')} <b>LIVE RUNNING</b>" if req_run else
                 (f"{emo('check2','🟡')} <b>READY (PAUSED)</b>" if req_cfg.get("msg_type") else
                  f"{emo('fire','🔴')} <b>NOT CONFIGURED</b>"))
    left_state = (f"{emo('glow','🟢')} <b>LIVE RUNNING</b>" if left_run else
                  (f"{emo('check2','🟡')} <b>READY (PAUSED)</b>" if left_cfg.get("msg_type") else
                   f"{emo('fire','🔴')} <b>NOT CONFIGURED</b>"))
    inv_line = (f"{emo('check','✅')} <b>Invite/Request Permission:</b> <b>GRANTED</b>"
                if ch.get("can_invite_users", True)
                else f"{emo('fire','⚠️')} <b>Invite/Request Permission:</b> <b>Enable 'Invite Users' in channel</b>")

    return _q(
        f"{emoP('briefcase','💼')} <b>PRO CHANNEL CONTROL</b> {emoP('fire1','🔥')}\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(ch.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{ch.get('bot_chat_id','—')}</code>\n"
        f"{emoS('gem','💎')} <b>Members:</b> {_fmt(ch.get('members'))}\n"
        f"{emo('check','✅')} <b>Bot Admin Status:</b> <b>VERIFIED</b>\n"
        f"{inv_line}\n{SEP}\n"
        f"{emo('new','📨')} <b>ON-REQ-DM:</b> {req_state} "
        f"<i>(Sent: {req_cfg.get('sent',0):,})</i>\n"
        f"{emo('wave','👋')} <b>ON-LEFT-DM:</b> {left_state} "
        f"<i>(Sent: {left_cfg.get('sent',0):,})</i>\n{SEP}\n"
        f"{emoP('card','💳')} <b>Configure ON-REQ-DM &amp; ON-LEFT-DM for this channel below:</b>")

def build_pro_verify_help():
    return _q(
        f"{emoF('title','💎')} <b>CHANNEL VERIFY &amp; SETUP</b>\n{SEP}\n"
        f"<b>Add multiple channels so @{BOT_USERNAME} can automatically send ON-REQ-DM &amp; ON-LEFT-DM.</b>\n"
        f"{emo('check','✅')} <b>Runs 100% by the Bot — no Telegram account login required!</b>\n\n"
        f"{emoF('step','✈️')} <b>Step 1:</b> Add @{BOT_USERNAME} as <b>Administrator</b> in your channel "
        f"(with <b>Invite Users</b> permission).\n"
        f"{emoF('step','✈️')} <b>Step 2:</b> Send ANY of these below:\n"
        f"• <code>@channelusername</code> <b>(Public)</b>\n"
        f"• <code>https://t.me/channelusername</code>\n"
        f"• <code>-1001234567890</code> <b>(Private Channel ID)</b>\n"
        f"• <code>https://t.me/c/1234567890/1</code>\n"
        f"• <b>Forward ANY post from your private/public channel here</b>\n\n"
        f"{emo('gear','⚙️')} <b>Send /cancel anytime or click Cancel below.</b>")

def build_pro_verifying(step):
    lines = [f"{emoV('diamond','💠')} <b>{s}</b>" if i < step else f"⚪️ <b>{s}</b>"
             for i, s in enumerate(PRO_VERIFY_STEPS)]
    return _q(f"{emoV('title','🎊')} <b>PRO CHANNEL VERIFICATION</b>\n{SEP}\n" +
              "\n".join(lines) + "\n<b>Please wait while we verify bot admin permissions.</b>\n" + SEP)

def build_pro_verify_done(d, can_invite=True):
    inv_status = (f"{emo('check','✅')} <b>Invite/Request Access:</b> <b>GRANTED</b>" if can_invite
                  else f"{emo('fire','⚠️')} <b>Invite/Request Access:</b> <b>Enable 'Invite Users' for ON-REQ-DM</b>")
    return _q(
        f"{emoF('party','🎉')} <b>CHANNEL VERIFIED &amp; PRO SETUP READY</b>\n{SEP}\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(d.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>ID:</b> <code>{d.get('bot_chat_id','—')}</code>\n"
        f"{emoS('gear','⚙️')} <b>Link:</b> {html.escape(str(d.get('link','—')))}\n"
        f"{emoS('gem','💎')} <b>Members:</b> {_fmt(d.get('members'))}\n"
        f"{emo('check','✅')} <b>Bot Admin Rights:</b> <b>VERIFIED</b>\n"
        f"{inv_status}\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>You can now set custom ON-REQ-DM &amp; ON-LEFT-DM messages for this channel!</b>")

def build_pro_dm_panel(uid, cid, mode):
    ch = get_pro_channel(uid, cid) or {}
    cfg = ch.get(mode) or _default_pro_mode(mode)
    running = is_pro_task_running(uid, cid, mode)
    is_req = (mode == "req_dm")
    title = "ON-REQ-DM (AUTO JOIN REQUEST DM)" if is_req else "ON-LEFT-DM (AUTO MEMBER LEAVE DM)"
    desc = ("<b>Bot automatically sends this custom DM whenever a user requests to join this channel (without approving).</b>"
            if is_req else
            "<b>Bot automatically sends this custom DM whenever a member leaves or is removed from this channel.</b>")

    status = f"{emo('glow','🟢')} <b>LIVE RUNNING</b>" if running else f"{emo('fire','🔴')} <b>STOPPED</b>"
    alerts_txt = (f"{emo('check','🔔')} <b>Admin Notifications:</b> <b>ON</b> <i>(View in /admin)</i>"
                  if cfg.get("alerts", True)
                  else f"{emo('gear','🔕')} <b>Admin Notifications:</b> <b>OFF</b>")
    mtype = cfg.get("msg_type")
    if mtype == "photo":
        snippet = html.escape((cfg.get("text") or "Photo only")[:120])
        msg_info = f"{emo('new','🖼')} <b>Photo + Caption:</b> <i>{snippet}</i>"
    elif mtype == "text":
        snippet = html.escape((cfg.get("text") or "")[:120])
        msg_info = f"{emo('new','💬')} <b>Text Message:</b> <i>{snippet}</i>"
    else:
        msg_info = f"{emo('fire','⚠️')} <b>Message:</b> <b>Not Set (Click Set DM Message)</b>"

    err_line = ""
    if cfg.get("last_error"):
        err_line = f"\n{emo('fire','⚠️')} <b>Last Note:</b> <i>{html.escape(str(cfg['last_error'])[:120])}</i>"

    return _q(
        f"{emoP('briefcase','💼')} <b>{title}</b>\n{SEP}\n"
        f"{desc}\n\n"
        f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(str(ch.get('name','—')))}\n"
        f"{emoS('star','⭐️')} <b>Channel ID:</b> <code>{ch.get('bot_chat_id','—')}</code>\n"
        f"{emo('gear','⚙️')} <b>Bot Monitor Status:</b> {status}\n"
        f"{alerts_txt}\n"
        f"{msg_info}\n{SEP}\n"
        f"{emo('check','✅')} <b>DMs Sent:</b> <b>{cfg.get('sent',0):,}</b>\n"
        f"{emo('fire','❌')} <b>Failed (Blocked/No /start):</b> <b>{cfg.get('failed',0):,}</b>"
        f"{err_line}\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Powered directly by @{BOT_USERNAME} — Premium Emojis &amp; formatting supported.</b>")

def build_pro_setmsg(mode, ch_name=""):
    label = "ON-REQ-DM" if mode == "req_dm" else "ON-LEFT-DM"
    ch_line = f"{emoS('check','☑️')} <b>Channel:</b> {html.escape(ch_name)}\n" if ch_name else ""
    return _q(
        f"{emoA('v1','✅')} <b>{label} — SET DM MESSAGE</b>\n{SEP}\n"
        f"{ch_line}"
        f"{emoF('step','✈️')} <b>Send the message you want the bot to deliver automatically:</b>\n"
        f"• <b>Text message</b> (Premium Emojis &amp; formatting supported)\n"
        f"• <b>Photo with caption</b> (Premium Emojis supported)\n"
        f"• <b>Sent directly by @{BOT_USERNAME}</b>\n\n"
        f"{emo('gear','⚙️')} <b>Send /cancel or click Cancel to go back.</b>")

# ── ACCOUNT / LOGIN ──
def build_login_start():
    return _q(
        f"{emo('check2','🔐')} <b>ACCESS &amp; SUBSCRIPTION</b>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Connect your Telegram account to unlock all features:</b>\n"
        f"• <b>Channel Fetch &amp; Analytics</b>\n• <b>Member Management</b>\n"
        f"• <b>Join Request Handling</b>\n• <b>Live data &amp; more</b>\n\n"
        f"{emo('check2','🔒')} <b>Security:</b>\n"
        f"<b>Your session is stored securely and used ONLY for the features above. "
        f"You can remove your account at any time.</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Click below to start login.</b>")

def build_input(step, otp_buf="", extra_note=""):
    if step == "phone":
        return _q(
            f"{emo('id','📱')} <b>STEP 1 — PHONE NUMBER</b>\n{SEP}\n"
            f"<b>Send your phone number in international format:</b>\n"
            f"• <b>Example:</b> <code>+1234567890</code>\n\n"
            f"{emo('check','✅')} <b>Anti-Logout Shield Active:</b> Unique device profile + Safe Numpad OTP.\n"
            f"{emo('fire','⚠️')} <b>Your message will be auto-deleted for privacy.</b>\n"
            f"{emo('gear','⚙️')} <b>Never send this code to anyone else — Telegram staff will never ask for it. "
            f"If your account gets logged out on all devices, stop using the bot and contact the admin.</b>\n"
            f"{emo('gear','⚙️')} <b>Send /cancel anytime to abort.</b>")
    if step == "code":
        shown = " ".join(list(otp_buf)) if otp_buf else "_ _ _ _ _"
        note = f"\n{emo('fire','⚠️')} <b>{html.escape(extra_note)}</b>\n" if extra_note else ""
        return _q(
            f"{emo('new','📨')} <b>STEP 2 — SAFE NUMPAD VERIFICATION</b>\n{SEP}\n"
            f"<b>A login code was sent to your Telegram app.</b>\n\n"
            f"{emo('check','🛡')} <b>IMPORTANT (ANTI-LOGOUT PROTECTION):</b>\n"
            f"<b>Tap your 5-digit code using the Numpad buttons below — DO NOT paste the raw 5-digit code directly into chat!</b>\n"
            f"<i>(Telegram auto-expires codes &amp; logs out devices/passkeys when raw OTPs are sent as chat messages.)</i>\n\n"
            f"{emo('id','🔢')} <b>Entered Code:</b> <code>{shown}</code>\n"
            f"{note}"
            f"{emo('gear','⚙️')} <b>Or if typing, separate digits with dashes like</b> <code>1-2-3-4-5</code><b>.</b>")
    if step == "session":
        return _q(
            f"{emo('check2','🔐')} <b>ZERO-RISK SESSION STRING LOGIN</b>\n{SEP}\n"
            f"<b>Paste your Telethon</b> <code>StringSession</code> <b>below.</b>\n\n"
            f"{emo('check','✅')} <b>Why Zero-Risk?</b> No OTP login event is triggered, so Telegram never resets your devices or passkeys.\n"
            f"{emo('fire','⚠️')} <b>Your message is deleted immediately after reading.</b>\n"
            f"{emo('gear','⚙️')} <b>Send /cancel anytime to abort.</b>")
    return _q(
        f"{emo('check2','🔐')} <b>STEP 3 — 2FA PASSWORD</b>\n{SEP}\n"
        f"<b>Your account is protected by two-factor authentication.</b>\n"
        f"<b>Send your 2FA password below.</b>\n\n"
        f"{emo('fire','⚠️')} <b>The password is used only once, NOT stored, and your message is auto-deleted.</b>\n"
        f"{emo('gear','⚙️')} <b>Send /cancel to abort.</b>")

def build_account(me, is_pro_user):
    name = " ".join(filter(None, [me.first_name, me.last_name])) or "—"
    prem = "Yes" if getattr(me, "premium", False) else "No"
    acc = (f"{emo('check','✅')} <b>Access:</b> <b>PRO — GRANTED</b>" if is_pro_user
           else f"{emo('fire','❌')} <b>Access:</b> <b>NOT GRANTED — Contact admin to request PRO</b>")
    return _q(
        f"{emo('check','✅')} <b>ACCOUNT CONNECTED</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Name:</b> {html.escape(name)}\n"
        f"{emo('id','🆔')} <b>User ID:</b> <code>{me.id}</code>\n"
        f"{emo('globe','🔗')} <b>Username:</b> {('@'+me.username) if me.username else '—'}\n"
        f"{emo('profile','📱')} <b>Phone:</b> {me.phone or '—'}\n"
        f"{emo('premium','💎')} <b>Telegram Premium:</b> {prem}\n"
        f"{emo('check2','🔐')} <b>Session:</b> <b>Active &amp; Stored</b>\n{SEP}\n"
        f"{acc}\n{SEP}\n"
        f"{emo('gem','💎')} <i>This account is used for Channel Fetch, Analytics, and other live features.</i>\n"
        f"{emo('star','⭐')} <i>Session stays until you remove it.</i>")

def build_login_ok(me, is_pro_user):
    name = " ".join(filter(None, [me.first_name, me.last_name])) or "—"
    nxt = (f"{emo('check','✅')} <b>Your account is now connected.</b>\n"
           f"{emo('rocket','🚀')} <b>PRO access is active — all tools are unlocked!</b>") if is_pro_user \
        else (f"{emo('check','✅')} <b>Your account is now connected.</b>\n"
              f"{emo('fire','⚠️')} <b>PRO access not yet granted — contact admin to unlock tools.</b>")
    return _q(
        f"{emoF('party','🎉')} <b>LOGIN SUCCESSFUL!</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Welcome, {html.escape(name)}!</b>\n"
        f"{emo('id','🆔')} <b>User ID:</b> <code>{me.id}</code>\n"
        f"{emo('globe','🔗')} <b>Username:</b> {('@'+me.username) if me.username else '—'}\n"
        f"{SEP}\n{nxt}\n{SEP}")

def build_account_required():
    return _q(
        f"{emo('check2','🔐')} <b>ACCOUNT REQUIRED</b>\n{SEP}\n"
        f"{emo('fire','⚠️')} <b>You must link your Telegram account before using Channel Control tools.</b>\n\n"
        f"{emo('gear','⚙️')} <b>Why we need it:</b>\n"
        f"• <b>Fetch channels using YOUR account</b>\n"
        f"• <b>Read live member &amp; join-request data</b>\n"
        f"• <b>Respect your own permissions on each channel</b>\n\n"
        f"{emo('rocket','🚀')} <b>Steps:</b>\n• <b>Step 1:</b> Click <b>Login Now</b>\n"
        f"• <b>Step 2:</b> Send your phone number (with country code)\n"
        f"• <b>Step 3:</b> Enter the code from Telegram\n"
        f"• <b>Step 4:</b> Enter 2FA password if enabled\n\n"
        f"{emo('check','✅')} <b>Your session is stored securely and can be removed at any time.</b>")

def build_admin():
    s = load_settings()
    users = load_users()
    notifs = load_notifications()
    unread = sum(1 for n in notifs if not n.get("read"))
    granted = sum(1 for u in users.values() if isinstance(u, dict) and u.get("access"))
    pro = sum(1 for u in users.values() if isinstance(u, dict) and u.get("plan") == PRO_PLAN)
    conn = sum(1 for u in users.values() if isinstance(u, dict) and u.get("session"))
    banned_cnt = sum(1 for u in users.values() if isinstance(u, dict) and u.get("banned"))
    paused_cnt = sum(1 for u in users.values() if isinstance(u, dict) and u.get("paused"))
    prot = is_protected()
    fsub_title = html.escape(s.get("fsub_channel_title") or "Not Set")
    fsub_status = f"ON ({fsub_title})" if s.get("fsub_enabled") else f"OFF ({fsub_title})"
    return _q(
        f"{emo('premium','👑')} <b>ADMIN PANEL</b>\n{SEP}\n"
        f"{emo('check2','🛡')} <b>Security:</b> {'ON' if s['security'] else 'OFF'}\n"
        f"{emo('fire','🔥')} <b>Forward Protection:</b> {'ON' if s['protect_forward'] else 'OFF'}\n"
        f"{emo('check2','🔒')} <b>Copy Protection:</b> {'ON' if s['protect_copy'] else 'OFF'}\n"
        f"{emo('gear','⚙️')} <b>Download Protection:</b> {'ON' if s['protect_download'] else 'OFF'}\n"
        f"{emo('check','✅')} <b>Content Protected:</b> {'YES' if prot else 'NO'}\n"
        f"{emo('globe','📢')} <b>Force Channel Join:</b> {fsub_status}\n"
        f"{emo('rocket','🤖')} <b>Bot:</b> {'PAUSED' if s['paused'] else 'RUNNING'}\n"
        f"{emo('new','🔔')} <b>Notifications:</b> {len(notifs)} ({unread} new)\n"
        f"{emo('profile','👥')} <b>Users:</b> {len(users)}  ({granted} granted)\n"
        f"{emo('gem','💎')} <b>Pro Plans:</b> {pro}\n"
        f"{emo('check2','🔐')} <b>Connected Accounts:</b> {conn}\n"
        f"{emo('fire','🚫')} <b>Banned:</b> {banned_cnt}  ·  <b>Paused:</b> {paused_cnt}\n{SEP}")

def build_admin_notifications(page=0, per_page=6):
    items = load_notifications()
    total = len(items)
    if total == 0:
        return _q(
            f"{emo('new','🔔')} <b>ADMIN NOTIFICATIONS</b>\n{SEP}\n"
            f"{emo('check','✅')} <b>No notifications yet.</b>\n\n"
            f"<i>All ON-REQ-DM &amp; ON-LEFT-DM activity logs appear here instead of spamming your bot chat.</i>"
        ), 0, 1
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = items[page * per_page:(page + 1) * per_page]
    blocks = []
    for n in chunk:
        mode_lbl = "ON-REQ-DM" if n.get("mode") == "req_dm" else "ON-LEFT-DM"
        mode_ico = emo('new', '📨') if n.get("mode") == "req_dm" else emo('wave', '👋')
        uname = f"@{n['username']}" if n.get("username") else "—"
        st_ico = emo('check', '✅') if n.get("ok") else emo('fire', '❌')
        blocks.append(
            f"{mode_ico} <b>{mode_lbl}</b> · <i>{html.escape(str(n.get('time','—')))}</i>\n"
            f"👤 <b>User:</b> {html.escape(str(n.get('first_name','User')))} "
            f"(<code>{n.get('user_id','—')}</code> | {html.escape(uname)})\n"
            f"☑️ <b>Channel:</b> {html.escape(str(n.get('channel_name','—')))} "
            f"(<code>{n.get('channel_id','—')}</code>)\n"
            f"{st_ico} <b>Status:</b> {html.escape(str(n.get('status','—')))}"
        )
    header = (
        f"{emo('new','🔔')} <b>ADMIN NOTIFICATIONS</b> "
        f"<i>(Page {page + 1}/{total_pages} · Total: {total})</i>\n{SEP}\n"
    )
    return _q(header + f"\n{SEP}\n".join(blocks)), page, total_pages

def build_admin_bc_prompt(total_users):
    return _q(
        f"{emo('rocket','📢')} <b>ADMIN BROADCAST — STEP 1</b>\n{SEP}\n"
        f"{emo('profile','👥')} <b>Target Bot Users:</b> <b>{total_users:,}</b>\n\n"
        f"{emoF('step','✈️')} <b>Send the message you want to broadcast to all bot users:</b>\n"
        f"• <b>Text message</b> (any size — small or long, Premium Emojis supported)\n"
        f"• <b>Photo only</b> or <b>Photo + Caption</b> (any length supported)\n"
        f"• <b>Long captions &amp; texts are automatically preserved without loss</b>\n\n"
        f"{emo('gear','⚙️')} <b>Send /cancel or click Cancel to abort.</b>")

def build_admin_bc_confirm(total_users, msg_type, text):
    kind = "Photo + Caption" if (msg_type == "photo" and text) else ("Photo Only" if msg_type == "photo" else "Text Message")
    snippet = html.escape((text or "Photo attachment")[:180])
    if text and len(text) > 180:
        snippet += "..."
    return _q(
        f"{emoA('v1','✅')} <b>ADMIN BROADCAST — CONFIRM</b>\n{SEP}\n"
        f"{emo('profile','👥')} <b>Recipients:</b> <b>{total_users:,} bot user(s)</b>\n"
        f"{emo('new','📨')} <b>Message Type:</b> <b>{kind}</b>\n"
        f"{emo('gear','⚙️')} <b>Preview:</b>\n<i>{snippet}</i>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Click CONFIRM &amp; SEND TO ALL to start delivery.</b>")

def build_admin_bc_progress(done, total, ok, failed):
    return _q(
        f"{emoV('title','🎊')} <b>BROADCASTING TO USERS</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Progress:</b> {done:,}/{total:,}\n"
        f"{emo('check','✅')} <b>Delivered:</b> {ok:,}\n"
        f"{emo('fire','❌')} <b>Failed (Blocked/Stopped):</b> {failed:,}\n"
        f"{SEP}\n{emo('gear','⚙️')} <b>Sending...</b>")

def build_admin_bc_done(ok, failed, total):
    return _q(
        f"{emoF('party','🎉')} <b>BROADCAST COMPLETED</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Delivered:</b> <b>{ok:,}</b>\n"
        f"{emo('fire','❌')} <b>Failed (Blocked/Stopped):</b> <b>{failed:,}</b>\n"
        f"{emo('new','📨')} <b>Total Users:</b> <b>{total:,}</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>All bot users have been processed.</b>")

# ── USER HUB MESSAGES ──
def build_user_hub(uid):
    acc_st = (f"{emo('check','✅')} <b>Account:</b> <b>Connected</b>"
              if has_account(uid)
              else f"{emo('fire','⚠️')} <b>Account:</b> <b>Not Connected</b> <i>(Needed for Analyse &amp; Clean Data)</i>")
    return _q(
        f"{emoP('briefcase','💼')} <b>USER HUB</b> {emoP('fire1','🔥')}\n{SEP}\n"
        f"{acc_st}\n{SEP}\n"
        f"{emo('globe','🆔')} <b>Get ID:</b> Find User, Bot, Channel, or Group IDs via <code>@username</code>, link, or forward\n"
        f"{emo('gem','💎')} <b>Find Emoji ID:</b> Send any Premium Emoji or Emoji Pack link to get all Emoji IDs in expandable quote format\n"
        f"{emo('user','👤')} <b>Account Analyse:</b> Full scan of channels, groups, chats, Premium &amp; account health\n"
        f"{emoA('v1','🧹')} <b>Clean Data:</b> Clean chats, bots, groups &amp; channels safely with confirmation\n{SEP}\n"
        f"{emoP('card','💳')} <b>Select a tool below to continue:</b>")

def build_uh_getid(uid=None):
    return _q(
        f"{emo('globe','🆔')} <b>GET ID — LINK &amp; USERNAME FINDER</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>100% Bot-Powered — No connected account &amp; no chat membership needed!</b>\n\n"
        f"{emoF('step','✈️')} <b>Send any of the following:</b>\n"
        f"• <b>Username:</b> <code>@username</code> or <code>https://t.me/username</code>\n"
        f"• <b>Channel / Group Link:</b> <code>https://t.me/channel</code> or <code>https://t.me/c/123456/1</code>\n"
        f"• <b>Numeric ID:</b> <code>-1001234567890</code> or <code>123456789</code>\n"
        f"• <b>Forward any post or message</b> from a channel, group, bot, or user\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send a @username or link now to get its ID instantly:</b>")

def build_uh_emoji_prompt():
    return _q(
        f"{emo('gem','💎')} <b>FIND EMOJI ID — PACK &amp; EMOJI EXTRACTOR</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Works directly with the Bot — no account login needed!</b>\n\n"
        f"{emoF('step','✈️')} <b>Send any of the following:</b>\n"
        f"• <b>Any Premium / Custom Emoji</b> (send 1 or multiple emojis in one message)\n"
        f"• <b>Emoji Pack Link:</b> <code>https://t.me/addemoji/PackName</code>\n"
        f"• <b>Animated / Sticker Pack Link:</b> <code>https://t.me/addstickers/PackName</code>\n"
        f"• <b>Pack Short Name:</b> <code>PackName</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Output Format:</b> Clean quote header + compact expandable quote (tap to open full ID list)!\n"
        f"{emo('rocket','🚀')} <b>Send an emoji or pack link now:</b>")

def _build_emoji_pack_chunks(pack_title: str, pack_name: str, items: list, header_note: str = None) -> list[str]:
    """Build HTML messages with a normal <blockquote> header and <blockquote expandable> full emoji ID list.
    Automatically splits very large packs safely under Telegram's 4096-char limit.
    """
    total = len(items)
    link = f"https://t.me/addemoji/{pack_name}" if pack_name else ""
    header_lines = [
        f"{emo('gem','💎')} <b>EMOJI PACK ID LIST</b>",
        SEP,
        f"{emo('star','⭐')} <b>Pack Title:</b> {html.escape(pack_title or pack_name or 'Emoji Pack')}",
    ]
    if pack_name:
        header_lines.append(f"{emo('id','🆔')} <b>Pack Name:</b> <code>{html.escape(pack_name)}</code>")
    header_lines.append(f"{emo('chart','📊')} <b>Total Emojis:</b> <code>{total}</code>")
    if link:
        header_lines.append(f"{emo('globe','🔗')} <b>Link:</b> {html.escape(link)}")
    if header_note:
        header_lines.append(header_note)
    header_lines.append(f"{emo('check','✅')} <b>Tap the small quote below to expand the full list &amp; copy any ID:</b>")
    header_html = "<blockquote>" + "\n".join(header_lines) + "</blockquote>"

    row_lines = []
    for idx, it in enumerate(items, 1):
        eid = str(it.get("id") or "")
        fb = html.escape(str(it.get("emoji") or "⭐"))
        if it.get("is_custom") and eid.isdigit():
            row_lines.append(f'{idx}. <tg-emoji emoji-id="{eid}">{fb}</tg-emoji> — <code>{eid}</code>')
        else:
            row_lines.append(f"{idx}. {fb} — <code>{html.escape(eid)}</code>")

    if not row_lines:
        return [header_html + "\n<blockquote expandable>No emojis found in this pack.</blockquote>"]

    chunks = []
    cur = []
    cur_len = len(header_html) + 60
    max_chunk = 3600

    for line in row_lines:
        add_len = len(line) + 1
        if cur and (cur_len + add_len > max_chunk):
            body = "\n".join(cur)
            if not chunks:
                chunks.append(f"{header_html}\n<blockquote expandable>{body}</blockquote>")
            else:
                chunks.append(f"<blockquote>{emo('gem','💎')} <b>{html.escape(pack_title or pack_name)} — Part {len(chunks) + 1}</b></blockquote>\n<blockquote expandable>{body}</blockquote>")
            cur = [line]
            cur_len = 160 + add_len
        else:
            cur.append(line)
            cur_len += add_len

    if cur:
        body = "\n".join(cur)
        if not chunks:
            chunks.append(f"{header_html}\n<blockquote expandable>{body}</blockquote>")
        else:
            chunks.append(f"<blockquote>{emo('gem','💎')} <b>{html.escape(pack_title or pack_name)} — Part {len(chunks) + 1}</b></blockquote>\n<blockquote expandable>{body}</blockquote>")

    return chunks

def build_uh_id_result(info: dict):
    kind = info.get("kind", "Chat")
    lines = [
        f"{emo('check','✅')} <b>ID RESOLVED SUCCESSFULLY</b>\n{SEP}",
        f"{emo('gem','💎')} <b>Type:</b> <b>{html.escape(str(kind))}</b>",
        f"{emo('user','👤')} <b>Name / Title:</b> {html.escape(str(info.get('title') or '—'))}",
        f"{emo('id','🆔')} <b>Full ID:</b> <code>{info.get('id','—')}</code>",
    ]
    if info.get("short_id") is not None:
        lines.append(f"{emo('star','⭐️')} <b>Raw / Peer ID:</b> <code>{info['short_id']}</code>")
    if info.get("username"):
        lines.append(f"{emo('globe','🔗')} <b>Username:</b> @{html.escape(str(info['username']))}")
    if info.get("usernames_extra"):
        lines.append(f"{emo('star','✨')} <b>Collectible Usernames:</b> {html.escape(str(info['usernames_extra']))}")
    if info.get("members") is not None:
        lines.append(f"{emo('profile','👥')} <b>Members:</b> <b>{_fmt(info['members'])}</b>")
    if info.get("premium") is not None:
        lines.append(f"{emo('premium','💎')} <b>Telegram Premium:</b> <b>{'Yes' if info['premium'] else 'No'}</b>")
    if info.get("dc_id"):
        lines.append(f"{emo('gear','🌐')} <b>Data Center:</b> <b>DC {html.escape(str(info['dc_id']))}</b>")
    if info.get("phone"):
        lines.append(f"{emo('profile','📱')} <b>Phone:</b> <code>{html.escape(str(info['phone']))}</code>")
    if info.get("link"):
        lines.append(f"{emo('gear','⚙️')} <b>Link:</b> {html.escape(str(info['link']))}")
    if info.get("bio"):
        bio_s = str(info["bio"]).strip()
        if len(bio_s) > 160:
            bio_s = bio_s[:160] + "..."
        lines.append(f"{emo('new','📝')} <b>Bio / About:</b> <i>{html.escape(bio_s)}</i>")
    if info.get("extra"):
        lines.append(f"{emo('active','ℹ️')} <b>Details:</b> {html.escape(str(info['extra']))}")
    lines.append(f"{SEP}\n{emo('rocket','🚀')} <b>Send another @username, link, or forward to look up more!</b>")
    return _q("\n".join(lines))

def build_uh_analyse_wait():
    return _q(
        f"{emoV('title','🎊')} <b>ACCOUNT ANALYSE</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Scanning your connected Telegram account...</b>\n"
        f"{emo('gear','⚙️')} <b>Checking profile, Premium status, channels, groups &amp; chats...</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Please wait a few seconds.</b>")

def build_uh_analysis(st: dict):
    prem_str = f"{emo('check','✅')} YES (Active)" if st.get("premium") else f"{emo('fire','❌')} NO (Free)"
    flags = []
    if st.get("verified"): flags.append("Verified ✅")
    if st.get("restricted"): flags.append("Restricted ⚠️")
    if st.get("scam"): flags.append("Scam 🚨")
    if st.get("fake"): flags.append("Fake 🚨")
    if st.get("support"): flags.append("Official Support")
    health_str = ", ".join(flags) if flags else f"{emo('check','✅')} Clean (No Restrictions)"
    uname = f"@{st['username']}" if st.get("username") else "—"
    bio = html.escape(st.get("bio") or "Not Set")[:100]
    return _q(
        f"{emo('user','👤')} <b>ACCOUNT FULL ANALYSIS</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Name:</b> {html.escape(st.get('name','—'))}\n"
        f"{emo('id','🆔')} <b>User ID:</b> <code>{st.get('id','—')}</code>\n"
        f"{emo('globe','🔗')} <b>Username:</b> {html.escape(uname)}\n"
        f"{emo('profile','📱')} <b>Phone:</b> <code>{html.escape(str(st.get('phone') or '—'))}</code>\n"
        f"{emo('premium','💎')} <b>Telegram Premium:</b> <b>{prem_str}</b>\n"
        f"{emo('check2','🛡')} <b>Account Health:</b> {health_str}\n"
        f"{emo('gear','⚙️')} <b>Data Center:</b> DC {st.get('dc_id','?')} · <b>Bio:</b> <i>{bio}</i>\n{SEP}\n"
        f"{emo('chart','📊')} <b>CHATS &amp; DIALOGS SUMMARY</b>\n"
        f"• <b>Total Chats / Dialogs:</b> <b>{st.get('total_dialogs',0):,}</b>\n"
        f"• <b>Private User Chats:</b> <b>{st.get('private_users',0):,}</b> <i>(Deleted: {st.get('deleted_users',0):,})</i>\n"
        f"• <b>Bots:</b> <b>{st.get('bots',0):,}</b>\n"
        f"• <b>Groups / Supergroups:</b> <b>{st.get('groups',0):,}</b> <i>(Owner: {st.get('owned_groups',0):,} · Admin: {st.get('admin_groups',0):,})</i>\n"
        f"• <b>Channels:</b> <b>{st.get('channels',0):,}</b> <i>(Public: {st.get('public_channels',0):,} · Private: {st.get('private_channels',0):,})</i>\n"
        f"• <b>Channels Owned / Admin:</b> <b>{st.get('owned_channels',0):,}</b> owned · <b>{st.get('admin_channels',0):,}</b> admin\n{SEP}\n"
        f"{emo('new','🔔')} <b>Activity &amp; Security Checks:</b>\n"
        f"• <b>Unread Chats:</b> <b>{st.get('unread_dialogs',0):,}</b> <i>({st.get('unread_msgs',0):,} unread msgs)</i>\n"
        f"• <b>Pinned:</b> <b>{st.get('pinned',0):,}</b> · <b>Archived:</b> <b>{st.get('archived',0):,}</b>\n"
        f"• <b>2FA Password:</b> <b>{st.get('two_fa','Unknown')}</b> · <b>Active Sessions:</b> <b>{st.get('sessions','?')}</b>\n"
        f"• <b>Bot Pro Access:</b> <b>Active ✅</b>\n{SEP}")

def build_uh_clean_scan():
    return _q(
        f"{emoV('title','🎊')} <b>CLEAN DATA — SCANNING</b>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Scanning all chats, bots, groups &amp; channels on your account...</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Please wait...</b>")

def build_uh_clean_confirm(counts: dict):
    return _q(
        f"{emo('fire','🚨')} <b>CLEAN DATA — CONFIRMATION</b>\n{SEP}\n"
        f"{emo('chart','📊')} <b>Found on your connected account:</b>\n"
        f"• <b>Private Chats:</b> <b>{counts.get('private',0):,}</b>\n"
        f"• <b>Bot Chats:</b> <b>{counts.get('bots',0):,}</b>\n"
        f"• <b>Groups / Supergroups:</b> <b>{counts.get('groups',0):,}</b>\n"
        f"• <b>Channels:</b> <b>{counts.get('channels',0):,}</b>\n"
        f"• <b>Total Targets:</b> <b>{counts.get('total',0):,}</b>\n{SEP}\n"
        f"{emo('fire','⚠️')} <b>WARNING — DESTRUCTIVE ACTION</b>\n"
        f"<b>This will delete selected chat histories and leave selected groups/channels on your Telegram account.</b>\n"
        f"<b>Owned channels/groups that cannot be left are safely skipped.</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Choose an option below to confirm or cancel:</b>")

def build_uh_clean_progress(done, total, cleaned, failed):
    return _q(
        f"{emoV('title','🎊')} <b>CLEANING ACCOUNT DATA</b>\n{SEP}\n"
        f"{emoV('diamond','💠')} <b>Progress:</b> {done:,}/{total:,}\n"
        f"{emo('check','✅')} <b>Cleaned / Left:</b> {cleaned:,}\n"
        f"{emo('fire','⚠️')} <b>Skipped / Failed:</b> {failed:,}\n"
        f"{SEP}\n{emo('gear','⚙️')} <b>Please wait...</b>")

def build_uh_clean_done(scope_label, cleaned, failed, total):
    return _q(
        f"{emoF('party','🎉')} <b>CLEAN DATA COMPLETE</b>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Scope:</b> <b>{html.escape(scope_label)}</b>\n"
        f"{emo('check','✅')} <b>Successfully Cleaned / Left:</b> <b>{cleaned:,}</b>\n"
        f"{emo('fire','⚠️')} <b>Skipped / Failed (e.g. Owned):</b> <b>{failed:,}</b>\n"
        f"{emo('new','📨')} <b>Total Processed:</b> <b>{total:,}</b>\n"
        f"{SEP}\n{emo('rocket','🚀')} <b>Your account cleanup is finished.</b>")

# ── LOGIN FLOW (ANTI-LOGOUT HARDENED) ──
async def _safe_delete_msg(msg: Message):
    try:
        await msg.delete()
    except Exception:
        pass

async def handle_access_sub(cb):
    uid = cb.from_user.id
    if not get_session(uid):
        return await safe_edit(cb, build_login_start(), kb_login_start())
    client = await get_client(uid)
    if not client:
        if not get_session(uid):
            return await safe_edit(cb, build_login_start(), kb_login_start())
        return await safe_edit(cb, _warn("Temporary Connection Issue",
            "<b>Your session is still saved safely, but Telegram took too long to respond.</b>\n"
            "<b>Tap Refresh Status in a few seconds.</b>"), kb_account())
    try:
        me = await client.get_me()
        t = build_account(me, has_pro_access(uid))
        k = kb_account()
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
    await safe_edit(cb, t, k)

async def finalize_login(msg, uid, client, device_profile=None, edit_cb=None):
    try:
        # Let Telegram finish settling the fresh authorization before reading profile
        await asyncio.sleep(1.2)
        me = await client.get_me()
        sess_str = client.session.save()
        if not device_profile:
            device_profile = get_or_create_device_profile(uid)
        save_session(uid, sess_str, device_profile=device_profile)

        # Keep the EXACT SAME live authenticated connection warm in the pool (no disconnect/reconnect storm!)
        await close_user_client(uid, logout=False)
        lock = _get_user_lock(uid)
        async with lock:
            _USER_CLIENTS[int(uid)] = client
        await cleanup_login(uid, disconnect_client=False)

        pro_ok = has_pro_access(uid)
        if pro_ok and get_auto_reply_cfg(uid).get("enabled"):
            try:
                await start_auto_reply(uid)
            except Exception:
                pass
        rows = [[ibtn("View Account Details", callback_data="access_sub", style="success", icon=ACC["user"])]]
        if pro_ok:
            rows.append([ibtn("Open Channel Control", callback_data="channel", icon=BTN["channel"])])
        rows.append([ibtn("Back to Main Menu", callback_data="main_menu", icon=ACC["back"])])
        markup = _kb(*rows)
        if edit_cb is not None:
            await safe_edit(edit_cb, build_login_ok(me, pro_ok), markup)
        else:
            await safe_answer(msg, build_login_ok(me, pro_ok), reply_markup=markup)
    except Exception as e:
        if edit_cb is not None:
            await safe_edit(edit_cb, _exc("Error saving session", e), kb_login_start())
        else:
            await safe_answer(msg, _exc("Error saving session", e))

async def _submit_login_code(uid: int, code: str, msg: Message = None, cb: CallbackQuery = None):
    state = LOGIN_STATE.get(uid)
    if not state or state.get("step") != "code":
        return
    if state.get("busy"):
        if cb:
            await cb.answer("Verifying code, please wait...", show_alert=False)
        return
    state["busy"] = True
    client = state["client"]
    clean_code = re.sub(r"\D+", "", code or "")
    try:
        if len(clean_code) < 5:
            note = "Code must be at least 5 digits."
            if cb:
                await safe_edit(cb, build_input("code", state.get("otp", ""), note), kb_otp_pad(state.get("otp", "")))
            elif msg:
                await safe_answer(msg, build_input("code", state.get("otp", ""), note), reply_markup=kb_otp_pad(state.get("otp", "")))
            return

        try:
            await client.sign_in(state["phone"], clean_code, phone_code_hash=state["code_hash"])
        except SessionPasswordNeededError:
            state["step"] = "password"
            state["otp"] = ""
            cancel_kb = _kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])])
            if cb:
                await safe_edit(cb, build_input("password"), cancel_kb)
            elif msg:
                await safe_answer(msg, build_input("password"), reply_markup=cancel_kb)
            return
        except PhoneCodeInvalidError:
            state["otp"] = ""
            note = "Invalid code — tap the digits again carefully."
            if cb:
                await safe_edit(cb, build_input("code", "", note), kb_otp_pad(""))
            elif msg:
                await safe_answer(msg, build_input("code", "", note), reply_markup=kb_otp_pad(""))
            return
        except PhoneCodeExpiredError:
            state["otp"] = ""
            note = "Code expired — click 'Resend Code' below to get a fresh one."
            if cb:
                await safe_edit(cb, build_input("code", "", note), kb_otp_pad(""))
            elif msg:
                await safe_answer(msg, build_input("code", "", note), reply_markup=kb_otp_pad(""))
            return
        except FloodWaitError as fw:
            note = f"Telegram rate limit: wait {fw.seconds}s before retrying."
            if cb:
                await safe_edit(cb, build_input("code", state.get("otp", ""), note), kb_otp_pad(state.get("otp", "")))
            elif msg:
                await safe_answer(msg, build_input("code", state.get("otp", ""), note), reply_markup=kb_otp_pad(state.get("otp", "")))
            return
        except Exception as e:
            if _is_api_cred_error(e):
                await cleanup_login(uid)
                if cb:
                    return await safe_edit(cb, _err("Invalid API credentials", API_CRED_HELP), kb_login_start())
                if msg:
                    return await safe_answer(msg, _err("Invalid API credentials", API_CRED_HELP),
                                             reply_markup=kb_login_start())
                return
            if cb:
                await safe_edit(cb, _exc("Login Error", e), kb_otp_pad(state.get("otp", "")))
            elif msg:
                await safe_answer(msg, _exc("Login Error", e), reply_markup=kb_otp_pad(state.get("otp", "")))
            return

        await finalize_login(msg, uid, client, device_profile=state.get("device_profile"), edit_cb=cb)
    finally:
        if uid in LOGIN_STATE:
            LOGIN_STATE[uid]["busy"] = False

async def handle_login_text(msg):
    uid = msg.from_user.id
    state = LOGIN_STATE.get(uid)
    if not state:
        return
    step = state["step"]
    client = state.get("client")
    raw = (msg.text or "").strip()

    if step in ("phone", "code", "password") and client is None:
        await cleanup_login(uid)
        return await safe_answer(msg, _err("Login expired",
            "<b>This login attempt timed out. Please start Login again.</b>"),
            reply_markup=kb_login_start())

    if step == "session":
        await _safe_delete_msg(msg)
        if not raw or len(raw) < 50:
            return await safe_answer(msg, _err("Invalid Session String",
                "<b>Paste a valid Telethon StringSession.</b>"),
                reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
        prof = get_or_create_device_profile(uid, force_new=True)
        c = None
        try:
            c = _build_telethon_client(raw, prof)
            await c.connect()
            if not await c.is_user_authorized():
                await c.disconnect()
                return await safe_answer(msg, _err("Session Not Authorized",
                    "<b>That StringSession is expired or invalid. Generate a fresh Telethon StringSession and try again.</b>"),
                    reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
            await finalize_login(msg, uid, c, device_profile=prof)
        except Exception as e:
            if c is not None:
                try:
                    await c.disconnect()
                except Exception:
                    pass
            if _is_api_cred_error(e):
                return await safe_answer(
                    msg,
                    _err("Invalid API credentials", API_CRED_HELP),
                    reply_markup=kb_login_start())
            await safe_answer(msg, _exc("Session Login Error", e),
                              reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
        return

    if step == "phone":
        await _safe_delete_msg(msg)
        phone = raw.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if not phone.startswith("+") or not phone[1:].isdigit() or len(phone) < 8:
            return await safe_answer(msg, _err("Invalid phone format.",
                "• <b>Use international format:</b> <code>+1234567890</code>"),
                reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
        try:
            if not client.is_connected():
                await client.connect()
            sent = await client.send_code_request(phone)
            state["phone"] = phone
            state["code_hash"] = sent.phone_code_hash
            state["step"] = "code"
            state["otp"] = ""
            await safe_answer(msg, build_input("code", ""), reply_markup=kb_otp_pad(""))
        except PhoneNumberBannedError:
            await cleanup_login(uid)
            await safe_answer(msg, _err("Phone Number Banned",
                "<b>Telegram reported this phone number is banned.</b>"), reply_markup=kb_login_start())
        except PhoneNumberInvalidError:
            await safe_answer(msg, _err("Invalid Phone Number",
                "<b>Check the country code and digits and send again.</b>"),
                reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
        except FloodWaitError as e:
            await safe_answer(msg, _warn("Too many attempts.", f"<b>Try again in {e.seconds}s.</b>"))
        except Exception as e:
            if _is_api_cred_error(e):
                await cleanup_login(uid)
                return await safe_answer(
                    msg,
                    _err("Invalid API credentials", API_CRED_HELP),
                    reply_markup=kb_login_start())
            await safe_answer(msg, _exc("Error sending code", e))

    elif step == "code":
        # Immediately delete typed OTP from chat to minimize Telegram OTP-in-chat interception!
        await _safe_delete_msg(msg)
        await _submit_login_code(uid, raw, msg=msg)

    elif step == "password":
        await _safe_delete_msg(msg)
        if not raw:
            return
        try:
            await client.sign_in(password=raw)
        except PasswordHashInvalidError:
            return await safe_answer(msg, _err("Invalid 2FA password.", "<b>Try again carefully.</b>"),
                                     reply_markup=_kb([ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))
        except FloodWaitError as e:
            return await safe_answer(msg, _warn("Too many password attempts.", f"<b>Wait {e.seconds}s and try again.</b>"))
        except Exception as e:
            if _is_api_cred_error(e):
                return await safe_answer(msg, _err("Invalid API credentials", API_CRED_HELP),
                                         reply_markup=kb_login_start())
            return await safe_answer(msg, _exc("2FA Login Error", e))
        await finalize_login(msg, uid, client, device_profile=state.get("device_profile"))

@dp.callback_query(F.data.startswith("otp:"))
async def cb_otp(cb: CallbackQuery):
    uid = cb.from_user.id
    state = LOGIN_STATE.get(uid)
    if not state or state.get("step") != "code":
        return await cb.answer("Login session expired. Start login again.", show_alert=True)
    parts = cb.data.split(":")
    act = parts[1] if len(parts) > 1 else ""
    cur = state.get("otp", "")

    if act == "d" and len(parts) > 2:
        digit = parts[2]
        if len(cur) >= 7:
            return await cb.answer("Max digits reached — tap Verify Code.")
        cur += digit
        state["otp"] = cur
        await cb.answer(f"Entered: {' '.join(cur)}")
        return await safe_edit(cb, build_input("code", cur), kb_otp_pad(cur))

    if act == "back":
        cur = cur[:-1]
        state["otp"] = cur
        await cb.answer()
        return await safe_edit(cb, build_input("code", cur), kb_otp_pad(cur))

    if act == "clear":
        state["otp"] = ""
        await cb.answer("Cleared")
        return await safe_edit(cb, build_input("code", ""), kb_otp_pad(""))

    if act == "resend":
        await cb.answer("Requesting fresh code...")
        client = state.get("client")
        if client is None:
            return await safe_edit(cb, _err("Login expired",
                "<b>Please start Login again.</b>"), kb_login_start())
        try:
            if not client.is_connected():
                await client.connect()
            sent = await client.send_code_request(state["phone"])
            state["code_hash"] = sent.phone_code_hash
            state["otp"] = ""
            return await safe_edit(cb, build_input("code", "", "Fresh code sent! Enter it using the Numpad."), kb_otp_pad(""))
        except FloodWaitError as fw:
            return await safe_edit(cb, build_input("code", cur, f"Wait {fw.seconds}s before resending."), kb_otp_pad(cur))
        except Exception as ex:
            return await safe_edit(cb, build_input("code", cur, f"Resend failed: {str(ex)[:80]}"), kb_otp_pad(cur))

    if act == "submit":
        if len(cur) < 5:
            return await cb.answer("Tap at least 5 digits on the Numpad first!", show_alert=True)
        await cb.answer("Verifying...")
        return await _submit_login_code(uid, cur, cb=cb)

    await cb.answer()

# ── CHANNEL ANALYSIS ──
async def resolve_channel(client, text):
    text = (text or "").strip()
    if not text:
        raise ValueError("Empty input")

    if re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)", text):
        h = text.rstrip("/").split("/")[-1].lstrip("+")
        try:
            r = await client(CheckChatInviteRequest(hash=h))
        except Exception as e:
            raise ValueError(f"Could not check invite link: {str(e)[:120]}")
        if isinstance(r, ChatInviteAlready):
            entity = r.chat
        else:
            raise ValueError("You are not a member of this channel yet. "
                             "Join it first with your account, then try again.")
    else:
        if re.match(r"^-100\d+$", text):
            ei = PeerChannel(int(text[4:]))
        elif re.match(r"^(?:https?://)?t\.me/c/(\d+)", text):
            ei = PeerChannel(int(re.match(r"^(?:https?://)?t\.me/c/(\d+)", text).group(1)))
        elif re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{3,})", text):
            ei = "@" + re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{3,})", text).group(1)
        elif text.startswith("@"):
            ei = text
        elif re.match(r"^-?\d+$", text):
            ei = PeerChannel(int(text[4:]) if text.startswith("-100") else int(text))
        else:
            ei = "@" + text
        try:
            entity = await client.get_entity(ei)
        except Exception as e:
            raise ValueError("Could not resolve channel. Try opening it in Telegram first, "
                             f"or use its public @username. (Error: {str(e)[:100]})")

    if not isinstance(entity, (Channel, Chat)):
        raise ValueError("That is not a channel or group.")

    members = admins = about = created = None
    try:
        fc = (await client(GetFullChannelRequest(channel=entity))).full_chat
        members = getattr(fc, "participants_count", None)
        admins = getattr(fc, "admins_count", None)
        about = getattr(fc, "about", None)
        created = getattr(fc, "date", None)
    except Exception:
        pass

    pending = None
    try:
        imp = await client(GetChatInviteImportersRequest(
            peer=entity, offset_date=None, offset_user=InputUserEmpty(),
            limit=1, requested=True))
        pending = imp.count
    except Exception:
        pass

    is_admin = False
    try:
        # Prefer reliable participant check (works for private channels / invite-resolved entities)
        me = await client.get_me()
        try:
            part = await client(GetParticipantRequest(channel=entity, participant=me))
            is_admin = isinstance(part.participant, (ChannelParticipantAdmin, ChannelParticipantCreator))
        except Exception:
            # Fallback to high-level permissions
            perms = await client.get_permissions(entity)
            is_admin = bool(getattr(perms, "is_admin", False) or getattr(perms, "is_creator", False))
    except Exception:
        pass

    un = getattr(entity, "username", None)
    link = f"https://t.me/{un}" if un else f"https://t.me/c/{entity.id}"

    return {
        "name": entity.title or "Unknown",
        "id": entity.id,
        "access_hash": getattr(entity, "access_hash", 0),
        "username": un,
        "link": link,
        "members": members,
        "admins": admins,
        "about": about,
        "date": created,
        "pending_requests": pending,
        "is_admin": is_admin,
        "is_public": bool(un)
    }

async def handle_channel_link(msg, bot):
    uid = msg.from_user.id
    if not CHANNEL_WAITING.get(uid): return
    if not has_pro_access(uid):
        CHANNEL_WAITING.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())
    if not has_account(uid):
        CHANNEL_WAITING.pop(uid, None)
        return await safe_answer(msg, build_account_required(), reply_markup=kb_account_required())

    text = (msg.text or "").strip()
    if not text: return
    CHANNEL_WAITING.pop(uid, None)

    client = await get_client(uid)
    if not client:
        return await safe_answer(msg, _err("Session expired.",
            "<b>Please log in again via Access &amp; Subscription.</b>"),
            reply_markup=kb_account_required())

    m = await safe_answer(msg, build_verifying(1))
    try:
        await asyncio.sleep(0.5)
        try:
            data = await resolve_channel(client, text)
        except ValueError as ve:
            return await m.edit_text(_err("Could not resolve channel",
                f"{emo('fire','⚠️')} <b>Reason:</b> {html.escape(str(ve))}\n\n"
                f"{emo('check2','✅')} <b>Accepted inputs:</b>\n"
                f"• <code>@channelusername</code>\n• <code>https://t.me/channel</code>\n"
                f"• <code>-1001234567890</code>\n"
                f"• <code>https://t.me/+invite</code> <b>(must be joined)</b>"),
                reply_markup=_back_cc())

        await m.edit_text(build_verifying(2)); await asyncio.sleep(0.5)
        await m.edit_text(build_verifying(3)); await asyncio.sleep(0.5)
        await m.edit_text(build_verifying(4)); await asyncio.sleep(0.5)
        set_channel(uid, data)
        await m.edit_text(build_success(data), reply_markup=kb_fetch_final())
    except Exception as e:
        try:
            await m.edit_text(_exc("Error", e), reply_markup=_back_cc())
        except Exception:
            pass
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

# ── REQUESTS ACCEPT FLOW ──
async def handle_accept_text(msg):
    uid = msg.from_user.id
    state = ACCEPT_STATE.get(uid)
    if not state: return
    if not has_pro_access(uid):
        ACCEPT_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())
    raw = (msg.text or "").strip()

    if state["step"] == "link":
        if not raw:
            return await safe_answer(msg, _err("Empty input", "<b>Send a channel link.</b>"),
                                     reply_markup=kb_accept_cancel())
        client = await get_client(uid)
        if not client:
            ACCEPT_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Session expired.",
                "<b>Please log in again via Access &amp; Subscription.</b>"),
                reply_markup=kb_account_required())

        m = await safe_answer(msg, build_verifying(1))
        try:
            await asyncio.sleep(0.4)
            try:
                data = await resolve_channel(client, raw)
            except ValueError as ve:
                return await m.edit_text(
                    _err("Could not resolve channel",
                         f"{emo('fire','⚠️')} <b>Reason:</b> {html.escape(str(ve))}"),
                    reply_markup=kb_accept_cancel())

            await m.edit_text(build_verifying(3))
            await asyncio.sleep(0.3)

            pending = data.get("pending_requests")
            if pending is None:
                ACCEPT_STATE.pop(uid, None)
                return await m.edit_text(
                    _err("Cannot read join requests",
                         f"<b>Channel:</b> {html.escape(data['name'])}\n"
                         f"<b>Reason:</b> Your account must be an admin with "
                         f"<i>Add Users / Invite Users</i> permission."),
                    reply_markup=kb_accept_cancel())
            if pending == 0:
                ACCEPT_STATE.pop(uid, None)
                return await m.edit_text(
                    _ok("No pending requests",
                        f"<b>Channel:</b> {html.escape(data['name'])}\n"
                        f"<b>Pending:</b> 0\n\n"
                        f"<b>There are no join requests to accept.</b>"),
                    reply_markup=_back_cc())

            set_channel(uid, data)
            state["step"] = "count"
            state["channel"] = data
            state["pending"] = pending
            await m.edit_text(build_accept_count(data, pending),
                              reply_markup=kb_accept_cancel())
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass
        return

    if state["step"] == "count":
        low = raw.lower()
        if low in ("all", "a", "*"):
            count = state["pending"]
        elif low.isdigit():
            count = int(low)
            if count <= 0:
                return await safe_answer(msg, _err("Invalid number",
                    "<b>Send a positive number or</b> <code>all</code>."),
                    reply_markup=kb_accept_cancel())
            if count > state["pending"]:
                count = state["pending"]
        else:
            return await safe_answer(msg, _err("Invalid input",
                "<b>Send a number (e.g.</b> <code>50</code><b>) or</b> <code>all</code>."),
                reply_markup=kb_accept_cancel())

        channel = state["channel"]
        total_pending = state["pending"]
        client = await get_client(uid)
        if not client:
            ACCEPT_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Session expired.",
                "<b>Please log in again via Access &amp; Subscription.</b>"),
                reply_markup=kb_account_required())

        processing = await safe_answer(msg, build_accept_processing(count))
        try:
            entity = await client.get_entity(PeerChannel(int(channel["id"])))
            approved = 0
            failed = 0

            if count >= total_pending:
                try:
                    await client(HideAllChatJoinRequestsRequest(peer=entity, approved=True))
                    approved = total_pending
                except Exception:
                    approved, failed = await _accept_batch(client, entity, processing, count, 0, 0)
            else:
                approved, failed = await _accept_batch(client, entity, processing, count, 0, 0)

            remaining = "?"
            try:
                imp2 = await client(GetChatInviteImportersRequest(
                    peer=entity, offset_date=None, offset_user=InputUserEmpty(),
                    limit=1, requested=True))
                remaining = imp2.count
                channel["pending_requests"] = remaining
            except Exception:
                pass

            set_channel(uid, channel)
            ACCEPT_STATE.pop(uid, None)
            await processing.edit_text(
                build_accept_done(channel, approved, failed, remaining),
                reply_markup=_back_cc())
        except Exception as e:
            ACCEPT_STATE.pop(uid, None)
            try:
                await processing.edit_text(_exc("Error while accepting", e),
                                           reply_markup=_back_cc())
            except Exception:
                pass
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass

async def _accept_batch(client, entity, processing, count, approved, failed):
    sem = asyncio.Semaphore(3)
    processed = 0

    async def approve_one(user_id):
        async with sem:
            try:
                user = await client.get_input_entity(user_id)
                await client(HideChatJoinRequestRequest(
                    peer=entity, user_id=user, approved=True))
                return True
            except Exception:
                return False

    while processed < count:
        page_limit = min(count - processed, 100)
        try:
            importers = await client(GetChatInviteImportersRequest(
                peer=entity, offset_date=None, offset_user=InputUserEmpty(),
                limit=page_limit, requested=True))
        except Exception:
            break
        if not importers.importers:
            break

        results = await asyncio.gather(
            *[approve_one(i.user_id) for i in importers.importers])
        batch_ok = sum(1 for r in results if r)
        approved += batch_ok
        failed += len(results) - batch_ok
        processed += len(results)

        try:
            await processing.edit_text(
                build_accept_progress(processed, count, approved, failed))
        except TelegramBadRequest:
            pass

        await asyncio.sleep(0.25)

    return approved, failed

# ── JOIN REQUEST DM CORE ──
async def fetch_pending_user_ids(client, entity, limit):
    user_ids = []
    peer_map = {}
    offset_date = None
    offset_user = InputUserEmpty()

    while len(user_ids) < limit:
        batch = min(100, limit - len(user_ids))
        try:
            res = await client(GetChatInviteImportersRequest(
                peer=entity,
                offset_date=offset_date,
                offset_user=offset_user,
                limit=batch,
                requested=True
            ))
        except Exception:
            break

        for u in getattr(res, "users", []) or []:
            uid_u = getattr(u, "id", None)
            ah = getattr(u, "access_hash", None)
            if uid_u and ah is not None:
                peer_map[uid_u] = InputPeerUser(uid_u, ah)

        importers = getattr(res, "importers", []) or []
        if not importers:
            break

        for imp in importers:
            uid = getattr(imp, "user_id", None)
            if uid and uid not in user_ids:
                user_ids.append(uid)

        last = importers[-1]
        offset_date = getattr(last, "date", None)
        last_uid = getattr(last, "user_id", None)
        if last_uid in peer_map:
            offset_user = peer_map[last_uid]
        else:
            try:
                offset_user = await client.get_input_entity(last_uid)
            except Exception:
                offset_user = InputUserEmpty()

        if len(importers) < batch:
            break

    return user_ids, peer_map

async def handle_jrdm_text(msg):
    uid = msg.from_user.id
    state = JRDM_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        JRDM_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())

    # STEP 1 — Channel Link
    if state["step"] == "link":
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty input", "<b>Send a channel link.</b>"),
                                     reply_markup=kb_jrdm_cancel())

        client = await get_client(uid)
        if not client:
            JRDM_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Session expired.",
                "<b>Please log in again via Access &amp; Subscription.</b>"),
                reply_markup=kb_account_required())

        m = await safe_answer(msg, build_verifying(1))
        try:
            await asyncio.sleep(0.3)
            try:
                data = await resolve_channel(client, raw)
            except ValueError as ve:
                return await m.edit_text(
                    _err("Could not resolve channel",
                         f"{emo('fire','⚠️')} <b>Reason:</b> {html.escape(str(ve))}"),
                    reply_markup=kb_jrdm_cancel())

            pending = data.get("pending_requests")
            if pending is None:
                JRDM_STATE.pop(uid, None)
                return await m.edit_text(
                    _err("Cannot read join requests",
                         f"<b>Channel:</b> {html.escape(data['name'])}\n"
                         f"<b>Reason:</b> Your account must be an admin with "
                         f"<i>Add Users</i> permission."),
                    reply_markup=kb_jrdm_cancel())

            if pending == 0:
                JRDM_STATE.pop(uid, None)
                return await m.edit_text(
                    _ok("No pending requests",
                        f"<b>Channel:</b> {html.escape(data['name'])}\n"
                        f"<b>Pending:</b> 0\n\n"
                        f"<b>There are no join requests to DM.</b>"),
                    reply_markup=_back_cc())

            set_channel(uid, data)
            state["step"] = "message"
            state["channel"] = data
            state["pending"] = pending
            await m.edit_text(build_jrdm_channel_ok(data, pending),
                              reply_markup=kb_jrdm_cancel())
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass
        return

    # STEP 2 — Message (Text / Photo + Premium Emojis)
    if state["step"] == "message":
        msg_type = "text"
        text = ""
        entities = None
        photo_file_id = None

        if msg.photo:
            msg_type = "photo"
            photo_file_id = msg.photo[-1].file_id
            text = msg.caption or ""
            entities = msg.caption_entities
        elif msg.text:
            text = msg.text
            entities = msg.entities
        else:
            return await safe_answer(msg, _err("Invalid content",
                "<b>Send text or a photo with caption.</b>\n"
                "<b>Premium / Custom Emojis are fully supported.</b>"),
                reply_markup=kb_jrdm_cancel())

        state["msg_type"] = msg_type
        state["text"] = text
        state["entities"] = entities
        state["photo_file_id"] = photo_file_id
        state["step"] = "limit"

        await safe_answer(msg, build_jrdm_limit(state["pending"]),
                          reply_markup=kb_jrdm_cancel())
        return

    # STEP 3 — Limit + Execute
    if state["step"] == "limit":
        raw = (msg.text or "").strip().lower()
        if raw in ("all", "a", "*"):
            count = state["pending"]
        elif raw.isdigit():
            count = int(raw)
            if count <= 0:
                return await safe_answer(msg, _err("Invalid number",
                    "<b>Send a positive number or</b> <code>all</code>."),
                    reply_markup=kb_jrdm_cancel())
            count = min(count, state["pending"])
        else:
            return await safe_answer(msg, _err("Invalid input",
                "<b>Send a number or</b> <code>all</code>."),
                reply_markup=kb_jrdm_cancel())

        channel = state["channel"]
        msg_type = state["msg_type"]
        text = state["text"]
        entities = state.get("entities")
        photo_file_id = state.get("photo_file_id")
        tele_entities = convert_entities(entities)

        client = await get_client(uid)
        if not client:
            JRDM_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Session expired.",
                "<b>Please log in again via Access &amp; Subscription.</b>"),
                reply_markup=kb_account_required())

        processing = await safe_answer(msg, build_jrdm_processing(count))
        JRDM_STATE.pop(uid, None)

        try:
            cid = int(channel["id"])
            ah = int(channel.get("access_hash") or 0)
            entity = None
            if ah:
                try:
                    entity = InputPeerChannel(cid, ah)
                except Exception:
                    pass
            if not entity and channel.get("username"):
                try:
                    entity = await client.get_entity("@" + str(channel["username"]).lstrip("@"))
                except Exception:
                    pass
            if not entity:
                try:
                    entity = await client.get_entity(PeerChannel(cid))
                except Exception:
                    pass
            if not entity:
                try:
                    async for dialog in client.iter_dialogs(limit=50):
                        if getattr(dialog.entity, "id", None) == cid:
                            entity = dialog.entity
                            break
                except Exception:
                    pass
            if not entity:
                entity = PeerChannel(cid)

            target_ids, peer_map = await fetch_pending_user_ids(client, entity, count)

            # ── Daily cold-DM quota (anti-spam / anti-account-ban) ──
            quota_left = max(0, MAX_DAILY_COLD_DMS - get_counter(uid, "cold_dm"))
            quota_note = ""
            if quota_left <= 0:
                await processing.edit_text(
                    _err("Daily DM limit reached",
                         f"<b>This account already sent</b> <code>{MAX_DAILY_COLD_DMS}</code> "
                         f"<b>cold DMs today (UTC day).</b>\n"
                         f"<b>Sending more today is the fastest way to get the account limited.</b>\n"
                         f"<b>Limit resets at 00:00 UTC.</b>"),
                    reply_markup=_back_cc())
                return
            if len(target_ids) > quota_left:
                target_ids = target_ids[:quota_left]
                quota_note = (f"⚠️ Limited to {quota_left} DMs — daily safety quota "
                              f"({MAX_DAILY_COLD_DMS}/day) reached for this account.")

            if not target_ids:
                await processing.edit_text(
                    _err("No users found",
                         "<b>Could not fetch pending request users.</b>\n"
                         "Ensure your logged-in account has <i>Add Users</i> admin permission."),
                    reply_markup=_back_cc())
                return

            total = len(target_ids)
            ok = 0
            failed = 0
            campaign_flags = {"force_caption_split": False, "strip_custom_emoji": False}

            photo_bytes = None
            if msg_type == "photo" and photo_file_id:
                try:
                    from io import BytesIO
                    bio = BytesIO()
                    await msg.bot.download(file=photo_file_id, destination=bio)
                    photo_bytes = bio.getvalue()
                except Exception as e:
                    await processing.edit_text(_exc("Failed to download photo", e),
                                               reply_markup=_back_cc())
                    return

            async def _send_single_photo(target, caption_text, caption_ents):
                from io import BytesIO
                bio = BytesIO(photo_bytes)
                bio.name = "photo.jpg"
                try:
                    await client.send_file(
                        target, bio,
                        caption=caption_text or None,
                        formatting_entities=caption_ents,
                        force_document=False,
                    )
                except FloodWaitError:
                    raise
                except Exception as ex:
                    err_u = str(ex).upper()
                    if any(k in err_u for k in (
                        "CAPTION_TOO_LONG", "MESSAGE_TOO_LONG",
                        "PREMIUM_ACCOUNT_REQUIRED", "USER_IS_BLOCKED",
                        "PEER_FLOOD", "USER_PRIVACY", "INPUT_USER_DEACTIVATED",
                        "CHAT_WRITE_FORBIDDEN", "YOU_BLOCKED_USER"
                    )):
                        raise
                    bio2 = BytesIO(photo_bytes)
                    bio2.name = "photo.jpg"
                    await client.send_file(
                        target, bio2,
                        caption=caption_text or None,
                        formatting_entities=caption_ents,
                    )

            async def _send_parts(user_id):
                target = peer_map.get(user_id, user_id)
                strip_ce = campaign_flags["strip_custom_emoji"]
                ents_full = _clone_entities(tele_entities, strip_custom_emoji=strip_ce)

                if msg_type == "photo" and photo_bytes:
                    # Always try sending as ONE single photo+caption message (no splitting!)
                    if not campaign_flags["force_caption_split"]:
                        try:
                            await _send_single_photo(target, text or "", ents_full)
                            return
                        except FloodWaitError:
                            raise
                        except Exception as ex:
                            err_u = str(ex).upper()
                            if "PREMIUM_ACCOUNT_REQUIRED" in err_u and not strip_ce:
                                campaign_flags["strip_custom_emoji"] = True
                                ents_full = _clone_entities(tele_entities, strip_custom_emoji=True)
                                await _send_single_photo(target, text or "", ents_full)
                                return
                            if "CAPTION_TOO_LONG" in err_u:
                                # Only fall back if Telegram server enforces 1024-char limit (non-Premium)
                                campaign_flags["force_caption_split"] = True
                            else:
                                raise

                    # Emergency fallback only when Telegram rejects single caption length
                    parts = split_message(text or "", ents_full, MAX_CAPTION_LEN)
                    first_text, first_ents = parts[0]
                    await _send_single_photo(target, first_text, first_ents)
                    for t, ents in parts[1:]:
                        if t:
                            await client.send_message(target, t, formatting_entities=ents)
                            await asyncio.sleep(0.05)
                else:
                    # Text message: send as ONE single message whenever <= 4096 UTF-16 code units
                    if utf16_len(text) <= MAX_TEXT_LEN:
                        try:
                            await client.send_message(target, text, formatting_entities=ents_full)
                            return
                        except FloodWaitError:
                            raise
                        except Exception as ex:
                            err_u = str(ex).upper()
                            if "PREMIUM_ACCOUNT_REQUIRED" in err_u and not strip_ce:
                                campaign_flags["strip_custom_emoji"] = True
                                ents_full = _clone_entities(tele_entities, strip_custom_emoji=True)
                                await client.send_message(target, text, formatting_entities=ents_full)
                                return
                            if "MESSAGE_TOO_LONG" not in err_u:
                                raise

                    # Emergency fallback only if text exceeds Telegram's 4096 UTF-16 limit
                    parts = split_message(text, ents_full, MAX_TEXT_LEN)
                    for t, ents in parts:
                        if t:
                            await client.send_message(target, t, formatting_entities=ents)
                            await asyncio.sleep(0.05)

            # Safe human-like sequential delivery: avoids PEER_FLOOD and ban penalties
            safety_note = ""
            for idx, target_uid_ in enumerate(target_ids):
                try:
                    await _send_parts(target_uid_)
                    ok += 1
                except FloodWaitError as fw:
                    if fw.seconds > 60:
                        safety_note = f"⚠️ Telegram FloodWait ({fw.seconds}s). Stopped early to protect your account."
                        break
                    await asyncio.sleep(fw.seconds + 1)
                    try:
                        await _send_parts(target_uid_)
                        ok += 1
                    except Exception:
                        failed += 1
                except Exception as ex:
                    err_u = str(ex).upper()
                    if "PEER_FLOOD" in err_u:
                        safety_note = "⚠️ Telegram PEER_FLOOD anti-spam limit reached. Stopped early to protect your account from restriction."
                        break
                    if any(k in err_u for k in ("USER_DEACTIVATED", "AUTH_KEY_UNREGISTERED", "SESSION_REVOKED")):
                        safety_note = "⚠️ Telegram session was disconnected."
                        break
                    failed += 1

                # Human-like randomised pacing. Fixed 1.5s intervals to hundreds of
                # strangers is the classic spam pattern -> account restriction.
                if idx < total - 1:
                    await _human_pause(MIN_DM_DELAY, MIN_DM_DELAY * 2.2)
                    bump_counter(uid, "cold_dm", 1)

                # Update progress periodically
                if (idx + 1) % 5 == 0 or (idx + 1) == total:
                    try:
                        await processing.edit_text(
                            build_jrdm_progress(idx + 1, total, ok, failed))
                    except TelegramBadRequest:
                        pass

            if quota_note:
                safety_note = (safety_note + "\n" + quota_note).strip()
            await processing.edit_text(
                build_jrdm_done(channel, ok, failed, total, note=safety_note),
                reply_markup=_back_cc())

        except Exception as e:
            try:
                await processing.edit_text(_exc("Error during campaign", e),
                                           reply_markup=_back_cc())
            except Exception:
                pass
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass

# ── CHANNEL CLEANER FLOW ──
async def handle_cleaner_text(msg):
    uid = msg.from_user.id
    state = CLEANER_STATE.get(uid)
    if not state: return
    if not has_pro_access(uid):
        CLEANER_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())

    if state["step"] == "link":
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty input", "<b>Send a channel link.</b>"),
                                     reply_markup=kb_cleaner_cancel())

        client = await get_client(uid)
        if not client:
            CLEANER_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Session expired.",
                "<b>Please log in again via Access &amp; Subscription.</b>"),
                reply_markup=kb_account_required())

        m = await safe_answer(msg, build_verifying(1))
        try:
            await asyncio.sleep(0.4)
            try:
                data = await resolve_channel(client, raw)
            except ValueError as ve:
                return await m.edit_text(
                    _err("Could not resolve channel",
                         f"{emo('fire','⚠️')} <b>Reason:</b> {html.escape(str(ve))}"),
                    reply_markup=kb_cleaner_cancel())

            if not data.get("is_admin"):
                CLEANER_STATE.pop(uid, None)
                return await m.edit_text(
                    _err("Admin required",
                         f"<b>Channel:</b> {html.escape(data['name'])}\n"
                         f"<b>Reason:</b> Your account must be an admin with "
                         f"<i>Delete Messages</i> permission to run the cleaner."),
                    reply_markup=kb_cleaner_cancel())

            await m.edit_text(build_verifying(3))
            await asyncio.sleep(0.3)

            # Fetch total posts (max message ID)
            total_msgs = 0
            try:
                latest = await client.get_messages(PeerChannel(int(data["id"])), limit=1)
                if latest:
                    total_msgs = latest[0].id
            except Exception:
                pass

            set_channel(uid, data)
            state["step"] = "confirm"
            state["channel"] = data
            state["total_msgs"] = total_msgs

            await m.edit_text(
                build_cleaner_details(data, total_msgs),
                reply_markup=kb_cleaner_confirm())
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass
        return

@dp.callback_query(F.data == "clean:confirm")
async def cb_clean_confirm(cb):
    await cb.answer()
    uid = cb.from_user.id

    if not has_pro_access(uid):
        CLEANER_STATE.pop(uid, None)
        return await run_verification(cb)

    state = CLEANER_STATE.get(uid)
    if not state or state.get("step") != "confirm":
        return await cb.answer("Session expired. Start again.", show_alert=True)

    channel = state["channel"]
    CLEANER_STATE.pop(uid, None)

    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session expired.",
            "<b>Please log in again via Access &amp; Subscription.</b>"),
            kb_account_required())

    try:
        entity = await client.get_entity(PeerChannel(int(channel["id"])))
        await execute_cleaner(cb, client, entity)
    except Exception as e:
        try:
            await safe_edit(cb, _exc("Cleaner error", e), _back_cc())
        except Exception:
            pass
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def execute_cleaner(cb, client, entity):
    # Get initial max ID for display
    initial_max = 0
    try:
        before = await client.get_messages(entity, limit=1)
        if before:
            initial_max = before[0].id
    except Exception:
        pass

    # ── Attempt 1: fast bulk delete via DeleteHistoryRequest ──
    await safe_edit(cb, build_cleaner_fast_start(), None)
    try:
        await client(DeleteHistoryRequest(
            peer=entity, max_id=0, just_clear=False, revoke=True))
        await asyncio.sleep(2)
    except FloodWaitError as fw:
        await asyncio.sleep(fw.seconds + 2)
    except Exception:
        pass

    # Verify if channel is now empty
    try:
        after = await client.get_messages(entity, limit=1)
    except Exception as e:
        return await safe_edit(cb, _exc("Cleaner verification failed", e), _back_cc())

    if not after:
        return await safe_edit(cb, build_cleaner_done_fast(initial_max), _back_cc())

    # ── Attempt 2: batched DeleteMessagesRequest ──
    max_id = after[0].id
    if max_id <= 0:
        return await safe_edit(cb, build_cleaner_done_fast(initial_max), _back_cc())

    deleted = 0
    failed = 0
    batch_size = 100
    total_batches = (max_id + batch_size - 1) // batch_size
    processed = 0
    start_time = asyncio.get_event_loop().time()

    for batch_start in range(1, max_id + 1, batch_size):
        batch_end = min(batch_start + batch_size, max_id + 1)
        ids = list(range(batch_start, batch_end))

        try:
            result = await client(DeleteMessagesRequest(channel=entity, id=ids))
            cnt = getattr(result, "pts_count", None)
            deleted += cnt if cnt is not None else len(ids)
        except FloodWaitError as fw:
            await asyncio.sleep(fw.seconds + 2)
            try:
                result = await client(DeleteMessagesRequest(channel=entity, id=ids))
                cnt = getattr(result, "pts_count", None)
                deleted += cnt if cnt is not None else 0
            except Exception:
                failed += len(ids)
        except Exception:
            failed += len(ids)

        processed += 1

        if processed % 5 == 0 or processed == total_batches:
            elapsed = asyncio.get_event_loop().time() - start_time
            try:
                await safe_edit(
                    cb,
                    build_cleaner_progress(processed, total_batches, deleted, failed, elapsed),
                    None)
            except TelegramBadRequest:
                pass

        await asyncio.sleep(0.15)

    # Final verification
    remaining = 0
    try:
        final = await client.get_messages(entity, limit=1)
        if final:
            remaining = final[0].id
    except Exception:
        pass

    return await safe_edit(cb, build_cleaner_done(deleted, failed, remaining), _back_cc())

# ── PRO SETUP FLOW & BOT-POWERED AUTOMATION (100% BOT API) ──
def _format_dm_fail_reason(err_str: str) -> str:
    low = (err_str or "").lower()
    if "can't initiate conversation" in low or "forbidden" in low and "bot can't" in low:
        return "User never pressed /start on the bot"
    if "blocked by the user" in low or "user is deactivated" in low:
        return "User blocked the bot or account deactivated"
    if "chat not found" in low:
        return "User chat not found (never started bot)"
    return (err_str or "Send failed")[:100]

def _apply_dm_placeholders(text: str, raw_ents: list, user=None, chat_title: str = ""):
    if not text or ("#name#" not in text and "#channel#" not in text):
        return text, raw_ents
    repl = {
        "#name#": (getattr(user, "first_name", None) or "User") if user else "User",
        "#channel#": chat_title or "Channel",
    }
    ents = [dict(e) for e in (raw_ents or [])]
    pat = re.compile(r"#(?:name|channel)#")
    for m in reversed(list(pat.finditer(text))):
        val = repl[m.group(0)]
        u_map = _py_to_utf16_map(text)
        ms_u = u_map[m.start()]
        me_u = u_map[m.end()]
        delta = utf16_len(val) - (me_u - ms_u)
        text = text[:m.start()] + val + text[m.end():]
        new_ents = []
        for e in ents:
            es = int(e.get("offset", 0))
            el = int(e.get("length", 0))
            ee = es + el
            if ee <= ms_u:
                new_ents.append(e)
            elif es >= me_u:
                e["offset"] = es + delta
                new_ents.append(e)
            elif es <= ms_u and ee >= me_u:
                e["length"] = max(0, el + delta)
                if e["length"] > 0:
                    new_ents.append(e)
        ents = new_ents
    return text, ents

async def _send_pro_bot_dm(bot: Bot, target_uid: int, cfg: dict, user=None, chat_title: str = "", is_join_req: bool = False):
    msg_type = cfg.get("msg_type")
    raw_text = cfg.get("text") or ""
    raw_ents = cfg.get("entities") or []
    text, raw_ents = _apply_dm_placeholders(raw_text, raw_ents, user=user, chat_title=chat_title)
    photo_file_id = cfg.get("photo_file_id")
    photo_path = cfg.get("photo_path")

    async def _send_photo_with(media, cap_text, cap_ents):
        return await bot.send_photo(
            chat_id=target_uid,
            photo=media,
            caption=cap_text or None,
            caption_entities=cap_ents,
            parse_mode=None,
        )

    async def _attempt(strip_ce=False):
        ents = deserialize_aiogram_entities(raw_ents, strip_custom_emoji=strip_ce)
        if msg_type == "photo":
            media = photo_file_id
            if not media and photo_path and os.path.exists(photo_path):
                media = FSInputFile(photo_path)
            if not media:
                raise ValueError("Photo missing")

            # ANTI-BAN PROTECTION:
            # Telegram strictly permits only ONE greeting message to unstarted users who submit a join request.
            # Never split into 2 separate messages (photo + text) for join requests, as the 2nd message
            # will be rejected as unauthorized cold messaging and lead to bot bans!
            if utf16_len(text) > 1024:
                if is_join_req:
                    # Truncate to ensure single-message photo caption
                    safe_caption = text[:1000] + "..."
                    await _send_photo_with(media, safe_caption, None)
                    return
                else:
                    try:
                        await _send_photo_with(media, text, ents)
                    except TelegramBadRequest as pex:
                        if "caption is too long" in str(pex).lower():
                            await _send_photo_with(media, "", None)
                            await bot.send_message(
                                chat_id=target_uid,
                                text=text,
                                entities=ents,
                                parse_mode=None,
                                disable_web_page_preview=True,
                            )
                            return
                        raise
            else:
                await _send_photo_with(media, text, ents)
        else:
            await bot.send_message(
                chat_id=target_uid,
                text=text,
                entities=ents,
                parse_mode=None,
                disable_web_page_preview=True,
            )

    try:
        await _attempt(strip_ce=False)
        return True, ""
    except TelegramForbiddenError as fe:
        low = str(fe).lower()
        if "blocked" in low:
            return False, "User blocked the bot"
        return False, "User privacy disallowed bot DM"
    except TelegramRetryAfter as ra:
        await asyncio.sleep(min(ra.retry_after, 5.0))
        try:
            await _attempt(strip_ce=True)
            return True, ""
        except Exception as ex3:
            return False, _format_dm_fail_reason(str(ex3))
    except TelegramBadRequest as ex:
        low = str(ex).lower()
        if any(k in low for k in ("emoji", "entit", "document", "custom_emoji", "parse", "tag")):
            try:
                await _attempt(strip_ce=True)
                return True, ""
            except Exception as ex2:
                return False, _format_dm_fail_reason(str(ex2))
        return False, _format_dm_fail_reason(str(ex))
    except Exception as ex:
        return False, _format_dm_fail_reason(str(ex))

def _find_pro_channels_for_chat(chat_id: int, mode: str):
    matches = []
    users = load_users()
    target_cid = int(chat_id)
    for uid_str in users.keys():
        try:
            uid = int(uid_str)
        except ValueError:
            continue
        if not has_pro_access(uid):
            continue
        channels = get_pro_channels(uid)
        ch = channels.get(str(target_cid))
        if not ch:
            continue
        cfg = ch.get(mode) or {}
        if cfg.get("enabled") and cfg.get("msg_type"):
            matches.append((uid, str(target_cid)))
    return matches

@dp.my_chat_member()
async def on_bot_member_update(update: ChatMemberUpdated):
    """Track channels where the bot itself is added/promoted as Admin (100% Bot API)."""
    chat_type = getattr(update.chat.type, "value", str(update.chat.type)).lower()
    if chat_type != "channel":
        return
    new_status = getattr(update.new_chat_member.status, "value", str(update.new_chat_member.status)).lower()
    chats = load_bot_chats()
    cid_str = str(update.chat.id)
    if new_status in ("administrator", "creator"):
        chats[cid_str] = {
            "id": int(update.chat.id),
            "title": update.chat.title or "Channel",
            "username": getattr(update.chat, "username", None),
            "added_by": update.from_user.id if update.from_user else None,
            "status": new_status,
        }
    else:
        chats.pop(cid_str, None)
    save_bot_chats(chats)

_JOIN_REQ_LOCK = asyncio.Lock()
_LAST_JOIN_REQ_TIME = 0.0

@dp.chat_join_request()
async def on_pro_join_request(request: ChatJoinRequest, bot: Bot):
    """Handle join requests for BOTH Force Channel Join auto-unlock AND Pro Setup ON-REQ-DM (100% Anti-Ban Safe)."""
    global _LAST_JOIN_REQ_TIME
    s = load_settings()
    if s["paused"]:
        return
    user = request.from_user
    if not user or user.is_bot:
        return
    chat = request.chat

    # Telegram Bot API 6.1+: Use dedicated user_chat_id to authorize messaging join requesters
    target_chat_id = getattr(request, "user_chat_id", None) or user.id

    # ── Global cold-DM rate limiter ────────────────────────────────────────
    # Sending an unsolicited DM to everyone who taps "Join" is the fastest way
    # to collect spam reports and get the BOT banned, so:
    #   • at most ONE cold DM every 15 seconds across the whole bot
    #   • only to users who already started the bot once (see known_user below)
    async with _JOIN_REQ_LOCK:
        now = time.time()
        elapsed = now - _LAST_JOIN_REQ_TIME
        can_cold_dm = elapsed >= 15.0
        if can_cold_dm:
            _LAST_JOIN_REQ_TIME = now

    # 1. Force Channel Join: auto-unlock record in fsub_verified.json
    fsub_cid = s.get("fsub_channel_id")
    is_fsub_channel = bool(s.get("fsub_enabled") and fsub_cid is not None and int(chat.id) == int(fsub_cid))
    already_verified = False
    if is_fsub_channel and not is_user_banned(user.id) and not is_user_paused(user.id):
        already_verified = is_fsub_verified(fsub_cid, user.id)
        mark_fsub_verified(fsub_cid, user.id)
        register_user(user)

    # 2. Pro Setup ON-REQ-DM (join request is NOT approved — bot DMs the user directly)
    matches = _find_pro_channels_for_chat(chat.id, "req_dm")
    sent_pro_dm = False
    known_user = str(user.id) in load_users()   # only people who already pressed /start

    if matches and can_cold_dm and known_user:
        for owner_uid, cid_str in matches:
            if is_user_banned(owner_uid) or is_user_paused(owner_uid):
                continue
            ch = get_pro_channel(owner_uid, cid_str)
            if not ch:
                continue
            cfg = ch.get("req_dm") or {}
            if not cfg.get("enabled") or not cfg.get("msg_type"):
                continue

            # Send to target_chat_id with strict single-message anti-ban guarantee
            ok, err_reason = await _send_pro_bot_dm(
                bot, target_chat_id, cfg, user=user, chat_title=chat.title or ch.get("name", ""), is_join_req=True
            )
            sent_pro_dm = True
            if ok:
                ch["req_dm"]["sent"] = ch["req_dm"].get("sent", 0) + 1
                ch["req_dm"]["last_error"] = None
                dm_status = "Sent ✅"
            else:
                ch["req_dm"]["failed"] = ch["req_dm"].get("failed", 0) + 1
                ch["req_dm"]["last_error"] = err_reason
                dm_status = f"Failed ({err_reason})"
            save_pro_channel(owner_uid, cid_str, ch)
            if cfg.get("alerts", True):
                add_notification("req_dm", owner_uid, user, chat, ch.get("name"), dm_status, ok)
            break  # Exactly ONE greeting message sent per join request

    # 3. If no Pro ON-REQ-DM was configured, but this is the Force Join channel, send start menu once
    if not sent_pro_dm and is_fsub_channel and not already_verified and not is_user_banned(user.id) and not is_user_paused(user.id):
        info = get_user(user.id) or register_user(user)
        menu_text = build_start(user, info)
        try:
            await bot.send_message(
                target_chat_id,
                menu_text,
                reply_markup=kb_start(),
                disable_web_page_preview=True,
                protect_content=is_protected(),
            )
        except TelegramForbiddenError:
            pass
        except TelegramBadRequest as ex:
            if _is_entity_error(str(ex)):
                try:
                    await bot.send_message(
                        target_chat_id,
                        _strip(menu_text),
                        reply_markup=kb_start(),
                        disable_web_page_preview=True,
                        protect_content=is_protected(),
                    )
                except Exception:
                    pass
        except Exception:
            pass

@dp.chat_member()
async def on_pro_member_update(update: ChatMemberUpdated, bot: Bot):
    """Member leaves a channel -> bot sends configured ON-LEFT-DM to the user."""
    old_status = getattr(update.old_chat_member.status, "value", str(update.old_chat_member.status)).lower()
    new_status = getattr(update.new_chat_member.status, "value", str(update.new_chat_member.status)).lower()
    chat_type = getattr(update.chat.type, "value", str(update.chat.type)).lower()

    if load_settings()["paused"]:
        return
    if chat_type != "channel":
        return
    if not (old_status in ("member", "restricted", "administrator")
            and new_status in ("left", "kicked")):
        return

    user = update.old_chat_member.user or update.new_chat_member.user
    if not user or user.is_bot:
        return

    chat = update.chat
    matches = _find_pro_channels_for_chat(chat.id, "left_dm")
    if not matches:
        return

    for owner_uid, cid_str in matches:
        if is_user_banned(owner_uid) or is_user_paused(owner_uid):
            continue
        ch = get_pro_channel(owner_uid, cid_str)
        if not ch:
            continue
        cfg = ch.get("left_dm") or _default_pro_mode("left_dm")
        if not cfg.get("enabled") or not cfg.get("msg_type"):
            continue
        ok, err_reason = await _send_pro_bot_dm(
            bot, user.id, cfg, user=user, chat_title=chat.title or ch.get("name", "")
        )
        if ok:
            ch["left_dm"]["sent"] = ch["left_dm"].get("sent", 0) + 1
            ch["left_dm"]["last_error"] = None
            dm_status = "Sent ✅"
        else:
            ch["left_dm"]["failed"] = ch["left_dm"].get("failed", 0) + 1
            ch["left_dm"]["last_error"] = err_reason
            dm_status = f"Failed ({err_reason})"
        save_pro_channel(owner_uid, cid_str, ch)
        if cfg.get("alerts", True):
            add_notification("left_dm", owner_uid, user, chat, ch.get("name"), dm_status, ok)

def _parse_bot_chat_ref(raw: str):
    raw = (raw or "").strip()
    if not raw:
        return None, "empty"
    if re.match(r"^-100\d+$", raw):
        return int(raw), "id"
    m_c = re.match(r"^(?:https?://)?t\.me/c/(\d+)", raw)
    if m_c:
        return int(f"-100{m_c.group(1)}"), "id"
    if re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)", raw):
        return raw, "invite"
    m_u = re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{3,})", raw)
    if m_u:
        return "@" + m_u.group(1), "username"
    if raw.startswith("@"):
        return raw, "username"
    if re.match(r"^\d{6,}$", raw):
        return int(f"-100{raw}"), "id"
    if re.match(r"^[A-Za-z0-9_]{3,}$", raw):
        return "@" + raw, "username"
    return None, "invalid"

async def _find_bot_chat_by_invite(bot: Bot, invite_url: str):
    norm_target = invite_url.rstrip("/").replace("http://", "https://")
    if not norm_target.startswith("https://"):
        norm_target = "https://" + norm_target
    bot_chats = load_bot_chats()
    for cid_str in list(bot_chats.keys()):
        try:
            chat = await bot.get_chat(int(cid_str))
            inv = getattr(chat, "invite_link", None) or ""
            if inv and inv.rstrip("/") == norm_target:
                return int(cid_str)
        except Exception:
            continue
    return None

async def _run_pro_channel_verify(msg: Message, bot: Bot, uid: int, channel_input, edit_target: Message = None):
    m = edit_target if edit_target is not None else await safe_answer(msg, build_pro_verifying(1))
    if edit_target is not None:
        try:
            await m.edit_text(build_pro_verifying(1))
        except Exception:
            pass
    try:
        if isinstance(channel_input, int):
            chat_ref, kind = channel_input, "id"
        else:
            chat_ref, kind = _parse_bot_chat_ref(str(channel_input))
            if not chat_ref:
                return await m.edit_text(
                    _err("Invalid Channel Link / ID",
                         "<b>Send a valid format:</b>\n"
                         "• <code>@channelusername</code>\n"
                         "• <code>https://t.me/channelusername</code>\n"
                         "• <code>-1001234567890</code>\n"
                         "• <b>Or forward any post from your channel!</b>"),
                    reply_markup=kb_pro_verify_prompt(uid))

            if kind == "invite":
                matched_cid = await _find_bot_chat_by_invite(bot, str(channel_input))
                if matched_cid:
                    chat_ref = matched_cid
                else:
                    return await m.edit_text(
                        _err("Private Invite Link Detected",
                             f"<b>Telegram Bot API cannot resolve</b> <code>t.me/+...</code> <b>invite links directly.</b>\n\n"
                             f"{emo('check','✅')} <b>How to verify this private channel with the Bot:</b>\n"
                             f"1. Make sure @{BOT_USERNAME} is <b>Admin</b> in the channel.\n"
                             f"2. <b>Forward ANY post from that channel</b> to me here, OR\n"
                             f"3. Send the channel's numeric ID (e.g. <code>-1001234567890</code>)."),
                        reply_markup=kb_pro_verify_prompt(uid))

        await asyncio.sleep(0.25)
        try:
            chat = await bot.get_chat(chat_ref)
        except Exception as ex:
            return await m.edit_text(
                _err("Bot Cannot Access Channel",
                     f"{emo('fire','⚠️')} <b>Reason:</b> <code>{html.escape(str(ex)[:140])}</code>\n\n"
                     f"<b>Make sure you added</b> @{BOT_USERNAME} <b>as Admin in this channel first!</b>"),
                reply_markup=kb_pro_verify_prompt(uid))

        chat_type = getattr(chat.type, "value", str(chat.type)).lower()
        if chat_type != "channel":
            return await m.edit_text(
                _err("Channel Required",
                     "<b>Please send a Telegram Channel link, ID, or forwarded channel post (not a group or private chat).</b>"),
                reply_markup=kb_pro_verify_prompt(uid))

        await m.edit_text(build_pro_verifying(2))
        await asyncio.sleep(0.25)

        bot_me = await bot.get_me()
        try:
            bot_member = await bot.get_chat_member(chat.id, bot_me.id)
        except Exception:
            return await m.edit_text(
                _err("Bot Not In Channel",
                     f"<b>Add</b> @{html.escape(bot_me.username or BOT_USERNAME)} <b>as Admin in</b> "
                     f"<b>{html.escape(chat.title or 'your channel')}</b> <b>and try again.</b>"),
                reply_markup=kb_pro_verify_prompt(uid))

        bot_status = getattr(bot_member.status, "value", str(bot_member.status)).lower()
        if bot_status not in ("administrator", "creator"):
            return await m.edit_text(
                _err("Bot Admin Rights Required",
                     f"<b>Channel:</b> {html.escape(chat.title or '—')}\n"
                     f"<b>Current Bot Status:</b> <code>{html.escape(bot_status)}</code>\n\n"
                     f"{emo('fire','⚠️')} <b>Please promote</b> @{html.escape(bot_me.username or BOT_USERNAME)} "
                     f"<b>to Administrator (with Invite Users permission) so it can send ON-REQ-DM &amp; ON-LEFT-DM!</b>"),
                reply_markup=kb_pro_verify_prompt(uid))

        await m.edit_text(build_pro_verifying(3))
        await asyncio.sleep(0.25)

        member_count = None
        try:
            member_count = await bot.get_chat_member_count(chat.id)
        except Exception:
            pass

        await m.edit_text(build_pro_verifying(4))
        await asyncio.sleep(0.25)

        can_invite = bool(getattr(bot_member, "can_invite_users", False) or bot_status == "creator")
        un = getattr(chat, "username", None)
        short_id = str(chat.id)[4:] if str(chat.id).startswith("-100") else str(abs(chat.id))
        link = f"https://t.me/{un}" if un else f"https://t.me/c/{short_id}"
        cid_str = str(int(chat.id))

        # Preserve existing req_dm / left_dm config if re-verifying an existing channel
        existing = get_pro_channel(uid, cid_str) or {}
        data = {
            "name": chat.title or "Unknown",
            "id": int(short_id) if short_id.isdigit() else chat.id,
            "bot_chat_id": int(chat.id),
            "username": un,
            "link": link,
            "members": member_count,
            "bot_is_admin": True,
            "can_invite_users": can_invite,
            "is_public": bool(un),
            "req_dm": existing.get("req_dm") or _default_pro_mode("req_dm"),
            "left_dm": existing.get("left_dm") or _default_pro_mode("left_dm"),
        }

        save_pro_channel(uid, cid_str, data)
        # Also cache in bot_chats
        bc = load_bot_chats()
        bc[cid_str] = {
            "id": int(chat.id),
            "title": data["name"],
            "username": un,
            "added_by": uid,
            "status": bot_status,
        }
        save_bot_chats(bc)
        PRO_SETUP_STATE.pop(uid, None)

        await m.edit_text(build_pro_verify_done(data, can_invite),
                          reply_markup=kb_pro_verify_done(cid_str))
    except Exception as e:
        try:
            await m.edit_text(_exc("Pro Setup verification error", e),
                              reply_markup=kb_pro_cancel("pro:home"))
        except Exception:
            pass

def _extract_forwarded_channel_id(msg: Message):
    fo = getattr(msg, "forward_origin", None)
    if fo is not None:
        chat = getattr(fo, "chat", None)
        if chat and getattr(chat.type, "value", str(chat.type)).lower() == "channel":
            return int(chat.id)
    ffc = getattr(msg, "forward_from_chat", None)
    if ffc and getattr(ffc.type, "value", str(ffc.type)).lower() == "channel":
        return int(ffc.id)
    return None

async def handle_pro_setup_text(msg: Message, bot: Bot):
    uid = msg.from_user.id
    state = PRO_SETUP_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        PRO_SETUP_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())

    step = state.get("step")
    if step == "verify_link":
        fwd_cid = _extract_forwarded_channel_id(msg)
        if fwd_cid is not None:
            return await _run_pro_channel_verify(msg, bot, uid, fwd_cid)
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty input",
                "<b>Send a channel link, ID, or forward any post from your channel.</b>"),
                reply_markup=kb_pro_verify_prompt(uid))
        return await _run_pro_channel_verify(msg, bot, uid, raw)

    if step in ("req_msg", "left_msg"):
        cid_str = str(state.get("cid") or "")
        ch = get_pro_channel(uid, cid_str)
        if not ch:
            PRO_SETUP_STATE.pop(uid, None)
            return await safe_answer(msg, _err("Channel not found",
                "<b>Please verify your channel again.</b>"),
                reply_markup=kb_pro_setup(uid))

        mode = "req_dm" if step == "req_msg" else "left_dm"
        msg_type = "text"
        text = ""
        entities = None
        photo_file_id = None
        photo_path = None

        if msg.photo:
            msg_type = "photo"
            photo_file_id = msg.photo[-1].file_id
            text = msg.caption or ""
            entities = msg.caption_entities
            os.makedirs(PRO_MEDIA_DIR, exist_ok=True)
            safe_cid = re.sub(r"[^0-9\-]", "", cid_str) or "ch"
            photo_path = os.path.join(PRO_MEDIA_DIR, f"{uid}_{safe_cid}_{mode}.jpg")
            try:
                await msg.bot.download(file=photo_file_id, destination=photo_path)
            except Exception as e:
                return await safe_answer(msg, _exc("Failed to save photo", e),
                                         reply_markup=kb_pro_cancel(f"pro:mode:{cid_str}:{mode}"))
        elif msg.text:
            text = msg.text
            entities = msg.entities
        else:
            return await safe_answer(msg, _err("Invalid content",
                "<b>Send text or a photo with caption.</b>\n"
                "<b>Premium / Custom Emojis are fully supported.</b>"),
                reply_markup=kb_pro_cancel(f"pro:mode:{cid_str}:{mode}"))

        ch[mode]["msg_type"] = msg_type
        ch[mode]["text"] = text
        ch[mode]["entities"] = serialize_entities(entities)
        ch[mode]["photo_file_id"] = photo_file_id
        ch[mode]["photo_path"] = photo_path
        ch[mode]["last_error"] = None
        save_pro_channel(uid, cid_str, ch)
        PRO_SETUP_STATE.pop(uid, None)

        await safe_answer(msg, build_pro_dm_panel(uid, cid_str, mode),
                          reply_markup=kb_pro_dm_panel(uid, cid_str, mode))

# ── FORCE CHANNEL JOIN (REQUEST-TO-JOIN GATE) ──
def build_fsub_gate():
    s = load_settings()
    title = html.escape(s.get("fsub_channel_title") or "Official Channel")
    return _q(
        f"{emo('check2','🔐')} <b>CHANNEL JOIN REQUEST REQUIRED</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Channel:</b> <b>{title}</b>\n\n"
        f"{emo('rocket','🚀')} <b>To unlock and use this bot:</b>\n"
        f"1. Tap <b>Send Join Request</b> below and request to join our channel.\n"
        f"2. The bot will <b>unlock automatically</b> and send your Main Menu immediately!\n{SEP}\n"
        f"{emo('gem','💎')} <b>Already sent a join request? Tap Verify below.</b>"
    )

def kb_fsub_gate():
    s = load_settings()
    link = s.get("fsub_channel_link") or "https://t.me"
    return _kb(
        [ibtn("Send Join Request", url=link, style="success", icon=BTN["channel"])],
        [ibtn("I Sent Request — Verify", callback_data="fsub:check", style="primary", icon=ACC["success"])],
    )

async def check_fsub_access(bot: Bot, uid: int) -> bool:
    """Returns True immediately if Force Join is OFF, unconfigured, or user is admin/verified."""
    if int(uid) == int(ADMIN_ID):
        return True
    s = load_settings()
    if not s.get("fsub_enabled"):
        return True
    cid = s.get("fsub_channel_id")
    link = s.get("fsub_channel_link")
    if not cid or not link:
        return True
    if is_fsub_verified(cid, uid):
        return True
    # Also allow users who are already members/admins of the channel
    try:
        m = await bot.get_chat_member(int(cid), int(uid))
        st = getattr(m.status, "value", str(m.status)).lower()
        if st in ("member", "administrator", "creator"):
            mark_fsub_verified(cid, uid)
            return True
    except Exception:
        pass
    return False

async def ensure_fsub(bot: Bot, target, is_cb: bool = False) -> bool:
    uid = target.from_user.id
    if await check_fsub_access(bot, uid):
        return True
    if is_cb:
        await safe_edit(target, build_fsub_gate(), kb_fsub_gate())
    else:
        await safe_answer(target, build_fsub_gate(), reply_markup=kb_fsub_gate(), disable_web_page_preview=True)
    return False

async def ensure_user_allowed(target, is_cb: bool = False) -> bool:
    """Enforce per-user Ban and Pause status cleanly (Admin is always exempt)."""
    uid = target.from_user.id
    if int(uid) == int(ADMIN_ID):
        return True
    if is_user_banned(uid):
        msg_txt = _q(
            f"{emo('fire','🚫')} <b>ACCESS BANNED</b>\n{SEP}\n"
            f"<b>You have been banned from using this bot by the administrator.</b>"
        )
        if is_cb:
            try:
                await target.answer("You are banned from using this bot.", show_alert=True)
            except Exception:
                pass
            try:
                await safe_edit(target, msg_txt)
            except Exception:
                pass
        else:
            await safe_answer(target, msg_txt)
        return False
    if is_user_paused(uid):
        msg_txt = _q(
            f"{emo('gear','⏸')} <b>ACCOUNT PAUSED</b>\n{SEP}\n"
            f"<b>Your access is currently paused by the administrator.</b>\n"
            f"<b>Please wait until your access is resumed.</b>"
        )
        if is_cb:
            try:
                await target.answer("Your account is currently paused.", show_alert=True)
            except Exception:
                pass
            try:
                await safe_edit(target, msg_txt)
            except Exception:
                pass
        else:
            await safe_answer(target, msg_txt)
        return False
    return True

# ── FIRST-TIME USER TERMS & CONDITIONS AGREEMENT ──
def build_terms():
    sep20 = "━" * 20
    return _q(
        f"{emo('check2','🔐')} <b>WELCOME TO TELEGRAM MARKETING BOT</b>\n"
        f"<b>Before using our services, please read and accept the following terms.</b>\n"
        f"{sep20}\n"
        f"{emo('star','📌')} <b>TERMS &amp; CONDITIONS</b>\n"
        f"• Use the bot only for legitimate and lawful purposes.\n"
        f"• Spam, scams, phishing, harassment, and abusive activities are strictly prohibited.\n"
        f"• Users are responsible for their actions and activities through this bot.\n"
        f"• Do not misuse account management, broadcasting, or marketing features.\n"
        f"• Keep your account credentials, OTPs, and session information secure.\n\n"
        f"{emo('fire','⚠️')} <b>IMPORTANT NOTICE</b>\n"
        f"• We are not responsible for Telegram account restrictions, bans, service interruptions, or misuse caused by users.\n"
        f"• Access may be suspended or permanently revoked if these rules are violated.\n\n"
        f"{emo('check2','🔒')} <b>PRIVACY</b>\n"
        f"• Your information may be processed to provide bot services. Never share sensitive account information unnecessarily.\n"
        f"{sep20}\n"
        f"{emo('new','📜')} <b>USER CONFIRMATION</b>\n"
        f"By clicking <b>I Agree and Continue</b>, you confirm that you have read, understood, and accepted all the terms mentioned above.\n"
        f"If you disagree, please select <b>Decline</b>.\n\n"
        f"<b>Thank you for using our platform!</b> {emo('glow','❤️')}\n"
        f"{emo('rocket','🚀')} <b>TELEGRAM MARKETING BOT</b>\n"
        f"<i>Smart Tools. Powerful Management.</i>"
    )

def kb_terms():
    return _kb(
        [ibtn("I Agree and Continue", callback_data="terms:agree", style="success", icon=ACC["success"])],
        [ibtn("Decline", callback_data="terms:decline", style="danger", icon=ACC["stop"])],
    )

def build_terms_declined():
    return _q(
        f"{emo('fire','⚠️')} <b>TERMS DECLINED</b>\n{SEP}\n"
        f"<b>You must accept the Terms &amp; Conditions to use TELEGRAM MARKETING BOT.</b>\n\n"
        f"{emo('rocket','🚀')} <b>Changed your mind? Tap Review Terms &amp; Conditions below or send /start anytime.</b>"
    )

def kb_terms_declined():
    return _kb([ibtn("Review Terms & Conditions", callback_data="terms:review", style="primary", icon=ACC["refresh"])])

async def ensure_terms_accepted(target, is_cb: bool = False) -> bool:
    uid = target.from_user.id
    if is_terms_accepted(uid):
        return True
    if is_cb:
        await safe_edit(target, build_terms(), kb_terms())
    else:
        await safe_answer(target, build_terms(), reply_markup=kb_terms(), disable_web_page_preview=True)
    return False

@dp.callback_query(F.data.startswith("terms:"))
async def cb_terms(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    act = cb.data.split(":", 1)[1] if ":" in cb.data else ""
    if act == "agree":
        register_user(cb.from_user)
        mark_terms_accepted(uid)
        await cb.answer("Terms accepted! Welcome!")
        if not await ensure_fsub(bot, cb, is_cb=True):
            return
        info = register_user(cb.from_user)
        return await safe_edit(cb, build_start(cb.from_user, info), kb_start())
    if act == "decline":
        await cb.answer("You declined the Terms & Conditions.")
        return await safe_edit(cb, build_terms_declined(), kb_terms_declined())
    await cb.answer()
    return await safe_edit(cb, build_terms(), kb_terms())

@dp.callback_query(F.data == "fsub:check")
async def cb_fsub_check(cb: CallbackQuery, bot: Bot):
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    if not await ensure_terms_accepted(cb, is_cb=True):
        await cb.answer()
        return
    uid = cb.from_user.id
    if await check_fsub_access(bot, uid):
        await cb.answer("Verified! Welcome!")
        info = register_user(cb.from_user)
        return await safe_edit(cb, build_start(cb.from_user, info), kb_start())
    return await cb.answer(
        "Join request not detected yet. Tap 'Send Join Request' first — the menu unlocks automatically!",
        show_alert=True,
    )

# ── HANDLERS ──
@dp.message(CommandStart())
async def cmd_start(msg, bot):
    uid = msg.from_user.id
    reset_flows(uid)
    await cleanup_login(uid)
    await _close_uh_picker(bot, msg.chat.id, uid)
    if load_settings()["paused"] and uid != ADMIN_ID:
        return await safe_answer(msg, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    info = register_user(msg.from_user)
    if not await ensure_user_allowed(msg, is_cb=False):
        return
    if not await ensure_terms_accepted(msg, is_cb=False):
        return
    if not await ensure_fsub(bot, msg, is_cb=False):
        return
    await safe_answer(msg, build_start(msg.from_user, info), disable_web_page_preview=True,
                      reply_markup=kb_start())

@dp.message(Command("admin"))
async def cmd_admin(msg):
    if msg.from_user.id != ADMIN_ID: return
    await safe_answer(msg, build_admin(), reply_markup=kb_admin())

@dp.message(Command("doctor"))
async def cmd_doctor(msg):
    """Admin-only diagnostics for the two failures you were hitting:
    duplicate bot instances and deadlocked user session locks."""
    if msg.from_user.id != ADMIN_ID:
        return
    counters = _load_counters()
    lines = [
        _q(
            f"{emo('gear','🩺')} <b>BOT SAFETY DIAGNOSTICS</b>\n{SEP}\n"
            f"{emo('check2','🔐')} <b>Instance lock file:</b> <code>{INSTANCE_LOCK_FILE}</code> "
            f"({'held by pid ' + str(_instance_lock_pid()) if _instance_lock_pid() else 'free'})\n"
            f"{emo('user','👤')} <b>Live user clients:</b> <code>{len(_USER_CLIENTS)}</code> · "
            f"<b>Active leases:</b> <code>{len(_USER_CLIENT_LEASES)}</code>\n"
            f"{emo('gem','💎')} <b>Saved sessions:</b> <code>{sum(1 for u in load_users().values() if isinstance(u, dict) and u.get('session'))}</code>\n"
            f"{emo('chart','📊')} <b>Cold DMs today:</b> <code>{sum(v for k, v in (counters.get('counts') or {}).items() if k.endswith(':cold_dm'))}</code> / {MAX_DAILY_COLD_DMS} per account\n"
            f"{emo('rocket','🚀')} <b>Group posts today:</b> <code>{sum(v for k, v in (counters.get('counts') or {}).items() if k.endswith(':group_post'))}</code> / {MAX_DAILY_GROUP_POSTS} per account\n"
            f"{emo('gear','⚙️')} <b>MTProto lookup:</b> {'ENABLED' if (BOT_API_ID and BOT_API_HASH) else 'DISABLED (Bot API fallback)'}\n"
            f"{SEP}\n{emo('fire','🚨')} <b>Only ONE copy of this bot may run at a time.</b>"
        )
    ]
    await safe_answer(msg, lines[0])

@dp.message(Command("cancel"))
async def cmd_cancel(msg, bot):
    uid = msg.from_user.id
    reset_flows(uid)
    await cleanup_login(uid)
    await _close_uh_picker(bot, msg.chat.id, uid)
    await safe_answer(msg, _q(f"{emo('check','✅')} <b>Cancelled.</b>\n"
                              f"{emo('gear','⚙️')} <b>Send /start to open the main menu.</b>"))

@dp.message(lambda m: m.chat.type == ChatType.PRIVATE and not (m.text and m.text.startswith("/")))
async def text_handler(msg, bot):
    uid = msg.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        return
    if uid == ADMIN_ID and uid in ADMIN_STATE:
        return await handle_admin_broadcast_input(msg, bot)
    if not await ensure_user_allowed(msg, is_cb=False):
        return
    if not await ensure_terms_accepted(msg, is_cb=False):
        return
    if not await ensure_fsub(bot, msg, is_cb=False):
        return
    if uid in LOGIN_STATE:
        return await handle_login_text(msg)
    if uid in UH_STATE:
        if has_pro_access(uid):
            return await handle_uh_input(msg, bot)
    if uid in PRO_SETUP_STATE:
        return await handle_pro_setup_text(msg, bot)
    if uid in CM_STATE:
        return await handle_cm_input(msg, bot)
    if uid in MC_STATE:
        return await handle_mc_input(msg, bot)
    if uid in MK_STATE:
        return await handle_mk_input(msg, bot)
    if uid in CLEANER_STATE:
        return await handle_cleaner_text(msg)
    if uid in ACCEPT_STATE:
        return await handle_accept_text(msg)
    if uid in JRDM_STATE:
        return await handle_jrdm_text(msg)
    if CHANNEL_WAITING.get(uid):
        return await handle_channel_link(msg, bot)

@dp.callback_query(F.data.in_(set(FEATURES.keys())))
async def cb_features(cb, bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    await cb.answer()
    if not await ensure_terms_accepted(cb, is_cb=True):
        return
    if not await ensure_fsub(bot, cb, is_cb=True):
        return
    reset_flows(uid)
    await cleanup_login(uid)
    await _close_uh_picker(bot, cb.message.chat.id, uid)
    # Access & Subscription is always open — needed for login / logout / status
    if cb.data == "access_sub":
        return await handle_access_sub(cb)
    # Gate ALL tools on BOTH Access Granted AND Pro Plan
    if not has_pro_access(uid):
        return await run_verification(cb)
    if cb.data == "channel":
        await safe_edit(cb, build_cc(uid), kb_cc(uid))
    elif cb.data == "user_hub":
        await safe_edit(cb, build_user_hub(uid), kb_user_hub())
    elif cb.data == "marketing":
        if not has_account(uid):
            return await safe_edit(cb, build_account_required(), kb_account_required())
        await safe_edit(cb, build_marketing_hub(uid), kb_marketing_hub(uid))
    elif cb.data == "chat_monitor":
        if not has_account(uid):
            return await safe_edit(cb, build_account_required(), kb_account_required())
        await safe_edit(cb, build_chat_monitor(uid), kb_chat_monitor(uid))
    elif cb.data == "master_control":
        if not has_account(uid):
            return await safe_edit(cb, build_account_required(), kb_account_required())
        await safe_edit(cb, build_master_control(uid), kb_master_control())
    else:
        await safe_edit(cb, build_feature(FEATURES[cb.data]), _back_main())

@dp.callback_query(F.data == "acc:login")
async def cb_acc_login(cb):
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    await cb.answer()
    uid = cb.from_user.id
    reset_flows(uid)
    await cleanup_login(uid)
    prof = get_or_create_device_profile(uid, force_new=False)
    try:
        client = _build_telethon_client("", prof)
        await client.connect()
    except Exception as e:
        return await cb.answer(f"Could not start login: {str(e)[:100]}", show_alert=True)
    LOGIN_STATE[uid] = {"client": client, "step": "phone", "device_profile": prof, "otp": ""}
    await safe_edit(cb, build_input("phone"), _kb(
        [ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))

@dp.callback_query(F.data == "acc:login_session")
async def cb_acc_login_session(cb):
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    await cb.answer()
    uid = cb.from_user.id
    reset_flows(uid)
    await cleanup_login(uid)
    LOGIN_STATE[uid] = {"client": None, "step": "session"}
    await safe_edit(cb, build_input("session"), _kb(
        [ibtn("Cancel Login", callback_data="access_sub", style="danger", icon=ACC["cancel"])]))

@dp.callback_query(F.data == "acc:remove")
async def cb_acc_remove(cb):
    await cb.answer()
    uid = cb.from_user.id
    await stop_auto_reply(uid, disable_flag=False)
    # Safely close & log out ONLY this bot's Telethon authorization (never touches other devices)
    if get_session(uid):
        if uid in _USER_CLIENTS:
            await close_user_client(uid, logout=True)
        else:
            c = await get_client(uid)
            if c:
                try:
                    await c.disconnect()
                except Exception:
                    pass
                await close_user_client(uid, logout=True)
    clear_session(uid)
    await cleanup_login(uid)
    reset_flows(uid)
    await safe_edit(cb, _q(
        f"{emo('fire','🗑')} <b>ACCOUNT REMOVED</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Only this bot's session has been logged out safely.</b>\n"
        f"{emo('check','✅')} <b>Session data removed from the bot.</b>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>You can add it again anytime.</b>"), _back_main())

@dp.callback_query(F.data.startswith("cc:"))
async def cb_cc(cb, bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    await cb.answer()
    reset_flows(uid)
    await cleanup_login(uid)
    # Gate sub-tools on BOTH Access Granted AND Pro Plan
    if not has_pro_access(uid):
        return await run_verification(cb)

    key = cb.data.split(":", 1)[1]
    # Pro Setup runs directly via the Bot API (no personal Telethon session required)
    if key == "newdm":
        return await safe_edit(cb, build_pro_setup(uid), kb_pro_setup(uid))

    if not has_account(uid):
        return await safe_edit(cb, build_account_required(), kb_account_required())

    if key == "fetch":
        CHANNEL_WAITING[uid] = True
        return await safe_edit(cb, build_fetch_help(), _back_cc())
    if key == "accept":
        ACCEPT_STATE[uid] = {"step": "link"}
        return await safe_edit(cb, build_accept_link(), kb_accept_cancel())
    if key == "joindm":
        JRDM_STATE[uid] = {"step": "link"}
        return await safe_edit(cb, build_jrdm_link(), kb_jrdm_cancel())
    if key == "cleaner":
        CLEANER_STATE[uid] = {"step": "link"}
        return await safe_edit(cb, build_cleaner_link(), kb_cleaner_cancel())
    await safe_edit(cb, build_feature(CC_NAMES.get(key, "Feature")), _back_cc())

@dp.callback_query(F.data.startswith("pro:"))
async def cb_pro(cb, bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    reset_flows(uid)
    await cleanup_login(uid)
    if not has_pro_access(uid):
        await cb.answer()
        return await run_verification(cb)

    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"

    if action == "home":
        await cb.answer()
        return await safe_edit(cb, build_pro_setup(uid), kb_pro_setup(uid))

    if action == "verify":
        await cb.answer()
        PRO_SETUP_STATE[uid] = {"step": "verify_link"}
        return await safe_edit(cb, build_pro_verify_help(), kb_pro_verify_prompt(uid))

    if action == "pick" and len(parts) > 2:
        cid_str = parts[2]
        try:
            cid_int = int(cid_str)
        except ValueError:
            return await cb.answer("Invalid channel.", show_alert=True)
        await cb.answer()
        return await _run_pro_channel_verify(cb.message, bot, uid, cid_int, edit_target=cb.message)

    if action == "reverify" and len(parts) > 2:
        cid_str = parts[2]
        try:
            cid_int = int(cid_str)
        except ValueError:
            return await cb.answer("Invalid channel.", show_alert=True)
        await cb.answer()
        return await _run_pro_channel_verify(cb.message, bot, uid, cid_int, edit_target=cb.message)

    if action == "ch" and len(parts) > 2:
        cid_str = parts[2]
        if not get_pro_channel(uid, cid_str):
            await cb.answer("Channel not found.", show_alert=True)
            return await safe_edit(cb, build_pro_setup(uid), kb_pro_setup(uid))
        await cb.answer()
        return await safe_edit(cb, build_pro_channel_panel(uid, cid_str), kb_pro_channel_panel(uid, cid_str))

    if action == "del" and len(parts) > 2:
        cid_str = parts[2]
        stop_pro_task(uid, cid_str, "req_dm")
        stop_pro_task(uid, cid_str, "left_dm")
        delete_pro_channel(uid, cid_str)
        await cb.answer("Channel removed from Pro Setup.")
        return await safe_edit(cb, build_pro_setup(uid), kb_pro_setup(uid))

    if action == "mode" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        if not get_pro_channel(uid, cid_str):
            await cb.answer("Verify your channel first!", show_alert=True)
            PRO_SETUP_STATE[uid] = {"step": "verify_link"}
            return await safe_edit(cb, build_pro_verify_help(), kb_pro_verify_prompt(uid))
        await cb.answer()
        return await safe_edit(cb, build_pro_dm_panel(uid, cid_str, mode), kb_pro_dm_panel(uid, cid_str, mode))

    if action == "setmsg" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        ch = get_pro_channel(uid, cid_str)
        if not ch:
            return await cb.answer("Channel not found.", show_alert=True)
        await cb.answer()
        PRO_SETUP_STATE[uid] = {
            "step": "req_msg" if mode == "req_dm" else "left_msg",
            "cid": cid_str,
        }
        return await safe_edit(cb, build_pro_setmsg(mode, ch.get("name", "")),
                               kb_pro_cancel(f"pro:mode:{cid_str}:{mode}"))

    if action == "start" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        ch = get_pro_channel(uid, cid_str)
        if not ch:
            return await cb.answer("Please complete Channel Verify & Setup first.", show_alert=True)
        if not ch[mode].get("msg_type"):
            return await cb.answer("Please set a DM message first!", show_alert=True)
        ch[mode]["enabled"] = True
        save_pro_channel(uid, cid_str, ch)
        await cb.answer("Bot Monitor STARTED! ✅")
        return await safe_edit(cb, build_pro_dm_panel(uid, cid_str, mode), kb_pro_dm_panel(uid, cid_str, mode))

    if action == "stop" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        stop_pro_task(uid, cid_str, mode)
        await cb.answer("Bot Monitor STOPPED.")
        return await safe_edit(cb, build_pro_dm_panel(uid, cid_str, mode), kb_pro_dm_panel(uid, cid_str, mode))

    if action == "alerts" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        ch = get_pro_channel(uid, cid_str)
        if not ch:
            return await cb.answer("Channel not found.", show_alert=True)
        cur = bool(ch[mode].get("alerts", True))
        ch[mode]["alerts"] = not cur
        save_pro_channel(uid, cid_str, ch)
        await cb.answer(f"Admin Notifications: {'ON' if not cur else 'OFF'}")
        return await safe_edit(cb, build_pro_dm_panel(uid, cid_str, mode), kb_pro_dm_panel(uid, cid_str, mode))

    if action == "reset" and len(parts) > 3:
        cid_str, mode = parts[2], parts[3]
        if mode not in ("req_dm", "left_dm"):
            return await cb.answer()
        ch = get_pro_channel(uid, cid_str)
        if not ch:
            return await cb.answer("Channel not found.", show_alert=True)
        ch[mode]["sent"] = 0
        ch[mode]["failed"] = 0
        ch[mode]["last_error"] = None
        save_pro_channel(uid, cid_str, ch)
        await cb.answer("Stats reset.")
        return await safe_edit(cb, build_pro_dm_panel(uid, cid_str, mode), kb_pro_dm_panel(uid, cid_str, mode))

    await cb.answer()
    return await safe_edit(cb, build_pro_setup(uid), kb_pro_setup(uid))

@dp.callback_query(F.data == "main_menu")
async def cb_main(cb, bot):
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    await cb.answer()
    reset_flows(cb.from_user.id)
    await cleanup_login(cb.from_user.id)
    await _close_uh_picker(bot, cb.message.chat.id, cb.from_user.id)
    if not await ensure_terms_accepted(cb, is_cb=True):
        return
    if not await ensure_fsub(bot, cb, is_cb=True):
        return
    info = register_user(cb.from_user)
    await safe_edit(cb, build_start(cb.from_user, info), kb_start())

# ── ADMIN FORCE CHANNEL JOIN HELPERS ──
def build_admin_fsub():
    s = load_settings()
    enabled = bool(s.get("fsub_enabled"))
    cid = s.get("fsub_channel_id")
    title = html.escape(s.get("fsub_channel_title") or "Not configured")
    link = html.escape(s.get("fsub_channel_link") or "—")
    verified_cnt = get_fsub_verified_count(cid) if cid else 0
    st_lbl = f"{emo('check','✅')} <b>ON (Active for all non-admin users)</b>" if enabled else f"{emoS('red','🔴')} <b>OFF (No restrictions for users)</b>"
    return _q(
        f"{emo('globe','📢')} <b>FORCE CHANNEL JOIN (REQUEST GATE)</b>\n{SEP}\n"
        f"{emo('active','⚡')} <b>Status:</b> {st_lbl}\n"
        f"{emo('star','⭐')} <b>Channel:</b> {title}\n"
        f"{emo('id','🆔')} <b>Channel ID:</b> <code>{cid or '—'}</code>\n"
        f"{emo('globe','🔗')} <b>Request Link:</b> <code>{link}</code>\n"
        f"{emo('profile','👥')} <b>Verified Join Requests:</b> <code>{verified_cnt}</code>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>How it works:</b>\n"
        f"• Requires <b>both You (Admin) &amp; Bot</b> to be Admins in the channel.\n"
        f"• When <b>ON</b>, users must send a join request to use the bot — it <b>unlocks automatically</b> and sends them the Main Menu instantly.\n"
        f"• When <b>OFF</b>, users have zero restrictions or delays."
    )

def kb_admin_fsub():
    s = load_settings()
    enabled = bool(s.get("fsub_enabled"))
    has_ch = bool(s.get("fsub_channel_id"))
    toggle_btn = (
        ibtn("Turn Force Join OFF", callback_data="adm:fsub_toggle", style="danger", icon=ACC["stop"])
        if enabled else
        ibtn("Turn Force Join ON", callback_data="adm:fsub_toggle", style="success", icon=ACC["rocket"])
    )
    rows = [[toggle_btn]]
    if has_ch:
        rows.append([
            ibtn("Change Channel", callback_data="adm:fsub_set", style="primary", icon=BTN["channel"]),
            ibtn("Set Custom Invite Link", callback_data="adm:fsub_link", style="primary", icon=ACC["globe"]),
        ])
        rows.append([ibtn("Remove Channel", callback_data="adm:fsub_clear", style="danger", icon=ACC["trash"])])
    else:
        rows.append([ibtn("Set Force Join Channel", callback_data="adm:fsub_set", style="success", icon=BTN["channel"])])
    rows.append([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])])
    return _kb(*rows)

def build_admin_fsub_prompt():
    return _q(
        f"{emo('globe','📢')} <b>SET FORCE JOIN CHANNEL</b>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Requirements:</b>\n"
        f"• Add @{html.escape(BOT_USERNAME)} as <b>Admin</b> (with Invite Users permission)\n"
        f"• You (Admin) must also be an <b>Admin / Owner</b> in that channel\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send any of the following now:</b>\n"
        f"• Public link or username (<code>@mychannel</code> or <code>https://t.me/mychannel</code>)\n"
        f"• Private channel numeric ID (<code>-1001234567890</code>)\n"
        f"• <b>Forward any post</b> from your channel here\n"
        f"• Or tap a detected channel button below:"
    )

def kb_admin_fsub_prompt():
    bc = load_bot_chats()
    pick_btns = []
    for cid_str, info in list(bc.items())[:12]:
        nm = (info.get("title") or cid_str)[:22]
        pick_btns.append(ibtn(nm, callback_data=f"adm:fsub_pick:{cid_str}", style="primary", icon=BTN["channel"]))
    rows = _stagger_rows(pick_btns)
    rows.append([ibtn("Cancel", callback_data="adm:fsub", style="danger", icon=ACC["stop"])])
    return _kb(*rows)

async def _verify_and_save_fsub_channel(target, bot: Bot, chat_ref, is_cb: bool = False, custom_invite: str = None):
    async def _reply(txt, kb):
        if is_cb:
            await safe_edit(target, txt, kb)
        else:
            await safe_answer(target, txt, reply_markup=kb)

    raw_str = str(chat_ref).strip()
    pending_invite = custom_invite
    resolved_ref = chat_ref

    if isinstance(chat_ref, str):
        m_inv = re.search(r"(https?://t\.me/(?:\+|joinchat/)[A-Za-z0-9_\-]+)", raw_str, re.I)
        if m_inv:
            pending_invite = m_inv.group(1)
            # Try matching against cached bot_chats invite link
            matched_cid = None
            bc = load_bot_chats()
            for cid_k in bc:
                try:
                    c_obj = await bot.get_chat(int(cid_k))
                    if getattr(c_obj, "invite_link", "") == pending_invite:
                        matched_cid = int(cid_k)
                        break
                except Exception:
                    pass
            if matched_cid is not None:
                resolved_ref = matched_cid
            else:
                ADMIN_STATE[ADMIN_ID] = {"step": "fsub_channel", "pending_invite": pending_invite}
                return await _reply(
                    _q(
                        f"{emo('check','✅')} <b>Invite Link Captured!</b>\n{SEP}\n"
                        f"{emo('globe','🔗')} <b>Link:</b> <code>{html.escape(pending_invite)}</code>\n\n"
                        f"{emo('rocket','🚀')} <b>Now forward ANY post from that private channel</b> (or send its numeric ID <code>-100...</code> or pick it below) so I can verify Admin &amp; Bot permissions:"
                    ),
                    kb_admin_fsub_prompt(),
                )
        else:
            m_un = re.search(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{3,})", raw_str, re.I)
            if m_un and m_un.group(1).lower() not in ("c", "joinchat", "addstickers", "addemoji"):
                resolved_ref = "@" + m_un.group(1)
            elif raw_str.startswith("@"):
                resolved_ref = raw_str
            elif re.fullmatch(r"-?\d{6,20}", raw_str):
                resolved_ref = int(raw_str)

    try:
        chat = await bot.get_chat(resolved_ref)
    except Exception as ex:
        return await _reply(
            _err("Bot Cannot Access Channel",
                 f"{emo('fire','⚠️')} <b>Reason:</b> <code>{html.escape(str(ex)[:140])}</code>\n\n"
                 f"<b>Add</b> @{html.escape(BOT_USERNAME)} <b>as Admin in the channel first, then try again.</b>"),
            kb_admin_fsub_prompt(),
        )

    chat_type = getattr(chat.type, "value", str(chat.type)).lower()
    if chat_type != "channel":
        return await _reply(
            _err("Channel Required",
                 "<b>Please provide a Telegram Channel (link, ID, or forwarded channel post).</b>"),
            kb_admin_fsub_prompt(),
        )

    bot_me = await bot.get_me()
    try:
        bot_member = await bot.get_chat_member(chat.id, bot_me.id)
    except Exception:
        return await _reply(
            _err("Bot Admin Required",
                 f"<b>Add</b> @{html.escape(bot_me.username or BOT_USERNAME)} <b>as Admin in</b> "
                 f"<b>{html.escape(chat.title or 'this channel')}</b> <b>first.</b>"),
            kb_admin_fsub_prompt(),
        )
    bot_status = getattr(bot_member.status, "value", str(bot_member.status)).lower()
    if bot_status not in ("administrator", "creator"):
        return await _reply(
            _err("Bot Admin Rights Required",
                 f"<b>Channel:</b> {html.escape(chat.title or '—')}\n"
                 f"<b>Bot Status:</b> <code>{html.escape(bot_status)}</code>\n\n"
                 f"<b>Promote</b> @{html.escape(bot_me.username or BOT_USERNAME)} <b>to Admin (with Invite Users permission) so it can detect join requests automatically.</b>"),
            kb_admin_fsub_prompt(),
        )

    # Verify Admin (ADMIN_ID) is ALSO an admin/creator in this channel
    try:
        adm_member = await bot.get_chat_member(chat.id, ADMIN_ID)
        adm_status = getattr(adm_member.status, "value", str(adm_member.status)).lower()
    except Exception:
        adm_status = "not_member"
    if adm_status not in ("administrator", "creator"):
        return await _reply(
            _err("Your Admin Rights Required",
                 f"<b>Channel:</b> {html.escape(chat.title or '—')}\n"
                 f"<b>Your Status:</b> <code>{html.escape(adm_status)}</code>\n\n"
                 f"<b>Both you (Admin) and the Bot must be Admins in this channel to enable Force Channel Join.</b>"),
            kb_admin_fsub_prompt(),
        )

    # Create or reuse a Join-Request invite link
    invite_link = pending_invite
    if not invite_link:
        try:
            inv_obj = await bot.create_chat_invite_link(
                chat.id,
                name="Force Join Request",
                creates_join_request=True,
            )
            invite_link = inv_obj.invite_link
        except Exception:
            un = getattr(chat, "username", None)
            invite_link = getattr(chat, "invite_link", None) or (f"https://t.me/{un}" if un else "")

    if not invite_link:
        return await _reply(
            _err("Invite Link Required",
                 "<b>Could not auto-create a join-request invite link (ensure the bot has Invite Users permission), or send your channel's</b> <code>t.me/+...</code> <b>invite link directly.</b>"),
            kb_admin_fsub_prompt(),
        )

    s = load_settings()
    old_cid = s.get("fsub_channel_id")
    s["fsub_channel_id"] = int(chat.id)
    s["fsub_channel_title"] = chat.title or "Channel"
    s["fsub_channel_link"] = invite_link
    s["fsub_channel_username"] = getattr(chat, "username", None) or ""
    if old_cid is None:
        s["fsub_enabled"] = True
    save_settings(s)

    # Cache in bot_chats too
    bc = load_bot_chats()
    bc[str(int(chat.id))] = {
        "id": int(chat.id),
        "title": s["fsub_channel_title"],
        "username": s["fsub_channel_username"] or None,
        "added_by": ADMIN_ID,
        "status": bot_status,
    }
    save_bot_chats(bc)
    ADMIN_STATE.pop(ADMIN_ID, None)

    return await _reply(build_admin_fsub(), kb_admin_fsub())

@dp.callback_query(F.data.startswith("adm:"))
async def cb_admin(cb, bot):
    if cb.from_user.id != ADMIN_ID:
        return await cb.answer("Admin only.", show_alert=True)
    p = cb.data.split(":")
    action = p[1] if len(p) > 1 else "home"

    key_map = {"sec": "security", "fwd": "protect_forward",
               "cpy": "protect_copy", "dwn": "protect_download"}
    label_map = {"sec": "Security", "fwd": "Forward Protection",
                 "cpy": "Copy Protection", "dwn": "Download Protection"}

    if action == "home":
        ADMIN_STATE.pop(ADMIN_ID, None)
        await cb.answer()
        return await safe_edit(cb, build_admin(), kb_admin())
    if action == "fsub":
        ADMIN_STATE.pop(ADMIN_ID, None)
        await cb.answer()
        return await safe_edit(cb, build_admin_fsub(), kb_admin_fsub())
    if action == "fsub_toggle":
        s = load_settings()
        if not s.get("fsub_enabled"):
            if not s.get("fsub_channel_id") or not s.get("fsub_channel_link"):
                return await cb.answer("Please set a Force Join channel first!", show_alert=True)
            s["fsub_enabled"] = True
            save_settings(s)
            await cb.answer("Force Channel Join: ON")
        else:
            s["fsub_enabled"] = False
            save_settings(s)
            await cb.answer("Force Channel Join: OFF (Zero restrictions)")
        return await safe_edit(cb, build_admin_fsub(), kb_admin_fsub())
    if action == "fsub_set":
        await cb.answer()
        ADMIN_STATE[ADMIN_ID] = {"step": "fsub_channel"}
        return await safe_edit(cb, build_admin_fsub_prompt(), kb_admin_fsub_prompt())
    if action == "fsub_pick" and len(p) > 2:
        await cb.answer("Verifying channel & admin permissions...")
        st = ADMIN_STATE.get(ADMIN_ID) or {}
        pending_inv = st.get("pending_invite")
        try:
            cid_int = int(p[2])
        except ValueError:
            cid_int = p[2]
        return await _verify_and_save_fsub_channel(cb, bot, cid_int, is_cb=True, custom_invite=pending_inv)
    if action == "fsub_link":
        s = load_settings()
        if not s.get("fsub_channel_id"):
            return await cb.answer("Set a channel first.", show_alert=True)
        await cb.answer()
        ADMIN_STATE[ADMIN_ID] = {"step": "fsub_link"}
        return await safe_edit(cb, _q(
            f"{emo('globe','🔗')} <b>SET CUSTOM REQUEST INVITE LINK</b>\n{SEP}\n"
            f"{emo('star','⭐')} <b>Channel:</b> {html.escape(s.get('fsub_channel_title') or '—')}\n\n"
            f"{emo('rocket','🚀')} <b>Send your channel's Request-to-Join invite link now</b> "
            f"(e.g. <code>https://t.me/+AbCdEf12345</code>):"
        ), _kb([ibtn("Cancel", callback_data="adm:fsub", style="danger", icon=ACC["stop"])]))
    if action == "fsub_clear":
        s = load_settings()
        old_cid = s.get("fsub_channel_id")
        s["fsub_enabled"] = False
        s["fsub_channel_id"] = None
        s["fsub_channel_title"] = ""
        s["fsub_channel_link"] = ""
        s["fsub_channel_username"] = ""
        save_settings(s)
        if old_cid:
            clear_fsub_verified(old_cid)
        await cb.answer("Force Join channel removed & turned OFF.")
        return await safe_edit(cb, build_admin_fsub(), kb_admin_fsub())
    if action == "broadcast":
        await cb.answer()
        users = load_users()
        if not users:
            return await safe_edit(cb, _err("No users yet", "<b>No bot users to broadcast to.</b>"),
                                   _kb([ibtn("Back to Admin Panel", callback_data="adm:home", icon=ACC["back"])]))
        ADMIN_STATE[ADMIN_ID] = {"step": "msg"}
        return await safe_edit(cb, build_admin_bc_prompt(len(users)), kb_admin_bc_cancel())
    if action == "bc_go":
        state = ADMIN_STATE.get(ADMIN_ID)
        if not state or state.get("step") != "confirm":
            return await cb.answer("Broadcast session expired. Start again.", show_alert=True)
        ADMIN_STATE.pop(ADMIN_ID, None)
        await cb.answer()
        return await _execute_admin_broadcast(cb, bot, state)
    if action in key_map:
        s = load_settings()
        key = key_map[action]
        s[key] = not s[key]
        save_settings(s)
        await cb.answer(f"{label_map[action]}: {'ON' if s[key] else 'OFF'}")
        return await safe_edit(cb, build_admin(), kb_admin())
    if action == "pause":
        s = load_settings()
        s["paused"] = not s["paused"]
        save_settings(s)
        ev = _get_bot_resume_event()
        if s["paused"]:
            ev.clear()
        else:
            ev.set()
            _wake_all_ga()
            asyncio.create_task(restore_auto_reply_tasks())
            asyncio.create_task(restore_group_ads_tasks(bot))
        await cb.answer(f"Bot {'PAUSED' if s['paused'] else 'RESUMED'}")
        return await safe_edit(cb, build_admin(), kb_admin())
    if action == "notifs":
        await cb.answer()
        page = int(p[2]) if len(p) > 2 and p[2].isdigit() else 0
        mark_notifications_read()
        txt, cur_page, total_pages = build_admin_notifications(page)
        has_items = bool(load_notifications())
        return await safe_edit(cb, txt, kb_admin_notifications(cur_page, total_pages, has_items))
    if action == "clear_notifs":
        clear_notifications()
        await cb.answer("All notifications cleared.")
        txt, cur_page, total_pages = build_admin_notifications(0)
        return await safe_edit(cb, txt, kb_admin_notifications(cur_page, total_pages, False))
    if action == "search_user":
        await cb.answer()
        ADMIN_STATE[ADMIN_ID] = {"step": "search_user"}
        return await safe_edit(cb, _q(
            f"{emo('globe','🔍')} <b>SEARCH BOT USER</b>\n{SEP}\n"
            f"{emo('user','👤')} <b>Send any of the following to find a user who started the bot:</b>\n"
            f"• <b>Username:</b> <code>@username</code> or <code>username</code>\n"
            f"• <b>User ID:</b> <code>1234567890</code>\n"
            f"• <b>First Name:</b> any part of their name\n{SEP}\n"
            f"{emo('rocket','🚀')} <b>From the result you can Grant/Revoke Access, Pause, or Ban the user instantly.</b>"
        ), _kb([ibtn("Cancel", callback_data="adm:home", style="danger", icon=ACC["stop"])]))
    if action in ("users", "restricted"):
        await cb.answer()
        ADMIN_STATE.pop(ADMIN_ID, None)
        users = load_users()
        if action == "restricted":
            items = [(k, v) for k, v in reversed(list(users.items())) if isinstance(v, dict) and (v.get("banned") or v.get("paused"))]
            if not items:
                return await safe_edit(cb, _q(
                    f"{emo('check','✅')} <b>BANNED &amp; PAUSED USERS (0)</b>\n{SEP}\n"
                    f"<b>No users are currently banned or paused.</b>"
                ), _kb(
                    [ibtn("Search User", callback_data="adm:search_user", style="primary", icon=ACC["globe"])],
                    [ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])],
                ))
        else:
            if not users:
                return await safe_edit(cb, _q(f"{emo('profile','👥')} <b>No users yet.</b>"),
                    _kb([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])]))
            items = list(reversed(list(users.items())))

        per_page = 15
        total_pages = max(1, (len(items) + per_page - 1) // per_page)
        page = int(p[2]) if len(p) > 2 and p[2].isdigit() else 0
        page = max(0, min(page, total_pages - 1))
        chunk = items[page * per_page:(page + 1) * per_page]

        user_btns = []
        for uid, info in chunk:
            nm = (info.get("first_name") or info.get("username") or str(uid)).strip()[:18]
            is_ban = bool(info.get("banned"))
            is_pse = bool(info.get("paused"))
            has_acc = bool(info.get("access"))
            has_sess = "session" in info
            if is_ban:
                u_icon = ACC["stop"]
                u_style = "danger"
            elif is_pse:
                u_icon = ACC["gear"]
                u_style = "danger"
            elif has_acc and has_sess:
                u_icon = ACC["gem"]
                u_style = "success"
            elif has_acc:
                u_icon = ACC["success"]
                u_style = "primary"
            else:
                u_icon = ACC["user"]
                u_style = "primary"
            user_btns.append(ibtn(nm, callback_data=f"adm:user:{uid}", style=u_style, icon=u_icon))

        rows = _stagger_rows(user_btns)
        if total_pages > 1:
            nav = []
            if page > 0:
                nav.append(ibtn("Prev", callback_data=f"adm:{action}:{page - 1}", style="primary", icon=ACC["back"]))
            if page < total_pages - 1:
                nav.append(ibtn("Next", callback_data=f"adm:{action}:{page + 1}", style="primary", icon=ACC["rocket"]))
            if nav:
                rows.append(nav)
        rows.append([ibtn("Search User", callback_data="adm:search_user", style="primary", icon=ACC["globe"])])
        rows.append([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])])

        if action == "restricted":
            ban_cnt = sum(1 for _, u in items if u.get("banned"))
            pse_cnt = sum(1 for _, u in items if u.get("paused"))
            hdr = (
                f"{emo('fire','🚫')} <b>BANNED &amp; PAUSED USERS ({len(items)})</b>\n{SEP}\n"
                f"{emo('fire','🚫')} <b>Banned:</b> <code>{ban_cnt}</code> · <b>Paused:</b> <code>{pse_cnt}</code>\n"
                f"{emo('chart','📊')} <b>Page:</b> <code>{page + 1} / {total_pages}</code>\n{SEP}\n"
                f"{emo('star','⭐')} <b>Tap any user to Unban or Unpause:</b>"
            )
        else:
            granted_cnt = sum(1 for u in users.values() if isinstance(u, dict) and u.get("access"))
            linked_cnt = sum(1 for u in users.values() if isinstance(u, dict) and "session" in u)
            ban_cnt = sum(1 for u in users.values() if isinstance(u, dict) and u.get("banned"))
            pse_cnt = sum(1 for u in users.values() if isinstance(u, dict) and u.get("paused"))
            hdr = (
                f"{emo('profile','👥')} <b>MANAGE USERS ({len(users)})</b>\n{SEP}\n"
                f"{emo('gem','💎')} <b>Pro + Account Linked:</b> <code>{linked_cnt}</code>\n"
                f"{emo('check','✅')} <b>Access Granted:</b> <code>{granted_cnt}</code>\n"
                f"{emo('fire','🚫')} <b>Banned:</b> <code>{ban_cnt}</code> · <b>Paused:</b> <code>{pse_cnt}</code>\n"
                f"{emo('chart','📊')} <b>Page:</b> <code>{page + 1} / {total_pages}</code>\n{SEP}\n"
                f"{emo('star','⭐')} <b>Tap any user below to Grant Access, Pause, or Ban:</b>"
            )
        return await safe_edit(cb, _q(hdr), _kb(*rows))
    if action == "user":
        await cb.answer()
        if len(p) < 3 or not p[2].isdigit():
            return await safe_edit(cb, _err("Invalid user", "<b>That user button is malformed.</b>"), kb_admin())
        return await render_user_detail(cb, p[2])
    if action == "toggle_acc":
        uid = p[2]
        users = load_users()
        if uid not in users:
            return await cb.answer("User not found.", show_alert=True)
        new = not bool(users[uid].get("access", False))
        users[uid]["access"] = new
        users[uid]["plan"] = PRO_PLAN if new else FREE_PLAN
        save_users(users)
        if not new:
            stop_all_pro_tasks(int(uid), disable_flag=True)
            await stop_auto_reply(int(uid), disable_flag=False)
            await stop_user_group_ads(int(uid), disable_flag=True)
        else:
            MK_GA_STOP.discard(int(uid))
            asyncio.create_task(ensure_user_group_ads_task(bot, int(uid)))
            asyncio.create_task(restore_auto_reply_tasks(target_uid=int(uid)))
        await cb.answer("Access granted → PRO" if new else "Access revoked → FREE")
        return await render_user_detail(cb, uid)
    if action == "toggle_pause":
        uid = p[2]
        if int(uid) == int(ADMIN_ID):
            return await cb.answer("Cannot pause Admin.", show_alert=True)
        users = load_users()
        if uid not in users:
            return await cb.answer("User not found.", show_alert=True)
        new_p = not bool(users[uid].get("paused", False))
        users[uid]["paused"] = new_p
        save_users(users)
        if new_p:
            stop_all_pro_tasks(int(uid), disable_flag=False)
            await stop_auto_reply(int(uid), disable_flag=False)
            CM_MS_STOP.add(int(uid))
            MK_GA_STOP.add(int(uid))
            _wake_user_ga(int(uid))
            MC_FWD_STOP.add(int(uid))
            reset_flows(int(uid))
        else:
            CM_MS_STOP.discard(int(uid))
            MK_GA_STOP.discard(int(uid))
            MC_FWD_STOP.discard(int(uid))
            _wake_user_ga(int(uid))
            asyncio.create_task(ensure_user_group_ads_task(bot, int(uid)))
            asyncio.create_task(restore_auto_reply_tasks(target_uid=int(uid)))
        await cb.answer("User PAUSED" if new_p else "User UNPAUSED")
        return await render_user_detail(cb, uid)
    if action == "toggle_ban":
        uid = p[2]
        if int(uid) == int(ADMIN_ID):
            return await cb.answer("Cannot ban Admin.", show_alert=True)
        users = load_users()
        if uid not in users:
            return await cb.answer("User not found.", show_alert=True)
        new_b = not bool(users[uid].get("banned", False))
        users[uid]["banned"] = new_b
        save_users(users)
        if new_b:
            stop_all_pro_tasks(int(uid), disable_flag=True)
            await stop_auto_reply(int(uid), disable_flag=True)
            await stop_user_group_ads(int(uid), disable_flag=True)
            CM_MS_STOP.add(int(uid))
            MC_FWD_STOP.add(int(uid))
            reset_flows(int(uid))
        await cb.answer("User BANNED" if new_b else "User UNBANNED")
        return await render_user_detail(cb, uid)
    if action == "force_logout":
        uid = p[2]
        await stop_auto_reply(int(uid), disable_flag=False)
        await stop_user_group_ads(int(uid), disable_flag=False)
        if get_session(int(uid)):
            if int(uid) in _USER_CLIENTS:
                await close_user_client(int(uid), logout=True)
            else:
                client = await get_client(int(uid))
                if client:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
                    await close_user_client(int(uid), logout=True)
        clear_session(uid)
        await cb.answer("Account session terminated.")
        return await render_user_detail(cb, uid)
    await cb.answer()
    return await safe_edit(cb, build_admin(), kb_admin())

async def handle_admin_broadcast_input(msg: Message, bot: Bot):
    uid = msg.from_user.id
    if uid != ADMIN_ID:
        ADMIN_STATE.pop(uid, None)
        return
    state = ADMIN_STATE.get(uid)
    if not state:
        return
    step = state.get("step")

    if step == "search_user":
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty Search",
                "<b>Send a @username, User ID, or name to search.</b>"),
                reply_markup=_kb([ibtn("Cancel", callback_data="adm:home", style="danger", icon=ACC["stop"])]))
        ADMIN_STATE.pop(uid, None)
        matches = search_bot_users(raw)
        if not matches:
            return await safe_answer(msg, _q(
                f"{emo('fire','❌')} <b>USER NOT FOUND</b>\n{SEP}\n"
                f"{emo('globe','🔍')} <b>Query:</b> <code>{html.escape(raw[:64])}</code>\n\n"
                f"<b>No user matching this username/ID has started the bot yet.</b>"
            ), reply_markup=_kb(
                [ibtn("Search Again", callback_data="adm:search_user", style="primary", icon=ACC["globe"])],
                [ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])],
            ))
        if len(matches) == 1:
            txt, kb = _build_user_detail_payload(matches[0][0])
            return await safe_answer(msg, txt, reply_markup=kb)
        user_btns = []
        for m_uid, info in matches[:15]:
            nm = (info.get("first_name") or info.get("username") or str(m_uid)).strip()[:18]
            if info.get("banned"):
                u_icon, u_style = ACC["stop"], "danger"
            elif info.get("paused"):
                u_icon, u_style = ACC["gear"], "danger"
            elif info.get("access") and "session" in info:
                u_icon, u_style = ACC["gem"], "success"
            elif info.get("access"):
                u_icon, u_style = ACC["success"], "primary"
            else:
                u_icon, u_style = ACC["user"], "primary"
            user_btns.append(ibtn(nm, callback_data=f"adm:user:{m_uid}", style=u_style, icon=u_icon))
        rows = _stagger_rows(user_btns)
        rows.append([ibtn("Search Again", callback_data="adm:search_user", style="primary", icon=ACC["globe"])])
        rows.append([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])])
        return await safe_answer(msg, _q(
            f"{emo('globe','🔍')} <b>SEARCH RESULTS ({len(matches)})</b>\n{SEP}\n"
            f"{emo('star','⭐')} <b>Query:</b> <code>{html.escape(raw[:64])}</code>\n"
            f"{emo('user','👤')} <b>Tap any user below to Grant Access, Pause, or Ban:</b>"
        ), reply_markup=_kb(*rows))

    if step == "fsub_channel":
        pending_inv = state.get("pending_invite")
        fwd_cid = _extract_forwarded_channel_id(msg)
        if fwd_cid is not None:
            return await _verify_and_save_fsub_channel(msg, bot, fwd_cid, is_cb=False, custom_invite=pending_inv)
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty input",
                "<b>Send a channel link, numeric ID, or forward any post from your channel.</b>"),
                reply_markup=kb_admin_fsub_prompt())
        return await _verify_and_save_fsub_channel(msg, bot, raw, is_cb=False, custom_invite=pending_inv)

    if step == "fsub_link":
        raw = (msg.text or "").strip()
        if not re.match(r"^https?://t\.me/.+", raw, re.I):
            return await safe_answer(msg, _err("Invalid Link",
                "<b>Send a valid Telegram invite link starting with</b> <code>https://t.me/</code><b>.</b>"),
                reply_markup=_kb([ibtn("Cancel", callback_data="adm:fsub", style="danger", icon=ACC["stop"])]))
        s = load_settings()
        s["fsub_channel_link"] = raw
        save_settings(s)
        ADMIN_STATE.pop(uid, None)
        return await safe_answer(msg, build_admin_fsub(), reply_markup=kb_admin_fsub())

    if step != "msg":
        return

    msg_type = "text"
    text = ""
    entities = None
    photo_file_id = None

    if msg.photo:
        msg_type = "photo"
        photo_file_id = msg.photo[-1].file_id
        text = msg.caption or ""
        entities = msg.caption_entities
    elif msg.text:
        text = msg.text
        entities = msg.entities
    else:
        return await safe_answer(msg, _err("Invalid content",
            "<b>Send a text message or a photo with optional caption.</b>\n"
            "<b>Premium / Custom Emojis are fully supported.</b>"),
            reply_markup=kb_admin_bc_cancel())

    raw_ents = serialize_entities(entities)
    users = load_users()
    ADMIN_STATE[uid] = {
        "step": "confirm",
        "msg_type": msg_type,
        "text": text,
        "entities": raw_ents,
        "photo_file_id": photo_file_id,
    }
    await safe_answer(msg, build_admin_bc_confirm(len(users), msg_type, text),
                      reply_markup=kb_admin_bc_confirm())

async def _execute_admin_broadcast(cb: CallbackQuery, bot: Bot, state: dict):
    users = load_users()
    target_ids = []
    for k in users.keys():
        try:
            target_ids.append(int(k))
        except ValueError:
            continue
    total = len(target_ids)
    if total == 0:
        return await safe_edit(cb, _err("No users", "<b>No bot users found.</b>"),
                               _kb([ibtn("Back to Admin Panel", callback_data="adm:home")]))

    msg_type = state.get("msg_type", "text")
    text = state.get("text") or ""
    raw_ents = state.get("entities") or []
    photo_file_id = state.get("photo_file_id")

    photo_bytes = None
    if msg_type == "photo" and photo_file_id:
        try:
            from io import BytesIO
            bio = BytesIO()
            await bot.download(file=photo_file_id, destination=bio)
            photo_bytes = bio.getvalue()
        except Exception:
            photo_bytes = None

    await safe_edit(cb, build_admin_bc_progress(0, total, 0, 0), None)

    flags = {"strip_ce": False}

    async def _send_parts_to(chat_id: int, strip_ce: bool):
        if msg_type == "photo":
            media = photo_file_id or (BufferedInputFile(photo_bytes, "photo.jpg") if photo_bytes else None)
            if not media:
                raise ValueError("Photo unavailable")
            if not text:
                await bot.send_photo(chat_id=chat_id, photo=media)
                return
            if utf16_len(text) <= MAX_CAPTION_LEN:
                cap_ents = deserialize_aiogram_entities(raw_ents, strip_custom_emoji=strip_ce)
                await bot.send_photo(
                    chat_id=chat_id,
                    photo=media,
                    caption=text,
                    caption_entities=cap_ents,
                    parse_mode=None,
                )
            else:
                # Caption exceeds 1024 UTF-16 code units: send photo + first 1024 chunk, then rest as text
                first_chunk, first_ents_raw = split_raw_message(text, raw_ents, MAX_CAPTION_LEN)[0]
                rest_text = text[len(first_chunk):]
                rest_u_offset = utf16_len(first_chunk)
                rest_raw_ents = []
                for e in raw_ents:
                    s = int(e.get("offset", 0))
                    l = int(e.get("length", 0))
                    e_end = s + l
                    if e_end <= rest_u_offset:
                        continue
                    if s >= rest_u_offset:
                        ne = dict(e)
                        ne["offset"] = s - rest_u_offset
                        rest_raw_ents.append(ne)
                    elif e.get("type") != "custom_emoji":
                        ne = dict(e)
                        ne["offset"] = 0
                        ne["length"] = e_end - rest_u_offset
                        rest_raw_ents.append(ne)
                first_ents = deserialize_aiogram_entities(first_ents_raw, strip_custom_emoji=strip_ce)
                await bot.send_photo(
                    chat_id=chat_id,
                    photo=media,
                    caption=first_chunk,
                    caption_entities=first_ents,
                    parse_mode=None,
                )
                for chunk, c_raw_ents in split_raw_message(rest_text, rest_raw_ents, MAX_TEXT_LEN):
                    if chunk:
                        c_ents = deserialize_aiogram_entities(c_raw_ents, strip_custom_emoji=strip_ce)
                        await bot.send_message(
                            chat_id=chat_id,
                            text=chunk,
                            entities=c_ents,
                            parse_mode=None,
                            disable_web_page_preview=True,
                        )
                        await asyncio.sleep(0.05)
        else:
            for chunk, c_raw_ents in split_raw_message(text, raw_ents, MAX_TEXT_LEN):
                if chunk:
                    c_ents = deserialize_aiogram_entities(c_raw_ents, strip_custom_emoji=strip_ce)
                    await bot.send_message(
                        chat_id=chat_id,
                        text=chunk,
                        entities=c_ents,
                        parse_mode=None,
                        disable_web_page_preview=True,
                    )
                    await asyncio.sleep(0.05)

    sem = asyncio.Semaphore(10)

    async def _deliver_one(chat_id: int):
        async with sem:
            for attempt in range(2):
                try:
                    await _send_parts_to(chat_id, flags["strip_ce"])
                    return True
                except TelegramRetryAfter as ra:
                    await asyncio.sleep(float(ra.retry_after) + 0.5)
                except TelegramForbiddenError:
                    return False
                except TelegramBadRequest as ex:
                    low = str(ex).lower()
                    if not flags["strip_ce"] and any(k in low for k in ("emoji", "entit", "document", "custom_emoji", "parse", "tag")):
                        flags["strip_ce"] = True
                        continue
                    return False
                except Exception:
                    return False
            return False

    ok = 0
    failed = 0
    batch_size = 20
    for i in range(0, total, batch_size):
        batch = target_ids[i:i + batch_size]
        res = await asyncio.gather(*[_deliver_one(cid) for cid in batch])
        ok += sum(1 for r in res if r)
        failed += sum(1 for r in res if not r)
        try:
            await safe_edit(cb, build_admin_bc_progress(min(i + batch_size, total), total, ok, failed), None)
        except Exception:
            pass
        await asyncio.sleep(0.25)

    await safe_edit(
        cb,
        build_admin_bc_done(ok, failed, total),
        _kb([ibtn("Back to Admin Panel", callback_data="adm:home", style="primary", icon=ACC["back"])]),
    )

# ── USER HUB HANDLERS (STANDALONE GET ID, ACCOUNT ANALYSE, CLEAN DATA) ──
async def _get_bot_mtproto():
    """Persistent Telethon MTProto client authorized with BOT_TOKEN only (zero personal user account needed)."""
    global _BOT_MTPROTO, _MT_CFG_WARNED
    async with _BOT_MTPROTO_LOCK:
        if not BOT_API_ID or not BOT_API_HASH:
            if not _MT_CFG_WARNED:
                _MT_CFG_WARNED = True
                print("[guard] BOT_API_ID / BOT_API_HASH are not set, so MTProto username")
                print("        lookup is disabled. Get ID still works through the Bot API")
                print("        for public chats and for users who started the bot.")
                print("        Never reuse a user account's api_id with a BOT_TOKEN.")
            return None
        expected_bot_id = None
        try:
            expected_bot_id = int(BOT_TOKEN.split(":")[0])
        except Exception:
            expected_bot_id = None
        try:
            if _BOT_MTPROTO is not None and _BOT_MTPROTO.is_connected():
                return _BOT_MTPROTO
        except Exception:
            _BOT_MTPROTO = None
        saved_sess = ""
        if os.path.exists(BOT_MTPROTO_SESSION_FILE):
            try:
                with open(BOT_MTPROTO_SESSION_FILE, "r", encoding="utf-8") as fh:
                    saved_sess = fh.read().strip()
            except Exception:
                saved_sess = ""
        c = None
        try:
            c = TelegramClient(StringSession(saved_sess), BOT_API_ID, BOT_API_HASH)
            await c.connect()
            need_signin = not await c.is_user_authorized()
            if not need_signin and expected_bot_id is not None:
                try:
                    me = await c.get_me()
                    if not me or int(getattr(me, "id", 0) or 0) != expected_bot_id:
                        need_signin = True
                except Exception:
                    need_signin = True
            if need_signin:
                try:
                    await c.disconnect()
                except Exception:
                    pass
                c = TelegramClient(StringSession(""), BOT_API_ID, BOT_API_HASH)
                await c.connect()
                await c.sign_in(bot_token=BOT_TOKEN)
                try:
                    with open(BOT_MTPROTO_SESSION_FILE, "w", encoding="utf-8") as fh:
                        fh.write(c.session.save())
                except Exception:
                    pass
            _BOT_MTPROTO = c
            return _BOT_MTPROTO
        except Exception:
            if c is not None:
                try:
                    await c.disconnect()
                except Exception:
                    pass
            return None

async def _close_uh_picker(bot: Bot, chat_id: int, uid: int, force: bool = False):
    if not force and uid not in UH_PICKER_OPEN:
        return
    UH_PICKER_OPEN.discard(uid)
    try:
        tmp = await bot.send_message(chat_id=chat_id, text=".", reply_markup=ReplyKeyboardRemove())
        try:
            await bot.delete_message(chat_id=chat_id, message_id=tmp.message_id)
        except Exception:
            pass
    except Exception:
        pass

def _fetch_tme_web_preview_sync(url: str) -> dict:
    """Fetch public OpenGraph metadata from t.me page as a safe read-only fallback."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; TelegramBot/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw_html = resp.read(120000).decode("utf-8", errors="ignore")
        def _meta(prop):
            m = re.search(rf'<meta[^>]+property=["\']{prop}["\'][^>]+content=["\']([^"\']*)["\']', raw_html, re.I)
            if not m:
                m = re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\']{prop}["\']', raw_html, re.I)
            return html.unescape(m.group(1)).strip() if m else None
        title = _meta("og:title")
        desc = _meta("og:description")
        extra_m = re.search(r'class=["\']tgme_page_extra["\'][^>]*>(.*?)</div>', raw_html, re.I | re.S)
        extra = html.unescape(re.sub(r"<[^>]+>", "", extra_m.group(1))).strip() if extra_m else None
        if title and title.lower().startswith("telegram: contact"):
            return {}
        return {"title": title, "desc": desc, "extra": extra}
    except Exception:
        return {}

def _format_bot_chat_info(chat, members=None) -> dict:
    ctype = getattr(chat.type, "value", str(chat.type)).lower()
    kind_map = {"channel": "Broadcast Channel", "supergroup": "Supergroup",
                "group": "Group", "private": "User"}
    un = getattr(chat, "username", None)
    cid = int(chat.id)
    short_id = str(cid)[4:] if str(cid).startswith("-100") else (str(abs(cid)) if cid < 0 else None)
    title = getattr(chat, "title", None) or " ".join(
        filter(None, [getattr(chat, "first_name", None), getattr(chat, "last_name", None)])
    ) or "Unknown"
    if un:
        link = f"https://t.me/{un}"
    elif short_id and str(cid).startswith("-100"):
        link = f"https://t.me/c/{short_id}"
    elif ctype == "private":
        link = f"tg://user?id={cid}"
    else:
        link = None
    bio = getattr(chat, "bio", None) or getattr(chat, "description", None)
    tags = []
    if ctype == "channel":
        tags.append("Public" if un else "Private")
    if getattr(chat, "is_forum", False):
        tags.append("Forum")
    if getattr(chat, "has_protected_content", False):
        tags.append("Protected Content")
    return {
        "kind": kind_map.get(ctype, ctype.title()),
        "title": title,
        "id": cid,
        "short_id": short_id,
        "username": un,
        "members": members,
        "bio": bio,
        "link": link,
        "extra": ", ".join(tags) if tags else None,
    }

def _format_tele_entity_info(ent, members=None, bio=None) -> dict:
    dc_id = getattr(getattr(ent, "photo", None), "dc_id", None)
    collectible = []
    for uo in (getattr(ent, "usernames", None) or []):
        uname_i = getattr(uo, "username", None)
        if uname_i and uname_i != getattr(ent, "username", None):
            collectible.append("@" + uname_i)

    if isinstance(ent, TeleUser):
        name = " ".join(filter(None, [ent.first_name, ent.last_name])) or "User"
        tags = []
        if getattr(ent, "bot", False): tags.append("Bot")
        if getattr(ent, "verified", False): tags.append("Verified ✅")
        if getattr(ent, "scam", False): tags.append("Scam 🚨")
        if getattr(ent, "fake", False): tags.append("Fake 🚨")
        if getattr(ent, "restricted", False): tags.append("Restricted ⚠️")
        if getattr(ent, "support", False): tags.append("Official Support")
        if getattr(ent, "deleted", False): tags.append("Deleted Account")
        if getattr(ent, "bot_inline_placeholder", None): tags.append("Inline Bot")
        un = getattr(ent, "username", None)
        if not un and collectible:
            un = collectible[0].lstrip("@")
            collectible = collectible[1:]
        return {
            "kind": "Bot" if getattr(ent, "bot", False) else "User",
            "title": name,
            "id": int(ent.id),
            "short_id": None,
            "username": un,
            "usernames_extra": ", ".join(collectible) if collectible else None,
            "premium": bool(getattr(ent, "premium", False)) if not getattr(ent, "bot", False) else None,
            "dc_id": dc_id,
            "bio": bio,
            "link": f"https://t.me/{un}" if un else f"tg://user?id={ent.id}",
            "extra": ", ".join(tags) if tags else "Active Account",
        }
    if isinstance(ent, Channel):
        is_sg = bool(getattr(ent, "megagroup", False))
        full_id = int(f"-100{ent.id}")
        un = getattr(ent, "username", None)
        if not un and collectible:
            un = collectible[0].lstrip("@")
            collectible = collectible[1:]
        tags = ["Public" if un else "Private"]
        if getattr(ent, "verified", False): tags.append("Verified ✅")
        if getattr(ent, "scam", False): tags.append("Scam 🚨")
        if getattr(ent, "fake", False): tags.append("Fake 🚨")
        if getattr(ent, "forum", False): tags.append("Forum")
        if getattr(ent, "gigagroup", False): tags.append("Gigagroup")
        if getattr(ent, "noforwards", False): tags.append("Protected Content")
        return {
            "kind": "Supergroup" if is_sg else "Broadcast Channel",
            "title": getattr(ent, "title", None) or "Channel",
            "id": full_id,
            "short_id": int(ent.id),
            "username": un,
            "usernames_extra": ", ".join(collectible) if collectible else None,
            "members": members if members is not None else getattr(ent, "participants_count", None),
            "dc_id": dc_id,
            "bio": bio,
            "link": f"https://t.me/{un}" if un else f"https://t.me/c/{ent.id}",
            "extra": ", ".join(tags),
        }
    if isinstance(ent, Chat):
        return {
            "kind": "Group",
            "title": getattr(ent, "title", None) or "Group",
            "id": -int(ent.id),
            "short_id": int(ent.id),
            "username": None,
            "members": members if members is not None else getattr(ent, "participants_count", None),
            "dc_id": dc_id,
            "bio": bio,
            "link": None,
            "extra": "Basic Group",
        }
    return {
        "kind": "Chat",
        "title": getattr(ent, "title", None) or "Unknown",
        "id": getattr(ent, "id", "—"),
        "short_id": None,
        "username": getattr(ent, "username", None),
        "link": None,
        "extra": None,
    }

async def _resolve_username_via_bot_mtproto(username: str, bot: Bot = None):
    """Resolve ANY public @username (User, Bot, Channel, Group) via Bot-Token MTProto — no user account or chat membership needed!"""
    clean = (username or "").strip().lstrip("@")
    if not clean or not re.match(r"^[A-Za-z0-9_]{3,64}$", clean):
        return None
    mt = await _get_bot_mtproto()
    if not mt:
        return None
    try:
        try:
            res = await mt(ResolveUsernameRequest(username=clean))
        except FloodWaitError as fw:
            if fw.seconds <= 3:
                await asyncio.sleep(fw.seconds + 0.5)
                res = await mt(ResolveUsernameRequest(username=clean))
            else:
                return None

        ent = None
        if getattr(res, "users", None):
            ent = res.users[0]
        elif getattr(res, "chats", None):
            ent = res.chats[0]
        if ent is None:
            return None

        members = None
        bio = None
        if isinstance(ent, Channel):
            try:
                fc = (await mt(GetFullChannelRequest(channel=ent))).full_chat
                members = getattr(fc, "participants_count", None)
                bio = getattr(fc, "about", None)
            except Exception:
                pass
            if members is None and bot is not None:
                try:
                    members = await bot.get_chat_member_count(int(f"-100{ent.id}"))
                except Exception:
                    pass
        elif isinstance(ent, TeleUser) and bot is not None:
            try:
                bchat = await bot.get_chat(int(ent.id))
                bio = getattr(bchat, "bio", None)
            except Exception:
                pass

        return _format_tele_entity_info(ent, members=members, bio=bio)
    except Exception:
        return None

def _parse_getid_query(raw: str):
    """Parse any Telegram link, @username, tg:// URI, or numeric ID into (kind, value)."""
    text = (raw or "").strip()
    if not text:
        return None, None
    # Strip trailing punctuation/spaces if pasted from sentence
    first_tok = text.split()[0].strip("<>()[]{}\"'.,;")
    # Check tg:// schemes
    m_tg_id = re.match(r"^tg://user\?id=(\d+)$", first_tok, re.I)
    if m_tg_id:
        return "id", int(m_tg_id.group(1))
    m_tg_dom = re.match(r"^tg://resolve\?domain=([A-Za-z0-9_]{3,64})", first_tok, re.I)
    if m_tg_dom:
        return "username", m_tg_dom.group(1)
    # Check private channel post link: t.me/c/123456789/12
    m_c = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/c/(\d+)(?:/\d+)?/?(?:\?.*)?$", first_tok, re.I)
    if m_c:
        return "private_c", int(m_c.group(1))
    # Check private invite link: t.me/+hash or t.me/joinchat/hash
    m_inv = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/(?:\+|joinchat/)([A-Za-z0-9_\-]+)", first_tok, re.I)
    if m_inv:
        return "invite", first_tok
    # Check public link: t.me/s/user/123 or t.me/user/123 or t.me/user?start=...
    m_u = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/(?:s/)?([A-Za-z0-9_]{3,64})(?:/\d+)?/?(?:\?.*)?$", first_tok, re.I)
    if m_u:
        return "username", m_u.group(1)
    # Numeric ID
    if re.match(r"^-?\d{5,20}$", first_tok):
        return "id", int(first_tok)
    # @username or bare username
    clean_u = first_tok.lstrip("@")
    if re.match(r"^[A-Za-z][A-Za-z0-9_]{2,63}$", clean_u):
        return "username", clean_u
    return "unknown", first_tok

async def _collect_selectable_channels(uid: int) -> list[dict]:
    """Collect channels known to the bot (Pro Setup + Bot Admin channels) — does NOT connect to any personal account."""
    found = {}
    for cid_str, ch in get_pro_channels(uid).items():
        found[cid_str] = {
            "cid": cid_str,
            "title": ch.get("name") or "Channel",
            "username": ch.get("username"),
            "link": ch.get("link"),
            "kind": "Broadcast Channel",
        }
    for cid_str, bc in load_bot_chats().items():
        if bc.get("added_by") == uid or uid == ADMIN_ID or cid_str in found:
            found.setdefault(cid_str, {
                "cid": cid_str,
                "title": bc.get("title") or "Channel",
                "username": bc.get("username"),
                "link": f"https://t.me/{bc['username']}" if bc.get("username") else None,
                "kind": "Broadcast Channel",
            })
    return list(found.values())

async def _enrich_chat_by_bot_api(bot: Bot, chat_ref):
    try:
        chat = await bot.get_chat(chat_ref)
        members = None
        ctype = getattr(chat.type, "value", str(chat.type)).lower()
        if ctype in ("channel", "supergroup", "group"):
            try:
                members = await bot.get_chat_member_count(chat.id)
            except Exception:
                pass
        return _format_bot_chat_info(chat, members=members)
    except Exception:
        return None

async def _resolve_uh_getid(msg: Message, bot: Bot, uid: int):
    # 0. Close Picker reply button
    if msg.text and msg.text.strip() == "❌ Close Picker":
        UH_STATE.pop(uid, None)
        await _close_uh_picker(bot, msg.chat.id, uid, force=True)
        return await safe_answer(msg, build_user_hub(uid), reply_markup=kb_user_hub())

    # 1. Native Telegram Picker — UsersShared (Bot API 7.0+)
    us = getattr(msg, "users_shared", None)
    if us is not None:
        shared_list = getattr(us, "users", None) or []
        if shared_list:
            su = shared_list[0]
            su_id = int(su.user_id)
            su_name = " ".join(filter(None, [getattr(su, "first_name", None), getattr(su, "last_name", None)])) or None
            su_un = getattr(su, "username", None)
        else:
            ids = getattr(us, "user_ids", None) or []
            if not ids:
                return
            su_id = int(ids[0])
            su_name = None
            su_un = None

        info = None
        if su_un:
            info = await _resolve_username_via_bot_mtproto(su_un, bot=bot)
        if not info:
            info = await _enrich_chat_by_bot_api(bot, su_id)
        if not info:
            is_bot_pick = (getattr(us, "request_id", 0) == 102)
            local_u = load_users().get(str(su_id)) or {}
            if not su_name and local_u.get("first_name"):
                su_name = local_u["first_name"]
            if not su_un and local_u.get("username"):
                su_un = local_u["username"]
            info = {
                "kind": "Bot" if is_bot_pick else "User",
                "title": su_name or ("Telegram Bot" if is_bot_pick else "Telegram User"),
                "id": su_id,
                "short_id": None,
                "username": su_un,
                "link": f"https://t.me/{su_un}" if su_un else f"tg://user?id={su_id}",
                "extra": "Picked via Native Telegram Picker",
            }
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    # 1b. Native Telegram Picker — legacy UserShared (Bot API 6.5)
    us_old = getattr(msg, "user_shared", None)
    if us_old is not None:
        su_id = int(us_old.user_id)
        info = await _enrich_chat_by_bot_api(bot, su_id)
        if not info:
            is_bot_pick = (getattr(us_old, "request_id", 0) == 102)
            info = {
                "kind": "Bot" if is_bot_pick else "User",
                "title": "Telegram Bot" if is_bot_pick else "Telegram User",
                "id": su_id,
                "short_id": None,
                "username": None,
                "link": f"tg://user?id={su_id}",
                "extra": "Picked via Native Telegram Picker",
            }
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    # 2. Native Telegram Picker — ChatShared (works for ANY public OR private channel/group!)
    cs = getattr(msg, "chat_shared", None)
    if cs is not None:
        cid = int(cs.chat_id)
        cs_title = getattr(cs, "title", None)
        cs_un = getattr(cs, "username", None)
        info = None
        if cs_un:
            info = await _resolve_username_via_bot_mtproto(cs_un, bot=bot)
        if not info:
            info = await _enrich_chat_by_bot_api(bot, cid)
        if not info:
            is_ch = (getattr(cs, "request_id", 0) == 103)
            cid_s = str(cid)
            short_id = cid_s[4:] if cid_s.startswith("-100") else str(abs(cid))
            info = {
                "kind": "Broadcast Channel" if is_ch else "Group / Supergroup",
                "title": cs_title or ("Channel" if is_ch else "Group"),
                "id": cid,
                "short_id": short_id,
                "username": cs_un,
                "link": f"https://t.me/{cs_un}" if cs_un else (f"https://t.me/c/{short_id}" if cid_s.startswith("-100") else None),
                "extra": "Public" if cs_un else "Private (Resolved via Native Picker)",
            }
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    # 3. Shared Contact
    if getattr(msg, "contact", None):
        ct = msg.contact
        cname = " ".join(filter(None, [ct.first_name, ct.last_name])) or "Contact"
        if ct.user_id:
            info = await _enrich_chat_by_bot_api(bot, int(ct.user_id)) or {
                "kind": "User",
                "title": cname,
                "id": int(ct.user_id),
                "short_id": None,
                "username": None,
                "link": f"tg://user?id={ct.user_id}",
                "extra": "Resolved from Shared Contact",
            }
            if ct.phone_number:
                info["phone"] = ct.phone_number
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())
        return await safe_answer(
            msg,
            _warn("Contact Not Linked To Telegram ID",
                  f"<b>Name:</b> {html.escape(cname)}\n"
                  f"<b>Phone:</b> <code>{html.escape(str(ct.phone_number or '—'))}</code>\n\n"
                  f"<b>This contact does not have an exposed Telegram User ID.</b>"),
            reply_markup=kb_uh_getid(),
        )

    # 4. Forwarded message / post (text, photo, video, doc, sticker — works for private channels too!)
    fo = getattr(msg, "forward_origin", None)
    if fo is not None:
        otype = getattr(fo, "type", "")
        if otype == "hidden_user" or (hasattr(fo, "sender_user_name") and not hasattr(fo, "sender_user")):
            sname = getattr(fo, "sender_user_name", "User")
            return await safe_answer(
                msg,
                _warn("User Hid Forward Privacy",
                      f"<b>Forwarded From:</b> {html.escape(str(sname))}\n\n"
                      f"<b>Telegram hides numeric IDs on forwards when a user disables 'Link to my account' in privacy settings.</b>\n"
                      f"{emo('rocket','🚀')} <b>Solution:</b> Send their <code>@username</code> or tap <b>👤 Select User</b> in the picker bar below!"),
                reply_markup=kb_uh_getid(),
            )
        fchat = getattr(fo, "chat", None) or getattr(fo, "sender_chat", None)
        if fchat is not None:
            info = None
            if getattr(fchat, "username", None):
                info = await _resolve_username_via_bot_mtproto(fchat.username, bot=bot)
            if not info:
                info = await _enrich_chat_by_bot_api(bot, fchat.id) or _format_bot_chat_info(fchat)
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())
        fuser = getattr(fo, "sender_user", None)
        if fuser is not None:
            info = None
            if getattr(fuser, "username", None):
                info = await _resolve_username_via_bot_mtproto(fuser.username, bot=bot)
            if not info:
                info = {
                    "kind": "Bot" if fuser.is_bot else "User",
                    "title": " ".join(filter(None, [fuser.first_name, fuser.last_name])) or "User",
                    "id": int(fuser.id),
                    "short_id": None,
                    "username": fuser.username,
                    "premium": bool(getattr(fuser, "is_premium", False)) if not fuser.is_bot else None,
                    "link": f"https://t.me/{fuser.username}" if fuser.username else f"tg://user?id={fuser.id}",
                    "extra": "Resolved from Forwarded Message",
                }
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    ffc = getattr(msg, "forward_from_chat", None)
    if ffc is not None:
        info = await _enrich_chat_by_bot_api(bot, ffc.id) or _format_bot_chat_info(ffc)
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())
    ff = getattr(msg, "forward_from", None)
    if ff is not None:
        info = None
        if getattr(ff, "username", None):
            info = await _resolve_username_via_bot_mtproto(ff.username, bot=bot)
        if not info:
            info = {
                "kind": "Bot" if ff.is_bot else "User",
                "title": " ".join(filter(None, [ff.first_name, ff.last_name])) or "User",
                "id": int(ff.id),
                "short_id": None,
                "username": ff.username,
                "premium": bool(getattr(ff, "is_premium", False)) if not ff.is_bot else None,
                "link": f"https://t.me/{ff.username}" if ff.username else f"tg://user?id={ff.id}",
                "extra": "Resolved from Forwarded Message",
            }
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    # 5. Text mention entity (mentioning a user without @username)
    for ent in (msg.entities or msg.caption_entities or []):
        if getattr(ent, "type", None) == "text_mention" and getattr(ent, "user", None):
            u = ent.user
            return await safe_answer(msg, build_uh_id_result({
                "kind": "Bot" if u.is_bot else "User",
                "title": " ".join(filter(None, [u.first_name, u.last_name])) or "User",
                "id": int(u.id),
                "short_id": None,
                "username": u.username,
                "premium": bool(getattr(u, "is_premium", False)) if not u.is_bot else None,
                "link": f"https://t.me/{u.username}" if u.username else f"tg://user?id={u.id}",
                "extra": "Resolved from Mention",
            }), reply_markup=kb_uh_getid())

    raw = (msg.text or msg.caption or "").strip()
    if not raw:
        return await safe_answer(msg, _err("Unsupported Input",
            "<b>Send a @username, channel link, numeric ID, forward any post, or tap a picker button below.</b>"),
            reply_markup=kb_uh_getid())

    qkind, qval = _parse_getid_query(raw)

    # 6. Username lookup (ANY user, bot, channel, or group — NO connected account, NO chat membership!)
    if qkind == "username":
        uname = str(qval)
        # 6a. Bot MTProto ResolveUsernameRequest (resolves ANY user/bot/channel/group globally!)
        info = await _resolve_username_via_bot_mtproto(uname, bot=bot)
        if info:
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

        # 6b. Bot API get_chat fallback (works for public channels/supergroups)
        info = await _enrich_chat_by_bot_api(bot, "@" + uname)
        if info:
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

        # 6c. Local bot database fallback (users.json / bot_chats.json)
        low_u = uname.lower()
        for k_uid, uinfo in load_users().items():
            if (uinfo.get("username") or "").lower() == low_u:
                return await safe_answer(msg, build_uh_id_result({
                    "kind": "User",
                    "title": uinfo.get("first_name") or "User",
                    "id": int(k_uid),
                    "short_id": None,
                    "username": uinfo.get("username"),
                    "link": f"https://t.me/{uinfo['username']}",
                    "extra": "Matched from Bot User Records",
                }), reply_markup=kb_uh_getid())
        for k_cid, binfo in load_bot_chats().items():
            if (binfo.get("username") or "").lower() == low_u:
                short_id = k_cid[4:] if k_cid.startswith("-100") else k_cid.lstrip("-")
                return await safe_answer(msg, build_uh_id_result({
                    "kind": "Broadcast Channel",
                    "title": binfo.get("title") or "Channel",
                    "id": int(k_cid),
                    "short_id": short_id,
                    "username": binfo.get("username"),
                    "link": f"https://t.me/{binfo['username']}",
                    "extra": "Matched from Bot Channels",
                }), reply_markup=kb_uh_getid())

        # 6d. Public t.me preview fallback (if username exists but MTProto temporarily rate-limited)
        web = await asyncio.to_thread(_fetch_tme_web_preview_sync, f"https://t.me/{uname}")
        if web.get("title"):
            return await safe_answer(
                msg,
                _warn("Username Found — Numeric ID Temporarily Limited",
                      f"<b>Title / Name:</b> {html.escape(web['title'])}\n"
                      f"<b>Username:</b> @{html.escape(uname)}\n"
                      + (f"<b>Info:</b> {html.escape(web['extra'])}\n" if web.get("extra") else "")
                      + (f"<b>Bio:</b> <i>{html.escape(web['desc'][:140])}</i>\n" if web.get("desc") else "")
                      + f"\n{emo('rocket','🚀')} <b>Tap 👤 Select User / 📢 Select Channel below to get its instant numeric ID!</b>"),
                reply_markup=kb_uh_getid(),
            )

        return await safe_answer(
            msg,
            _err("Username Not Found",
                 f"<b>Input:</b> <code>@{html.escape(uname)}</code>\n"
                 f"<b>No Telegram user, bot, channel, or group exists with that username.</b>\n\n"
                 f"{emo('rocket','🚀')} <b>Double-check the spelling or use the Picker Bar below.</b>"),
            reply_markup=kb_uh_getid(),
        )

    # 7. Private channel post link: t.me/c/123456789/12 -> exact ID is ALWAYS -100123456789
    if qkind == "private_c":
        raw_peer = int(qval)
        full_cid = int(f"-100{raw_peer}")
        info = await _enrich_chat_by_bot_api(bot, full_cid)
        if not info:
            bc = load_bot_chats().get(str(full_cid)) or {}
            info = {
                "kind": "Private Channel / Supergroup",
                "title": bc.get("title") or "Private Channel / Group",
                "id": full_cid,
                "short_id": raw_peer,
                "username": bc.get("username"),
                "link": f"https://t.me/c/{raw_peer}",
                "extra": "Extracted directly from private post link",
            }
        return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())

    # 8. Private invite link: t.me/+...
    if qkind == "invite":
        matched = await _find_bot_chat_by_invite(bot, str(qval))
        if matched:
            info = await _enrich_chat_by_bot_api(bot, matched)
            if info:
                return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())
        inv_url = str(qval) if str(qval).startswith("http") else "https://" + str(qval)
        web = await asyncio.to_thread(_fetch_tme_web_preview_sync, inv_url)
        preview_lines = ""
        if web.get("title"):
            preview_lines += f"<b>Title:</b> {html.escape(web['title'])}\n"
        if web.get("extra"):
            preview_lines += f"<b>Members:</b> {html.escape(web['extra'])}\n"
        if web.get("desc"):
            preview_lines += f"<b>About:</b> <i>{html.escape(web['desc'][:140])}</i>\n"
        return await safe_answer(
            msg,
            _warn("Private Invite Link",
                  f"{preview_lines}\n"
                  f"<b>Telegram does not expose the numeric</b> <code>-100...</code> <b>ID inside private invite links to bots.</b>\n\n"
                  f"{emo('check','✅')} <b>Get its exact ID in 1 second:</b>\n"
                  f"• Tap <b>📢 Select Channel</b> or <b>👥 Select Group</b> in the picker bar below, OR\n"
                  f"• <b>Forward any post</b> from that channel here!"),
            reply_markup=kb_uh_getid(),
        )

    # 9. Numeric ID
    if qkind == "id":
        num_id = int(qval)
        info = await _enrich_chat_by_bot_api(bot, num_id)
        if info:
            return await safe_answer(msg, build_uh_id_result(info), reply_markup=kb_uh_getid())
        s_id = str(num_id)
        if s_id in load_users():
            u = load_users()[s_id]
            return await safe_answer(msg, build_uh_id_result({
                "kind": "User",
                "title": u.get("first_name") or "User",
                "id": num_id,
                "short_id": None,
                "username": u.get("username"),
                "link": f"https://t.me/{u['username']}" if u.get("username") else f"tg://user?id={num_id}",
                "extra": "Matched from Bot User Records",
            }), reply_markup=kb_uh_getid())
        if s_id in load_bot_chats():
            bc = load_bot_chats()[s_id]
            short_id = s_id[4:] if s_id.startswith("-100") else s_id.lstrip("-")
            return await safe_answer(msg, build_uh_id_result({
                "kind": "Broadcast Channel",
                "title": bc.get("title") or "Channel",
                "id": num_id,
                "short_id": short_id,
                "username": bc.get("username"),
                "link": f"https://t.me/{bc['username']}" if bc.get("username") else f"https://t.me/c/{short_id}",
                "extra": "Matched from Bot Channels",
            }), reply_markup=kb_uh_getid())
        if s_id.startswith("-100"):
            short_id = s_id[4:]
            return await safe_answer(msg, build_uh_id_result({
                "kind": "Channel / Supergroup",
                "title": "Private / Unseen Channel",
                "id": num_id,
                "short_id": short_id,
                "username": None,
                "link": f"https://t.me/c/{short_id}",
                "extra": "Valid Supergroup/Channel ID (Bot not in chat)",
            }), reply_markup=kb_uh_getid())
        return await safe_answer(
            msg,
            build_uh_id_result({
                "kind": "Group" if num_id < 0 else "User / Bot",
                "title": "Unseen by Bot",
                "id": num_id,
                "short_id": abs(num_id) if num_id < 0 else None,
                "username": None,
                "link": f"tg://user?id={num_id}" if num_id > 0 else None,
                "extra": "Telegram hides profile details for unseen numeric IDs — send their @username or link for full info!",
            }),
            reply_markup=kb_uh_getid(),
        )

    await safe_answer(
        msg,
        _err("Invalid Input",
             f"<b>Could not recognize:</b> <code>{html.escape(raw[:100])}</code>\n\n"
             f"<b>Send a <code>@username</code>, <code>t.me/...</code> link, numeric ID, or forward any post/message.</b>"),
        reply_markup=kb_uh_getid(),
    )

_UH_EMOJI_PACK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/(?:addemoji|addstickers)/([A-Za-z0-9_]{2,64})",
    re.IGNORECASE,
)

def _extract_emoji_pack_name(raw_text: str):
    raw = (raw_text or "").strip()
    if not raw:
        return None
    m = _UH_EMOJI_PACK_RE.search(raw)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{2,63}", raw):
        return raw
    return None

async def _send_emoji_pack_by_name(target_msg: Message, bot: Bot, pack_name: str, header_note: str = None):
    try:
        st = await bot.get_sticker_set(name=pack_name)
    except Exception as ex:
        await safe_answer(
            target_msg,
            _err("Pack Not Found",
                 f"<b>Could not fetch emoji pack:</b> <code>{html.escape(pack_name)}</code>\n"
                 f"<b>Make sure the link is a valid</b> <code>https://t.me/addemoji/...</code> <b>or</b> <code>https://t.me/addstickers/...</code> <b>pack link.</b>\n"
                 f"<code>{html.escape(str(ex)[:140])}</code>"),
            reply_markup=kb_uh_emoji(),
        )
        return False

    items = []
    for s in (getattr(st, "stickers", None) or []):
        ceid = getattr(s, "custom_emoji_id", None)
        fb = getattr(s, "emoji", None) or "⭐"
        if ceid:
            items.append({"id": str(ceid), "emoji": fb, "is_custom": True})
        else:
            items.append({"id": str(getattr(s, "file_id", "") or getattr(s, "file_unique_id", "")), "emoji": fb, "is_custom": False})

    chunks = _build_emoji_pack_chunks(getattr(st, "title", pack_name), getattr(st, "name", pack_name), items, header_note=header_note)
    for idx, ch_html in enumerate(chunks):
        kb = kb_uh_emoji() if idx == len(chunks) - 1 else None
        await safe_answer(target_msg, ch_html, disable_web_page_preview=True, reply_markup=kb)
    return True

async def _resolve_uh_emoji_id(msg: Message, bot: Bot, uid: int):
    # 1. Collect any custom/premium emoji entities sent directly in the message (or caption)
    entities = list(msg.entities or []) + list(msg.caption_entities or [])
    custom_ids = []
    for e in entities:
        etype = str(getattr(e.type, "value", e.type))
        if etype == "custom_emoji" and getattr(e, "custom_emoji_id", None):
            cid = str(e.custom_emoji_id)
            if cid not in custom_ids:
                custom_ids.append(cid)

    # Also support sending a custom emoji / sticker directly
    sticker_obj = getattr(msg, "sticker", None)
    if sticker_obj is not None:
        scid = getattr(sticker_obj, "custom_emoji_id", None)
        if scid and str(scid) not in custom_ids:
            custom_ids.append(str(scid))
        sname = getattr(sticker_obj, "set_name", None)
        if not custom_ids and sname:
            return await _send_emoji_pack_by_name(msg, bot, sname)

    if custom_ids:
        stickers_map = {}
        pack_names = []
        try:
            st_list = await bot.get_custom_emoji_stickers(custom_emoji_ids=custom_ids[:200])
            for s in (st_list or []):
                ceid = str(getattr(s, "custom_emoji_id", "") or "")
                if ceid:
                    stickers_map[ceid] = {
                        "emoji": getattr(s, "emoji", None) or "⭐",
                        "set_name": getattr(s, "set_name", None),
                    }
                    sn = getattr(s, "set_name", None)
                    if sn and sn not in pack_names:
                        pack_names.append(sn)
        except Exception:
            pass

        sent_lines = []
        for idx, cid in enumerate(custom_ids, 1):
            meta = stickers_map.get(cid, {})
            fb = html.escape(meta.get("emoji") or "⭐")
            sent_lines.append(
                f'{idx}. <tg-emoji emoji-id="{cid}">{fb}</tg-emoji> — <code>{cid}</code>'
            )

        summary_note = (
            f"{emo('star','⭐')} <b>Sent Emoji ID(s):</b>\n" + "\n".join(sent_lines[:10])
            + (f"\n<i>...and {len(sent_lines) - 10} more</i>" if len(sent_lines) > 10 else "")
        )

        # If emojis belong to a pack, show the sent emoji(s) + full pack list in expandable quote!
        if pack_names:
            first_pack = pack_names[0]
            extra_packs = pack_names[1:]
            try:
                st = await bot.get_sticker_set(name=first_pack)
                items = []
                for s in (getattr(st, "stickers", None) or []):
                    ceid = getattr(s, "custom_emoji_id", None)
                    fb = getattr(s, "emoji", None) or "⭐"
                    if ceid:
                        items.append({"id": str(ceid), "emoji": fb, "is_custom": True})
                chunks = _build_emoji_pack_chunks(
                    getattr(st, "title", first_pack),
                    getattr(st, "name", first_pack),
                    items,
                    header_note=summary_note,
                )
                for idx, ch_html in enumerate(chunks):
                    kb = kb_uh_emoji(extra_packs) if idx == len(chunks) - 1 else None
                    await safe_answer(msg, ch_html, disable_web_page_preview=True, reply_markup=kb)
                return
            except Exception:
                pass

        # Fallback if no pack could be fetched: still deliver sent IDs cleanly in quote + expandable quote
        header = (
            f"<blockquote>{emo('gem','💎')} <b>EMOJI ID EXTRACTED</b>\n{SEP}\n"
            f"{emo('chart','📊')} <b>Total Found:</b> <code>{len(custom_ids)}</code>\n"
            f"{emo('check','✅')} <b>Tap the quote below to view &amp; copy all IDs:</b></blockquote>"
        )
        body = "<blockquote expandable>" + "\n".join(sent_lines) + "</blockquote>"
        return await safe_answer(msg, f"{header}\n{body}", disable_web_page_preview=True, reply_markup=kb_uh_emoji())

    # 2. Check for an emoji pack link or short name
    raw = (msg.text or msg.caption or "").strip()
    pack_name = _extract_emoji_pack_name(raw)
    if pack_name:
        return await _send_emoji_pack_by_name(msg, bot, pack_name)

    await safe_answer(
        msg,
        _err("No Premium Emoji or Pack Link Found",
             "<b>Send any Premium / Custom Emoji directly, or paste an Emoji Pack link like:</b>\n"
             "<code>https://t.me/addemoji/PackName</code>\n"
             "<code>https://t.me/addstickers/PackName</code>"),
        reply_markup=kb_uh_emoji(),
    )

async def handle_uh_input(msg: Message, bot: Bot):
    uid = msg.from_user.id
    state = UH_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        UH_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())
    step = state.get("step")
    if step == "getid":
        return await _resolve_uh_getid(msg, bot, uid)
    if step == "emoji_id":
        return await _resolve_uh_emoji_id(msg, bot, uid)

async def _run_uh_analyse(cb: CallbackQuery, uid: int):
    if not has_account(uid):
        return await safe_edit(cb, build_account_required(), kb_account_required())
    await safe_edit(cb, build_uh_analyse_wait(), None)
    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session expired.",
            "<b>Please log in again via Access &amp; Subscription.</b>"),
            kb_account_required())
    try:
        me = await client.get_me()
        bio = None
        try:
            full_u = await client(GetFullUserRequest(me))
            bio = getattr(getattr(full_u, "full_user", None), "about", None)
        except Exception:
            pass
        two_fa = "Unknown"
        try:
            pwd_info = await client(GetPasswordRequest())
            two_fa = "Enabled ✅" if getattr(pwd_info, "has_password", False) else "Disabled ⚠️"
        except Exception:
            pass
        sessions_cnt = "?"
        try:
            auths = await client(GetAuthorizationsRequest())
            sessions_cnt = len(getattr(auths, "authorizations", []) or [])
        except Exception:
            pass
        dialogs = await client.get_dialogs(limit=None)

        private_users = deleted_users = bots = 0
        groups = owned_groups = admin_groups = 0
        channels = owned_channels = admin_channels = public_channels = private_channels = 0
        unread_dialogs = unread_msgs = archived = pinned = 0

        for d in dialogs:
            ent = d.entity
            if getattr(d, "unread_count", 0) > 0:
                unread_dialogs += 1
                unread_msgs += int(d.unread_count)
            if getattr(d, "folder_id", 0) == 1:
                archived += 1
            if getattr(d, "pinned", False):
                pinned += 1

            if isinstance(ent, TeleUser):
                if getattr(ent, "is_self", False):
                    continue
                if getattr(ent, "bot", False):
                    bots += 1
                else:
                    private_users += 1
                    if getattr(ent, "deleted", False):
                        deleted_users += 1
            elif isinstance(ent, Chat):
                groups += 1
                if getattr(ent, "creator", False):
                    owned_groups += 1
                elif getattr(ent, "admin_rights", None):
                    admin_groups += 1
            elif isinstance(ent, Channel):
                if getattr(ent, "megagroup", False):
                    groups += 1
                    if getattr(ent, "creator", False):
                        owned_groups += 1
                    elif getattr(ent, "admin_rights", None):
                        admin_groups += 1
                else:
                    channels += 1
                    if getattr(ent, "username", None):
                        public_channels += 1
                    else:
                        private_channels += 1
                    if getattr(ent, "creator", False):
                        owned_channels += 1
                    elif getattr(ent, "admin_rights", None):
                        admin_channels += 1

        stats = {
            "name": " ".join(filter(None, [me.first_name, me.last_name])) or "User",
            "id": me.id,
            "username": me.username,
            "phone": me.phone,
            "premium": bool(getattr(me, "premium", False)),
            "verified": bool(getattr(me, "verified", False)),
            "restricted": bool(getattr(me, "restricted", False)),
            "scam": bool(getattr(me, "scam", False)),
            "fake": bool(getattr(me, "fake", False)),
            "support": bool(getattr(me, "support", False)),
            "dc_id": getattr(getattr(client, "session", None), "dc_id", "?"),
            "bio": bio,
            "two_fa": two_fa,
            "sessions": sessions_cnt,
            "total_dialogs": len(dialogs),
            "private_users": private_users,
            "deleted_users": deleted_users,
            "bots": bots,
            "groups": groups,
            "owned_groups": owned_groups,
            "admin_groups": admin_groups,
            "channels": channels,
            "public_channels": public_channels,
            "private_channels": private_channels,
            "owned_channels": owned_channels,
            "admin_channels": admin_channels,
            "unread_dialogs": unread_dialogs,
            "unread_msgs": unread_msgs,
            "archived": archived,
            "pinned": pinned,
        }
        await safe_edit(cb, build_uh_analysis(stats), kb_uh_analyse_done())
    except Exception as e:
        await safe_edit(cb, _exc("Account analysis failed", e), kb_uh_back())
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def _scan_uh_clean(cb: CallbackQuery, uid: int):
    if not has_account(uid):
        return await safe_edit(cb, build_account_required(), kb_account_required())
    await safe_edit(cb, build_uh_clean_scan(), None)
    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session expired.",
            "<b>Please log in again via Access &amp; Subscription.</b>"),
            kb_account_required())
    try:
        dialogs = await client.get_dialogs(limit=None)
        counts = {"private": 0, "bots": 0, "groups": 0, "channels": 0, "total": 0}
        for d in dialogs:
            ent = d.entity
            if isinstance(ent, TeleUser):
                if getattr(ent, "is_self", False):
                    continue
                if getattr(ent, "bot", False):
                    counts["bots"] += 1
                else:
                    counts["private"] += 1
            elif isinstance(ent, Chat):
                counts["groups"] += 1
            elif isinstance(ent, Channel):
                if getattr(ent, "megagroup", False):
                    counts["groups"] += 1
                else:
                    counts["channels"] += 1
        counts["total"] = counts["private"] + counts["bots"] + counts["groups"] + counts["channels"]
        if counts["total"] == 0:
            return await safe_edit(cb, _ok("Already Clean",
                "<b>No private chats, bots, groups, or channels found on this account.</b>"),
                kb_uh_back())
        await safe_edit(cb, build_uh_clean_confirm(counts), kb_uh_clean_confirm())
    except Exception as e:
        await safe_edit(cb, _exc("Scan failed", e), kb_uh_back())
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def _execute_uh_clean(cb: CallbackQuery, uid: int, scope: str):
    if not has_account(uid):
        return await safe_edit(cb, build_account_required(), kb_account_required())
    scope_labels = {
        "all": "All Chats, Bots, Groups & Channels",
        "chats": "Private Chats & Bots Only",
        "gc": "Groups & Channels Only",
    }
    scope_label = scope_labels.get(scope, "All Data")
    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session expired.",
            "<b>Please log in again via Access &amp; Subscription.</b>"),
            kb_account_required())
    try:
        dialogs = await client.get_dialogs(limit=None)
        targets = []
        for d in dialogs:
            ent = d.entity
            if isinstance(ent, TeleUser):
                if getattr(ent, "is_self", False):
                    continue
                if scope in ("all", "chats"):
                    targets.append(d)
            elif isinstance(ent, (Chat, Channel)):
                if scope in ("all", "gc"):
                    targets.append(d)

        total = len(targets)
        if total == 0:
            return await safe_edit(cb, _ok("Nothing To Clean",
                f"<b>No targets found for scope:</b> {html.escape(scope_label)}"),
                kb_uh_back())

        await safe_edit(cb, build_uh_clean_progress(0, total, 0, 0), None)
        cleaned = 0
        failed = 0
        for idx, d in enumerate(targets, 1):
            ent = d.entity
            done_one = False
            for _ in range(2):
                try:
                    await client.delete_dialog(ent)
                    done_one = True
                    break
                except FloodWaitError as fw:
                    await asyncio.sleep(fw.seconds + 1)
                except Exception:
                    if isinstance(ent, TeleUser):
                        try:
                            await client(DeleteHistoryRequest(peer=d.input_entity, max_id=0, just_clear=False))
                            done_one = True
                            break
                        except Exception:
                            pass
                    break
            if done_one:
                cleaned += 1
            else:
                failed += 1

            if idx % 5 == 0 or idx == total:
                try:
                    await safe_edit(cb, build_uh_clean_progress(idx, total, cleaned, failed), None)
                except Exception:
                    pass
            await asyncio.sleep(0.15)

        await safe_edit(cb, build_uh_clean_done(scope_label, cleaned, failed, total), kb_uh_back())
    except Exception as e:
        await safe_edit(cb, _exc("Clean data error", e), kb_uh_back())
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

@dp.callback_query(F.data.startswith("uh:"))
async def cb_uh(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    reset_flows(uid)
    await cleanup_login(uid)
    if not has_pro_access(uid):
        await cb.answer()
        return await run_verification(cb)

    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"

    if action == "getid":
        await cb.answer()
        await _close_uh_picker(bot, cb.message.chat.id, uid)
        UH_STATE[uid] = {"step": "getid"}
        return await safe_edit(cb, build_uh_getid(uid), kb_uh_getid())

    if action == "emoji":
        await cb.answer()
        await _close_uh_picker(bot, cb.message.chat.id, uid)
        UH_STATE[uid] = {"step": "emoji_id"}
        return await safe_edit(cb, build_uh_emoji_prompt(), kb_uh_emoji())

    if action == "emojipack" and len(parts) > 2:
        pname = parts[2]
        await cb.answer("Fetching emoji pack...")
        UH_STATE[uid] = {"step": "emoji_id"}
        await _send_emoji_pack_by_name(cb.message, bot, pname)
        return

    if action == "pickch":
        await cb.answer()
        page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        items = await _collect_selectable_channels(uid)
        if not items:
            UH_STATE[uid] = {"step": "getid"}
            return await safe_edit(
                cb,
                _err("No Bot Channels Found",
                     "<b>No bot-verified channels found yet.</b>\n\n"
                     f"{emo('check','✅')} <b>Simply send any</b> <code>@username</code>, <code>t.me/...</code> <b>link, or forward a post from your channel!</b>"),
                kb_uh_getid(),
            )
        UH_STATE[uid] = {"step": "getid"}
        return await safe_edit(
            cb,
            _q(f"{emo('globe','🆔')} <b>SELECT BOT CHANNEL TO GET ID</b>\n{SEP}\n"
               f"<b>Found {len(items)} channel(s). Tap one below:</b>"),
            kb_uh_pick_channel(items, page=page),
        )

    if action == "showch" and len(parts) > 2:
        cid_str = parts[2]
        await cb.answer()
        UH_STATE[uid] = {"step": "getid"}
        info = None
        try:
            info = await _enrich_chat_by_bot_api(bot, int(cid_str))
        except ValueError:
            info = None
        if not info:
            items = await _collect_selectable_channels(uid)
            m = next((x for x in items if x["cid"] == cid_str), None)
            if m:
                short = cid_str[4:] if cid_str.startswith("-100") else cid_str.lstrip("-")
                info = {
                    "kind": m.get("kind", "Broadcast Channel"),
                    "title": m.get("title", "Channel"),
                    "id": cid_str,
                    "short_id": short,
                    "username": m.get("username"),
                    "link": m.get("link"),
                    "extra": None,
                }
        if not info:
            return await safe_edit(cb, _err("Channel Not Accessible", "<b>Could not fetch channel details.</b>"), kb_uh_getid())
        return await safe_edit(cb, build_uh_id_result(info), kb_uh_getid())

    if action == "analyse":
        await cb.answer()
        await _close_uh_picker(bot, cb.message.chat.id, uid)
        return await _run_uh_analyse(cb, uid)

    if action == "clean":
        await cb.answer()
        await _close_uh_picker(bot, cb.message.chat.id, uid)
        return await _scan_uh_clean(cb, uid)

    if action == "clean_go" and len(parts) > 2:
        scope = parts[2]
        if scope not in ("all", "chats", "gc"):
            return await cb.answer()
        await cb.answer()
        return await _execute_uh_clean(cb, uid, scope)

    await cb.answer()
    await _close_uh_picker(bot, cb.message.chat.id, uid)
    return await safe_edit(cb, build_user_hub(uid), kb_user_hub())

def _build_user_detail_payload(uid: str):
    info = load_users().get(str(uid))
    if not info:
        return (
            _q(f"{emo('fire','❌')} <b>User not found.</b>"),
            _kb([ibtn("Back to Users", callback_data="adm:users:0", style="primary", icon=ACC["back"])]),
        )
    access = bool(info.get("access", False))
    banned = bool(info.get("banned", False))
    paused = bool(info.get("paused", False))
    plan = info.get("plan", FREE_PLAN)
    seen = info.get("last_seen") or info.get("join_date", "—")
    has_sess = "session" in info

    acc_btn = ibtn(
        "Revoke Access (→ Free)" if access else "Grant Access (→ Pro)",
        callback_data=f"adm:toggle_acc:{uid}",
        style="danger" if access else "success",
        icon=ACC["cancel"] if access else ACC["success"],
    )
    pause_btn = ibtn(
        "Unpause User" if paused else "Pause User",
        callback_data=f"adm:toggle_pause:{uid}",
        style="success" if paused else "danger",
        icon=ACC["rocket"] if paused else ACC["gear"],
    )
    ban_btn = ibtn(
        "Unban User" if banned else "Ban User",
        callback_data=f"adm:toggle_ban:{uid}",
        style="success" if banned else "danger",
        icon=ACC["success"] if banned else ACC["stop"],
    )
    rows = [
        [acc_btn],
        [pause_btn, ban_btn],
    ]
    if has_sess:
        rows.append([ibtn("Force-disconnect Account", callback_data=f"adm:force_logout:{uid}",
                          style="danger", icon=ACC["trash"])])
    rows.append([
        ibtn("Search User", callback_data="adm:search_user", style="primary", icon=ACC["globe"]),
        ibtn("Back to Users", callback_data="adm:users:0", style="primary", icon=ACC["back"]),
    ])

    acc_lbl = f"{emo('check','✅')} Granted" if access else f"{emo('fire','❌')} Not Granted"
    if banned:
        st_lbl = f"{emo('fire','🚫')} BANNED"
    elif paused:
        st_lbl = f"{emo('gear','⏸')} PAUSED"
    else:
        st_lbl = f"{emo('check','✅')} Active"

    txt = _q(
        f"{emo('user','👤')} <b>USER DETAILS</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Name:</b> {html.escape(info.get('first_name','?'))}\n"
        f"{emo('globe','🔗')} <b>Username:</b> {('@'+info['username']) if info.get('username') else '—'}\n"
        f"{emo('id','🆔')} <b>ID:</b> <code>{uid}</code>\n"
        f"{emo('active','⚡')} <b>Status:</b> {st_lbl}\n"
        f"{emo('rocket','🚀')} <b>Joined:</b> {info.get('join_date','—')}\n"
        f"{emo('active','👁️')} <b>Last Seen:</b> {seen}\n"
        f"{emo('check','✅')} <b>Access:</b> {acc_lbl}\n"
        f"{emo('gem','💎')} <b>Plan:</b> {plan} <i>(auto-synced)</i>\n"
        f"{emo('check2','🔐')} <b>Telegram Account:</b> {'Connected' if has_sess else 'Not connected'}\n{SEP}"
    )
    return txt, _kb(*rows)

async def render_user_detail(cb, uid):
    txt, kb = _build_user_detail_payload(uid)
    await safe_edit(cb, txt, kb)

# ── CHAT MONITOR (AUTO REPLY, SET ADS, MESSAGE SEND, SCHEDULED POSTS) ──
def _default_auto_reply_cfg():
    return {"enabled": False, "rules": [], "sent": 0}

def get_auto_reply_cfg(uid):
    u = load_users().get(str(uid), {})
    cfg = u.get("auto_reply")
    if not isinstance(cfg, dict):
        return _default_auto_reply_cfg()
    out = _default_auto_reply_cfg()
    out["enabled"] = bool(cfg.get("enabled", False))
    out["rules"] = list(cfg.get("rules") or [])
    out["sent"] = int(cfg.get("sent", 0))
    return out

def save_auto_reply_cfg(uid, cfg):
    users = load_users()
    k = str(uid)
    users.setdefault(k, {})["auto_reply"] = {
        "enabled": bool(cfg.get("enabled", False)),
        "rules": list(cfg.get("rules") or []),
        "sent": int(cfg.get("sent", 0)),
    }
    save_users(users)

def is_auto_reply_running(uid) -> bool:
    uid = int(uid)
    reg = _AUTO_REPLY_HANDLERS.get(uid)
    if not reg:
        return False
    c, _ = reg
    try:
        return bool(c and c.is_connected())
    except Exception:
        return False

def _match_auto_reply_rule(incoming_text: str, rules: list):
    """Match an incoming private message against active (non-paused) Auto Reply rules.
    Priority:
      1. Exact match (case-insensitive) against any comma/newline-separated keyword.
      2. Word-boundary / phrase match against any keyword.
      3. Catch-all rule ('*', 'any', 'all') if configured.
    """
    if not rules:
        return None
    active_rules = [r for r in rules if not r.get("paused", False)]
    if not active_rules:
        return None
    msg_norm = re.sub(r"\s+", " ", (incoming_text or "").strip().lower())
    if not msg_norm:
        return None

    catch_all = None
    # Pass 1: exact match
    for r in active_rules:
        trig_raw = (r.get("trigger") or "").strip()
        if not trig_raw:
            continue
        parts = [re.sub(r"\s+", " ", p.strip().lower()) for p in re.split(r"[,;\n]+", trig_raw) if p.strip()]
        for kw in parts:
            if kw in ("*", "any", "all"):
                if catch_all is None:
                    catch_all = r
                continue
            if msg_norm == kw:
                return r

    # Pass 2: word-boundary / phrase match
    for r in active_rules:
        trig_raw = (r.get("trigger") or "").strip()
        if not trig_raw:
            continue
        parts = [re.sub(r"\s+", " ", p.strip().lower()) for p in re.split(r"[,;\n]+", trig_raw) if p.strip()]
        for kw in parts:
            if kw in ("*", "any", "all"):
                continue
            if " " in kw:
                if kw in msg_norm:
                    return r
            elif re.search(r"[a-z0-9]", kw):
                if re.search(r"(?<![a-z0-9_])" + re.escape(kw) + r"(?![a-z0-9_])", msg_norm):
                    return r
            else:
                if kw in msg_norm:
                    return r

    # Pass 3: catch-all fallback
    return catch_all

async def _send_telethon_payload(
    client,
    target,
    msg_type: str,
    text: str,
    tele_entities=None,
    photo_bytes: bytes = None,
    photo_path: str = None,
    file_name: str = None,
    reply_to: int = None,
    flags: dict = None,
):
    """Unified single-message sender supporting Text, Photo, Video, Animation/GIF, Document
    with full Premium Emojis, Quotes (normal & expandable), Bold, Italic, Spoiler, Links, etc.
    Includes automatic PREMIUM_ACCOUNT_REQUIRED & CAPTION_TOO_LONG fallback.
    """
    from io import BytesIO
    if flags is None:
        flags = {"force_caption_split": False, "strip_custom_emoji": False}

    strip_ce = bool(flags.get("strip_custom_emoji", False))
    ents_full = _clone_entities(tele_entities, strip_custom_emoji=strip_ce)

    is_media = msg_type in ("photo", "video", "animation", "document")
    raw_bytes = photo_bytes
    if raw_bytes is None and is_media and photo_path and os.path.exists(photo_path):
        try:
            with open(photo_path, "rb") as fh:
                raw_bytes = fh.read()
        except Exception:
            raw_bytes = None

    default_names = {
        "photo": "photo.jpg",
        "video": "video.mp4",
        "animation": "animation.mp4",
        "document": "file.bin",
    }
    media_name = file_name or (os.path.basename(photo_path) if photo_path else None) or default_names.get(msg_type, "media.bin")

    async def _send_media_once(cap_text, cap_ents):
        bio = BytesIO(raw_bytes)
        bio.name = media_name
        kw = {
            "caption": cap_text or None,
            "formatting_entities": cap_ents,
            "force_document": (msg_type == "document"),
        }
        if msg_type in ("video", "animation"):
            kw["supports_streaming"] = True
        if reply_to:
            kw["reply_to"] = reply_to
        try:
            await client.send_file(target, bio, **kw)
        except FloodWaitError:
            raise
        except Exception as ex:
            err_u = str(ex).upper()
            if any(k in err_u for k in (
                "CAPTION_TOO_LONG", "MESSAGE_TOO_LONG",
                "PREMIUM_ACCOUNT_REQUIRED", "USER_IS_BLOCKED",
                "PEER_FLOOD", "USER_PRIVACY", "INPUT_USER_DEACTIVATED",
                "CHAT_WRITE_FORBIDDEN", "YOU_BLOCKED_USER"
            )):
                raise
            bio2 = BytesIO(raw_bytes)
            bio2.name = media_name
            kw.pop("force_document", None)
            kw.pop("supports_streaming", None)
            await client.send_file(target, bio2, **kw)

    async def _send_text_once(t_val, t_ents, rto=None):
        kw = {"formatting_entities": t_ents}
        if rto:
            kw["reply_to"] = rto
        await client.send_message(target, t_val, **kw)

    if is_media and raw_bytes:
        if not flags.get("force_caption_split"):
            try:
                await _send_media_once(text or "", ents_full)
                return
            except FloodWaitError:
                raise
            except Exception as ex:
                err_u = str(ex).upper()
                if "PREMIUM_ACCOUNT_REQUIRED" in err_u and not strip_ce:
                    flags["strip_custom_emoji"] = True
                    ents_full = _clone_entities(tele_entities, strip_custom_emoji=True)
                    await _send_media_once(text or "", ents_full)
                    return
                if "CAPTION_TOO_LONG" in err_u:
                    flags["force_caption_split"] = True
                else:
                    raise

        parts = split_message(text or "", ents_full, MAX_CAPTION_LEN)
        first_text, first_ents = parts[0]
        await _send_media_once(first_text, first_ents)
        for t, ents in parts[1:]:
            if t:
                await _send_text_once(t, ents)
        return

    parts = split_message(text or "", ents_full, MAX_TEXT_LEN)
    for idx, (t, ents) in enumerate(parts):
        if not t:
            continue
        rto = reply_to if idx == 0 else None
        try:
            await _send_text_once(t, ents, rto=rto)
        except FloodWaitError:
            raise
        except Exception as ex:
            err_u = str(ex).upper()
            if "PREMIUM_ACCOUNT_REQUIRED" in err_u and not flags.get("strip_custom_emoji"):
                flags["strip_custom_emoji"] = True
                ents2 = _clone_entities(ents, strip_custom_emoji=True)
                await _send_text_once(t, ents2, rto=rto)
            else:
                raise

async def stop_auto_reply(uid: int, disable_flag: bool = False):
    uid = int(uid)
    reg = _AUTO_REPLY_HANDLERS.pop(uid, None)
    if reg is not None:
        try:
            old_c, old_h = reg
            old_c.remove_event_handler(old_h)
        except Exception:
            pass
    if disable_flag:
        cfg = get_auto_reply_cfg(uid)
        if cfg.get("enabled"):
            cfg["enabled"] = False
            save_auto_reply_cfg(uid, cfg)

async def start_auto_reply(uid: int) -> tuple[bool, str]:
    """Attach a live Auto Reply listener to the user's SINGLE pooled Telethon client (zero duplicate connections)."""
    uid = int(uid)
    if not has_pro_access(uid):
        return False, "Pro Access is required to run Auto Reply."
    if not has_account(uid):
        return False, "Connect your Telegram account first in Access & Subscription."

    cfg = get_auto_reply_cfg(uid)
    if not cfg.get("rules"):
        return False, "Add at least one Auto Reply rule before starting."

    managed = await get_client(uid)
    if not managed:
        return False, "Account session expired or unavailable. Please re-connect in Access & Subscription."

    raw_client = managed._client
    try:
        me = await raw_client.get_me()
        my_id = int(me.id)
    except Exception as ex:
        await managed.disconnect()
        return False, f"Could not verify connected account: {str(ex)[:100]}"

    # Remove any old handler before registering fresh one
    old_reg = _AUTO_REPLY_HANDLERS.pop(uid, None)
    if old_reg is not None:
        try:
            old_reg[0].remove_event_handler(old_reg[1])
        except Exception:
            pass

    seen_set = _AUTO_REPLY_SEEN.setdefault(uid, set())

    async def _on_incoming_dm(event):
        try:
            if not event.is_private or event.out:
                return
            if load_settings()["paused"] or is_user_banned(uid) or is_user_paused(uid):
                return
            if not has_pro_access(uid) or not has_account(uid):
                await stop_auto_reply(uid, disable_flag=False)
                return
            live_cfg = get_auto_reply_cfg(uid)
            if not live_cfg.get("enabled") or not live_cfg.get("rules"):
                return
            msg_obj = event.message
            if not msg_obj:
                return
            mid = getattr(msg_obj, "id", None)
            if mid is not None:
                if mid in seen_set:
                    return
                seen_set.add(mid)
                if len(seen_set) > 500:
                    seen_set.clear()
                    seen_set.add(mid)

            sender = await event.get_sender()
            if not isinstance(sender, TeleUser):
                return
            if getattr(sender, "bot", False) or getattr(sender, "deleted", False):
                return
            if int(sender.id) == my_id or int(sender.id) == 777000:
                return

            incoming_text = (getattr(msg_obj, "raw_text", None) or getattr(msg_obj, "message", None) or "").strip()
            if not incoming_text:
                return

            matched = _match_auto_reply_rule(incoming_text, live_cfg.get("rules") or [])
            if not matched:
                return

            tele_ents = deserialize_telethon_entities(matched.get("entities") or [])
            try:
                await _send_telethon_payload(
                    raw_client,
                    event.chat_id,
                    matched.get("msg_type", "text"),
                    matched.get("text", ""),
                    tele_entities=tele_ents,
                    photo_path=matched.get("photo_path"),
                    file_name=matched.get("file_name"),
                    reply_to=mid,
                )
            except FloodWaitError as fw:
                await asyncio.sleep(min(int(fw.seconds) + 1, 15))
                await _send_telethon_payload(
                    raw_client,
                    event.chat_id,
                    matched.get("msg_type", "text"),
                    matched.get("text", ""),
                    tele_entities=tele_ents,
                    photo_path=matched.get("photo_path"),
                    file_name=matched.get("file_name"),
                    reply_to=mid,
                )

            # Update hit counters cleanly
            fresh_cfg = get_auto_reply_cfg(uid)
            fresh_cfg["sent"] = int(fresh_cfg.get("sent", 0)) + 1
            rid = matched.get("id")
            for rr in fresh_cfg.get("rules", []):
                if rr.get("id") == rid:
                    rr["hits"] = int(rr.get("hits", 0)) + 1
                    break
            save_auto_reply_cfg(uid, fresh_cfg)
        except Exception:
            pass

    raw_client.add_event_handler(_on_incoming_dm, events.NewMessage(incoming=True))
    _AUTO_REPLY_HANDLERS[uid] = (raw_client, _on_incoming_dm)

    cfg["enabled"] = True
    save_auto_reply_cfg(uid, cfg)

    # Release the lock while keeping raw_client warm and connected in _USER_CLIENTS[uid]!
    await managed.disconnect()
    return True, "Auto Reply is now LIVE on your connected account."

async def restore_auto_reply_tasks(target_uid: int = None):
    """Silently re-attach enabled Auto Reply listeners on startup/resume without noisy logs or user messages."""
    if load_settings()["paused"]:
        return
    users = load_users()
    restored = 0
    for uid_str, info in users.items():
        try:
            uid = int(uid_str)
        except ValueError:
            continue
        if target_uid is not None and uid != int(target_uid):
            continue
        if not isinstance(info, dict):
            continue
        if info.get("banned") or info.get("paused"):
            continue
        ar = info.get("auto_reply")
        if not isinstance(ar, dict) or not ar.get("enabled") or not ar.get("rules"):
            continue
        if not has_pro_access(uid) or not has_account(uid):
            continue
        # Boot-time reconnect cap: opening hundreds of user sessions in the first
        # second after a restart is what makes Telegram invalidate them.
        if target_uid is None and restored >= MAX_AUTO_REPLY_RESTORE:
            break
        try:
            await start_auto_reply(uid)
            restored += 1
            if target_uid is None:
                await asyncio.sleep(0.5)
        except Exception:
            pass

# ── CHAT MONITOR KEYBOARDS (STRICT: 1 PREMIUM EMOJI ICON PER BUTTON, ZERO NORMAL EMOJIS) ──
def kb_chat_monitor(uid):
    ar_on = is_auto_reply_running(uid)
    return _kb(
        [ibtn("Auto Reply", callback_data="cm:ar",
              style="success" if ar_on else "primary",
              icon=ACC["success"] if ar_on else ACC["rocket"]),
         ibtn("Set Ads", callback_data="cm:ads", style="primary", icon=ACC["star"])],
        [ibtn("Message Send", callback_data="cm:msgsend", style="primary", icon=CC_ICON["joindm"]),
         ibtn("Scheduled Posts", callback_data="cm:sched", style="primary", icon=ACC["new"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", style="primary", icon=ACC["back"])]
    )

def kb_cm_ar(uid):
    running = is_auto_reply_running(uid)
    cfg = get_auto_reply_cfg(uid)
    has_rules = bool(cfg.get("rules"))
    toggle_btn = (
        ibtn("Stop Auto Reply", callback_data="cm:ar_stop", style="danger", icon=ACC["stop"])
        if running else
        ibtn("Start Auto Reply", callback_data="cm:ar_start", style="success", icon=ACC["rocket"])
    )
    rows = [
        [toggle_btn],
        [ibtn("Add Reply Rule", callback_data="cm:ar_add", style="primary", icon=ACC["new"]),
         ibtn("Manage Rules", callback_data="cm:ar_rules",
              style="success" if has_rules else "primary", icon=CC_ICON["newdm"])],
        [ibtn("Refresh", callback_data="cm:ar", style="primary", icon=ACC["refresh"]),
         ibtn("Reset Stats", callback_data="cm:ar_reset", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Chat Monitor", callback_data="chat_monitor", style="primary", icon=ACC["back"])],
    ]
    return _kb(*rows)

def kb_cm_ar_rules(rules):
    rule_btns = []
    for idx, r in enumerate(rules, 1):
        trig = (r.get("trigger") or f"Rule {idx}")[:16]
        rid = str(r.get("id", str(idx)))
        paused = bool(r.get("paused", False))
        lbl = f"{idx}. {trig}" + (" (Paused)" if paused else "")
        rule_btns.append(
            ibtn(
                lbl,
                callback_data=f"cm:ar_rule:{rid}",
                style="danger" if paused else "primary",
                icon=ACC["stop"] if paused else ACC["star"],
            )
        )
    rows = _stagger_rows(rule_btns)
    rows.append([ibtn("Add Reply Rule", callback_data="cm:ar_add", style="success", icon=ACC["new"])])
    rows.append([ibtn("Back to Auto Reply", callback_data="cm:ar", style="primary", icon=ACC["back"])])
    return _kb(*rows)

def kb_cm_ar_rule_detail(rule):
    rid = str(rule.get("id", ""))
    paused = bool(rule.get("paused", False))
    pause_btn = (
        ibtn("Resume Rule", callback_data=f"cm:ar_pause:{rid}", style="success", icon=ACC["rocket"])
        if paused else
        ibtn("Pause Rule", callback_data=f"cm:ar_pause:{rid}", style="danger", icon=ACC["stop"])
    )
    return _kb(
        [pause_btn],
        [ibtn("Edit Trigger", callback_data=f"cm:ar_edit_trig:{rid}", style="primary", icon=ACC["gear"]),
         ibtn("Edit Reply", callback_data=f"cm:ar_edit_rep:{rid}", style="primary", icon=CC_ICON["newdm"])],
        [ibtn("Delete Rule", callback_data=f"cm:ar_del:{rid}", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Rules", callback_data="cm:ar_rules", style="primary", icon=ACC["back"])],
    )

def kb_cm_cancel(back_cb="chat_monitor"):
    return _kb([ibtn("Cancel", callback_data=back_cb, style="danger", icon=ACC["stop"])])

def kb_cm_coming_soon():
    return _kb([ibtn("Back to Chat Monitor", callback_data="chat_monitor", style="primary", icon=ACC["back"])])

def kb_cm_ms_confirm():
    return _kb(
        [ibtn("Confirm & Send to All Users", callback_data="cm:ms_go", style="success", icon=ACC["rocket"])],
        [ibtn("Change Message", callback_data="cm:ms_edit", style="primary", icon=CC_ICON["newdm"]),
         ibtn("Cancel", callback_data="chat_monitor", style="danger", icon=ACC["stop"])]
    )

def kb_cm_ms_stop():
    return _kb([ibtn("Stop Sending", callback_data="cm:ms_stop", style="danger", icon=ACC["stop"])])

# ── CHAT MONITOR MESSAGE BUILDERS (PREMIUM EMOJIS ONLY) ──
def build_chat_monitor(uid):
    cfg = get_auto_reply_cfg(uid)
    running = is_auto_reply_running(uid)
    ar_status = f"{emo('check','✅')} LIVE ({len(cfg['rules'])} rules)" if running else f"{emoS('red','🔴')} Stopped ({len(cfg['rules'])} rules)"
    return _q(
        f"{emoP('briefcase','💬')} <b>CHAT MONITOR</b>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Account Status:</b> Connected &amp; Ready\n"
        f"{emo('rocket','🚀')} <b>Auto Reply:</b> {ar_status}\n"
        f"{emo('chart','📊')} <b>Auto Replies Sent:</b> <code>{cfg['sent']}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Available Modules:</b>\n"
        f"• <b>Auto Reply</b> — Instant keyword auto-replies (Text, Photo, Video, Quote &amp; Premium Emojis)\n"
        f"• <b>Set Ads</b> — Updating soon\n"
        f"• <b>Message Send</b> — Scan &amp; send DM to all real users in your account\n"
        f"• <b>Scheduled Posts</b> — Updating soon\n{SEP}\n"
        f"{emo('gem','💎')} <b>Select an option below:</b>"
    )

def build_cm_ar_panel(uid):
    cfg = get_auto_reply_cfg(uid)
    running = is_auto_reply_running(uid)
    rules = cfg.get("rules") or []
    active_cnt = sum(1 for r in rules if not r.get("paused", False))
    st = f"{emo('check','✅')} <b>LIVE — Listening to Incoming DMs</b>" if running else f"{emoS('red','🔴')} <b>STOPPED</b>"
    preview_lines = []
    for i, r in enumerate(rules[:6], 1):
        trig = html.escape((r.get("trigger") or "")[:28])
        mt = r.get("msg_type", "text")
        mtype = f"{mt.title()} + Text" if (mt != "text" and r.get("text")) else mt.title()
        rep = html.escape((r.get("text") or f"[{mt.title()}]")[:32])
        hits = int(r.get("hits", 0))
        ptag = " [PAUSED]" if r.get("paused") else ""
        preview_lines.append(f"  {i}. <code>{trig}</code> → <i>{rep}</i> ({mtype}, {hits} hits){ptag}")
    if len(rules) > 6:
        preview_lines.append(f"  <i>...and {len(rules) - 6} more rule(s)</i>")
    rules_block = "\n".join(preview_lines) if preview_lines else "<i>No rules configured yet. Tap Add Reply Rule below.</i>"
    return _q(
        f"{emo('rocket','🚀')} <b>AUTO REPLY ENGINE</b>\n{SEP}\n"
        f"{emo('active','⚡')} <b>Status:</b> {st}\n"
        f"{emo('gear','⚙️')} <b>Active Rules:</b> <code>{active_cnt} / {len(rules)}</code>\n"
        f"{emo('chart','📊')} <b>Total Replies Sent:</b> <code>{cfg['sent']}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Configured Rules:</b>\n{rules_block}\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Supports Photo, Video, GIF, File, Quote, Expandable Quote &amp; Premium Emojis.</b>"
    )

def build_cm_ar_add_trigger():
    return _q(
        f"{emo('new','✨')} <b>ADD AUTO REPLY RULE — STEP 1 / 2</b>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Send the incoming trigger word or phrase:</b>\n\n"
        f"{emo('star','⭐')} <b>Examples:</b>\n"
        f"• <code>demo</code> (matches when user asks for demo)\n"
        f"• <code>demo, price, plans</code> (multiple triggers separated by comma)\n"
        f"• <code>*</code> (replies to ANY incoming user message if no other rule matches)\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Type and send your trigger text now:</b>"
    )

def build_cm_ar_add_reply(trigger_text):
    return _q(
        f"{emo('new','✨')} <b>ADD AUTO REPLY RULE — STEP 2 / 2</b>\n{SEP}\n"
        f"{emo('check','✅')} <b>Trigger Saved:</b> <code>{html.escape(trigger_text)}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Now send the Auto Reply message in ANY format:</b>\n"
        f"• <b>Text message</b> (e.g. <code>yes we have all</code>)\n"
        f"• <b>Photo + Caption</b> (or Video / GIF / File + Caption)\n"
        f"• <b>Quote &amp; Small Expandable Quote</b> format fully supported\n"
        f"• <b>Premium / Custom Emojis, Bold, Italic, Spoiler, Links</b> all preserved\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send your auto reply message now:</b>"
    )

def build_cm_ar_rules(rules):
    if not rules:
        return _q(
            f"{emo('gear','⚙️')} <b>MANAGE AUTO REPLY RULES</b>\n{SEP}\n"
            f"<b>No rules added yet. Tap Add Reply Rule to create your first rule.</b>"
        )
    lines = []
    for idx, r in enumerate(rules, 1):
        trig = html.escape(r.get("trigger") or "")
        mt = r.get("msg_type", "text")
        rep = html.escape((r.get("text") or f"[{mt.title()}]")[:48])
        hits = int(r.get("hits", 0))
        st_tag = "PAUSED" if r.get("paused") else "ACTIVE"
        lines.append(f"<b>{idx}.</b> <code>{trig}</code> — <i>{rep}</i> [{mt.title()} | {st_tag} | {hits} sent]")
    return _q(
        f"{emo('gear','⚙️')} <b>MANAGE AUTO REPLY RULES ({len(rules)})</b>\n{SEP}\n"
        + "\n".join(lines)
        + f"\n{SEP}\n{emo('star','⭐')} <b>Tap any rule below to Pause, Edit, or Delete it:</b>"
    )

def build_cm_ar_rule_detail(rule, idx=1):
    trig = html.escape(rule.get("trigger") or "")
    mt = rule.get("msg_type", "text")
    txt = rule.get("text") or ""
    ents = rule.get("entities") or []
    ce_cnt = sum(1 for e in ents if e.get("type") == "custom_emoji")
    q_cnt = sum(1 for e in ents if e.get("type") in ("blockquote", "expandable_blockquote"))
    paused = bool(rule.get("paused", False))
    st = f"{emoS('red','🔴')} <b>PAUSED</b>" if paused else f"{emo('check','✅')} <b>ACTIVE</b>"
    mtype = f"{mt.title()} + Caption" if (mt != "text" and txt) else (f"{mt.title()} Only" if mt != "text" else "Text")
    snippet = html.escape(txt[:220]) + ("..." if len(txt) > 220 else "")
    return _q(
        f"{emo('gear','⚙️')} <b>RULE #{idx} DETAILS</b>\n{SEP}\n"
        f"{emo('active','⚡')} <b>Status:</b> {st}\n"
        f"{emo('star','⭐')} <b>Trigger:</b> <code>{trig}</code>\n"
        f"{emo('new','✨')} <b>Reply Format:</b> {mtype}\n"
        f"{emo('gem','💎')} <b>Premium Emojis:</b> <code>{ce_cnt}</code> · <b>Quotes:</b> <code>{q_cnt}</code>\n"
        f"{emo('chart','📊')} <b>Total Hits:</b> <code>{int(rule.get('hits', 0))}</code>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Reply Preview:</b>\n<i>{snippet or f'[{mt.title()} Media]'}</i>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Choose an action below:</b>"
    )

def build_cm_ar_edit_trigger(old_trigger):
    return _q(
        f"{emo('gear','⚙️')} <b>EDIT RULE TRIGGER</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Current Trigger:</b> <code>{html.escape(old_trigger or '')}</code>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send the new trigger word or comma-separated keywords now:</b>"
    )

def build_cm_ar_edit_reply(trigger_text):
    return _q(
        f"{emo('new','✨')} <b>EDIT RULE REPLY MESSAGE</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Trigger:</b> <code>{html.escape(trigger_text or '')}</code>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send the new Auto Reply in ANY format</b> "
        f"(Text, Photo, Video, GIF, File + Quote / Expandable Quote / Premium Emojis):"
    )

def build_cm_coming_soon(title):
    return _q(
        f"{emo('star','⭐')} <b>{html.escape(title.upper())}</b>\n{SEP}\n"
        f"{emo('new','✨')} <b>Coming Soon!</b>\n\n"
        f"{emo('gear','⚙️')} <b>We will update {html.escape(title)} soon with full automation controls.</b>"
    )

def build_cm_ms_scan_done(stats: dict):
    return _q(
        f"{emo('chart','📊')} <b>ACCOUNT ANALYSIS COMPLETE</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Account:</b> {html.escape(stats['me_name'])}\n"
        f"{emo('globe','🌐')} <b>Total Dialogs Scanned:</b> <code>{stats['total_dialogs']}</code>\n"
        f"{emo('check','✅')} <b>Real Private Users (Targets):</b> <code>{stats['users']}</code>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Automatically Excluded:</b>\n"
        f"• <b>Channels:</b> <code>{stats['channels']}</code>\n"
        f"• <b>Groups:</b> <code>{stats['groups']}</code>\n"
        f"• <b>Bots &amp; Deleted:</b> <code>{stats['bots'] + stats['deleted']}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Now send the message to deliver to all {stats['users']} real users:</b>\n"
        f"• <b>Text</b> or <b>Photo / Video / GIF / File + Caption</b>\n"
        f"• <b>Premium Emojis, Quote &amp; Expandable Quote</b> formatting fully supported\n"
        f"{emo('rocket','🚀')} <b>Send your message now:</b>"
    )

def build_cm_ms_confirm(state: dict):
    stats = state["stats"]
    mtype = state["msg_type"]
    txt = state.get("text") or ""
    ents = state.get("entities") or []
    ce_count = sum(1 for e in ents if str(getattr(e.type, "value", e.type)) == "custom_emoji")
    q_count = sum(1 for e in ents if str(getattr(e.type, "value", e.type)) in ("blockquote", "expandable_blockquote"))
    type_lbl = f"{mtype.title()} + Caption" if (mtype != "text" and txt) else (f"{mtype.title()} Only" if mtype != "text" else "Text Message")
    snippet = html.escape(txt[:160]) + ("..." if len(txt) > 160 else "")
    return _q(
        f"{emo('check','✅')} <b>CONFIRM ACCOUNT MESSAGE SEND</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Target Real Users:</b> <code>{stats['users']}</code>\n"
        f"{emo('check2','🔐')} <b>Scope:</b> Private Users Only (No Bots / Groups / Channels)\n"
        f"{emo('new','✨')} <b>Message Type:</b> {type_lbl}\n"
        f"{emo('gem','💎')} <b>Premium Emojis:</b> <code>{ce_count}</code> · <b>Quotes:</b> <code>{q_count}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Preview:</b>\n<i>{snippet or f'[{mtype.title()} Only]'}</i>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Tap Confirm &amp; Send to start delivery to all users:</b>"
    )

def build_cm_ms_progress(sent: int, failed: int, total: int):
    done = sent + failed
    pct = int((done / total) * 100) if total else 100
    return _q(
        f"{emo('rocket','🚀')} <b>SENDING MESSAGES TO ACCOUNT USERS...</b>\n{SEP}\n"
        f"{emo('chart','📊')} <b>Progress:</b> <code>{done} / {total}</code> (<code>{pct}%</code>)\n"
        f"{emo('check','✅')} <b>Sent:</b> <code>{sent}</code>\n"
        f"{emo('fire','⚠️')} <b>Failed / Blocked:</b> <code>{failed}</code>\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Running safely with anti-flood protection...</b>"
    )

def build_cm_ms_done(sent: int, failed: int, total: int, stopped: bool = False, note: str = None):
    title = "MESSAGE SEND STOPPED" if stopped else "MESSAGE SEND COMPLETE"
    extra = f"\n{emo('fire','⚠️')} <b>Note:</b> {html.escape(note)}" if note else ""
    return _q(
        f"{emo('check','✅')} <b>{title}</b>\n{SEP}\n"
        f"{emo('user','👤')} <b>Total Real Users:</b> <code>{total}</code>\n"
        f"{emo('check','✅')} <b>Delivered:</b> <code>{sent}</code>\n"
        f"{emo('fire','⚠️')} <b>Failed / Skipped:</b> <code>{failed}</code>"
        f"{extra}\n{SEP}\n"
        f"{emo('gem','💎')} <b>All done via your connected Telegram account.</b>"
    )

async def _scan_cm_account_users(cb: CallbackQuery, uid: int):
    await safe_edit(cb, _q(
        f"{emo('gear','⚙️')} <b>ANALYSING YOUR CONNECTED ACCOUNT...</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Scanning all chats &amp; filtering real private users...</b>"
    ))
    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            kb_account_required())
    try:
        me = await client.get_me()
        me_name = ((me.first_name or "") + (" " + me.last_name if me.last_name else "")).strip() or "Account"
        targets = []
        seen_ids = set()
        total_dialogs = 0
        channels = 0
        groups = 0
        bots = 0
        deleted = 0

        async for d in client.iter_dialogs():
            total_dialogs += 1
            ent = d.entity
            if isinstance(ent, TeleUser):
                if ent.is_self or int(ent.id) == 777000:
                    continue
                if getattr(ent, "deleted", False):
                    deleted += 1
                    continue
                if getattr(ent, "bot", False):
                    bots += 1
                    continue
                if int(ent.id) not in seen_ids:
                    seen_ids.add(int(ent.id))
                    targets.append((int(ent.id), int(getattr(ent, "access_hash", 0) or 0)))
            elif isinstance(ent, Channel):
                if getattr(ent, "broadcast", False):
                    channels += 1
                else:
                    groups += 1
            elif isinstance(ent, Chat):
                groups += 1

        stats = {
            "me_name": me_name,
            "total_dialogs": total_dialogs,
            "users": len(targets),
            "channels": channels,
            "groups": groups,
            "bots": bots,
            "deleted": deleted,
        }
        if not targets:
            return await safe_edit(cb, _err("No Real Users Found",
                f"<b>Scanned {total_dialogs} dialogs in your account, but found 0 real private users to message.</b>"),
                kb_cm_coming_soon())

        CM_STATE[uid] = {
            "step": "ms_msg",
            "stats": stats,
            "targets": targets,
        }
        await safe_edit(cb, build_cm_ms_scan_done(stats), kb_cm_cancel("chat_monitor"))
    except Exception as ex:
        await safe_edit(cb, _exc("Account Scan Error", ex), kb_cm_coming_soon())
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def _execute_cm_message_send(cb: CallbackQuery, uid: int, bot: Bot):
    state = CM_STATE.get(uid)
    if not state or state.get("step") != "ms_confirm":
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please open Message Send again to scan your account.</b>"),
            kb_chat_monitor(uid))

    targets = list(state.get("targets") or [])
    msg_type = state.get("msg_type", "text")
    text = state.get("text", "")
    entities = state.get("entities")
    photo_file_id = state.get("photo_file_id")
    file_name = state.get("file_name")
    tele_entities = convert_entities(entities)
    CM_STATE.pop(uid, None)
    CM_MS_STOP.discard(uid)

    total = len(targets)
    if total == 0:
        return await safe_edit(cb, _err("No Users", "<b>No target users available.</b>"), kb_chat_monitor(uid))

    photo_bytes = None
    if msg_type in ("photo", "video", "animation", "document") and photo_file_id:
        try:
            from io import BytesIO
            bio = BytesIO()
            await bot.download(file=photo_file_id, destination=bio)
            photo_bytes = bio.getvalue()
        except Exception as ex:
            return await safe_edit(cb, _exc("Failed to Download Media", ex), kb_chat_monitor(uid))

    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            kb_account_required())

    await safe_edit(cb, build_cm_ms_progress(0, 0, total), kb_cm_ms_stop())
    sent = 0
    failed = 0
    stopped = False
    stop_note = None
    peer_flood_streak = 0
    flags = {"force_caption_split": False, "strip_custom_emoji": False}
    last_edit = asyncio.get_event_loop().time()

    try:
        for idx, (target_uid, access_hash) in enumerate(targets, 1):
            if uid in CM_MS_STOP:
                stopped = True
                stop_note = "Stopped by user."
                break
            peer = InputPeerUser(target_uid, access_hash) if access_hash else target_uid
            ok_one = False
            for attempt in range(2):
                try:
                    await _send_telethon_payload(
                        client,
                        peer,
                        msg_type,
                        text,
                        tele_entities=tele_entities,
                        photo_bytes=photo_bytes,
                        file_name=file_name,
                        flags=flags,
                    )
                    ok_one = True
                    peer_flood_streak = 0
                    break
                except FloodWaitError as fw:
                    wait_s = min(int(fw.seconds) + 1, 60)
                    await asyncio.sleep(wait_s)
                except Exception as ex:
                    err_u = str(ex).upper()
                    if "PEER_FLOOD" in err_u:
                        peer_flood_streak += 1
                    break
            if ok_one:
                sent += 1
            else:
                failed += 1

            if peer_flood_streak >= 5:
                stopped = True
                stop_note = "Telegram PEER_FLOOD protection triggered — paused automatically to protect your account."
                break

            now = asyncio.get_event_loop().time()
            if (idx % 5 == 0 or now - last_edit >= 2.5) and idx < total:
                last_edit = now
                try:
                    await safe_edit(cb, build_cm_ms_progress(sent, failed, total), kb_cm_ms_stop())
                except Exception:
                    pass

            # Polite, randomised anti-spam pacing (was a fixed 0.45s -> spam flag)
            bump_counter(uid, "cold_dm", 1)
            if idx < total:
                await _human_pause(MIN_DM_DELAY, MIN_DM_DELAY * 2.0)

        remaining = total - (sent + failed)
        if remaining > 0:
            failed += remaining
        await safe_edit(
            cb,
            build_cm_ms_done(sent, failed, total, stopped=stopped, note=stop_note),
            kb_cm_coming_soon(),
        )
    except Exception as ex:
        await safe_edit(cb, _exc("Message Send Error", ex), kb_cm_coming_soon())
    finally:
        CM_MS_STOP.discard(uid)
        try:
            await client.disconnect()
        except Exception:
            pass

def _extract_cm_media_input(msg: Message):
    """Extract (msg_type, text, entities, file_id, file_name) from any supported message."""
    if msg.photo:
        return "photo", (msg.caption or ""), msg.caption_entities, msg.photo[-1].file_id, "photo.jpg"
    if msg.video:
        fn = getattr(msg.video, "file_name", None) or "video.mp4"
        return "video", (msg.caption or ""), msg.caption_entities, msg.video.file_id, fn
    if msg.animation:
        fn = getattr(msg.animation, "file_name", None) or "animation.mp4"
        return "animation", (msg.caption or ""), msg.caption_entities, msg.animation.file_id, fn
    if msg.document:
        fn = getattr(msg.document, "file_name", None) or "file.bin"
        return "document", (msg.caption or ""), msg.caption_entities, msg.document.file_id, fn
    if msg.text:
        return "text", msg.text, msg.entities, None, None
    return None, "", None, None, None

async def handle_cm_input(msg: Message, bot: Bot):
    uid = msg.from_user.id
    state = CM_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        CM_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())

    step = state.get("step")

    if step == "ar_trigger":
        trig = (msg.text or "").strip()
        if not trig:
            return await safe_answer(msg, _err("Invalid Trigger",
                "<b>Send a text keyword or phrase (for example:</b> <code>demo</code><b>).</b>"),
                reply_markup=kb_cm_cancel("cm:ar"))
        state["trigger"] = trig[:120]
        state["step"] = "ar_reply"
        return await safe_answer(msg, build_cm_ar_add_reply(state["trigger"]), reply_markup=kb_cm_cancel("cm:ar"))

    if step == "ar_reply":
        msg_type, text, entities, file_id, file_name = _extract_cm_media_input(msg)
        if not msg_type:
            return await safe_answer(msg, _err("Invalid Content",
                "<b>Send text, photo, video, GIF, or file with caption. Quote, Expandable Quote &amp; Premium Emojis are all supported.</b>"),
                reply_markup=kb_cm_cancel("cm:ar"))

        photo_path = None
        rule_id = f"r{int(datetime.now(timezone.utc).timestamp() * 1000) % 100000000}"
        if msg_type != "text" and file_id:
            os.makedirs(CM_MEDIA_DIR, exist_ok=True)
            ext = os.path.splitext(file_name or "")[1] or (".jpg" if msg_type == "photo" else ".mp4")
            ext = re.sub(r"[^A-Za-z0-9.]", "", ext)[:10] or ".bin"
            photo_path = os.path.join(CM_MEDIA_DIR, f"{uid}_{rule_id}{ext}")
            try:
                await bot.download(file=file_id, destination=photo_path)
            except Exception as ex:
                return await safe_answer(msg, _exc("Failed to Save Media", ex), reply_markup=kb_cm_cancel("cm:ar"))

        cfg = get_auto_reply_cfg(uid)
        cfg["rules"].append({
            "id": rule_id,
            "trigger": state["trigger"],
            "msg_type": msg_type,
            "text": text,
            "entities": serialize_entities(entities),
            "photo_path": photo_path,
            "file_name": file_name,
            "hits": 0,
            "paused": False,
        })
        save_auto_reply_cfg(uid, cfg)
        CM_STATE.pop(uid, None)

        if cfg.get("enabled") and not is_auto_reply_running(uid):
            await start_auto_reply(uid)

        return await safe_answer(msg, build_cm_ar_panel(uid), reply_markup=kb_cm_ar(uid))

    if step == "ar_edit_trig":
        rid = str(state.get("rid") or "")
        trig = (msg.text or "").strip()
        if not trig:
            return await safe_answer(msg, _err("Invalid Trigger",
                "<b>Send a non-empty trigger keyword or phrase.</b>"),
                reply_markup=kb_cm_cancel(f"cm:ar_rule:{rid}"))
        cfg = get_auto_reply_cfg(uid)
        target_rule, target_idx = None, 1
        for i, r in enumerate(cfg["rules"], 1):
            if str(r.get("id")) == rid:
                r["trigger"] = trig[:120]
                target_rule, target_idx = r, i
                break
        CM_STATE.pop(uid, None)
        if not target_rule:
            return await safe_answer(msg, build_cm_ar_rules(cfg["rules"]), reply_markup=kb_cm_ar_rules(cfg["rules"]))
        save_auto_reply_cfg(uid, cfg)
        return await safe_answer(msg, build_cm_ar_rule_detail(target_rule, target_idx), reply_markup=kb_cm_ar_rule_detail(target_rule))

    if step == "ar_edit_rep":
        rid = str(state.get("rid") or "")
        msg_type, text, entities, file_id, file_name = _extract_cm_media_input(msg)
        if not msg_type:
            return await safe_answer(msg, _err("Invalid Content",
                "<b>Send text, photo, video, GIF, or file with caption (Quote &amp; Premium Emojis supported).</b>"),
                reply_markup=kb_cm_cancel(f"cm:ar_rule:{rid}"))
        cfg = get_auto_reply_cfg(uid)
        target_rule, target_idx = None, 1
        for i, r in enumerate(cfg["rules"], 1):
            if str(r.get("id")) == rid:
                target_rule, target_idx = r, i
                break
        if not target_rule:
            CM_STATE.pop(uid, None)
            return await safe_answer(msg, build_cm_ar_rules(cfg["rules"]), reply_markup=kb_cm_ar_rules(cfg["rules"]))

        old_path = target_rule.get("photo_path")
        new_path = None
        if msg_type != "text" and file_id:
            os.makedirs(CM_MEDIA_DIR, exist_ok=True)
            ext = os.path.splitext(file_name or "")[1] or (".jpg" if msg_type == "photo" else ".mp4")
            ext = re.sub(r"[^A-Za-z0-9.]", "", ext)[:10] or ".bin"
            ts_tag = int(datetime.now(timezone.utc).timestamp() * 1000) % 100000
            new_path = os.path.join(CM_MEDIA_DIR, f"{uid}_{rid}_{ts_tag}{ext}")
            try:
                await bot.download(file=file_id, destination=new_path)
            except Exception as ex:
                return await safe_answer(msg, _exc("Failed to Save Media", ex), reply_markup=kb_cm_cancel(f"cm:ar_rule:{rid}"))

        if old_path and old_path != new_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass
        target_rule["msg_type"] = msg_type
        target_rule["text"] = text
        target_rule["entities"] = serialize_entities(entities)
        target_rule["photo_path"] = new_path
        target_rule["file_name"] = file_name
        save_auto_reply_cfg(uid, cfg)
        CM_STATE.pop(uid, None)
        return await safe_answer(msg, build_cm_ar_rule_detail(target_rule, target_idx), reply_markup=kb_cm_ar_rule_detail(target_rule))

    if step == "ms_msg":
        msg_type, text, entities, file_id, file_name = _extract_cm_media_input(msg)
        if not msg_type:
            return await safe_answer(msg, _err("Invalid Content",
                "<b>Send a text message or photo / video / GIF / file + caption (Quote &amp; Premium Emojis supported).</b>"),
                reply_markup=kb_cm_cancel("chat_monitor"))

        state["msg_type"] = msg_type
        state["text"] = text
        state["entities"] = entities
        state["photo_file_id"] = file_id
        state["file_name"] = file_name
        state["step"] = "ms_confirm"
        return await safe_answer(msg, build_cm_ms_confirm(state), reply_markup=kb_cm_ms_confirm())

@dp.callback_query(F.data.startswith("cm:"))
async def cb_chat_monitor(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    if not has_pro_access(uid):
        await cb.answer()
        return await run_verification(cb)

    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"

    if action == "ms_stop":
        CM_MS_STOP.add(uid)
        return await cb.answer("Stopping Message Send...", show_alert=False)

    if not has_account(uid):
        await cb.answer()
        reset_flows(uid)
        return await safe_edit(cb, build_account_required(), kb_account_required())

    if action == "ar":
        await cb.answer()
        CM_STATE.pop(uid, None)
        return await safe_edit(cb, build_cm_ar_panel(uid), kb_cm_ar(uid))

    if action == "ar_start":
        await cb.answer("Starting Auto Reply...")
        ok, reason = await start_auto_reply(uid)
        if not ok:
            return await safe_edit(cb, _err("Could Not Start Auto Reply", f"<b>{html.escape(reason)}</b>"), kb_cm_ar(uid))
        return await safe_edit(cb, build_cm_ar_panel(uid), kb_cm_ar(uid))

    if action == "ar_stop":
        await cb.answer("Auto Reply stopped.")
        await stop_auto_reply(uid, disable_flag=True)
        return await safe_edit(cb, build_cm_ar_panel(uid), kb_cm_ar(uid))

    if action == "ar_add":
        await cb.answer()
        CM_STATE[uid] = {"step": "ar_trigger"}
        return await safe_edit(cb, build_cm_ar_add_trigger(), kb_cm_cancel("cm:ar"))

    if action == "ar_rules":
        await cb.answer()
        CM_STATE.pop(uid, None)
        cfg = get_auto_reply_cfg(uid)
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_rule" and len(parts) > 2:
        rid = parts[2]
        CM_STATE.pop(uid, None)
        cfg = get_auto_reply_cfg(uid)
        for i, r in enumerate(cfg["rules"], 1):
            if str(r.get("id")) == rid:
                await cb.answer()
                return await safe_edit(cb, build_cm_ar_rule_detail(r, i), kb_cm_ar_rule_detail(r))
        await cb.answer("Rule not found.", show_alert=True)
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_pause" and len(parts) > 2:
        rid = parts[2]
        cfg = get_auto_reply_cfg(uid)
        for i, r in enumerate(cfg["rules"], 1):
            if str(r.get("id")) == rid:
                r["paused"] = not bool(r.get("paused", False))
                save_auto_reply_cfg(uid, cfg)
                await cb.answer("Rule paused." if r["paused"] else "Rule resumed.")
                return await safe_edit(cb, build_cm_ar_rule_detail(r, i), kb_cm_ar_rule_detail(r))
        await cb.answer("Rule not found.", show_alert=True)
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_edit_trig" and len(parts) > 2:
        rid = parts[2]
        cfg = get_auto_reply_cfg(uid)
        for r in cfg["rules"]:
            if str(r.get("id")) == rid:
                await cb.answer()
                CM_STATE[uid] = {"step": "ar_edit_trig", "rid": rid}
                return await safe_edit(cb, build_cm_ar_edit_trigger(r.get("trigger")), kb_cm_cancel(f"cm:ar_rule:{rid}"))
        await cb.answer("Rule not found.", show_alert=True)
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_edit_rep" and len(parts) > 2:
        rid = parts[2]
        cfg = get_auto_reply_cfg(uid)
        for r in cfg["rules"]:
            if str(r.get("id")) == rid:
                await cb.answer()
                CM_STATE[uid] = {"step": "ar_edit_rep", "rid": rid}
                return await safe_edit(cb, build_cm_ar_edit_reply(r.get("trigger")), kb_cm_cancel(f"cm:ar_rule:{rid}"))
        await cb.answer("Rule not found.", show_alert=True)
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_del" and len(parts) > 2:
        rid = parts[2]
        cfg = get_auto_reply_cfg(uid)
        new_rules = []
        removed = None
        for r in cfg["rules"]:
            if str(r.get("id")) == rid:
                removed = r
            else:
                new_rules.append(r)
        cfg["rules"] = new_rules
        if removed and removed.get("photo_path") and os.path.exists(removed["photo_path"]):
            try:
                os.remove(removed["photo_path"])
            except Exception:
                pass
        if not new_rules and cfg.get("enabled"):
            cfg["enabled"] = False
            await stop_auto_reply(uid, disable_flag=False)
        save_auto_reply_cfg(uid, cfg)
        await cb.answer("Rule deleted.")
        return await safe_edit(cb, build_cm_ar_rules(cfg["rules"]), kb_cm_ar_rules(cfg["rules"]))

    if action == "ar_reset":
        cfg = get_auto_reply_cfg(uid)
        cfg["sent"] = 0
        for r in cfg["rules"]:
            r["hits"] = 0
        save_auto_reply_cfg(uid, cfg)
        await cb.answer("Auto Reply stats reset.")
        return await safe_edit(cb, build_cm_ar_panel(uid), kb_cm_ar(uid))

    if action == "ads":
        await cb.answer()
        return await safe_edit(cb, build_cm_coming_soon("Set Ads"), kb_cm_coming_soon())

    if action == "sched":
        await cb.answer()
        return await safe_edit(cb, build_cm_coming_soon("Scheduled Posts"), kb_cm_coming_soon())

    if action == "msgsend":
        await cb.answer()
        CM_STATE.pop(uid, None)
        return await _scan_cm_account_users(cb, uid)

    if action == "ms_edit":
        await cb.answer()
        st = CM_STATE.get(uid)
        if not st or not st.get("targets"):
            return await _scan_cm_account_users(cb, uid)
        st["step"] = "ms_msg"
        return await safe_edit(cb, build_cm_ms_scan_done(st["stats"]), kb_cm_cancel("chat_monitor"))

    if action == "ms_go":
        await cb.answer("Starting delivery...")
        return await _execute_cm_message_send(cb, uid, bot)

    await cb.answer()
    return await safe_edit(cb, build_chat_monitor(uid), kb_chat_monitor(uid))


# ── MASTER CONTROL (CONTENT FORWARD — HIDE USERNAME & CHANNEL NAME, PRESERVE PREMIUM EMOJIS & QUOTES) ──
_MC_LINK_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/[^\s<>\"'\)\]]+", re.IGNORECASE)
_MC_MENTION_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_]{3,32}\b")
_MC_DANGLING_LABEL_RE = re.compile(
    r"(?:join|channel|backup|credit|source|by|via|from|link|links|visit|follow|subscribe|more|owner|admin|contact)?[\s:\-|•👉➡️🔗📢]*",
    re.IGNORECASE,
)

def _strip_channel_identifiers_with_entities(
    text: str,
    entities=None,
    src_username: str = None,
    src_title: str = None,
    strip_mentions: bool = True,
) -> tuple[str, list | None, bool]:
    """UTF-16 aware cleaner: removes @usernames, t.me links, source channel title, and hidden t.me hyperlinks
    while PRESERVING Premium Emojis, Quotes (normal & expandable), Bold, Italic, Spoilers, Code, etc. at exact UTF-16 offsets!
    Returns (clean_text, clean_entities, was_modified).
    """
    orig = text or ""
    if not strip_mentions:
        return orig, _clone_entities(entities), False

    n = len(orig)
    keep = [True] * n

    def _mark_remove(pattern: str, flags: int = 0):
        for m in re.finditer(pattern, orig, flags):
            for i in range(m.start(), m.end()):
                keep[i] = False

    if orig:
        for m in _MC_LINK_RE.finditer(orig):
            for i in range(m.start(), m.end()):
                keep[i] = False
        for m in _MC_MENTION_RE.finditer(orig):
            for i in range(m.start(), m.end()):
                keep[i] = False
        if src_username:
            _mark_remove(r"@?" + re.escape(src_username.lstrip("@")), re.IGNORECASE)
        if src_title and len(src_title.strip()) >= 3:
            _mark_remove(re.escape(src_title.strip()), re.IGNORECASE)

    # Identify hidden t.me / telegram.me hyperlink entities to strip
    drop_ent_idxs = set()
    if entities:
        for idx, e in enumerate(entities):
            url = getattr(e, "url", None) or ""
            if url and re.search(r"(?:t\.me|telegram\.me|telegram\.dog)", url, re.IGNORECASE):
                drop_ent_idxs.add(idx)

    # Check if anything actually needs modification
    any_char_removed = any(not k for k in keep)
    if not any_char_removed and not drop_ent_idxs:
        return orig, _clone_entities(entities), False

    # Tidy lines where identifiers were stripped (drop dangling "Join:" / empty promo lines & duplicate spaces)
    if any_char_removed:
        pos = 0
        while pos < n:
            nl = orig.find("\n", pos)
            line_end = n if nl == -1 else nl
            line_has_removal = any(not keep[i] for i in range(pos, line_end))
            if line_has_removal:
                rem_chars = "".join(orig[i] for i in range(pos, line_end) if keep[i]).strip()
                if not rem_chars or _MC_DANGLING_LABEL_RE.fullmatch(rem_chars):
                    for i in range(pos, line_end):
                        keep[i] = False
                    if nl != -1:
                        keep[nl] = False
                else:
                    # Collapse multiple spaces caused by removing an inline mention/link
                    prev_space = False
                    for i in range(pos, line_end):
                        if not keep[i]:
                            continue
                        if orig[i] in (" ", "\t"):
                            if prev_space:
                                keep[i] = False
                            prev_space = True
                        else:
                            prev_space = False
                    # Trim leading/trailing spaces on this modified line
                    for i in range(pos, line_end):
                        if not keep[i]:
                            continue
                        if orig[i] in (" ", "\t"):
                            keep[i] = False
                        else:
                            break
                    for i in range(line_end - 1, pos - 1, -1):
                        if not keep[i]:
                            continue
                        if orig[i] in (" ", "\t"):
                            keep[i] = False
                        else:
                            break
            pos = n if nl == -1 else (nl + 1)

        # Trim leading/trailing whitespace across the whole message
        for i in range(n):
            if not keep[i]:
                continue
            if orig[i].isspace():
                keep[i] = False
            else:
                break
        for i in range(n - 1, -1, -1):
            if not keep[i]:
                continue
            if orig[i].isspace():
                keep[i] = False
            else:
                break

        # Collapse 3+ consecutive kept newlines into 2
        nl_run = 0
        for i in range(n):
            if not keep[i]:
                continue
            if orig[i] == "\n":
                nl_run += 1
                if nl_run > 2:
                    keep[i] = False
            else:
                nl_run = 0

    # Rebuild cleaned text and exact old_utf16 -> new_utf16 offset mapping
    u_map = _py_to_utf16_map(orig)
    total_u = u_map[-1]
    old_to_new_u = [0] * (total_u + 1)
    new_chars = []
    cur_new_u = 0
    for idx, ch in enumerate(orig):
        u_start = u_map[idx]
        u_end = u_map[idx + 1]
        old_to_new_u[u_start] = cur_new_u
        if keep[idx]:
            new_chars.append(ch)
            cur_new_u += (u_end - u_start)
        if u_end - u_start == 2:
            old_to_new_u[u_start + 1] = cur_new_u
    old_to_new_u[total_u] = cur_new_u
    cleaned = "".join(new_chars)

    new_ents = []
    if entities and cleaned:
        for idx, e in enumerate(entities):
            if idx in drop_ent_idxs:
                continue
            es = max(0, min(int(getattr(e, "offset", 0)), total_u))
            ee = max(es, min(es + int(getattr(e, "length", 0)), total_u))
            ns = old_to_new_u[es]
            ne = old_to_new_u[ee]
            if ne <= ns:
                continue
            # Never emit a partially sliced custom emoji
            if isinstance(e, MessageEntityCustomEmoji) and (ne - ns) != int(e.length):
                continue
            ce = _clone_entity(e, ns, ne - ns)
            if ce is not None:
                new_ents.append(ce)

    return cleaned, (new_ents if new_ents else None), True

def _strip_channel_identifiers(
    text: str,
    entities=None,
    src_username: str = None,
    src_title: str = None,
    strip_mentions: bool = True,
) -> tuple[str, bool]:
    cleaned, _, mod = _strip_channel_identifiers_with_entities(
        text, entities=entities, src_username=src_username, src_title=src_title, strip_mentions=strip_mentions
    )
    return cleaned, mod

def kb_master_control():
    return _kb(
        [ibtn("Content Forward", callback_data="mc:forward", style="primary", icon=ACC["rocket"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", style="primary", icon=ACC["back"])]
    )

def kb_mc_cancel():
    return _kb([ibtn("Cancel", callback_data="master_control", style="danger", icon=ACC["stop"])])

def kb_mc_fwd_confirm(strip_mentions: bool):
    lbl = "Clean Captions & Mentions: ON" if strip_mentions else "Clean Captions & Mentions: OFF"
    return _kb(
        [ibtn(lbl, callback_data="mc:fwd_toggle_strip",
              style="success" if strip_mentions else "primary",
              icon=ACC["check2"])],
        [ibtn("Start Content Forward", callback_data="mc:fwd_go", style="success", icon=ACC["rocket"])],
        [ibtn("Cancel", callback_data="master_control", style="danger", icon=ACC["stop"])]
    )

def kb_mc_fwd_stop():
    return _kb([ibtn("Stop Content Forward", callback_data="mc:fwd_stop", style="danger", icon=ACC["stop"])])

def build_master_control(uid):
    return _q(
        f"{emo('gem','💎')} <b>MASTER CONTROL</b>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Account Status:</b> Connected &amp; Ready\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Content Forward:</b>\n"
        f"• Copy ALL files, photos, videos, albums &amp; posts from any unrestricted channel\n"
        f"• Source channel needs <b>NO admin rights</b> (only valid link + no restrictions)\n"
        f"• Target main channel requires <b>Admin / Post</b> rights\n"
        f"• <b>100% Anonymous Copy</b> — Hides sender username &amp; channel name completely\n{SEP}\n"
        f"{emo('star','⭐')} <b>Select a tool below:</b>"
    )

def build_mc_fwd_src_prompt():
    return _q(
        f"{emo('rocket','🚀')} <b>CONTENT FORWARD — STEP 1 / 2</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Send the SOURCE channel link (where content will be copied FROM):</b>\n\n"
        f"{emo('check','✅')} <b>Accepted formats:</b>\n"
        f"• <code>@sourcechannel</code>\n"
        f"• <code>https://t.me/sourcechannel</code>\n"
        f"• <code>https://t.me/+invitehash</code> (joined private channel)\n"
        f"• <code>-1001234567890</code> or <code>https://t.me/c/1234567890</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>No admin rights needed on the source channel.</b>\n"
        f"{emo('fire','⚠️')} <b>Forward / Content Restrictions must be OFF on the source channel.</b>"
    )

def build_mc_fwd_dst_prompt(src: dict):
    return _q(
        f"{emo('check','✅')} <b>SOURCE CHANNEL VERIFIED — STEP 2 / 2</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Source:</b> {html.escape(src['title'])}\n"
        f"{emo('chart','📊')} <b>Total Posts Found:</b> <code>{src['total_posts']}</code>\n"
        f"{emo('check2','🔐')} <b>Forward Restrictions:</b> OFF (Allowed)\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Now send your TARGET (MAIN) channel link:</b>\n"
        f"• Your connected account must be <b>Creator or Admin with Post Messages</b> permission in the target channel."
    )

def build_mc_fwd_confirm(state: dict):
    src = state["src"]
    dst = state["dst"]
    strip_on = bool(state.get("strip_mentions", True))
    clean_lbl = "ON (Strips @username, t.me links &amp; source name)" if strip_on else "OFF (Only hides Forwarded-From header)"
    return _q(
        f"{emo('check','✅')} <b>READY TO START CONTENT FORWARD</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Source Channel:</b> {html.escape(src['title'])}\n"
        f"{emo('chart','📊')} <b>Total Posts:</b> <code>{src['total_posts']}</code>\n"
        f"{emo('rocket','🚀')} <b>Target Main Channel:</b> {html.escape(dst['title'])}\n"
        f"{emo('check','✅')} <b>Target Admin Rights:</b> Verified (Can Post)\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Hide Forwarded Author / Channel:</b> ALWAYS ON\n"
        f"{emo('star','⭐')} <b>Clean Captions &amp; Mentions:</b> {clean_lbl}\n{SEP}\n"
        f"{emo('gem','💎')} <b>Tap Start Content Forward below to begin copying all posts cleanly:</b>"
    )

def build_mc_fwd_progress(src_title: str, dst_title: str, copied: int, skipped: int, failed: int, total: int):
    done = copied + skipped + failed
    pct = min(100, int((done / total) * 100)) if total else 0
    return _q(
        f"{emo('rocket','🚀')} <b>CONTENT FORWARD IN PROGRESS...</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>From:</b> {html.escape(src_title)}\n"
        f"{emo('star','⭐')} <b>To:</b> {html.escape(dst_title)}\n{SEP}\n"
        f"{emo('chart','📊')} <b>Progress:</b> <code>{done} / {total}</code> (<code>{pct}%</code>)\n"
        f"{emo('check','✅')} <b>Copied (Hidden Author):</b> <code>{copied}</code>\n"
        f"{emo('gear','⚙️')} <b>Skipped (Service/Empty):</b> <code>{skipped}</code>\n"
        f"{emo('fire','⚠️')} <b>Failed:</b> <code>{failed}</code>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Username &amp; source channel name are hidden on every post.</b>"
    )

def build_mc_fwd_done(src_title: str, dst_title: str, copied: int, skipped: int, failed: int, stopped: bool = False):
    title = "CONTENT FORWARD STOPPED" if stopped else "CONTENT FORWARD COMPLETE"
    return _q(
        f"{emo('check','✅')} <b>{title}</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>From:</b> {html.escape(src_title)}\n"
        f"{emo('star','⭐')} <b>To:</b> {html.escape(dst_title)}\n{SEP}\n"
        f"{emo('check','✅')} <b>Total Copied:</b> <code>{copied}</code>\n"
        f"{emo('gear','⚙️')} <b>Skipped (Service/Empty):</b> <code>{skipped}</code>\n"
        f"{emo('fire','⚠️')} <b>Failed:</b> <code>{failed}</code>\n"
        f"{emo('check2','🔐')} <b>Privacy:</b> Sender Username &amp; Channel Name Hidden\n{SEP}\n"
        f"{emo('gem','💎')} <b>All content has been uploaded cleanly to your main channel.</b>"
    )

async def _mc_resolve_entity(client, raw_text: str):
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty channel link.")

    if re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)", text):
        h = text.rstrip("/").split("/")[-1].lstrip("+")
        try:
            r = await client(CheckChatInviteRequest(hash=h))
        except Exception as e:
            raise ValueError(f"Could not check invite link: {str(e)[:120]}")
        if isinstance(r, ChatInviteAlready):
            entity = r.chat
        elif isinstance(r, ChatInvitePeek):
            entity = r.chat
        else:
            raise ValueError("Your account has not joined this private invite channel yet. Join it first, then send the link again.")
    else:
        if re.match(r"^-100\d+$", text):
            ei = PeerChannel(int(text[4:]))
        elif re.match(r"^(?:https?://)?t\.me/c/(\d+)", text):
            ei = PeerChannel(int(re.match(r"^(?:https?://)?t\.me/c/(\d+)", text).group(1)))
        elif re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{3,})", text):
            ei = "@" + re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{3,})", text).group(1)
        elif text.startswith("@"):
            ei = text
        elif re.match(r"^-?\d+$", text):
            ei = PeerChannel(int(text[4:]) if text.startswith("-100") else int(text))
        else:
            ei = "@" + text
        try:
            entity = await client.get_entity(ei)
        except Exception as e:
            raise ValueError(f"Could not resolve channel link. Check the link or open it in Telegram first. ({str(e)[:90]})")

    if not isinstance(entity, (Channel, Chat)):
        raise ValueError("That link does not belong to a channel or group.")
    return entity

async def _mc_check_source(client, raw_text: str) -> dict:
    entity = await _mc_resolve_entity(client, raw_text)
    restricted = bool(getattr(entity, "noforwards", False))

    if isinstance(entity, Channel):
        try:
            fc = (await client(GetFullChannelRequest(channel=entity))).full_chat
            if getattr(fc, "noforwards", False):
                restricted = True
        except Exception:
            pass

    total_posts = 0
    try:
        sample = await client.get_messages(entity, limit=5)
        total_posts = int(getattr(sample, "total", len(sample)) or 0)
        for m in sample:
            if getattr(m, "noforwards", False):
                restricted = True
                break
    except Exception as ex:
        raise ValueError(f"Could not read messages from this channel: {str(ex)[:110]}")

    if restricted:
        raise ValueError(
            "FORWARD RESTRICTIONS ARE ON! This channel has Content Protection (No Forwards) enabled, "
            "so its content cannot be forwarded. Please send a channel link without forward restrictions."
        )

    if total_posts <= 0:
        raise ValueError("This source channel has 0 posts to copy.")

    un = getattr(entity, "username", None)
    return {
        "id": int(entity.id),
        "is_channel": isinstance(entity, Channel),
        "title": getattr(entity, "title", None) or "Source Channel",
        "username": un,
        "link": f"https://t.me/{un}" if un else f"https://t.me/c/{entity.id}",
        "total_posts": total_posts,
        "raw": raw_text.strip(),
    }

async def _mc_check_target(client, raw_text: str, src_id: int) -> dict:
    entity = await _mc_resolve_entity(client, raw_text)
    if int(entity.id) == int(src_id):
        raise ValueError("Target channel cannot be the same as the source channel.")

    can_post = False
    is_admin = False
    me = await client.get_me()
    if isinstance(entity, Channel):
        try:
            part = await client(GetParticipantRequest(channel=entity, participant=me))
            p = part.participant
            if isinstance(p, ChannelParticipantCreator):
                is_admin = True
                can_post = True
            elif isinstance(p, ChannelParticipantAdmin):
                is_admin = True
                rights = getattr(p, "admin_rights", None)
                if getattr(entity, "broadcast", False):
                    can_post = bool(getattr(rights, "post_messages", False))
                else:
                    can_post = True
        except Exception:
            try:
                perms = await client.get_permissions(entity)
                is_admin = bool(getattr(perms, "is_admin", False) or getattr(perms, "is_creator", False))
                can_post = bool(getattr(perms, "is_creator", False) or getattr(perms, "post_messages", False) or getattr(perms, "send_messages", False))
            except Exception:
                pass
    else:
        try:
            perms = await client.get_permissions(entity)
            is_admin = bool(getattr(perms, "is_admin", False) or getattr(perms, "is_creator", False))
            can_post = is_admin
        except Exception:
            pass

    if not is_admin or not can_post:
        raise ValueError(
            "Admin + Post Messages permission is required in the target main channel. "
            "Make your connected account an Admin with 'Post Messages' right and try again."
        )

    un = getattr(entity, "username", None)
    return {
        "id": int(entity.id),
        "is_channel": isinstance(entity, Channel),
        "title": getattr(entity, "title", None) or "Target Channel",
        "username": un,
        "link": f"https://t.me/{un}" if un else f"https://t.me/c/{entity.id}",
        "raw": raw_text.strip(),
    }

async def _mc_send_group_clean(client, src_entity, dst_entity, msgs: list, src_username, src_title, strip_mentions: bool) -> int:
    """Copy a single message or grouped album to dst_entity with sender username & channel name completely hidden,
    while PRESERVING Premium Emojis, Quotes (normal & expandable), Bold, Italic, Spoilers, and ALL media types.
    Returns number of posts copied.
    """
    if not msgs:
        return 0

    async def _send_file_with_fallback(media_obj, caption_val, ents_val):
        try:
            await client.send_file(dst_entity, media_obj, caption=caption_val or None, formatting_entities=ents_val)
        except FloodWaitError:
            raise
        except Exception as ex:
            if "PREMIUM_ACCOUNT_REQUIRED" in str(ex).upper() and ents_val:
                stripped = _clone_entities(ents_val, strip_custom_emoji=True)
                await client.send_file(dst_entity, media_obj, caption=caption_val or None, formatting_entities=stripped)
            else:
                raise

    async def _send_text_with_fallback(text_val, ents_val):
        try:
            await client.send_message(dst_entity, text_val, formatting_entities=ents_val)
        except FloodWaitError:
            raise
        except Exception as ex:
            if "PREMIUM_ACCOUNT_REQUIRED" in str(ex).upper() and ents_val:
                stripped = _clone_entities(ents_val, strip_custom_emoji=True)
                await client.send_message(dst_entity, text_val, formatting_entities=stripped)
            else:
                raise

    # Album (multiple media messages sharing grouped_id)
    if len(msgs) > 1:
        cleaned_caps = []
        cleaned_ents = []
        any_modified = False
        for m in msgs:
            raw_t = getattr(m, "raw_text", None) or getattr(m, "message", None) or ""
            ct, ce, mod = _strip_channel_identifiers_with_entities(
                raw_t, getattr(m, "entities", None), src_username, src_title, strip_mentions
            )
            cleaned_caps.append(ct)
            cleaned_ents.append(ce)
            if mod:
                any_modified = True

        if any_modified:
            media_items = []
            caps_for_media = []
            ents_for_media = []
            for m, c, ce in zip(msgs, cleaned_caps, cleaned_ents):
                if getattr(m, "media", None) is not None:
                    media_items.append(m.media)
                    caps_for_media.append(c)
                    ents_for_media.append(ce)
            if media_items:
                non_empty_idxs = [i for i, c in enumerate(caps_for_media) if c]
                try:
                    # Standard single-caption album: preserve exact Premium Emojis & Quotes!
                    if len(non_empty_idxs) == 1 and non_empty_idxs[0] == 0:
                        await _send_file_with_fallback(media_items, caps_for_media[0], ents_for_media[0])
                        return len(media_items)
                    await client.send_file(dst_entity, media_items, caption=caps_for_media)
                    return len(media_items)
                except FloodWaitError:
                    raise
                except Exception:
                    try:
                        await client.send_file(dst_entity, media_items, caption=caps_for_media)
                        return len(media_items)
                    except FloodWaitError:
                        raise
                    except Exception:
                        pass
        # Fast server-side anonymous album copy (zero Forwarded-From header, preserves 100% Premium Emojis & Quotes!)
        await client.forward_messages(dst_entity, [m.id for m in msgs], from_peer=src_entity, drop_author=True)
        return len(msgs)

    # Single message
    m = msgs[0]
    raw_t = getattr(m, "raw_text", None) or getattr(m, "message", None) or ""
    clean_t, clean_ents, modified = _strip_channel_identifiers_with_entities(
        raw_t, getattr(m, "entities", None), src_username, src_title, strip_mentions
    )
    has_media = getattr(m, "media", None) is not None

    if modified:
        if has_media:
            try:
                await _send_file_with_fallback(m.media, clean_t, clean_ents)
                return 1
            except FloodWaitError:
                raise
            except Exception:
                # Special media (e.g. MessageMediaWebPage): send clean formatted text if available
                if clean_t:
                    await _send_text_with_fallback(clean_t, clean_ents)
                    return 1
                await client.forward_messages(dst_entity, m.id, from_peer=src_entity, drop_author=True)
                return 1
        else:
            if not clean_t:
                return 0
            await _send_text_with_fallback(clean_t, clean_ents)
            return 1

    # No channel/username string inside caption -> exact server-side clone with drop_author=True (100% Premium Emojis, Quotes & all media!)
    await client.forward_messages(dst_entity, m.id, from_peer=src_entity, drop_author=True)
    return 1

async def _execute_mc_content_forward(cb: CallbackQuery, uid: int):
    state = MC_STATE.get(uid)
    if not state or state.get("step") != "confirm":
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please start Content Forward again from Master Control.</b>"),
            kb_master_control())

    src = state["src"]
    dst = state["dst"]
    strip_mentions = bool(state.get("strip_mentions", True))
    MC_STATE.pop(uid, None)
    MC_FWD_STOP.discard(uid)

    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            kb_account_required())

    await safe_edit(
        cb,
        build_mc_fwd_progress(src["title"], dst["title"], 0, 0, 0, src["total_posts"]),
        kb_mc_fwd_stop(),
    )

    copied = 0
    skipped = 0
    failed = 0
    stopped = False
    last_edit = asyncio.get_event_loop().time()

    try:
        src_entity = await client.get_entity(PeerChannel(src["id"]) if src["is_channel"] else src["id"])
        dst_entity = await client.get_entity(PeerChannel(dst["id"]) if dst["is_channel"] else dst["id"])

        async def _flush_batch(batch):
            nonlocal copied, skipped, failed, last_edit
            if not batch:
                return
            for attempt in range(3):
                try:
                    n_ok = await _mc_send_group_clean(
                        client,
                        src_entity,
                        dst_entity,
                        batch,
                        src.get("username"),
                        src.get("title"),
                        strip_mentions,
                    )
                    if n_ok > 0:
                        copied += n_ok
                    else:
                        skipped += len(batch)
                    break
                except FloodWaitError as fw:
                    await asyncio.sleep(min(int(fw.seconds) + 1, 90))
                except Exception as ex:
                    err_u = str(ex).upper()
                    if "CHAT_FORWARDS_RESTRICTED" in err_u:
                        raise ValueError("Source channel enabled Forward Restrictions mid-copy.")
                    if attempt == 2:
                        failed += len(batch)
                    else:
                        await asyncio.sleep(1.0)

            now = asyncio.get_event_loop().time()
            if now - last_edit >= 3.0:
                last_edit = now
                try:
                    await safe_edit(
                        cb,
                        build_mc_fwd_progress(src["title"], dst["title"], copied, skipped, failed, src["total_posts"]),
                        kb_mc_fwd_stop(),
                    )
                except Exception:
                    pass
            await asyncio.sleep(0.55)

        cur_gid = None
        cur_batch = []

        async for m in client.iter_messages(src_entity, reverse=True):
            if uid in MC_FWD_STOP:
                stopped = True
                break
            if MessageService and isinstance(m, MessageService):
                skipped += 1
                continue
            if getattr(m, "action", None) is not None:
                skipped += 1
                continue
            if not getattr(m, "media", None) and not (getattr(m, "raw_text", None) or getattr(m, "message", None)):
                skipped += 1
                continue

            gid = getattr(m, "grouped_id", None)
            if gid is not None:
                if cur_gid == gid:
                    cur_batch.append(m)
                else:
                    if cur_batch:
                        await _flush_batch(cur_batch)
                    cur_gid = gid
                    cur_batch = [m]
            else:
                if cur_batch:
                    await _flush_batch(cur_batch)
                    cur_gid = None
                    cur_batch = []
                await _flush_batch([m])

        if not stopped and cur_batch:
            await _flush_batch(cur_batch)

        await safe_edit(
            cb,
            build_mc_fwd_done(src["title"], dst["title"], copied, skipped, failed, stopped=stopped),
            kb_master_control(),
        )
    except Exception as ex:
        await safe_edit(cb, _exc("Content Forward Error", ex), kb_master_control())
    finally:
        MC_FWD_STOP.discard(uid)
        try:
            await client.disconnect()
        except Exception:
            pass

async def handle_mc_input(msg: Message, bot: Bot):
    uid = msg.from_user.id
    state = MC_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        MC_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())
    if not has_account(uid):
        MC_STATE.pop(uid, None)
        return await safe_answer(msg, build_account_required(), reply_markup=kb_account_required())

    raw = (msg.text or "").strip()
    if not raw:
        return await safe_answer(msg, _err("Invalid Input",
            "<b>Send a valid channel link, @username, or channel ID.</b>"),
            reply_markup=kb_mc_cancel())

    step = state.get("step")
    client = await get_client(uid)
    if not client:
        MC_STATE.pop(uid, None)
        return await safe_answer(msg, _err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            reply_markup=kb_account_required())

    m = await safe_answer(msg, _q(
        f"{emo('gear','⚙️')} <b>VERIFYING CHANNEL...</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Checking link &amp; permissions...</b>"
    ))
    try:
        if step == "src_link":
            try:
                src = await _mc_check_source(client, raw)
            except ValueError as ve:
                return await m.edit_text(
                    _err("Source Channel Rejected", f"<b>{html.escape(str(ve))}</b>"),
                    reply_markup=kb_mc_cancel(),
                )
            state["src"] = src
            state["step"] = "dst_link"
            return await m.edit_text(build_mc_fwd_dst_prompt(src), reply_markup=kb_mc_cancel())

        if step == "dst_link":
            src = state.get("src")
            if not src:
                MC_STATE.pop(uid, None)
                return await m.edit_text(_err("Flow Reset", "<b>Please start Content Forward again.</b>"), reply_markup=kb_master_control())
            try:
                dst = await _mc_check_target(client, raw, src["id"])
            except ValueError as ve:
                return await m.edit_text(
                    _err("Target Channel Rejected", f"<b>{html.escape(str(ve))}</b>"),
                    reply_markup=kb_mc_cancel(),
                )
            state["dst"] = dst
            state["strip_mentions"] = True
            state["step"] = "confirm"
            return await m.edit_text(build_mc_fwd_confirm(state), reply_markup=kb_mc_fwd_confirm(True))
    except Exception as ex:
        await m.edit_text(_exc("Channel Check Error", ex), reply_markup=kb_mc_cancel())
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

@dp.callback_query(F.data.startswith("mc:"))
async def cb_master_control(cb: CallbackQuery):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    if not has_pro_access(uid):
        await cb.answer()
        return await run_verification(cb)

    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"

    if action == "fwd_stop":
        MC_FWD_STOP.add(uid)
        return await cb.answer("Stopping Content Forward...", show_alert=False)

    if not has_account(uid):
        await cb.answer()
        reset_flows(uid)
        return await safe_edit(cb, build_account_required(), kb_account_required())

    if action == "forward":
        await cb.answer()
        MC_STATE[uid] = {"step": "src_link"}
        return await safe_edit(cb, build_mc_fwd_src_prompt(), kb_mc_cancel())

    if action == "fwd_toggle_strip":
        st = MC_STATE.get(uid)
        if not st or st.get("step") != "confirm":
            return await cb.answer("Session expired. Start Content Forward again.", show_alert=True)
        st["strip_mentions"] = not bool(st.get("strip_mentions", True))
        await cb.answer("Caption cleaning ON" if st["strip_mentions"] else "Caption cleaning OFF")
        return await safe_edit(cb, build_mc_fwd_confirm(st), kb_mc_fwd_confirm(st["strip_mentions"]))

    if action == "fwd_go":
        await cb.answer("Starting Content Forward...")
        return await _execute_mc_content_forward(cb, uid)

    await cb.answer()
    return await safe_edit(cb, build_master_control(uid), kb_master_control())

# ── MARKETING HUB (GROUP ADS — UNLIMITED 1000+ GROUPS, FULL AUTO SCHEDULER & CHANNEL ADS) ──
def _default_group_ads_auto():
    return {
        "enabled": False,
        "start_mode": "now",        # "now", "delay", "at"
        "start_offset_sec": 0,
        "start_at": None,
        "stop_mode": "forever",     # "forever", "dur", "at"
        "duration_sec": 0,
        "stop_at": None,
        "interval_sec": 3600,       # Default gap: 1 hour
        "next_run_at": None,
        "last_run_at": None,
        "last_round_sent": 0,
        "last_round_failed": 0,
        "last_round_slowmode": 0,
        "rounds_done": 0,
        "in_progress": False,
        "last_group_index": 0,
        "cur_round_sent": 0,
        "cur_round_failed": 0,
        "cur_round_slowmode": 0,
        "last_error": None,
        "alerts": False,
        "notify_chat_id": None,
    }

def _default_group_ads_cfg():
    return {
        "groups": [],
        "ad": {
            "msg_type": None,
            "text": "",
            "entities": [],
            "media_path": None,
            "file_name": None,
        },
        "delay": 5.0,
        "total_sent": 0,
        "total_failed": 0,
        "runs": 0,
        "auto": _default_group_ads_auto(),
    }

def get_group_ads_cfg(uid):
    u = load_users().get(str(uid), {})
    cfg = u.get("group_ads")
    if not isinstance(cfg, dict):
        return _default_group_ads_cfg()
    out = _default_group_ads_cfg()
    out["groups"] = list(cfg.get("groups") or [])
    ad = cfg.get("ad") or {}
    out["ad"] = {
        "msg_type": ad.get("msg_type"),
        "text": ad.get("text") or "",
        "entities": list(ad.get("entities") or []),
        "media_path": ad.get("media_path"),
        "file_name": ad.get("file_name"),
    }
    try:
        out["delay"] = max(MIN_GROUP_DELAY, float(cfg.get("delay", 5.0)))
    except Exception:
        out["delay"] = 5.0
    out["total_sent"] = int(cfg.get("total_sent", 0))
    out["total_failed"] = int(cfg.get("total_failed", 0))
    out["runs"] = int(cfg.get("runs", 0))
    raw_auto = cfg.get("auto")
    if isinstance(raw_auto, dict):
        auto = _default_group_ads_auto()
        auto["enabled"] = bool(raw_auto.get("enabled", False))
        auto["start_mode"] = raw_auto.get("start_mode") if raw_auto.get("start_mode") in ("now", "delay", "at") else "now"
        auto["start_offset_sec"] = max(0, int(raw_auto.get("start_offset_sec") or 0))
        auto["start_at"] = float(raw_auto["start_at"]) if raw_auto.get("start_at") is not None else None
        auto["stop_mode"] = raw_auto.get("stop_mode") if raw_auto.get("stop_mode") in ("forever", "dur", "at") else "forever"
        auto["duration_sec"] = max(0, int(raw_auto.get("duration_sec") or 0))
        auto["stop_at"] = float(raw_auto["stop_at"]) if raw_auto.get("stop_at") is not None else None
        auto["interval_sec"] = max(30, int(raw_auto.get("interval_sec") or 3600))
        auto["next_run_at"] = float(raw_auto["next_run_at"]) if raw_auto.get("next_run_at") is not None else None
        auto["last_run_at"] = float(raw_auto["last_run_at"]) if raw_auto.get("last_run_at") is not None else None
        auto["last_round_sent"] = int(raw_auto.get("last_round_sent") or 0)
        auto["last_round_failed"] = int(raw_auto.get("last_round_failed") or 0)
        auto["last_round_slowmode"] = int(raw_auto.get("last_round_slowmode") or 0)
        auto["rounds_done"] = int(raw_auto.get("rounds_done") or 0)
        auto["in_progress"] = bool(raw_auto.get("in_progress", False))
        auto["last_group_index"] = max(0, int(raw_auto.get("last_group_index") or 0))
        auto["cur_round_sent"] = int(raw_auto.get("cur_round_sent") or 0)
        auto["cur_round_failed"] = int(raw_auto.get("cur_round_failed") or 0)
        auto["cur_round_slowmode"] = int(raw_auto.get("cur_round_slowmode") or 0)
        auto["last_error"] = raw_auto.get("last_error")
        auto["alerts"] = bool(raw_auto.get("alerts", False))
        auto["notify_chat_id"] = int(raw_auto["notify_chat_id"]) if raw_auto.get("notify_chat_id") is not None else None
        out["auto"] = auto
    return out

def save_group_ads_cfg(uid, cfg):
    users = load_users()
    k = str(uid)
    auto = dict(_default_group_ads_auto())
    auto.update(dict(cfg.get("auto") or {}))
    users.setdefault(k, {})["group_ads"] = {
        "groups": list(cfg.get("groups") or []),
        "ad": dict(cfg.get("ad") or {}),
        "delay": max(MIN_GROUP_DELAY, float(cfg.get("delay", 5.0))),
        "total_sent": int(cfg.get("total_sent", 0)),
        "total_failed": int(cfg.get("total_failed", 0)),
        "runs": int(cfg.get("runs", 0)),
        "auto": auto,
    }
    save_users(users)

def _get_bot_resume_event() -> asyncio.Event:
    global _BOT_RESUME_EVENT
    if _BOT_RESUME_EVENT is None:
        _BOT_RESUME_EVENT = asyncio.Event()
        if not load_settings()["paused"]:
            _BOT_RESUME_EVENT.set()
    return _BOT_RESUME_EVENT

def _wake_user_ga(uid: int):
    ev = MK_GA_WAKE.get(int(uid))
    if ev is not None:
        ev.set()

def _wake_all_ga():
    try:
        ev = _get_bot_resume_event()
        if not load_settings()["paused"]:
            ev.set()
    except Exception:
        pass
    for ev in list(MK_GA_WAKE.values()):
        try:
            ev.set()
        except Exception:
            pass

def _fmt_ist(ts: float | None, default: str = "Not set") -> str:
    if ts is None:
        return default
    try:
        dt = datetime.fromtimestamp(float(ts), tz=IST_TZ)
        return dt.strftime("%d-%m-%Y %H:%M IST")
    except Exception:
        return default

def _format_duration_human(sec: int | float) -> str:
    s = max(0, int(round(float(sec))))
    if s == 0:
        return "0s"
    units = [
        ("year", 31536000),
        ("week", 604800),
        ("day", 86400),
        ("hour", 3600),
        ("min", 60),
        ("sec", 1),
    ]
    parts = []
    rem = s
    for name, u in units:
        if rem >= u:
            val, rem = divmod(rem, u)
            label = name if val == 1 else f"{name}s"
            parts.append(f"{val} {label}")
            if len(parts) == 2:
                break
    return " ".join(parts)

def _parse_duration_seconds(raw: str, min_sec: int = 30, max_sec: int = 31536000 * 5, default_plain_unit: str = "m"):
    """Parse flexible durations like '2m', '1h', '2h', '1h 30m', '1d', '1w', '1mo', '1y'."""
    txt = (raw or "").strip().lower()
    if not txt:
        return None, "Empty duration input."
    txt = re.sub(r"^(?:every|in|for)\s+", "", txt).strip()
    txt = txt.lstrip("+").strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", txt):
        mult = 60 if default_plain_unit == "m" else 1
        sec = int(round(float(txt) * mult))
    else:
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|y|months?|mos?|mo|weeks?|wks?|w|days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", txt)
        if not matches:
            return None, "Invalid format. Try examples like <code>2m</code>, <code>1h</code>, <code>2h</code>, <code>1d</code>, <code>1w</code>, or <code>1y</code>."
        leftover = re.sub(r"\d+(?:\.\d+)?\s*(?:years?|yrs?|y|months?|mos?|mo|weeks?|wks?|w|days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", "", txt)
        if leftover.strip(" ,and+"):
            return None, "Unrecognized text in duration. Use e.g. <code>2m</code>, <code>1h 30m</code>, <code>1d</code>, <code>1w</code>, <code>1y</code>."
        unit_map = {
            "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
            "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
            "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
            "d": 86400, "day": 86400, "days": 86400,
            "w": 604800, "wk": 604800, "wks": 604800, "week": 604800, "weeks": 604800,
            "mo": 2592000, "mos": 2592000, "month": 2592000, "months": 2592000,
            "y": 31536000, "yr": 31536000, "yrs": 31536000, "year": 31536000, "years": 31536000,
        }
        sec = 0
        for num_s, u_s in matches:
            sec += int(round(float(num_s) * unit_map[u_s]))
    if sec < min_sec:
        return None, f"Minimum allowed value is <b>{_format_duration_human(min_sec)}</b>."
    if sec > max_sec:
        return None, f"Maximum allowed value is <b>{_format_duration_human(max_sec)}</b>."
    return sec, None

def _parse_ist_datetime(raw: str, now_ts: float = None):
    txt = re.sub(r"\s+ist$", "", (raw or "").strip(), flags=re.I).strip()
    now_dt = datetime.fromtimestamp(now_ts if now_ts is not None else time.time(), tz=IST_TZ)
    for fmt in ("%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(txt, fmt).replace(tzinfo=IST_TZ)
            return dt.timestamp()
        except ValueError:
            pass
    m_hm = re.fullmatch(r"(\d{1,2}):(\d{2})", txt)
    if m_hm:
        hh, mm = int(m_hm.group(1)), int(m_hm.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            cand = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand.timestamp() <= now_dt.timestamp() + 15:
                cand = cand + timedelta(days=1)
            return cand.timestamp()
    return None

def _parse_start_input(raw: str, now_ts: float = None):
    now_ts = now_ts if now_ts is not None else time.time()
    txt = (raw or "").strip()
    low = txt.lower()
    if low in ("now", "immediately", "immediate", "0", "0m", "0s"):
        return {"start_mode": "now", "start_offset_sec": 0, "start_at": None}, None
    ts = _parse_ist_datetime(txt, now_ts=now_ts)
    if ts is not None:
        if ts < now_ts - 60:
            return None, "That Start date/time is already in the past. Send a future IST time like <code>14:30</code> or <code>25-11-2026 09:00</code>."
        return {"start_mode": "at", "start_offset_sec": 0, "start_at": ts}, None
    sec, err = _parse_duration_seconds(txt, min_sec=60, max_sec=31536000)
    if sec is not None:
        return {"start_mode": "delay", "start_offset_sec": sec, "start_at": None}, None
    return None, (
        "Invalid Start Time. Send:\n"
        "• <code>now</code> — Start immediately\n"
        "• <code>15m</code> or <code>2h</code> — Start after delay\n"
        "• <code>14:30</code> or <code>25-11-2026 14:30</code> — Exact IST time"
    )

def _parse_stop_input(raw: str, now_ts: float = None):
    now_ts = now_ts if now_ts is not None else time.time()
    txt = (raw or "").strip()
    low = txt.lower()
    if low in ("forever", "unlimited", "until stopped", "no limit", "none", "off", "0"):
        return {"stop_mode": "forever", "duration_sec": 0, "stop_at": None}, None
    ts = _parse_ist_datetime(txt, now_ts=now_ts)
    if ts is not None:
        if ts <= now_ts + 60:
            return None, "Stop date/time must be at least 1 minute in the future (IST)."
        return {"stop_mode": "at", "duration_sec": 0, "stop_at": ts}, None
    sec, err = _parse_duration_seconds(txt, min_sec=60, max_sec=31536000 * 5)
    if sec is not None:
        return {"stop_mode": "dur", "duration_sec": sec, "stop_at": None}, None
    return None, (
        "Invalid Stop Time / Duration. Send:\n"
        "• <code>forever</code> — Run until manually stopped\n"
        "• <code>1d</code>, <code>1w</code>, <code>1mo</code>, <code>1y</code> — Total run duration\n"
        "• <code>23:00</code> or <code>31-12-2026 23:59</code> — Exact IST stop time"
    )

def _parse_gap_input(raw: str):
    return _parse_duration_seconds(raw, min_sec=30, max_sec=31536000, default_plain_unit="m")

def _compute_schedule_window(auto_cfg: dict, now_ts: float = None):
    now_ts = float(now_ts if now_ts is not None else time.time())
    sm = auto_cfg.get("start_mode", "now")
    if sm == "now":
        start_ts = now_ts
    elif sm == "delay":
        start_ts = now_ts + max(0, int(auto_cfg.get("start_offset_sec") or 0))
    else:
        raw_start = auto_cfg.get("start_at")
        if raw_start is None:
            return None, None, "Scheduled Start Time is missing. Please pick Start Time again."
        raw_start = float(raw_start)
        if raw_start < now_ts - 120:
            return None, None, f"Scheduled Start Time (<code>{_fmt_ist(raw_start)}</code>) has already passed. Choose Now or set a new Start Time."
        start_ts = max(raw_start, now_ts)

    st_m = auto_cfg.get("stop_mode", "forever")
    if st_m == "forever":
        stop_ts = None
    elif st_m == "dur":
        dur = max(0, int(auto_cfg.get("duration_sec") or 0))
        if dur < 60:
            return None, None, "Run duration must be at least 1 minute."
        stop_ts = start_ts + dur
    else:
        raw_stop = auto_cfg.get("stop_at")
        if raw_stop is None:
            return None, None, "Scheduled Stop Time is missing. Please pick Stop Time again."
        stop_ts = float(raw_stop)
        if stop_ts <= start_ts or stop_ts <= now_ts + 30:
            return None, None, f"Stop Time (<code>{_fmt_ist(stop_ts)}</code>) must be later than Start Time (<code>{_fmt_ist(start_ts)}</code>)."

    return start_ts, stop_ts, None

def _describe_start_cfg(auto: dict) -> str:
    sm = auto.get("start_mode", "now")
    if sm == "now":
        return "Now (Immediate)"
    if sm == "delay":
        return f"In {_format_duration_human(auto.get('start_offset_sec', 0))}"
    return _fmt_ist(auto.get("start_at"))

def _describe_stop_cfg(auto: dict) -> str:
    st_m = auto.get("stop_mode", "forever")
    if st_m == "forever":
        return "Until Stopped (Forever)"
    if st_m == "dur":
        dur_lbl = _format_duration_human(auto.get("duration_sec", 0))
        if auto.get("enabled") and auto.get("stop_at"):
            return f"{dur_lbl} (ends {_fmt_ist(auto.get('stop_at'))})"
        return f"For {dur_lbl}"
    return _fmt_ist(auto.get("stop_at"))

def _describe_gap_cfg(auto: dict) -> str:
    return f"Every {_format_duration_human(auto.get('interval_sec', 3600))}"

def _mk_speed_label(delay: float) -> str:
    if delay <= 5.0:
        return "Safe (5s)"
    if delay <= 10.0:
        return "Safer (10s)"
    return "Slowest (20s)"

def _mk_next_delay(delay: float) -> float:
    if delay <= 5.0:
        return 10.0
    if delay <= 10.0:
        return 20.0
    return 5.0

def _parse_group_link_tokens(raw_text: str) -> list:
    """Split user input into clean group link / username / ID tokens."""
    tokens = []
    seen = set()
    for part in re.split(r"[\s,;]+", (raw_text or "").strip()):
        tok = part.strip()
        if not tok:
            continue
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            tokens.append(tok)
    return tokens

# ── MARKETING HUB KEYBOARDS (STRICTLY 1 PREMIUM EMOJI PER BUTTON, ZERO NORMAL EMOJIS) ──
def kb_marketing_hub(uid):
    return _kb(
        [ibtn("Group Ads", callback_data="mk:gads", style="success", icon=ACC["rocket"]),
         ibtn("Channel Ads", callback_data="mk:cads", style="primary", icon=BTN["channel"])],
        [ibtn("Back to Main Menu", callback_data="main_menu", style="primary", icon=ACC["back"])],
    )

def kb_mk_coming_soon():
    return _kb([ibtn("Back to Marketing Hub", callback_data="marketing", style="primary", icon=ACC["back"])])

def kb_mk_gads(uid):
    cfg = get_group_ads_cfg(uid)
    auto = cfg["auto"]
    g_cnt = len(cfg["groups"])
    has_ad = bool(cfg["ad"].get("msg_type"))
    spd = _mk_speed_label(cfg["delay"])
    auto_on = bool(auto.get("enabled"))
    auto_lbl = "Auto Ads: LIVE" if auto_on else "Auto Ads Scheduler"
    return _kb(
        [ibtn(auto_lbl, callback_data="mk:ga_auto", style="success" if auto_on else "primary", icon=ACC["rocket"]),
         ibtn("Run Once Now", callback_data="mk:ga_confirm", style="primary", icon=ACC["star"])],
        [ibtn("Sync All Account Groups", callback_data="mk:ga_sync", style="primary", icon=ACC["refresh"]),
         ibtn("Add Group Links", callback_data="mk:ga_add", style="primary", icon=ACC["new"])],
        [ibtn("Edit Ad Message" if has_ad else "Set Ad Message", callback_data="mk:ga_setmsg", style="primary", icon=CC_ICON["newdm"]),
         ibtn(f"Manage Groups ({g_cnt})", callback_data="mk:ga_list:0", style="primary", icon=ACC["globe"])],
        [ibtn(f"Speed: {spd}", callback_data="mk:ga_speed", style="primary", icon=ACC["gear"]),
         ibtn("Clear All Groups", callback_data="mk:ga_clear_ask", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Marketing Hub", callback_data="marketing", style="primary", icon=ACC["back"])],
    )

def kb_mk_ga_auto(uid):
    cfg = get_group_ads_cfg(uid)
    auto = cfg["auto"]
    enabled = bool(auto.get("enabled"))
    alerts_on = bool(auto.get("alerts", True))
    rows = []
    if enabled:
        rows.append([
            ibtn("Stop Auto Ads", callback_data="mk:ga_auto_stop", style="danger", icon=ACC["stop"]),
            ibtn("Run Round Now", callback_data="mk:ga_auto_run_now", style="success", icon=ACC["rocket"]),
        ])
    else:
        rows.append([ibtn("START AUTO ADS", callback_data="mk:ga_auto_start", style="success", icon=ACC["rocket"])])
    rows.append([
        ibtn("Set Start Time", callback_data="mk:ga_set_start", style="primary", icon=ACC["new"]),
        ibtn("Set Stop Time", callback_data="mk:ga_set_stop", style="primary", icon=ACC["gear"]),
    ])
    rows.append([
        ibtn(f"Gap: {_format_duration_human(auto.get('interval_sec', 3600))}", callback_data="mk:ga_set_gap", style="primary", icon=ACC["refresh"]),
        ibtn(f"Notifs: {'ON' if alerts_on else 'OFF'}", callback_data="mk:ga_auto_alerts", style="success" if alerts_on else "primary", icon=ACC["check2"]),
    ])
    rows.append([
        ibtn("Refresh Status", callback_data="mk:ga_auto", style="primary", icon=ACC["refresh"]),
        ibtn("Back to Group Ads", callback_data="mk:gads", style="primary", icon=ACC["back"]),
    ])
    return _kb(*rows)

def kb_mk_ga_start_opts():
    return _kb(
        [ibtn("Now (Immediately)", callback_data="mk:ga_start_val:now", style="success", icon=ACC["rocket"]),
         ibtn("In 5 Minutes", callback_data="mk:ga_start_val:300", style="primary", icon=ACC["new"])],
        [ibtn("In 15 Minutes", callback_data="mk:ga_start_val:900", style="primary", icon=ACC["new"]),
         ibtn("In 1 Hour", callback_data="mk:ga_start_val:3600", style="primary", icon=ACC["new"])],
        [ibtn("In 6 Hours", callback_data="mk:ga_start_val:21600", style="primary", icon=ACC["new"]),
         ibtn("In 12 Hours", callback_data="mk:ga_start_val:43200", style="primary", icon=ACC["new"])],
        [ibtn("Back to Auto Ads", callback_data="mk:ga_auto", style="primary", icon=ACC["back"])],
    )

def kb_mk_ga_stop_opts():
    return _kb(
        [ibtn("Forever (Until Stopped)", callback_data="mk:ga_stop_val:forever", style="success", icon=ACC["gem"]),
         ibtn("1 Hour", callback_data="mk:ga_stop_val:3600", style="primary", icon=ACC["gear"])],
        [ibtn("6 Hours", callback_data="mk:ga_stop_val:21600", style="primary", icon=ACC["gear"]),
         ibtn("1 Day", callback_data="mk:ga_stop_val:86400", style="primary", icon=ACC["gear"])],
        [ibtn("3 Days", callback_data="mk:ga_stop_val:259200", style="primary", icon=ACC["gear"]),
         ibtn("1 Week", callback_data="mk:ga_stop_val:604800", style="primary", icon=ACC["gear"])],
        [ibtn("1 Month (30d)", callback_data="mk:ga_stop_val:2592000", style="primary", icon=ACC["gear"]),
         ibtn("1 Year (365d)", callback_data="mk:ga_stop_val:31536000", style="primary", icon=ACC["star"])],
        [ibtn("Back to Auto Ads", callback_data="mk:ga_auto", style="primary", icon=ACC["back"])],
    )

def kb_mk_ga_gap_opts():
    return _kb(
        [ibtn("Every 2 Minutes", callback_data="mk:ga_gap_val:120", style="primary", icon=ACC["rocket"]),
         ibtn("Every 5 Minutes", callback_data="mk:ga_gap_val:300", style="primary", icon=ACC["rocket"])],
        [ibtn("Every 15 Minutes", callback_data="mk:ga_gap_val:900", style="primary", icon=ACC["gear"]),
         ibtn("Every 30 Minutes", callback_data="mk:ga_gap_val:1800", style="primary", icon=ACC["gear"])],
        [ibtn("Every 1 Hour", callback_data="mk:ga_gap_val:3600", style="success", icon=ACC["star"]),
         ibtn("Every 2 Hours", callback_data="mk:ga_gap_val:7200", style="primary", icon=ACC["star"])],
        [ibtn("Every 6 Hours", callback_data="mk:ga_gap_val:21600", style="primary", icon=ACC["gear"]),
         ibtn("Every 12 Hours", callback_data="mk:ga_gap_val:43200", style="primary", icon=ACC["gear"])],
        [ibtn("Every 24 Hours", callback_data="mk:ga_gap_val:86400", style="primary", icon=ACC["gem"]),
         ibtn("Back to Auto Ads", callback_data="mk:ga_auto", style="primary", icon=ACC["back"])],
    )

def kb_mk_gads_list(groups: list, page: int = 0, per_page: int = 15):
    total_pages = max(1, (len(groups) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = groups[page * per_page:(page + 1) * per_page]
    btns = []
    for g in chunk:
        title = (g.get("title") or str(g.get("id")))[:18]
        gid = str(g.get("id"))
        btns.append(ibtn(title, callback_data=f"mk:ga_grp:{gid}:{page}", style="primary", icon=ACC["globe"]))
    rows = _stagger_rows(btns)
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(ibtn("Prev", callback_data=f"mk:ga_list:{page - 1}", style="primary", icon=ACC["back"]))
        if page < total_pages - 1:
            nav.append(ibtn("Next", callback_data=f"mk:ga_list:{page + 1}", style="primary", icon=ACC["rocket"]))
        if nav:
            rows.append(nav)
    rows.append([ibtn("Add Group Links", callback_data="mk:ga_add", style="success", icon=ACC["new"]),
                 ibtn("Sync All Groups", callback_data="mk:ga_sync", style="primary", icon=ACC["refresh"])])
    rows.append([ibtn("Back to Group Ads", callback_data="mk:gads", style="primary", icon=ACC["back"])])
    return _kb(*rows)

def kb_mk_gads_group_detail(gid, page: int = 0):
    return _kb(
        [ibtn("Remove Group", callback_data=f"mk:ga_del:{gid}:{page}", style="danger", icon=ACC["trash"])],
        [ibtn("Back to Groups", callback_data=f"mk:ga_list:{page}", style="primary", icon=ACC["back"])],
    )

def kb_mk_gads_confirm():
    return _kb(
        [ibtn("CONFIRM & START GROUP ADS", callback_data="mk:ga_go", style="success", icon=ACC["rocket"])],
        [ibtn("Edit Ad Message", callback_data="mk:ga_setmsg", style="primary", icon=CC_ICON["newdm"]),
         ibtn("Cancel", callback_data="mk:gads", style="danger", icon=ACC["stop"])],
    )

def kb_mk_gads_stop():
    return _kb([ibtn("Stop Group Ads", callback_data="mk:ga_stop", style="danger", icon=ACC["stop"])])

def kb_mk_gads_clear_confirm():
    return _kb(
        [ibtn("CONFIRM CLEAR ALL GROUPS", callback_data="mk:ga_clear_go", style="danger", icon=ACC["trash"])],
        [ibtn("Cancel", callback_data="mk:gads", style="primary", icon=ACC["stop"])],
    )

def kb_mk_cancel(back_cb="mk:gads"):
    return _kb([ibtn("Cancel", callback_data=back_cb, style="danger", icon=ACC["stop"])])

# ── MARKETING HUB MESSAGE BUILDERS (PREMIUM EMOJIS ONLY) ──
def build_marketing_hub(uid):
    cfg = get_group_ads_cfg(uid)
    auto = cfg["auto"]
    auto_tag = "LIVE (Auto Scheduler Active)" if auto.get("enabled") else "Manual / Ready"
    return _q(
        f"{emo('rocket','🚀')} <b>MARKETING HUB</b>\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Account Status:</b> Connected &amp; Ready\n"
        f"{emo('globe','🌐')} <b>Connected Ad Groups:</b> <code>{len(cfg['groups'])}</code> (Unlimited)\n"
        f"{emo('refresh','🔄')} <b>Group Ads Mode:</b> <b>{auto_tag}</b>\n"
        f"{emo('chart','📊')} <b>Total Group Ads Sent:</b> <code>{cfg['total_sent']}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Available Modules:</b>\n"
        f"• <b>Group Ads</b> — Broadcast manually or on full Auto Scheduler (2m, 1h, 2h · 1 day to 1 year+, crash &amp; pause auto-resume)\n"
        f"• <b>Channel Ads</b> — Updating soon\n{SEP}\n"
        f"{emo('gem','💎')} <b>Choose a marketing engine below:</b>"
    )

def build_mk_coming_soon(title):
    return _q(
        f"{emo('star','⭐')} <b>{html.escape(title.upper())}</b>\n{SEP}\n"
        f"{emo('new','✨')} <b>Coming Soon!</b>\n\n"
        f"{emo('gear','⚙️')} <b>We will update {html.escape(title)} soon with full multi-channel campaign controls.</b>"
    )

def build_mk_gads_panel(uid):
    cfg = get_group_ads_cfg(uid)
    ad = cfg["ad"]
    auto = cfg["auto"]
    mtype = ad.get("msg_type")
    if mtype:
        txt = ad.get("text") or ""
        ents = ad.get("entities") or []
        ce_cnt = sum(1 for e in ents if e.get("type") == "custom_emoji")
        q_cnt = sum(1 for e in ents if e.get("type") in ("blockquote", "expandable_blockquote"))
        ad_fmt = f"{mtype.title()} + Caption" if (mtype != "text" and txt) else (f"{mtype.title()} Only" if mtype != "text" else "Text Message")
        ad_snippet = html.escape(txt[:100]) + ("..." if len(txt) > 100 else "")
        ad_block = (
            f"{emo('check','✅')} <b>Ad Format:</b> {ad_fmt} (<code>{ce_cnt}</code> Premium Emojis · <code>{q_cnt}</code> Quotes)\n"
            f"{emo('star','⭐')} <b>Preview:</b> <i>{ad_snippet or f'[{mtype.title()} Media]'}</i>"
        )
    else:
        ad_block = f"{emoS('red','🔴')} <b>Ad Message:</b> Not set yet — tap <b>Set Ad Message</b> below."

    if auto.get("enabled"):
        if load_settings()["paused"] or is_user_paused(uid):
            auto_status = f"{emo('gear','⏸️')} <b>PAUSED (Will auto-resume on restart/unpause)</b>"
        elif auto.get("in_progress"):
            auto_status = f"{emo('rocket','🟢')} <b>RUNNING ROUND ({auto.get('last_group_index', 0)}/{len(cfg['groups'])})</b>"
        elif auto.get("next_run_at") and auto["next_run_at"] > time.time():
            rem = _format_duration_human(auto["next_run_at"] - time.time())
            auto_status = f"{emo('check','🟢')} <b>ACTIVE — Next round in {rem}</b>"
        else:
            auto_status = f"{emo('check','🟢')} <b>ACTIVE — Starting round...</b>"
    else:
        auto_status = f"{emoS('red','⚪')} <b>OFF (Tap Auto Ads Scheduler to automate)</b>"

    return _q(
        f"{emo('rocket','🚀')} <b>GROUP ADS ENGINE (UNLIMITED)</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Connected Groups:</b> <code>{len(cfg['groups'])}</code> <i>(No admin needed · 1,000+ ready)</i>\n"
        f"{emo('gear','⚙️')} <b>Pacing Speed:</b> <code>{_mk_speed_label(cfg['delay'])}</code>\n"
        f"{emo('chart','📊')} <b>Lifetime Sent:</b> <code>{cfg['total_sent']}</code> · <b>Campaigns:</b> <code>{cfg['runs']}</code>\n{SEP}\n"
        f"{emo('refresh','🔄')} <b>Auto Ads Status:</b> {auto_status}\n"
        f"• <b>Schedule:</b> <code>{_describe_start_cfg(auto)}</code> → <code>{_describe_stop_cfg(auto)}</code>\n"
        f"• <b>Gap:</b> <code>{_describe_gap_cfg(auto)}</code> · <b>Auto Rounds:</b> <code>{auto.get('rounds_done', 0)}</code>\n{SEP}\n"
        f"{ad_block}\n{SEP}\n"
        f"{emo('gem','💎')} <b>Use Auto Ads Scheduler for 24/7 hands-free campaigns with full restart &amp; pause recovery!</b>"
    )

def build_mk_ga_auto(uid):
    cfg = get_group_ads_cfg(uid)
    auto = cfg["auto"]
    enabled = bool(auto.get("enabled"))
    bot_paused = load_settings()["paused"]
    usr_paused = is_user_paused(uid)
    now_ts = time.time()

    if not enabled:
        status_line = f"{emoS('red','🔴')} <b>STOPPED</b> — Configure Start, Stop &amp; Gap below, then tap <b>START AUTO ADS</b>."
    elif bot_paused or usr_paused:
        why = "Bot Under Maintenance" if bot_paused else "Account Paused by Admin"
        status_line = f"{emo('gear','⏸️')} <b>PAUSED ({why})</b> — Will auto-resume seamlessly!"
    elif auto.get("in_progress"):
        status_line = f"{emo('rocket','🚀')} <b>SENDING ROUND</b> (<code>{auto.get('last_group_index', 0)} / {len(cfg['groups'])}</code> groups)"
    elif auto.get("next_run_at") and float(auto["next_run_at"]) > now_ts:
        rem = _format_duration_human(float(auto["next_run_at"]) - now_ts)
        status_line = f"{emo('check','🟢')} <b>LIVE &amp; ARMED</b> — Next round in <code>{rem}</code>"
    else:
        status_line = f"{emo('rocket','🟢')} <b>LIVE — Launching Round Now</b>"

    next_line = "In Progress" if auto.get("in_progress") else (
        f"<code>{_fmt_ist(auto.get('next_run_at'))}</code>" if (enabled and auto.get("next_run_at")) else "<code>Pending Start</code>"
    )
    last_line = (
        f"<code>{_fmt_ist(auto.get('last_run_at'))}</code> "
        f"(Sent: <code>{auto.get('last_round_sent', 0)}</code> · Failed: <code>{auto.get('last_round_failed', 0)}</code>)"
        if auto.get("last_run_at") else "<code>No rounds completed yet</code>"
    )
    err_block = f"\n{emo('fire','⚠️')} <b>Last Notice:</b> <code>{html.escape(str(auto['last_error'])[:120])}</code>" if auto.get("last_error") else ""

    return _q(
        f"{emo('rocket','🤖')} <b>AUTO GROUP ADS SCHEDULER</b>\n{SEP}\n"
        f"<b>Status:</b> {status_line}\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Target Groups:</b> <code>{len(cfg['groups'])}</code> · <b>Pacing:</b> <code>{_mk_speed_label(cfg['delay'])}</code>\n"
        f"{emo('new','🟢')} <b>Start Time:</b> <code>{_describe_start_cfg(auto)}</code>\n"
        f"{emo('stop','🛑')} <b>Stop Time / Duration:</b> <code>{_describe_stop_cfg(auto)}</code>\n"
        f"{emo('refresh','⏱️')} <b>Gap Between Rounds:</b> <code>{_describe_gap_cfg(auto)}</code>\n"
        f"{emo('star','🔔')} <b>Notifications:</b> <code>{'ON' if auto.get('alerts', False) else 'OFF (Silent)'}</code>\n{SEP}\n"
        f"{emo('chart','📊')} <b>Next Round:</b> {next_line}\n"
        f"{emo('check','✅')} <b>Last Round:</b> {last_line}\n"
        f"{emo('gem','💎')} <b>Auto Rounds Done:</b> <code>{auto.get('rounds_done', 0)}</code>{err_block}\n{SEP}\n"
        f"{emo('check2','🔐')} <b>Auto-Persistence:</b> Surviving server restarts, crashes &amp; bot pauses automatically."
    )

def build_mk_ga_start_prompt(uid):
    auto = get_group_ads_cfg(uid)["auto"]
    now_ist = _fmt_ist(time.time())
    return _q(
        f"{emo('new','🟢')} <b>SET AUTO ADS START TIME</b>\n{SEP}\n"
        f"<b>Current Selection:</b> <code>{_describe_start_cfg(auto)}</code>\n"
        f"<b>Current Time:</b> <code>{now_ist}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Tap a quick preset below OR send a custom Start Time:</b>\n"
        f"• <code>now</code> — Start immediately\n"
        f"• <code>10m</code>, <code>30m</code>, <code>2h</code> — Start after a delay\n"
        f"• <code>14:30</code> — Today/Next 14:30 IST\n"
        f"• <code>25-11-2026 09:00</code> — Exact date &amp; time (IST)"
    )

def build_mk_ga_stop_prompt(uid):
    auto = get_group_ads_cfg(uid)["auto"]
    now_ist = _fmt_ist(time.time())
    return _q(
        f"{emo('gear','🛑')} <b>SET AUTO ADS STOP TIME / DURATION</b>\n{SEP}\n"
        f"<b>Current Selection:</b> <code>{_describe_stop_cfg(auto)}</code>\n"
        f"<b>Current Time:</b> <code>{now_ist}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Tap a preset (1 Day, 1 Week, 1 Year, Forever) OR send custom input:</b>\n"
        f"• <code>forever</code> — Run continuously until you stop it\n"
        f"• <code>12h</code>, <code>1d</code>, <code>3d</code>, <code>1w</code>, <code>1mo</code>, <code>1y</code> — Total duration\n"
        f"• <code>23:30</code> or <code>31-12-2026 23:59</code> — Exact stop date &amp; time (IST)"
    )

def build_mk_ga_gap_prompt(uid):
    auto = get_group_ads_cfg(uid)["auto"]
    return _q(
        f"{emo('refresh','⏱️')} <b>SET GAP BETWEEN AD ROUNDS</b>\n{SEP}\n"
        f"<b>Current Gap:</b> <code>{_describe_gap_cfg(auto)}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Tap any preset (2m, 1h, 2h, etc.) OR type your own custom interval:</b>\n"
        f"• <code>2m</code> — Every 2 minutes\n"
        f"• <code>15m</code> — Every 15 minutes\n"
        f"• <code>1h</code> / <code>2h</code> — Every 1 or 2 hours\n"
        f"• <code>1h 30m</code> / <code>1d</code> — Any custom interval (min <code>30s</code>)"
    )

def build_mk_gads_add_prompt():
    return _q(
        f"{emo('new','✨')} <b>ADD GROUPS FOR GROUP ADS</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Send one or multiple group links / usernames</b> (one per line or space-separated):\n\n"
        f"{emo('star','⭐')} <b>Supported Formats (No Admin Required):</b>\n"
        f"• <code>@publicgroup</code>\n"
        f"• <code>https://t.me/publicgroup</code>\n"
        f"• <code>https://t.me/+PrivateInviteHash</code>\n"
        f"• <code>-1001234567890</code>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Tip:</b> You can also tap <b>Sync All Account Groups</b> to import 1,000+ joined groups in one click.\n"
        f"{emo('check2','🔐')} <b>Send your group link(s) now:</b>"
    )

def build_mk_gads_setmsg_prompt():
    return _q(
        f"{emo('new','✨')} <b>SET GROUP AD MESSAGE</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Send your advertisement in ANY format:</b>\n"
        f"• <b>Text message</b>\n"
        f"• <b>Photo / Video / GIF / File + Caption</b>\n"
        f"• <b>Premium / Custom Emojis</b> fully preserved\n"
        f"• <b>Quote &amp; Small Expandable Quote</b> fully preserved\n"
        f"• <b>Bold, Italic, Underline, Spoiler, Hyperlinks</b> all supported\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Send your ad message now:</b>"
    )

def build_mk_gads_list(groups: list, page: int = 0, per_page: int = 15):
    if not groups:
        return _q(
            f"{emo('globe','🌐')} <b>CONNECTED AD GROUPS (0)</b>\n{SEP}\n"
            f"<b>No groups connected yet. Tap Sync All Groups or Add Group Links below.</b>"
        )
    total_pages = max(1, (len(groups) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    return _q(
        f"{emo('globe','🌐')} <b>CONNECTED AD GROUPS ({len(groups)})</b>\n{SEP}\n"
        f"{emo('chart','📊')} <b>Page:</b> <code>{page + 1} / {total_pages}</code>\n"
        f"{emo('check2','🔐')} <b>Admin Rights Required:</b> None\n{SEP}\n"
        f"{emo('star','⭐')} <b>Tap any group below to inspect or remove it:</b>"
    )

def build_mk_gads_group_detail(g: dict):
    title = html.escape(g.get("title") or "Group")
    gid = g.get("id")
    un = f"@{g['username']}" if g.get("username") else "Private Group"
    kind = "Supergroup" if g.get("kind") == "channel" else "Basic Group"
    return _q(
        f"{emo('globe','🌐')} <b>GROUP DETAILS</b>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Title:</b> {title}\n"
        f"{emo('id','🆔')} <b>ID:</b> <code>{gid}</code>\n"
        f"{emo('globe','🔗')} <b>Username:</b> {html.escape(un)}\n"
        f"{emo('gear','⚙️')} <b>Type:</b> {kind}\n{SEP}"
    )

def build_mk_gads_confirm(uid):
    cfg = get_group_ads_cfg(uid)
    ad = cfg["ad"]
    mtype = ad.get("msg_type") or "text"
    txt = ad.get("text") or ""
    ents = ad.get("entities") or []
    ce_cnt = sum(1 for e in ents if e.get("type") == "custom_emoji")
    q_cnt = sum(1 for e in ents if e.get("type") in ("blockquote", "expandable_blockquote"))
    ad_fmt = f"{mtype.title()} + Caption" if (mtype != "text" and txt) else (f"{mtype.title()} Only" if mtype != "text" else "Text Message")
    snippet = html.escape(txt[:160]) + ("..." if len(txt) > 160 else "")
    return _q(
        f"{emo('check','✅')} <b>CONFIRM GROUP ADS CAMPAIGN</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Target Groups:</b> <code>{len(cfg['groups'])}</code>\n"
        f"{emo('new','✨')} <b>Ad Format:</b> {ad_fmt}\n"
        f"{emo('gem','💎')} <b>Premium Emojis:</b> <code>{ce_cnt}</code> · <b>Quotes:</b> <code>{q_cnt}</code>\n"
        f"{emo('gear','⚙️')} <b>Pacing Speed:</b> <code>{_mk_speed_label(cfg['delay'])}</code>\n{SEP}\n"
        f"{emo('star','⭐')} <b>Ad Preview:</b>\n<i>{snippet or f'[{mtype.title()} Media]'}</i>\n{SEP}\n"
        f"{emo('rocket','🚀')} <b>Tap Confirm &amp; Start to broadcast to all {len(cfg['groups'])} groups now:</b>"
    )

def build_mk_gads_progress(sent: int, failed: int, slowmode: int, total: int, cur_title: str = ""):
    done = sent + failed
    pct = int((done / total) * 100) if total else 100
    cur_line = f"\n{emo('globe','🌐')} <b>Current:</b> {html.escape(cur_title[:36])}" if cur_title else ""
    return _q(
        f"{emo('rocket','🚀')} <b>SENDING GROUP ADS...</b>\n{SEP}\n"
        f"{emo('chart','📊')} <b>Progress:</b> <code>{done} / {total}</code> (<code>{pct}%</code>)\n"
        f"{emo('check','✅')} <b>Delivered:</b> <code>{sent}</code>\n"
        f"{emo('fire','⚠️')} <b>Failed / Restricted:</b> <code>{failed}</code>"
        + (f" (<code>{slowmode}</code> slowmode)" if slowmode else "")
        + f"{cur_line}\n{SEP}\n"
        f"{emo('gear','⚙️')} <b>Auto FloodWait protection active...</b>"
    )

def build_mk_gads_done(sent: int, failed: int, slowmode: int, total: int, stopped: bool = False, note: str = None):
    title = "GROUP ADS STOPPED" if stopped else "GROUP ADS COMPLETE"
    extra = f"\n{emo('fire','⚠️')} <b>Note:</b> {html.escape(note)}" if note else ""
    return _q(
        f"{emo('check','✅')} <b>{title}</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Total Target Groups:</b> <code>{total}</code>\n"
        f"{emo('check','✅')} <b>Successfully Posted:</b> <code>{sent}</code>\n"
        f"{emo('fire','⚠️')} <b>Skipped / Failed:</b> <code>{failed}</code>"
        + (f" (<code>{slowmode}</code> slowmode)" if slowmode else "")
        + f"{extra}\n{SEP}\n"
        f"{emo('gem','💎')} <b>Powered by your connected Telegram account.</b>"
    )

async def _sync_mk_account_groups(cb: CallbackQuery, uid: int):
    await safe_edit(cb, _q(
        f"{emo('refresh','🔄')} <b>SYNCING ALL GROUPS FROM YOUR ACCOUNT...</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Scanning all joined groups &amp; supergroups (1,000+ supported)...</b>"
    ))
    client = await get_client(uid)
    if not client:
        return await safe_edit(cb, _err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            kb_account_required())
    try:
        cfg = get_group_ads_cfg(uid)
        by_id = {int(g["id"]): g for g in cfg["groups"]}
        added = 0
        updated = 0
        scanned = 0
        async for d in client.iter_dialogs():
            scanned += 1
            ent = d.entity
            if isinstance(ent, Channel) and not getattr(ent, "broadcast", False):
                if getattr(ent, "left", False) or getattr(ent, "kicked", False):
                    continue
                gid = int(ent.id)
                rec = {
                    "id": gid,
                    "access_hash": int(getattr(ent, "access_hash", 0) or 0),
                    "kind": "channel",
                    "title": getattr(ent, "title", None) or f"Group {gid}",
                    "username": getattr(ent, "username", None),
                }
                if gid in by_id:
                    by_id[gid].update(rec)
                    updated += 1
                else:
                    by_id[gid] = rec
                    added += 1
            elif isinstance(ent, Chat):
                if getattr(ent, "deactivated", False) or getattr(ent, "left", False) or getattr(ent, "kicked", False):
                    continue
                gid = int(ent.id)
                rec = {
                    "id": gid,
                    "access_hash": 0,
                    "kind": "chat",
                    "title": getattr(ent, "title", None) or f"Group {gid}",
                    "username": None,
                }
                if gid in by_id:
                    by_id[gid].update(rec)
                    updated += 1
                else:
                    by_id[gid] = rec
                    added += 1

        cfg["groups"] = list(by_id.values())
        save_group_ads_cfg(uid, cfg)
        await safe_edit(cb, _q(
            f"{emo('check','✅')} <b>ACCOUNT GROUPS SYNCED</b>\n{SEP}\n"
            f"{emo('chart','📊')} <b>Total Dialogs Scanned:</b> <code>{scanned}</code>\n"
            f"{emo('new','✨')} <b>New Groups Added:</b> <code>{added}</code>\n"
            f"{emo('refresh','🔄')} <b>Existing Groups Updated:</b> <code>{updated}</code>\n"
            f"{emo('globe','🌐')} <b>Total Connected Groups:</b> <code>{len(cfg['groups'])}</code>\n{SEP}\n"
            f"{emo('rocket','🚀')} <b>All groups are ready for Group Ads (no admin rights needed).</b>"
        ), kb_mk_gads(uid))
    except Exception as ex:
        await safe_edit(cb, _exc("Group Sync Error", ex), kb_mk_gads(uid))
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def _add_mk_group_links(msg: Message, uid: int, raw_text: str):
    tokens = _parse_group_link_tokens(raw_text)
    if not tokens:
        return await safe_answer(msg, _err("No Links Found",
            "<b>Send at least one group link, @username, invite link, or group ID.</b>"),
            reply_markup=kb_mk_cancel("mk:gads"))

    status_msg = await safe_answer(msg, _q(
        f"{emo('gear','⚙️')} <b>CONNECTING {len(tokens)} GROUP LINK(S)...</b>\n{SEP}\n"
        f"{emo('globe','🌐')} <b>Resolving &amp; validating groups via your connected account...</b>"
    ))
    client = await get_client(uid)
    if not client:
        MK_STATE.pop(uid, None)
        return await status_msg.edit_text(_err("Session Expired",
            "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
            reply_markup=kb_account_required())

    cfg = get_group_ads_cfg(uid)
    by_id = {int(g["id"]): g for g in cfg["groups"]}
    added = 0
    already = 0
    failed_list = []

    try:
        for tok in tokens:
            try:
                ent = None
                m_inv = re.search(r"(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)([A-Za-z0-9_\-]+)", tok, re.I)
                if m_inv:
                    inv_hash = m_inv.group(1)
                    try:
                        res = await client(CheckChatInviteRequest(inv_hash))
                        if isinstance(res, ChatInviteAlready):
                            ent = res.chat
                        else:
                            try:
                                upd = await client(ImportChatInviteRequest(inv_hash))
                                chats_list = getattr(upd, "chats", None) or []
                                ent = chats_list[0] if chats_list else None
                            except UserAlreadyParticipantError:
                                res2 = await client(CheckChatInviteRequest(inv_hash))
                                ent = getattr(res2, "chat", None)
                    except FloodWaitError as fw:
                        await asyncio.sleep(min(int(fw.seconds) + 1, 15))
                        failed_list.append(f"{tok[:28]} (FloodWait)")
                        continue
                else:
                    ref = tok
                    m_un = re.search(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{3,})", tok, re.I)
                    if m_un and m_un.group(1).lower() not in ("c", "joinchat"):
                        ref = m_un.group(1)
                    elif re.fullmatch(r"-?\d{6,20}", tok):
                        ref = int(tok)
                    ent = await client.get_entity(ref)
                    if isinstance(ent, Channel) and not getattr(ent, "broadcast", False):
                        try:
                            if getattr(ent, "left", False):
                                await client(JoinChannelRequest(ent))
                        except Exception:
                            pass

                if isinstance(ent, Channel) and not getattr(ent, "broadcast", False):
                    gid = int(ent.id)
                    rec = {
                        "id": gid,
                        "access_hash": int(getattr(ent, "access_hash", 0) or 0),
                        "kind": "channel",
                        "title": getattr(ent, "title", None) or f"Group {gid}",
                        "username": getattr(ent, "username", None),
                    }
                    if gid in by_id:
                        by_id[gid].update(rec)
                        already += 1
                    else:
                        by_id[gid] = rec
                        added += 1
                elif isinstance(ent, Chat):
                    gid = int(ent.id)
                    rec = {
                        "id": gid,
                        "access_hash": 0,
                        "kind": "chat",
                        "title": getattr(ent, "title", None) or f"Group {gid}",
                        "username": None,
                    }
                    if gid in by_id:
                        by_id[gid].update(rec)
                        already += 1
                    else:
                        by_id[gid] = rec
                        added += 1
                else:
                    failed_list.append(f"{tok[:28]} (Not a group)")
            except Exception as ex:
                failed_list.append(f"{tok[:28]} ({str(ex)[:32]})")
            await asyncio.sleep(0.25)

        cfg["groups"] = list(by_id.values())
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)

        fail_block = ""
        if failed_list:
            sample = "\n".join(f"• <code>{html.escape(x)}</code>" for x in failed_list[:6])
            more = f"\n<i>...and {len(failed_list) - 6} more</i>" if len(failed_list) > 6 else ""
            fail_block = f"\n{SEP}\n{emo('fire','⚠️')} <b>Skipped ({len(failed_list)}):</b>\n{sample}{more}"

        await status_msg.edit_text(
            _q(
                f"{emo('check','✅')} <b>GROUPS PROCESSED</b>\n{SEP}\n"
                f"{emo('new','✨')} <b>New Groups Added:</b> <code>{added}</code>\n"
                f"{emo('refresh','🔄')} <b>Already Connected:</b> <code>{already}</code>\n"
                f"{emo('globe','🌐')} <b>Total Connected Groups:</b> <code>{len(cfg['groups'])}</code>"
                f"{fail_block}"
            ),
            reply_markup=kb_mk_gads(uid),
        )
    except Exception as ex:
        await status_msg.edit_text(_exc("Add Groups Error", ex), reply_markup=kb_mk_gads(uid))
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass

async def _execute_mk_group_ads(cb: CallbackQuery, uid: int):
    if uid in MK_GA_RUNNING:
        return
    MK_GA_RUNNING.add(uid)
    MK_GA_STOP.discard(uid)
    client = None
    try:
        cfg = get_group_ads_cfg(uid)
        groups = list(cfg.get("groups") or [])
        ad = cfg.get("ad") or {}
        msg_type = ad.get("msg_type")
        if not groups:
            return await safe_edit(cb, _err("No Groups Connected",
                "<b>Connect groups first via Sync All Account Groups or Add Group Links.</b>"),
                kb_mk_gads(uid))
        if not msg_type:
            return await safe_edit(cb, _err("No Ad Message Set",
                "<b>Tap Set Ad Message first to configure your advertisement.</b>"),
                kb_mk_gads(uid))

        total = len(groups)
        await safe_edit(cb, _q(
            f"{emo('rocket','🚀')} <b>STARTING GROUP ADS CAMPAIGN...</b>\n{SEP}\n"
            f"{emo('globe','🌐')} <b>Target Groups:</b> <code>{total}</code>\n"
            f"{emo('gear','⚙️')} <b>Connecting your Telegram account &amp; preparing ad payload...</b>"
        ), kb_mk_gads_stop())

        text = ad.get("text") or ""
        raw_ents = ad.get("entities") or []
        tele_entities = deserialize_telethon_entities(raw_ents) if raw_ents else None
        media_path = ad.get("media_path")
        file_name = ad.get("file_name")
        delay_s = max(MIN_GROUP_DELAY, float(cfg.get("delay", 5.0)))

        # Pre-load media bytes ONCE into memory for fast unlimited (1,000+) sending
        photo_bytes = None
        if msg_type != "text":
            if not media_path or not os.path.exists(media_path):
                return await safe_edit(cb, _err("Ad Media Missing",
                    "<b>Please tap Edit Ad Message to re-upload your ad media.</b>"),
                    kb_mk_gads(uid))
            with open(media_path, "rb") as fh:
                photo_bytes = fh.read()

        client = await get_client(uid)
        if not client:
            return await safe_edit(cb, _err("Session Expired",
                "<b>Please re-connect your Telegram account in Access &amp; Subscription.</b>"),
                kb_account_required())

        sent = 0
        failed = 0
        slowmode = 0
        stopped = False
        stop_note = None
        flags = {"force_caption_split": False, "strip_custom_emoji": False}
        last_edit = asyncio.get_event_loop().time()

        await safe_edit(cb, build_mk_gads_progress(0, 0, 0, total), kb_mk_gads_stop())

        for idx, g in enumerate(groups, 1):
            if uid in MK_GA_STOP or load_settings()["paused"] or is_user_paused(uid) or is_user_banned(uid):
                stopped = True
                stop_note = "Stopped by user." if uid in MK_GA_STOP else "Paused by admin."
                break

            gid = int(g["id"])
            ah = int(g.get("access_hash") or 0)
            kind = g.get("kind") or "channel"
            gtitle = g.get("title") or str(gid)

            if kind == "channel" and ah:
                peer = InputPeerChannel(gid, ah)
            elif kind == "chat":
                peer = PeerChat(gid)
            else:
                peer = g.get("username") or gid

            ok_one = False
            for attempt in range(2):
                if uid in MK_GA_STOP:
                    break
                try:
                    await _send_telethon_payload(
                        client,
                        peer,
                        msg_type,
                        text,
                        tele_entities=tele_entities,
                        photo_bytes=photo_bytes,
                        file_name=file_name,
                        flags=flags,
                    )
                    ok_one = True
                    break
                except FloodWaitError as fw:
                    wait_s = min(int(fw.seconds) + 1, 60)
                    for _ in range(wait_s):
                        if uid in MK_GA_STOP or load_settings()["paused"] or is_user_paused(uid):
                            break
                        await asyncio.sleep(1)
                except SlowModeWaitError:
                    slowmode += 1
                    break
                except Exception as ex:
                    err_u = str(ex).upper()
                    if attempt == 0 and ("INVALID" in err_u or "CHANNEL_INVALID" in err_u or "PEER_ID_INVALID" in err_u):
                        try:
                            peer = await client.get_entity(g.get("username") or (PeerChannel(gid) if kind == "channel" else PeerChat(gid)))
                            continue
                        except Exception:
                            break
                    if "SLOWMODE" in err_u:
                        slowmode += 1
                    break

            if ok_one:
                sent += 1
                bump_counter(uid, "group_post", 1)
            else:
                failed += 1

            now = asyncio.get_event_loop().time()
            if (idx == 1 or idx % 5 == 0 or now - last_edit >= 3.0) and idx < total:
                last_edit = now
                try:
                    await safe_edit(cb, build_mk_gads_progress(sent, failed, slowmode, total, gtitle), kb_mk_gads_stop())
                except Exception:
                    pass

            if idx < total and uid not in MK_GA_STOP:
                await asyncio.sleep(delay_s + random.uniform(0.0, 2.5))

        latest = get_group_ads_cfg(uid)
        latest["total_sent"] = int(latest.get("total_sent", 0)) + sent
        latest["total_failed"] = int(latest.get("total_failed", 0)) + failed
        latest["runs"] = int(latest.get("runs", 0)) + 1
        save_group_ads_cfg(uid, latest)

        await safe_edit(
            cb,
            build_mk_gads_done(sent, failed, slowmode, total, stopped=stopped, note=stop_note),
            kb_mk_gads(uid),
        )
    except Exception as ex:
        try:
            await safe_edit(cb, _exc("Group Ads Error", ex), kb_mk_gads(uid))
        except Exception:
            pass
    finally:
        MK_GA_STOP.discard(uid)
        MK_GA_RUNNING.discard(uid)
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass

async def _send_ga_auto_notice(bot: Bot, uid: int, chat_id: int | None, text: str):
    target = chat_id or int(uid)
    try:
        await bot.send_message(chat_id=target, text=text, protect_content=is_protected())
    except Exception:
        pass

async def _ga_sleep(uid: int, seconds: float):
    """Sleep up to `seconds` in responsive chunks so pause/resume/edit/stop wake immediately."""
    uid = int(uid)
    ev = MK_GA_WAKE.setdefault(uid, asyncio.Event())
    deadline = time.time() + max(0.0, float(seconds))
    while True:
        rem = deadline - time.time()
        if rem <= 0:
            return
        if ev.is_set():
            ev.clear()
            return
        try:
            await asyncio.wait_for(ev.wait(), timeout=min(rem, 300.0))
            ev.clear()
            return
        except asyncio.TimeoutError:
            pass

async def _run_auto_ga_round(bot: Bot, uid: int) -> tuple[str, int, int, int]:
    """Run (or resume) a single scheduled Group Ads round with atomic mid-round checkpointing."""
    uid = int(uid)
    while uid in MK_GA_RUNNING:
        cfg_chk = get_group_ads_cfg(uid)
        if not cfg_chk["auto"].get("enabled"):
            return "stopped", 0, 0, 0
        await asyncio.sleep(2.0)

    MK_GA_RUNNING.add(uid)
    MK_GA_STOP.discard(uid)
    client = None
    sent = 0
    failed = 0
    slowmode = 0
    idx = 0
    groups = []
    paused_mid = False
    stopped_mid = False
    try:
        cfg = get_group_ads_cfg(uid)
        auto = cfg["auto"]
        if not auto.get("enabled"):
            return "stopped", 0, 0, 0
        groups = list(cfg.get("groups") or [])
        ad = cfg.get("ad") or {}
        msg_type = ad.get("msg_type")
        if not groups:
            auto["last_error"] = "No connected groups."
            auto["in_progress"] = False
            save_group_ads_cfg(uid, cfg)
            return "error", 0, 0, 0
        if not msg_type:
            auto["last_error"] = "No Ad Message set."
            auto["in_progress"] = False
            save_group_ads_cfg(uid, cfg)
            return "error", 0, 0, 0

        text = ad.get("text") or ""
        raw_ents = ad.get("entities") or []
        tele_entities = deserialize_telethon_entities(raw_ents) if raw_ents else None
        media_path = ad.get("media_path")
        file_name = ad.get("file_name")
        delay_s = max(MIN_GROUP_DELAY, float(cfg.get("delay", 5.0)))

        photo_bytes = None
        if msg_type != "text":
            if not media_path or not os.path.exists(media_path):
                auto["last_error"] = "Ad media file missing."
                auto["in_progress"] = False
                save_group_ads_cfg(uid, cfg)
                return "error", 0, 0, 0
            with open(media_path, "rb") as fh:
                photo_bytes = fh.read()

        client = await get_client(uid)
        if not client:
            auto["last_error"] = "Account session temporarily unavailable; will retry."
            save_group_ads_cfg(uid, cfg)
            return "transient_error", 0, 0, 0

        # Resume mid-round if recovering from restart or pause
        if auto.get("in_progress") and 0 <= int(auto.get("last_group_index", 0)) < len(groups):
            idx = int(auto.get("last_group_index", 0))
            sent = int(auto.get("cur_round_sent", 0))
            failed = int(auto.get("cur_round_failed", 0))
            slowmode = int(auto.get("cur_round_slowmode", 0))
        else:
            idx = 0
            sent = 0
            failed = 0
            slowmode = 0
            auto["in_progress"] = True
            auto["last_group_index"] = 0
            auto["cur_round_sent"] = 0
            auto["cur_round_failed"] = 0
            auto["cur_round_slowmode"] = 0
            auto["last_error"] = None
            save_group_ads_cfg(uid, cfg)

        flags = {"force_caption_split": False, "strip_custom_emoji": False}
        total = len(groups)

        while idx < total:
            if load_settings()["paused"] or is_user_paused(uid):
                paused_mid = True
                break
            if is_user_banned(uid) or not has_pro_access(uid) or not has_account(uid):
                stopped_mid = True
                break
            live_chk = get_group_ads_cfg(uid)
            live_auto = live_chk["auto"]
            if not live_auto.get("enabled") or uid in MK_GA_STOP:
                stopped_mid = True
                break
            stop_at = live_auto.get("stop_at")
            if stop_at is not None and time.time() >= float(stop_at):
                stopped_mid = True
                break

            g = groups[idx]
            gid = int(g["id"])
            ah = int(g.get("access_hash") or 0)
            kind = g.get("kind") or "channel"
            if kind == "channel" and ah:
                peer = InputPeerChannel(gid, ah)
            elif kind == "chat":
                peer = PeerChat(gid)
            else:
                peer = g.get("username") or gid

            ok_one = False
            for attempt in range(2):
                if load_settings()["paused"] or is_user_paused(uid) or uid in MK_GA_STOP:
                    break
                try:
                    await _send_telethon_payload(
                        client,
                        peer,
                        msg_type,
                        text,
                        tele_entities=tele_entities,
                        photo_bytes=photo_bytes,
                        file_name=file_name,
                        flags=flags,
                    )
                    ok_one = True
                    break
                except FloodWaitError as fw:
                    wait_s = min(int(fw.seconds) + 1, 60)
                    for _ in range(wait_s):
                        if load_settings()["paused"] or is_user_paused(uid) or uid in MK_GA_STOP:
                            break
                        await asyncio.sleep(1)
                except SlowModeWaitError:
                    slowmode += 1
                    break
                except Exception as ex:
                    err_u = str(ex).upper()
                    if attempt == 0 and ("INVALID" in err_u or "CHANNEL_INVALID" in err_u or "PEER_ID_INVALID" in err_u):
                        try:
                            peer = await client.get_entity(g.get("username") or (PeerChannel(gid) if kind == "channel" else PeerChat(gid)))
                            continue
                        except Exception:
                            break
                    if "SLOWMODE" in err_u:
                        slowmode += 1
                    break

            if load_settings()["paused"] or is_user_paused(uid):
                paused_mid = True
                break
            if uid in MK_GA_STOP:
                stopped_mid = True
                break

            if ok_one:
                sent += 1
            else:
                failed += 1
            idx += 1

            if idx % 5 == 0 or idx >= total:
                snap = get_group_ads_cfg(uid)
                snap["auto"]["last_group_index"] = idx
                snap["auto"]["cur_round_sent"] = sent
                snap["auto"]["cur_round_failed"] = failed
                snap["auto"]["cur_round_slowmode"] = slowmode
                save_group_ads_cfg(uid, snap)

            if idx < total:
                await asyncio.sleep(delay_s + random.uniform(0.0, 2.5))

        if paused_mid:
            snap = get_group_ads_cfg(uid)
            snap["auto"]["in_progress"] = True
            snap["auto"]["last_group_index"] = idx
            snap["auto"]["cur_round_sent"] = sent
            snap["auto"]["cur_round_failed"] = failed
            snap["auto"]["cur_round_slowmode"] = slowmode
            save_group_ads_cfg(uid, snap)
            return "paused", sent, failed, slowmode

        if stopped_mid:
            snap = get_group_ads_cfg(uid)
            snap["total_sent"] = int(snap.get("total_sent", 0)) + sent
            snap["total_failed"] = int(snap.get("total_failed", 0)) + failed
            snap["auto"]["in_progress"] = False
            snap["auto"]["last_group_index"] = 0
            snap["auto"]["cur_round_sent"] = 0
            snap["auto"]["cur_round_failed"] = 0
            snap["auto"]["cur_round_slowmode"] = 0
            save_group_ads_cfg(uid, snap)
            return "stopped", sent, failed, slowmode

        return "done", sent, failed, slowmode
    except asyncio.CancelledError:
        # Preserve mid-round checkpoint on server shutdown!
        try:
            snap = get_group_ads_cfg(uid)
            if snap["auto"].get("enabled"):
                snap["auto"]["in_progress"] = True
                snap["auto"]["last_group_index"] = idx
                snap["auto"]["cur_round_sent"] = sent
                snap["auto"]["cur_round_failed"] = failed
                snap["auto"]["cur_round_slowmode"] = slowmode
                save_group_ads_cfg(uid, snap)
        except Exception:
            pass
        raise
    except Exception as ex:
        try:
            snap = get_group_ads_cfg(uid)
            snap["auto"]["last_error"] = str(ex)[:150]
            snap["auto"]["in_progress"] = True
            snap["auto"]["last_group_index"] = idx
            snap["auto"]["cur_round_sent"] = sent
            snap["auto"]["cur_round_failed"] = failed
            snap["auto"]["cur_round_slowmode"] = slowmode
            save_group_ads_cfg(uid, snap)
        except Exception:
            pass
        return "transient_error", sent, failed, slowmode
    finally:
        MK_GA_STOP.discard(uid)
        MK_GA_RUNNING.discard(uid)
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass

async def _auto_group_ads_worker(bot: Bot, uid: int):
    """Persistent 24/7 Group Ads scheduler loop surviving pauses, errors, and server restarts."""
    uid = int(uid)
    wake_ev = MK_GA_WAKE.setdefault(uid, asyncio.Event())
    try:
        while True:
            cfg = get_group_ads_cfg(uid)
            auto = cfg["auto"]
            if not auto.get("enabled"):
                break
            if is_user_banned(uid) or not has_pro_access(uid) or not has_account(uid):
                auto["enabled"] = False
                auto["in_progress"] = False
                auto["last_error"] = "Disabled: access revoked, banned, or account disconnected."
                save_group_ads_cfg(uid, cfg)
                break

            # Wait silently while Bot is globally paused OR user is paused by Admin
            if load_settings()["paused"] or is_user_paused(uid):
                if load_settings()["paused"]:
                    bot_ev = _get_bot_resume_event()
                    bot_ev.clear()
                    t_bot = asyncio.create_task(bot_ev.wait())
                    t_wake = asyncio.create_task(wake_ev.wait())
                    try:
                        done, pending = await asyncio.wait({t_bot, t_wake}, timeout=60.0, return_when=asyncio.FIRST_COMPLETED)
                        for p_task in pending:
                            p_task.cancel()
                        if wake_ev.is_set():
                            wake_ev.clear()
                    except Exception:
                        t_bot.cancel()
                        t_wake.cancel()
                else:
                    await _ga_sleep(uid, 60.0)
                continue

            now_ts = time.time()
            stop_at = auto.get("stop_at")
            if stop_at is not None and now_ts >= float(stop_at):
                auto["enabled"] = False
                auto["in_progress"] = False
                auto["next_run_at"] = None
                auto["last_group_index"] = 0
                save_group_ads_cfg(uid, cfg)
                if auto.get("alerts", False):
                    await _send_ga_auto_notice(bot, uid, auto.get("notify_chat_id"), _q(
                        f"{emo('check','✅')} <b>AUTO GROUP ADS SCHEDULE FINISHED</b>\n{SEP}\n"
                        f"{emo('chart','📊')} <b>Total Auto Rounds:</b> <code>{auto.get('rounds_done', 0)}</code>\n"
                        f"{emo('gem','💎')} <b>Stopped at Scheduled Time:</b> <code>{_fmt_ist(stop_at)}</code>"
                    ))
                break

            # If waiting for next scheduled run (and not resuming a half-finished round)
            if not auto.get("in_progress"):
                next_run = auto.get("next_run_at")
                if next_run is None:
                    next_run = now_ts
                    auto["next_run_at"] = next_run
                    save_group_ads_cfg(uid, cfg)
                wait_s = float(next_run) - now_ts
                if wait_s > 0.5:
                    if stop_at is not None and float(next_run) >= float(stop_at):
                        auto["enabled"] = False
                        auto["in_progress"] = False
                        auto["next_run_at"] = None
                        save_group_ads_cfg(uid, cfg)
                        if auto.get("alerts", False):
                            await _send_ga_auto_notice(bot, uid, auto.get("notify_chat_id"), _q(
                                f"{emo('check','✅')} <b>AUTO GROUP ADS SCHEDULE COMPLETE</b>\n{SEP}\n"
                                f"{emo('chart','📊')} <b>Total Auto Rounds:</b> <code>{auto.get('rounds_done', 0)}</code>\n"
                                f"{emo('gem','💎')} <b>Schedule End Reached:</b> <code>{_fmt_ist(stop_at)}</code>"
                            ))
                        break
                    sleep_cap = min(wait_s, float(stop_at) - now_ts) if stop_at is not None else wait_s
                    await _ga_sleep(uid, sleep_cap)
                    continue

            # Ready to execute or resume round!
            status, s_cnt, f_cnt, sl_cnt = await _run_auto_ga_round(bot, uid)

            if status == "paused":
                continue
            if status == "stopped":
                break
            if status == "transient_error":
                await _ga_sleep(uid, 45.0)
                continue
            if status == "error":
                fresh = get_group_ads_cfg(uid)
                fresh["auto"]["enabled"] = False
                save_group_ads_cfg(uid, fresh)
                if fresh["auto"].get("alerts", False):
                    await _send_ga_auto_notice(bot, uid, fresh["auto"].get("notify_chat_id"), _err(
                        "Auto Group Ads Stopped",
                        f"<b>{html.escape(str(fresh['auto'].get('last_error') or 'Configuration incomplete.'))}</b>"
                    ))
                break

            # Round succeeded!
            finish_ts = time.time()
            fresh = get_group_ads_cfg(uid)
            f_auto = fresh["auto"]
            fresh["total_sent"] = int(fresh.get("total_sent", 0)) + s_cnt
            fresh["total_failed"] = int(fresh.get("total_failed", 0)) + f_cnt
            fresh["runs"] = int(fresh.get("runs", 0)) + 1
            f_auto["rounds_done"] = int(f_auto.get("rounds_done", 0)) + 1
            f_auto["last_run_at"] = finish_ts
            f_auto["last_round_sent"] = s_cnt
            f_auto["last_round_failed"] = f_cnt
            f_auto["last_round_slowmode"] = sl_cnt
            f_auto["in_progress"] = False
            f_auto["last_group_index"] = 0
            f_auto["cur_round_sent"] = 0
            f_auto["cur_round_failed"] = 0
            f_auto["cur_round_slowmode"] = 0
            f_auto["last_error"] = None

            gap_sec = max(30, int(f_auto.get("interval_sec") or 3600))
            next_ts = finish_ts + gap_sec
            f_stop = f_auto.get("stop_at")

            if f_stop is not None and (finish_ts >= float(f_stop) or next_ts >= float(f_stop)):
                f_auto["enabled"] = False
                f_auto["next_run_at"] = None
                save_group_ads_cfg(uid, fresh)
                if f_auto.get("alerts", False):
                    await _send_ga_auto_notice(bot, uid, f_auto.get("notify_chat_id"), _q(
                        f"{emo('check','✅')} <b>AUTO GROUP ADS FINISHED (ROUND #{f_auto['rounds_done']})</b>\n{SEP}\n"
                        f"{emo('check','✅')} <b>Last Round Sent:</b> <code>{s_cnt}</code> · <b>Failed:</b> <code>{f_cnt}</code>\n"
                        f"{emo('chart','📊')} <b>Total Auto Rounds:</b> <code>{f_auto['rounds_done']}</code>\n"
                        f"{emo('gem','💎')} <b>Scheduled Stop Time Reached:</b> <code>{_fmt_ist(f_stop)}</code>"
                    ))
                break

            f_auto["next_run_at"] = next_ts
            save_group_ads_cfg(uid, fresh)
            # Silent execution: round completion notifications are completely hidden/removed
            # to prevent chat flooding. Real-time stats are always available in the Auto Ads panel.
    except asyncio.CancelledError:
        raise
    except Exception as ex:
        try:
            err_cfg = get_group_ads_cfg(uid)
            err_cfg["auto"]["last_error"] = str(ex)[:140]
            save_group_ads_cfg(uid, err_cfg)
        except Exception:
            pass
    finally:
        cur_t = MK_GA_TASKS.get(uid)
        if cur_t is asyncio.current_task():
            MK_GA_TASKS.pop(uid, None)

async def ensure_user_group_ads_task(bot: Bot, uid: int):
    uid = int(uid)
    cfg = get_group_ads_cfg(uid)
    if not cfg["auto"].get("enabled"):
        return
    if is_user_banned(uid) or not has_pro_access(uid) or not has_account(uid):
        return
    existing = MK_GA_TASKS.get(uid)
    if existing and not existing.done():
        return
    MK_GA_TASKS[uid] = asyncio.create_task(_auto_group_ads_worker(bot, uid))

async def stop_user_group_ads(uid: int, disable_flag: bool = True):
    uid = int(uid)
    MK_GA_STOP.add(uid)
    if disable_flag:
        cfg = get_group_ads_cfg(uid)
        if cfg["auto"].get("enabled") or cfg["auto"].get("in_progress"):
            cfg["auto"]["enabled"] = False
            cfg["auto"]["in_progress"] = False
            cfg["auto"]["next_run_at"] = None
            cfg["auto"]["last_group_index"] = 0
            cfg["auto"]["cur_round_sent"] = 0
            cfg["auto"]["cur_round_failed"] = 0
            cfg["auto"]["cur_round_slowmode"] = 0
            save_group_ads_cfg(uid, cfg)
    _wake_user_ga(uid)
    t = MK_GA_TASKS.pop(uid, None)
    if t and not t.done() and t is not asyncio.current_task():
        t.cancel()
        try:
            await t
        except Exception:
            pass

async def restore_group_ads_tasks(bot: Bot):
    """Automatically resume all active Auto Group Ads schedules across server restarts & unpauses."""
    users = load_users()
    for uid_str, info in users.items():
        try:
            uid = int(uid_str)
        except ValueError:
            continue
        if not isinstance(info, dict):
            continue
        ga = info.get("group_ads")
        if not isinstance(ga, dict):
            continue
        auto = ga.get("auto")
        if not isinstance(auto, dict) or not auto.get("enabled"):
            continue
        if info.get("banned") or not has_pro_access(uid) or not has_account(uid):
            # Keep user paused schedules intact; disable banned/revoked accounts cleanly
            if info.get("paused") and not info.get("banned") and has_account(uid):
                await ensure_user_group_ads_task(bot, uid)
            else:
                await stop_user_group_ads(uid, disable_flag=True)
            continue
        await ensure_user_group_ads_task(bot, uid)

async def _supervisor_loop(bot: Bot):
    """Self-healing 30s watchdog ensuring Auto Group Ads & Auto Reply stay alive, and halts polling cleanly if token is banned/revoked."""
    while True:
        try:
            await asyncio.sleep(30.0)
            heartbeat_instance_lock()
            try:
                await _reap_stale_leases(900.0)
            except Exception:
                pass
            if load_settings()["paused"]:
                continue

            # Token health check: stop polling immediately if Telegram revokes or bans token
            try:
                await bot.get_me()
            except TelegramUnauthorizedError:
                print("\n" + "=" * 65)
                print("🛑 [Watchdog] Bot token was revoked or banned by Telegram (HTTP 401)!")
                print("   Stopping polling immediately to protect your server IP from being blocked.")
                print("   👉 Create a new bot token via @BotFather and update BOT_TOKEN.")
                print("=" * 65 + "\n")
                try:
                    await dp.stop_polling()
                except Exception:
                    pass
                break
            except Exception as e:
                if "unauthorized" in str(e).lower():
                    print("\n🛑 [Watchdog] Unauthorized token detected! Stopping polling...")
                    try:
                        await dp.stop_polling()
                    except Exception:
                        pass
                    break

            await restore_group_ads_tasks(bot)
            # Re-attach any missing Auto Reply handlers cleanly
            users = load_users()
            for uid_str, info in users.items():
                try:
                    uid = int(uid_str)
                except ValueError:
                    continue
                if not isinstance(info, dict) or info.get("banned") or info.get("paused"):
                    continue
                ar = info.get("auto_reply")
                if isinstance(ar, dict) and ar.get("enabled") and ar.get("rules"):
                    if has_pro_access(uid) and has_account(uid) and not is_auto_reply_running(uid):
                        try:
                            await start_auto_reply(uid)
                        except Exception:
                            pass
        except asyncio.CancelledError:
            break
        except Exception:
            pass

async def handle_mk_input(msg: Message, bot: Bot):
    uid = msg.from_user.id
    state = MK_STATE.get(uid)
    if not state:
        return
    if not has_pro_access(uid):
        MK_STATE.pop(uid, None)
        return await safe_answer(msg, build_verify("denied"), reply_markup=_back_main())

    step = state.get("step")
    if step == "ga_add":
        raw = (msg.text or "").strip()
        if not raw:
            return await safe_answer(msg, _err("Empty Input",
                "<b>Send one or more group links, @usernames, or group IDs.</b>"),
                reply_markup=kb_mk_cancel("mk:gads"))
        return await _add_mk_group_links(msg, uid, raw)

    if step == "ga_setmsg":
        msg_type, text, entities, file_id, file_name = _extract_cm_media_input(msg)
        if not msg_type:
            return await safe_answer(msg, _err("Invalid Ad Content",
                "<b>Send text, photo, video, GIF, or file + caption (Quote, Expandable Quote &amp; Premium Emojis supported).</b>"),
                reply_markup=kb_mk_cancel("mk:gads"))

        cfg = get_group_ads_cfg(uid)
        old_path = (cfg.get("ad") or {}).get("media_path")
        new_path = None
        if msg_type != "text" and file_id:
            os.makedirs(MK_MEDIA_DIR, exist_ok=True)
            ext = os.path.splitext(file_name or "")[1] or (".jpg" if msg_type == "photo" else ".mp4")
            ext = re.sub(r"[^A-Za-z0-9.]", "", ext)[:10] or ".bin"
            ts_tag = int(datetime.now(timezone.utc).timestamp() * 1000) % 100000
            new_path = os.path.join(MK_MEDIA_DIR, f"{uid}_gads_{ts_tag}{ext}")
            try:
                await bot.download(file=file_id, destination=new_path)
            except Exception as ex:
                return await safe_answer(msg, _exc("Failed to Save Ad Media", ex), reply_markup=kb_mk_cancel("mk:gads"))

        if old_path and old_path != new_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass

        cfg["ad"] = {
            "msg_type": msg_type,
            "text": text,
            "entities": serialize_entities(entities),
            "media_path": new_path,
            "file_name": file_name,
        }
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        return await safe_answer(msg, build_mk_gads_panel(uid), reply_markup=kb_mk_gads(uid))

    if step == "ga_set_start":
        parsed, err = _parse_start_input(msg.text or "")
        if err:
            return await safe_answer(msg, _err("Invalid Start Time", err), reply_markup=kb_mk_ga_start_opts())
        cfg = get_group_ads_cfg(uid)
        cfg["auto"].update(parsed)
        if cfg["auto"].get("enabled"):
            start_ts, stop_ts, w_err = _compute_schedule_window(cfg["auto"])
            if w_err:
                return await safe_answer(msg, _err("Schedule Conflict", w_err), reply_markup=kb_mk_ga_start_opts())
            cfg["auto"]["start_at"] = start_ts
            cfg["auto"]["stop_at"] = stop_ts
            if not cfg["auto"].get("in_progress"):
                cfg["auto"]["next_run_at"] = start_ts
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        return await safe_answer(msg, build_mk_ga_auto(uid), reply_markup=kb_mk_ga_auto(uid))

    if step == "ga_set_stop":
        parsed, err = _parse_stop_input(msg.text or "")
        if err:
            return await safe_answer(msg, _err("Invalid Stop Time", err), reply_markup=kb_mk_ga_stop_opts())
        cfg = get_group_ads_cfg(uid)
        cfg["auto"].update(parsed)
        if cfg["auto"].get("enabled"):
            base_start = cfg["auto"].get("start_at") or time.time()
            if parsed["stop_mode"] == "forever":
                cfg["auto"]["stop_at"] = None
            elif parsed["stop_mode"] == "dur":
                cfg["auto"]["stop_at"] = float(base_start) + int(parsed["duration_sec"])
            else:
                cfg["auto"]["stop_at"] = parsed["stop_at"]
            if cfg["auto"]["stop_at"] is not None and float(cfg["auto"]["stop_at"]) <= time.time() + 10:
                return await safe_answer(msg, _err("Invalid Stop Time", "Stop time must be in the future compared to current campaign start."), reply_markup=kb_mk_ga_stop_opts())
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        return await safe_answer(msg, build_mk_ga_auto(uid), reply_markup=kb_mk_ga_auto(uid))

    if step == "ga_set_gap":
        sec, err = _parse_gap_input(msg.text or "")
        if err:
            return await safe_answer(msg, _err("Invalid Gap Interval", err), reply_markup=kb_mk_ga_gap_opts())
        cfg = get_group_ads_cfg(uid)
        cfg["auto"]["interval_sec"] = sec
        if cfg["auto"].get("enabled") and not cfg["auto"].get("in_progress"):
            base = cfg["auto"].get("last_run_at") or time.time()
            cfg["auto"]["next_run_at"] = max(time.time(), float(base) + sec) if cfg["auto"].get("last_run_at") else cfg["auto"].get("next_run_at")
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        return await safe_answer(msg, build_mk_ga_auto(uid), reply_markup=kb_mk_ga_auto(uid))

@dp.callback_query(F.data.startswith("mk:"))
async def cb_marketing(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    if load_settings()["paused"] and uid != ADMIN_ID:
        await cb.answer()
        return await safe_edit(cb, _q(f"{emo('gear','🔧')} <b>Bot is under maintenance.</b>\n<b>Please try again later.</b>"))
    if not await ensure_user_allowed(cb, is_cb=True):
        return
    if not await ensure_fsub(bot, cb, is_cb=True):
        await cb.answer()
        return
    if not has_pro_access(uid):
        await cb.answer()
        return await run_verification(cb)

    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"

    if action == "ga_stop":
        MK_GA_STOP.add(uid)
        return await cb.answer("Stopping Group Ads...", show_alert=False)

    if not has_account(uid):
        await cb.answer()
        reset_flows(uid)
        return await safe_edit(cb, build_account_required(), kb_account_required())

    if action == "cads":
        await cb.answer()
        MK_STATE.pop(uid, None)
        return await safe_edit(cb, build_mk_coming_soon("Channel Ads"), kb_mk_coming_soon())

    if action == "gads":
        await cb.answer()
        MK_STATE.pop(uid, None)
        return await safe_edit(cb, build_mk_gads_panel(uid), kb_mk_gads(uid))

    if action == "ga_auto":
        await cb.answer()
        MK_STATE.pop(uid, None)
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_set_start":
        await cb.answer()
        MK_STATE[uid] = {"step": "ga_set_start"}
        return await safe_edit(cb, build_mk_ga_start_prompt(uid), kb_mk_ga_start_opts())

    if action == "ga_start_val" and len(parts) > 2:
        val = parts[2]
        cfg = get_group_ads_cfg(uid)
        if val == "now":
            cfg["auto"]["start_mode"] = "now"
            cfg["auto"]["start_offset_sec"] = 0
            cfg["auto"]["start_at"] = None
        else:
            sec = max(60, int(val))
            cfg["auto"]["start_mode"] = "delay"
            cfg["auto"]["start_offset_sec"] = sec
            cfg["auto"]["start_at"] = None
        if cfg["auto"].get("enabled"):
            start_ts, stop_ts, w_err = _compute_schedule_window(cfg["auto"])
            if w_err:
                return await cb.answer(w_err[:180], show_alert=True)
            cfg["auto"]["start_at"] = start_ts
            cfg["auto"]["stop_at"] = stop_ts
            if not cfg["auto"].get("in_progress"):
                cfg["auto"]["next_run_at"] = start_ts
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        await cb.answer(f"Start Time: {_describe_start_cfg(cfg['auto'])}")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_set_stop":
        await cb.answer()
        MK_STATE[uid] = {"step": "ga_set_stop"}
        return await safe_edit(cb, build_mk_ga_stop_prompt(uid), kb_mk_ga_stop_opts())

    if action == "ga_stop_val" and len(parts) > 2:
        val = parts[2]
        cfg = get_group_ads_cfg(uid)
        if val == "forever":
            cfg["auto"]["stop_mode"] = "forever"
            cfg["auto"]["duration_sec"] = 0
            cfg["auto"]["stop_at"] = None
        else:
            sec = max(60, int(val))
            cfg["auto"]["stop_mode"] = "dur"
            cfg["auto"]["duration_sec"] = sec
            if cfg["auto"].get("enabled"):
                base = cfg["auto"].get("start_at") or time.time()
                cfg["auto"]["stop_at"] = float(base) + sec
            else:
                cfg["auto"]["stop_at"] = None
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        await cb.answer(f"Stop Time: {_describe_stop_cfg(cfg['auto'])}")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_set_gap":
        await cb.answer()
        MK_STATE[uid] = {"step": "ga_set_gap"}
        return await safe_edit(cb, build_mk_ga_gap_prompt(uid), kb_mk_ga_gap_opts())

    if action == "ga_gap_val" and len(parts) > 2:
        sec = max(30, int(parts[2]))
        cfg = get_group_ads_cfg(uid)
        cfg["auto"]["interval_sec"] = sec
        if cfg["auto"].get("enabled") and not cfg["auto"].get("in_progress") and cfg["auto"].get("last_run_at"):
            cfg["auto"]["next_run_at"] = max(time.time(), float(cfg["auto"]["last_run_at"]) + sec)
        save_group_ads_cfg(uid, cfg)
        MK_STATE.pop(uid, None)
        _wake_user_ga(uid)
        await cb.answer(f"Gap set: {_format_duration_human(sec)}")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_auto_alerts":
        cfg = get_group_ads_cfg(uid)
        cfg["auto"]["alerts"] = not bool(cfg["auto"].get("alerts", False))
        save_group_ads_cfg(uid, cfg)
        await cb.answer(f"Notifications: {'ON' if cfg['auto']['alerts'] else 'OFF (Silent)'}")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_auto_start":
        cfg = get_group_ads_cfg(uid)
        if not cfg["groups"]:
            return await cb.answer("Connect at least 1 group first (Sync All Account Groups or Add Group Links).", show_alert=True)
        if not (cfg.get("ad") or {}).get("msg_type"):
            return await cb.answer("Set your Ad Message first!", show_alert=True)
        start_ts, stop_ts, err = _compute_schedule_window(cfg["auto"])
        if err:
            return await cb.answer(err.replace("<code>", "").replace("</code>", "")[:190], show_alert=True)
        cfg["auto"]["enabled"] = True
        cfg["auto"]["start_at"] = start_ts
        cfg["auto"]["stop_at"] = stop_ts
        cfg["auto"]["next_run_at"] = start_ts
        cfg["auto"]["in_progress"] = False
        cfg["auto"]["last_group_index"] = 0
        cfg["auto"]["cur_round_sent"] = 0
        cfg["auto"]["cur_round_failed"] = 0
        cfg["auto"]["cur_round_slowmode"] = 0
        cfg["auto"]["last_error"] = None
        cfg["auto"]["notify_chat_id"] = cb.message.chat.id
        save_group_ads_cfg(uid, cfg)
        MK_GA_STOP.discard(uid)
        await ensure_user_group_ads_task(bot, uid)
        _wake_user_ga(uid)
        await cb.answer("Auto Group Ads STARTED!", show_alert=False)
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_auto_stop":
        await stop_user_group_ads(uid, disable_flag=True)
        await cb.answer("Auto Group Ads STOPPED.")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_auto_run_now":
        cfg = get_group_ads_cfg(uid)
        if not cfg["auto"].get("enabled"):
            return await cb.answer("Start Auto Ads first.", show_alert=True)
        if uid in MK_GA_RUNNING or cfg["auto"].get("in_progress"):
            return await cb.answer("A round is already sending right now!", show_alert=True)
        cfg["auto"]["next_run_at"] = time.time()
        save_group_ads_cfg(uid, cfg)
        await ensure_user_group_ads_task(bot, uid)
        _wake_user_ga(uid)
        await cb.answer("Triggering round right now...")
        return await safe_edit(cb, build_mk_ga_auto(uid), kb_mk_ga_auto(uid))

    if action == "ga_sync":
        await cb.answer("Syncing all account groups...")
        MK_STATE.pop(uid, None)
        return await _sync_mk_account_groups(cb, uid)

    if action == "ga_add":
        await cb.answer()
        MK_STATE[uid] = {"step": "ga_add"}
        return await safe_edit(cb, build_mk_gads_add_prompt(), kb_mk_cancel("mk:gads"))

    if action == "ga_setmsg":
        await cb.answer()
        MK_STATE[uid] = {"step": "ga_setmsg"}
        return await safe_edit(cb, build_mk_gads_setmsg_prompt(), kb_mk_cancel("mk:gads"))

    if action == "ga_speed":
        cfg = get_group_ads_cfg(uid)
        cfg["delay"] = _mk_next_delay(cfg["delay"])
        save_group_ads_cfg(uid, cfg)
        await cb.answer(f"Speed set to {_mk_speed_label(cfg['delay'])}")
        return await safe_edit(cb, build_mk_gads_panel(uid), kb_mk_gads(uid))

    if action == "ga_list":
        await cb.answer()
        MK_STATE.pop(uid, None)
        page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        cfg = get_group_ads_cfg(uid)
        return await safe_edit(cb, build_mk_gads_list(cfg["groups"], page), kb_mk_gads_list(cfg["groups"], page))

    if action == "ga_grp" and len(parts) > 2:
        gid = parts[2]
        page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        cfg = get_group_ads_cfg(uid)
        for g in cfg["groups"]:
            if str(g.get("id")) == gid:
                await cb.answer()
                return await safe_edit(cb, build_mk_gads_group_detail(g), kb_mk_gads_group_detail(gid, page))
        await cb.answer("Group not found.", show_alert=True)
        return await safe_edit(cb, build_mk_gads_list(cfg["groups"], page), kb_mk_gads_list(cfg["groups"], page))

    if action == "ga_del" and len(parts) > 2:
        gid = parts[2]
        page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        cfg = get_group_ads_cfg(uid)
        cfg["groups"] = [g for g in cfg["groups"] if str(g.get("id")) != gid]
        save_group_ads_cfg(uid, cfg)
        await cb.answer("Group removed.")
        return await safe_edit(cb, build_mk_gads_list(cfg["groups"], page), kb_mk_gads_list(cfg["groups"], page))

    if action == "ga_clear_ask":
        cfg = get_group_ads_cfg(uid)
        if not cfg["groups"]:
            return await cb.answer("No groups connected to clear.", show_alert=True)
        await cb.answer()
        return await safe_edit(cb, _q(
            f"{emo('fire','⚠️')} <b>CLEAR ALL CONNECTED GROUPS?</b>\n{SEP}\n"
            f"<b>This will remove all</b> <code>{len(cfg['groups'])}</code> <b>connected groups from Group Ads.</b>\n"
            f"<i>Your Telegram account will NOT leave any groups.</i>"
        ), kb_mk_gads_clear_confirm())

    if action == "ga_clear_go":
        cfg = get_group_ads_cfg(uid)
        cfg["groups"] = []
        save_group_ads_cfg(uid, cfg)
        await cb.answer("All groups cleared.")
        return await safe_edit(cb, build_mk_gads_panel(uid), kb_mk_gads(uid))

    if action == "ga_confirm":
        cfg = get_group_ads_cfg(uid)
        if not cfg["groups"]:
            return await cb.answer("Connect at least 1 group first (Sync All Account Groups or Add Group Links).", show_alert=True)
        if not (cfg.get("ad") or {}).get("msg_type"):
            return await cb.answer("Set your Ad Message first!", show_alert=True)
        await cb.answer()
        return await safe_edit(cb, build_mk_gads_confirm(uid), kb_mk_gads_confirm())

    if action == "ga_go":
        if uid in MK_GA_RUNNING:
            return await cb.answer("Group Ads campaign is already running!", show_alert=True)
        await cb.answer("Starting Group Ads campaign...")
        asyncio.create_task(_execute_mk_group_ads(cb, uid))
        return

    await cb.answer()
    return await safe_edit(cb, build_marketing_hub(uid), kb_marketing_hub(uid))

# ── ENTRY ──
@dp.errors()
async def _global_error_handler(event, exception=None, **kwargs):
    exc = exception or getattr(event, "exception", None)
    if isinstance(exc, TelegramUnauthorizedError) or (exc and "unauthorized" in str(exc).lower()):
        print("\n" + "=" * 65)
        print("🛑 [CRITICAL ERROR] TelegramUnauthorizedError caught in dispatcher!")
        print("   Telegram has revoked this bot token (HTTP 401 Unauthorized).")
        print("   Halting polling immediately to prevent IP or bot bans.")
        print("=" * 65 + "\n")
        try:
            await dp.stop_polling()
        except Exception:
            pass
        return True
    return False

async def _deferred_restore(bot: Bot, delay: float = 40.0):
    """Re-attach background engines only after polling is stable.

    Reconnecting every stored user session immediately on boot is what makes
    Telegram kill the authorization when a host restarts in a loop."""
    try:
        await asyncio.sleep(delay)
        if load_settings()["paused"]:
            return
        await restore_auto_reply_tasks()
        await restore_group_ads_tasks(bot)
    except asyncio.CancelledError:
        raise
    except Exception as ex:
        print(f"[guard] deferred restore failed: {str(ex)[:160]}")

async def main():
    global BOT_USERNAME, _BOT_MTPROTO, _SUPERVISOR_TASK
    try:
        bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

        # ── Validate MTProto credentials before anything else ──
        if not API_ID or not API_HASH:
            print("\n" + "=" * 66)
            print("🛑 API_ID / API_HASH are missing.")
            print("   Create an app at https://my.telegram.org -> API development tools")
            print("   and set API_ID / API_HASH (or TELEGRAM_API_ID / TELEGRAM_API_HASH).")
            print("=" * 66 + "\n")
            return
        if int(API_ID) == 36035817:
            print("\n" + "=" * 66)
            print("⚠️  You are still using the OLD api_id 36035817.")
            print("   Telegram now answers 'api_id/api_hash combination is invalid' for it,")
            print("   so phone login and session login will FAIL.")
            print("   👉 Create your own app at https://my.telegram.org and set")
            print("      API_ID / API_HASH at the top of this file.")
            print("=" * 66 + "\n")

        # Pre-validate token BEFORE starting polling: prevents endless retry loop
        try:
            me = await bot.get_me()
        except TelegramUnauthorizedError as ue:
            print("\n" + "=" * 65)
            print("🛑 [CRITICAL ERROR] TelegramUnauthorizedError (HTTP 401 Unauthorized)")
            print(f"   Telegram server says: {ue}")
            print(f"   BOT_TOKEN prefix: {BOT_TOKEN[:12]}...")
            print("   The bot token is INVALID, REVOKED, or BANNED by Telegram!")
            print("   Polling has NOT started to prevent IP bans or repeated failed requests.")
            print("   👉 ACTION REQUIRED: Obtain a fresh bot token from @BotFather")
            print("      and update BOT_TOKEN at the top of main_bot_updated.py.")
            print("=" * 65 + "\n")
            return
        except Exception as e:
            if "unauthorized" in str(e).lower():
                print("\n" + "=" * 65)
                print(f"🛑 [CRITICAL ERROR] Unauthorized bot token: {e}")
                print("   Polling halted to prevent IP ban.")
                print("=" * 65 + "\n")
                return
            raise

        if me.username:
            BOT_USERNAME = me.username

        # ── Single-instance guard (anti "logged out on all devices") ──
        if not acquire_instance_lock():
            return

        await bot.delete_webhook(drop_pending_updates=False)
        _get_bot_resume_event()
        asyncio.create_task(_deferred_restore(bot))
        _SUPERVISOR_TASK = asyncio.create_task(_supervisor_loop(bot))
        print(f"🤖 Bot running as @{me.username}  (id={me.id})")
        print(f"🛡  Single-instance lock : {INSTANCE_LOCK_FILE} (pid={os.getpid()})")
        print(f"🛡  Daily cold-DM quota  : {MAX_DAILY_COLD_DMS} per account")
        print(f"🛡  Daily group-post cap : {MAX_DAILY_GROUP_POSTS} per account")
        print(f"🛡  DM / group pacing    : {MIN_DM_DELAY}s / {MIN_GROUP_DELAY}s (+ jitter)")
        if not (BOT_API_ID and BOT_API_HASH):
            print("⚠️  BOT_API_ID / BOT_API_HASH not set - MTProto username lookup disabled.")

        try:
            await dp.start_polling(
                bot,
                allowed_updates=["message", "callback_query", "chat_join_request", "chat_member", "my_chat_member"],
            )
        except TelegramUnauthorizedError as ue:
            print("\n" + "=" * 65)
            print("🛑 [CRITICAL ERROR] TelegramUnauthorizedError occurred during polling:")
            print(f"   {ue}")
            print("   Stopped polling immediately to protect IP and account.")
            print("=" * 65 + "\n")
    except Exception as e:
        print("=" * 50)
        print("CRITICAL ERROR ON STARTUP:")
        print(e)
        import traceback
        traceback.print_exc()
        print("=" * 50)
        await asyncio.sleep(10)
    finally:
        if _SUPERVISOR_TASK is not None and not _SUPERVISOR_TASK.done():
            _SUPERVISOR_TASK.cancel()
            try:
                await _SUPERVISOR_TASK
            except Exception:
                pass
            _SUPERVISOR_TASK = None
        pending_ga = [t for t in list(MK_GA_TASKS.values()) if t and not t.done()]
        for t in pending_ga:
            t.cancel()
        if pending_ga:
            await asyncio.gather(*pending_ga, return_exceptions=True)
        MK_GA_TASKS.clear()
        await close_all_user_clients()
        if _BOT_MTPROTO is not None:
            try:
                await _BOT_MTPROTO.disconnect()
            except Exception:
                pass
            _BOT_MTPROTO = None
        release_instance_lock()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print("Fatal error outside main:")
        print(e)
        import traceback
        traceback.print_exc()
        time.sleep(30)