import random, time, re, json, os, requests
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, JobQueue
from datetime import datetime, timedelta

BOT_TOKEN = "8358728504:AAFxltusGe1TpY5_3fKeFZw-AaKxMzzTtok"
GITHUB_URL = "https://raw.githubusercontent.com/AL3ATEL/TXT-bot-telegram-/refs/heads/main/sentences.txt"
REPEAT_WORDS = ["صمت","صوف","سين","عين","جيم","كتب","خبر","حلم","جمل","تعب","حسد","نار","برد","علي","عمر","قطر","درب","خطر","علم","صوت","صعب","سهل","حول","وبر","شرب","اكل","وقت","لون","ورد","bصر","سبع","عشر","دوم","ان","كيف","كان","عسل"]
CHAR_MAP = {'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ئ':'ي','ؤ':'و','ٱ':'ا','ٳ':'ا'}

MAX_WPM_TEXT = 220
MAX_WPM_REPEAT = 320
SPEED_VIOLATIONS = {}
BANNED_USERS = set()
ADMIN_IDS = {5562144078}
OWNER_ID = 5562144078  # إضافة معرف المالك
NEW_USERS_TRACKING = set()
AWARDS_FILE = "user_awards.json"
user_data, used_texts, used_repeat_patterns = {}, {}, {}
weekly_leaderboard_text, weekly_leaderboard_repeat, weekly_user_best_scores, leaderboard_reset_date = [], [], {}, None

BOT_STATS = {
    "total_messages_sent": 0,
    "yesterday_messages": 0,
    "today_messages": 0,
    "total_users": 0,
    "daily_users": set(),
    "last_reset_date": datetime.now().date()
}

# نظام الجولات الجماعية
ACTIVE_ROUNDS = {}
ROUND_PARTICIPANTS = {}

class GitHubManager:
    def __init__(self, url):
        self.url = url
        self.sentences = []
        self.last = 0
        self.cache = 3600
    
    def load(self):
        try:
            r = requests.get(self.url, timeout=10)
            if r.status_code == 200:
                self.sentences = [l.strip() for l in r.text.split('\n') if l.strip()]
                self.last = time.time()
                return True
        except:
            pass
        return False
    
    def get_random_sentence(self):
        if not self.sentences or time.time() - self.last > self.cache:
            if not self.load():
                return "جرب مرة أخرى هناك مشكلة في الاتصال"
        return random.choice(self.sentences) if self.sentences else "لا توجد جمل متاحة حالياً"

github_manager = GitHubManager(GITHUB_URL)

def load_awards():
    global USER_AWARDS
    if os.path.exists(AWARDS_FILE):
        try:
            with open(AWARDS_FILE, 'r', encoding='utf-8') as f:
                USER_AWARDS = {int(k): v for k, v in json.load(f).items()}
        except:
            USER_AWARDS = {}
    else:
        USER_AWARDS = {}

def save_awards():
    try:
        json.dump(USER_AWARDS, open(AWARDS_FILE, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    except:
        pass

def update_message_stats():
    global BOT_STATS
    today = datetime.now().date()
    
    if today != BOT_STATS["last_reset_date"]:
        BOT_STATS["yesterday_messages"] = BOT_STATS["today_messages"]
        BOT_STATS["today_messages"] = 0
        BOT_STATS["daily_users"] = set()
        BOT_STATS["last_reset_date"] = today
    
    BOT_STATS["total_messages_sent"] += 1
    BOT_STATS["today_messages"] += 1

def update_user_stats(user_id):
    global BOT_STATS
    if user_id not in user_data:
        BOT_STATS["total_users"] += 1
    BOT_STATS["daily_users"].add(user_id)

def is_admin(uid):
    return uid in ADMIN_IDS

def is_owner(uid):
    return uid == OWNER_ID

def ban_user(uid):
    BANNED_USERS.add(uid)
    user_data.pop(uid, None)
    used_texts.pop(uid, None)
    used_repeat_patterns.pop(uid, None)
    SPEED_VIOLATIONS.pop(uid, None)

def unban_user(uid):
    BANNED_USERS.discard(uid)
    SPEED_VIOLATIONS.pop(uid, None)

def check_speed_violation(uid, wpm, test_type):
    max_wpm = MAX_WPM_TEXT if test_type == 'text' else MAX_WPM_REPEAT
    
    if wpm > max_wpm:
        if uid not in SPEED_VIOLATIONS:
            SPEED_VIOLATIONS[uid] = 1
            return "warning"
        else:
            SPEED_VIOLATIONS[uid] += 1
            if SPEED_VIOLATIONS[uid] >= 2:
                ban_user(uid)
                return "banned"
            return "final_warning"
    return "ok"

async def forward_user_message_to_admin(update: Update, ctx, is_new=False):
    u = update.message.from_user
    info = f"مستخدم جديد: {u.first_name or 'بدون اسم'}\nID: {u.id}\n@{u.username or 'لا يوجد'}"
    msg = f"مستخدم جديد!\n{info}" if is_new else f"رسالة:\n{info}\n{update.message.text}"
    for a in ADMIN_IDS:
        try:
            await ctx.bot.send_message(a, msg)
        except:
            pass

def add_user_award(uid, name, uname, type, pos, wpm, week):
    if uid not in USER_AWARDS:
        USER_AWARDS[uid] = []
    USER_AWARDS[uid].append({
        'award_text': f"الجائزة {pos} {type} للأسبوع {week} بسرعة {wpm:.1f} WPM",
        'type': type,
        'position': pos,
        'wpm': wpm,
        'week_range': week,
        'username': uname or 'لايوجد',
        'user_name': name,
        'date_awarded': datetime.now().strftime("%Y/%m/%d")
    })
    save_awards()

def get_user_awards(uid):
    return USER_AWARDS.get(uid, [])

def normalize_text(t):
    return re.sub(r'\s+', ' ', ''.join(CHAR_MAP.get(c, c) for c in re.sub(r'[\u064B-\u065F\u0670]', '', t))).strip()

def texts_match(o, u):
    return normalize_text(o.replace('≈', '').strip()) == normalize_text(u)

def get_unique_text_for_user(uid):
    t = github_manager.get_random_sentence()
    print(f"جملة للمستخدم {uid}: {t}")
    return t

def generate_unique_repeat_pattern(uid):
    if uid not in used_repeat_patterns:
        used_repeat_patterns[uid] = set()
    
    for _ in range(100):
        w = random.sample(REPEAT_WORDS, 4)
        p = []
        k = []
        for word in w:
            c = random.randint(2, 4)
            p.append(f"{word}({c})")
            k.append(f"{word}_{c}")
        k2 = "|".join(k)
        if k2 not in used_repeat_patterns[uid]:
            used_repeat_patterns[uid].add(k2)
            return " ".join(p)
    
    used_repeat_patterns[uid] = set()
    return generate_unique_repeat_pattern(uid)

def validate_repeat_text(e, u):
    m = re.findall(r'(\S+)\((\d+)\)', e)
    w = u.split()
    t = sum(int(c) for _, c in m)
    
    if len(w) != t:
        return False, f"عدد الكلمات غير صحيح. المفترض: {t}، المكتوب: {len(w)}"
    
    i = 0
    for word, count in m:
        ew = normalize_text(word)
        c = int(count)
        for j in range(i, i + c):
            if j >= len(w) or normalize_text(w[j]) != ew:
                return False, f"الكلمة '{w[j]}' يجب أن تكون '{word}'"
        i += c
    
    return True, ""

def initialize_weekly_leaderboard():
    global weekly_leaderboard_text, weekly_leaderboard_repeat, weekly_user_best_scores, leaderboard_reset_date
    weekly_leaderboard_text, weekly_leaderboard_repeat, weekly_user_best_scores = [], [], {}
    leaderboard_reset_date = datetime.now()

def should_reset_weekly_leaderboard():
    global leaderboard_reset_date
    if leaderboard_reset_date is None:
        initialize_weekly_leaderboard()
        return True
    return (datetime.now() - leaderboard_reset_date).days >= 7

def get_week_range():
    t = datetime.now()
    s = t - timedelta(days=t.weekday())
    e = s + timedelta(days=6)
    return s.strftime("%Y/%m/%d"), e.strftime("%Y/%m/%d")

def update_weekly_leaderboard(uid, un, w, tt):
    global weekly_leaderboard_text, weekly_leaderboard_repeat
    k = f"{uid}_{tt}"
    
    if k not in weekly_user_best_scores or w > weekly_user_best_scores[k]['wpm']:
        weekly_user_best_scores[k] = {
            'user_id': uid,
            'user_name': un,
            'wpm': w,
            'test_type': tt
        }
    
    t = [s for s in weekly_user_best_scores.values() if s['test_type'] == 'text']
    r = [s for s in weekly_user_best_scores.values() if s['test_type'] == 'repeat']
    
    weekly_leaderboard_text = sorted(t, key=lambda x: x['wpm'], reverse=True)
    weekly_leaderboard_repeat = sorted(r, key=lambda x: x['wpm'], reverse=True)

async def show_weekly_leaderboard(u, c):
    if not weekly_leaderboard_text and not weekly_leaderboard_repeat:
        await u.message.reply_text("لا توجد نتائج بعد")
        return
    
    ws, we = get_week_range()
    m = f"قائمة أسرع الناس لهذا الأسبوع {ws} إلى {we}\n\nأسرع 5 في الجمل:\n"
    
    for i, s in enumerate(weekly_leaderboard_text[:5], 1):
        medal = '1.' if i == 1 else '2.' if i == 2 else '3.' if i == 3 else f'{i}.'
        m += f"{medal} {s['user_name']}: {s['wpm']:.1f} WPM\n"
    
    m += "\n" + "=" * 35 + "\n\nأسرع 5 في التكرار:\n"
    
    for i, s in enumerate(weekly_leaderboard_repeat[:5], 1):
        medal = '1.' if i == 1 else '2.' if i == 2 else '3.' if i == 3 else f'{i}.'
        m += f"{medal} {s['user_name']}: {s['wpm']:.1f} WPM\n"
    
    nr = leaderboard_reset_date + timedelta(days=7)
    d = (nr - datetime.now()).days
    m += f"\nالتجديد بعد: {d} يوم\n"
    await u.message.reply_text(m)

async def show_stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    # التحقق إذا كان المالك
    if not is_owner(user_id):
        await update.message.reply_text("أوامر خاصة بالمالك")
        return
    
    today_users_count = len(BOT_STATS["daily_users"])
    yesterday_users_count = BOT_STATS["yesterday_messages"]
    
    stats_message = f"""
إحصائيات البوت

الرسائل:
• إجمالي الرسائل: {BOT_STATS['total_messages_sent']:,}
• رسائل اليوم: {BOT_STATS['today_messages']:,}
• رسائل الأمس: {BOT_STATS['yesterday_messages']:,}

المستخدمين:
• إجمالي المستخدمين: {BOT_STATS['total_users']:,}
• مستخدمين اليوم: {today_users_count:,}
• مستخدمين الأمس: {yesterday_users_count:,}

نشاط البوت:
• متوسط رسائل/يوم: {BOT_STATS['total_messages_sent'] / max(1, (datetime.now().date() - BOT_STATS['last_reset_date']).days):.1f}
• آخر تحديث: {BOT_STATS['last_reset_date'].strftime('%Y/%m/%d')}
"""
    await update.message.reply_text(stats_message)

async def show_my_awards(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    user_name = update.message.from_user.first_name or "مستخدم"
    
    awards = get_user_awards(user_id)
    
    if not awards:
        await update.message.reply_text("ليس لديك أي جوائز بعد")
        return
    
    awards_text = f"جوائز {user_name}:\n\n"
    
    for i, award in enumerate(awards, 1):
        awards_text += f"{i}. {award['award_text']}\n"
        awards_text += f"   التاريخ: {award['date_awarded']}\n\n"
    
    awards_text += f"المجموع: {len(awards)} جائزة"
    
    await update.message.reply_text(awards_text)

# نظام الجولات الجماعية
async def start_round_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    chat_id = update.message.chat_id
    
    if chat_id in ACTIVE_ROUNDS:
        await update.message.reply_text("⚠️ هناك جولة نشطة بالفعل في هذه المجموعة!")
        return
    
    # بدء عملية إنشاء الجولة
    ACTIVE_ROUNDS[chat_id] = {
        'creator': user_id,
        'step': 'waiting_win_score',
        'participants': set(),
        'results': {}
    }
    
    await update.message.reply_text(
        "🎮 بدء جولة جديدة!\n\n"
        "كم عدد النقاط المطلوبة للفوز؟\n"
        "ارسل رقم فقط (مثال: 5)"
    )

async def handle_round_setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    chat_id = update.message.chat_id
    message_text = update.message.text.strip()
    
    if chat_id not in ACTIVE_ROUNDS:
        return
    
    round_data = ACTIVE_ROUNDS[chat_id]
    
    if round_data['creator'] != user_id:
        return
    
    if round_data['step'] == 'waiting_win_score':
        if message_text.isdigit():
            win_score = int(message_text)
            if win_score < 1 or win_score > 20:
                await update.message.reply_text("⚠️ الرقم يجب أن يكون بين 1 و 20")
                return
            
            round_data['win_score'] = win_score
            round_data['step'] = 'waiting_round_type'
            
            await update.message.reply_text(
                f"✅ تم تحديد {win_score} نقطة للفوز\n\n"
                "اختر نوع الجولة:\n"
                "• اكتب 'جمل' للجمل العادية\n"
                "• اكتب 'كرر' للتكرار"
            )
        else:
            await update.message.reply_text("⚠️ ارسل رقم صحيح فقط")
    
    elif round_data['step'] == 'waiting_round_type':
        if message_text in ['جمل', 'كرر']:
            round_data['type'] = message_text
            round_data['step'] = 'waiting_question'
            
            await update.message.reply_text(
                f"✅ نوع الجولة: {message_text}\n\n"
                "اكتب سؤال عام للجولة (مثال: من سيفوز اليوم؟)\n"
                "او اكتب 'تخطي' لبدء الجولة مباشرة"
            )
        else:
            await update.message.reply_text("⚠️ اكتب 'جمل' او 'كرر' فقط")
    
    elif round_data['step'] == 'waiting_question':
        if message_text.lower() != 'تخطي':
            round_data['question'] = message_text
        else:
            round_data['question'] = "من سيفوز في هذه الجولة؟"
        
        round_data['step'] = 'waiting_participants'
        
        await update.message.reply_text(
            f"🎯 جولة جاهزة!\n"
            f"• النقاط للفوز: {round_data['win_score']}\n"
            f"• النوع: {round_data['type']}\n"
            f"• السؤال: {round_data['question']}\n\n"
            "الان يبدأ التسجيل!\n"
            "اكتب 'بشارك' للانضمام للجولة\n"
            "اكتب 'انهاء' لبدء الجولة"
        )

async def handle_participation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    chat_id = update.message.chat_id
    user_name = update.message.from_user.first_name or "مستخدم"
    message_text = update.message.text.strip()
    
    if chat_id not in ACTIVE_ROUNDS:
        return
    
    round_data = ACTIVE_ROUNDS[chat_id]
    
    if round_data['step'] != 'waiting_participants':
        return
    
    if message_text == 'بشارك':
        if user_id not in round_data['participants']:
            round_data['participants'].add(user_id)
            participants_count = len(round_data['participants'])
            await update.message.reply_text(
                f"✅ {user_name} انضم للجولة!\n"
                f"عدد المشاركين: {participants_count}"
            )
        else:
            await update.message.reply_text("✅ أنت مسجل بالفعل في الجولة!")
    
    elif message_text == 'انهاء' and user_id == round_data['creator']:
        if len(round_data['participants']) < 2:
            await update.message.reply_text("⚠️ تحتاج على الأقل مشاركين للبدء!")
            return
        
        # بدء العد التنازلي
        round_data['step'] = 'countdown'
        await start_round_countdown(update, context, chat_id)

async def start_round_countdown(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    round_data = ACTIVE_ROUNDS[chat_id]
    
    # العد التنازلي
    for i in range(3, 0, -1):
        await context.bot.send_message(chat_id, f"⏰ {i}...")
        time.sleep(1)
    
    # بدء الجولة
    round_data['step'] = 'active'
    round_data['scores'] = {uid: 0 for uid in round_data['participants']}
    round_data['current_text'] = None
    round_data['start_time'] = {}
    
    # إرسال النص الأول
    await send_round_text(context, chat_id)

async def send_round_text(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    round_data = ACTIVE_ROUNDS[chat_id]
    
    if round_data['type'] == 'جمل':
        text = github_manager.get_random_sentence()
    else:
        text = generate_unique_repeat_pattern(chat_id)  # استخدام الـ chat_id كمعرف فريد
    
    round_data['current_text'] = text
    round_data['current_start'] = time.time()
    
    await context.bot.send_message(
        chat_id,
        f"🎯 اكتب:\n{text}"
    )

async def handle_round_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    chat_id = update.message.chat_id
    message_text = update.message.text.strip()
    
    if chat_id not in ACTIVE_ROUNDS:
        return
    
    round_data = ACTIVE_ROUNDS[chat_id]
    
    if round_data['step'] != 'active':
        return
    
    # التحقق إذا كان المستخدم مشارك في الجولة
    if user_id not in round_data['participants']:
        return
    
    current_text = round_data['current_text']
    start_time = round_data['current_start']
    end_time = time.time()
    time_taken = end_time - start_time
    
    is_correct = False
    wpm = 0
    
    if round_data['type'] == 'جمل':
        if texts_match(current_text, message_text):
            is_correct = True
            words = len(current_text.replace('≈', '').split())
            wpm = (words / time_taken) * 60
    else:
        is_valid, _ = validate_repeat_text(current_text, message_text)
        if is_valid:
            is_correct = True
            words = len(message_text.split())
            wpm = (words / time_taken) * 60
    
    if is_correct:
        round_data['scores'][user_id] += 1
        current_score = round_data['scores'][user_id]
        
        user_name = update.message.from_user.first_name or "مستخدم"
        await update.message.reply_text(
            f"✅ {user_name} +1 نقطة!\n"
            f"السرعة: {wpm:.1f} WPM\n"
            f"النقاط: {current_score}/{round_data['win_score']}"
        )
        
        # التحقق إذا فاز أحد
        if current_score >= round_data['win_score']:
            await end_round(context, chat_id, user_id, user_name)
            return
        
        # إرسال نص جديد بعد ثانية
        time.sleep(1)
        await send_round_text(context, chat_id)

async def end_round(context: ContextTypes.DEFAULT_TYPE, chat_id: int, winner_id: int, winner_name: str):
    round_data = ACTIVE_ROUNDS[chat_id]
    
    # عرض النتائج النهائية
    results_text = f"🏆 نهاية الجولة!\n\nالفائز: {winner_name}\n\nالنتائج النهائية:\n"
    
    sorted_scores = sorted(round_data['scores'].items(), key=lambda x: x[1], reverse=True)
    
    for i, (user_id, score) in enumerate(sorted_scores, 1):
        user = await context.bot.get_chat(user_id)
        user_name = user.first_name or "مستخدم"
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
        results_text += f"{medal} {user_name}: {score} نقطة\n"
    
    await context.bot.send_message(chat_id, results_text)
    
    # مسح الجولة
    del ACTIVE_ROUNDS[chat_id]

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in NEW_USERS_TRACKING:
        NEW_USERS_TRACKING.add(user_id)
        await forward_user_message_to_admin(update, context, is_new=True)
    
    await update.message.reply_text(
        "مرحباً! اكتب `جمل` لبدء اختبار الجمل، `كرر` للتكرار، `الصدارة` للوحة الأسبوعية، `عرض` للتعليمات، `جوائزي` لعرض جوائزك، `فتح جولة` لبدء جولة جماعية.\n\n"
        "ملاحظة: السرعة القصوى المسموحة:\n"
        f"• الجمل: {MAX_WPM_TEXT} WPM\n"
        f"• التكرار: {MAX_WPM_REPEAT} WPM\n"
        "تجاوز السرعة يؤدي إلى تحذير ثم حظر!"
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    user_name = update.message.from_user.first_name or "مستخدم"
    message_text = update.message.text.strip()
    
    update_message_stats()
    update_user_stats(user_id)
    
    if user_id in BANNED_USERS:
        await update.message.reply_text("انت محظور. جيب اثبات وارسل هنا @XXVV_99")
        return
    
    # التعامل مع الجولات أولاً
    if message_text == 'فتح جولة':
        await start_round_command(update, context)
        return
    
    if message_text in ['بشارك', 'انهاء']:
        await handle_participation(update, context)
        return
    
    # التحقق إذا كانت الرسالة جزء من جولة نشطة
    if update.message.chat_id in ACTIVE_ROUNDS:
        await handle_round_message(update, context)
        return
    
    # التعامل مع الأوامر الخاصة بالمالك
    if message_text in ['إحصاء', 'احصاء', 'المحظورين']:
        if not is_owner(user_id):
            await update.message.reply_text("أوامر خاصة بالمالك")
            return
    
    if update.message.reply_to_message and is_admin(user_id):
        if message_text.startswith('حظر'):
            if not is_owner(user_id):
                await update.message.reply_text("أوامر خاصة بالمالك")
                return
            ban_user(update.message.reply_to_message.from_user.id)
            await update.message.reply_text("تم الحظر")
            return
        if message_text.startswith('فك حظر'):
            if not is_owner(user_id):
                await update.message.reply_text("أوامر خاصة بالمالك")
                return
            unban_user(update.message.reply_to_message.from_user.id)
            await update.message.reply_text("تم فك الحظر")
            return
        if message_text.startswith('جوائز'):
            awards = get_user_awards(update.message.reply_to_message.from_user.id)
            await update.message.reply_text(f"جوائز: {len(awards) if awards else 0}")
            return
    
    if message_text not in ['جمل', 'كرر', 'عرض', 'الصدارة', 'المحظورين', 'إحصاء', 'احصاء', 'جوائزي'] and not is_admin(user_id):
        await forward_user_message_to_admin(update, context)
    
    if should_reset_weekly_leaderboard():
        initialize_weekly_leaderboard()
    
    if message_text == 'جمل':
        text = get_unique_text_for_user(user_id)
        user_data[user_id] = {'type': 'text', 'original_text': text, 'start_time': time.time()}
        await update.message.reply_text(f'{text}')
        return
    
    if message_text == 'كرر':
        text = generate_unique_repeat_pattern(user_id)
        user_data[user_id] = {'type': 'repeat', 'original_text': text, 'start_time': time.time()}
        await update.message.reply_text(f'{text}')
        return
    
    if message_text == 'عرض':
        await start_command(update, context)
        return
    
    if message_text == 'الصدارة':
        await show_weekly_leaderboard(update, context)
        return
    
    if message_text in ['إحصاء', 'احصاء']:
        await show_stats_command(update, context)
        return
    
    if message_text == 'جوائزي':
        await show_my_awards(update, context)
        return
    
    if message_text == 'المحظورين' and is_owner(user_id):
        await update.message.reply_text("لا يوجد" if not BANNED_USERS else "\n".join(f"• {i}" for i in BANNED_USERS))
        return
    
    if user_id in user_data and 'original_text' in user_data[user_id]:
        original_text = user_data[user_id]['original_text']
        start_time = user_data[user_id]['start_time']
        end_time = time.time()
        test_type = user_data[user_id]['type']
        time_taken = end_time - start_time
        
        if test_type == 'text':
            if texts_match(original_text, message_text):
                words = len(original_text.replace('≈', '').split())
                wpm = (words / time_taken) * 60
                
                speed_check = check_speed_violation(user_id, wpm, 'text')
                
                if speed_check == "banned":
                    await update.message.reply_text("انت محظور. جيب اثبات وارسل هنا @XXVV_99")
                    return
                elif speed_check == "final_warning":
                    await update.message.reply_text("بتنسخ مرة ثانية راح تنحظر!")
                elif speed_check == "warning":
                    await update.message.reply_text(f"سرعتك {wpm:.1f} WPM - هذه سرعة مشبوهة! بتنسخ مرة ثانية راح تنحظر!")
                else:
                    update_weekly_leaderboard(user_id, user_name, wpm, 'text')
                    await update.message.reply_text(f"ممتاز! سرعتك {wpm:.2f} كلمة في الدقيقة (WPM)")
        
        elif test_type == 'repeat':
            is_valid, error_msg = validate_repeat_text(original_text, message_text)
            if is_valid:
                words = len(message_text.split())
                wpm = (words / time_taken) * 60
                
                speed_check = check_speed_violation(user_id, wpm, 'repeat')
                
                if speed_check == "banned":
                    await update.message.reply_text("انت محظور. جيب اثبات وارسل هنا @XXVV_99")
                    return
                elif speed_check == "final_warning":
                    await update.message.reply_text("بتنسخ مرة ثانية راح تنحظر!")
                elif speed_check == "warning":
                    await update.message.reply_text(f"سرعتك {wpm:.1f} WPM - هذه سرعة مشبوهة! بتنسخ مرة ثانية راح تنحظر!")
                else:
                    update_weekly_leaderboard(user_id, user_name, wpm, 'repeat')
                    await update.message.reply_text(f"ممتاز! سرعتك {wpm:.2f} كلمة في الدقيقة (WPM)")
            else:
                await update.message.reply_text(f"خطأ: {error_msg}")
        
        del user_data[user_id]

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    print(f'خطأ: {context.error}')

def main():
    load_awards()
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler('start', start_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_error_handler(error_handler)
    initialize_weekly_leaderboard()
    print("البوت جاهز مع نظام الجولات الجماعية!")
    application.run_polling()

if __name__ == '__main__':
    main()
