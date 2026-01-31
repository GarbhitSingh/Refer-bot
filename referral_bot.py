import sqlite3
import logging
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ================= CONFIG =================
BOT_TOKEN = "8371023677:AAHLRm8I-v11lAaamxLW2t0F133UkAeQo8A"
OWNER_ID = 6240677007  # FIRST ADMIN (YOUR TELEGRAM ID)
# =========================================

logging.basicConfig(level=logging.INFO)

# ================= DATABASE =================
db = sqlite3.connect("bot.db", check_same_thread=False)
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    points INTEGER DEFAULT 0,
    ref_by INTEGER
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS coupons (
    code TEXT PRIMARY KEY,
    points INTEGER
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS admins (
    user_id INTEGER PRIMARY KEY
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS channels (
    channel TEXT PRIMARY KEY
)
""")

cursor.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (OWNER_ID,))
db.commit()

# ================= HELPERS =================
def is_admin(uid):
    cursor.execute("SELECT 1 FROM admins WHERE user_id=?", (uid,))
    return cursor.fetchone() is not None

def must_join_keyboard():
    cursor.execute("SELECT channel FROM channels")
    rows = cursor.fetchall()
    if not rows:
        return None
    buttons = [
        [InlineKeyboardButton(f"Join {c[0]}", url=f"https://t.me/{c[0].replace('@','')}")]
        for c in rows
    ]
    buttons.append([InlineKeyboardButton("✅ Joined", callback_data="check_join")])
    return InlineKeyboardMarkup(buttons)

async def check_joined(update, context):
    user = update.effective_user
    cursor.execute("SELECT channel FROM channels")
    channels = cursor.fetchall()
    for (ch,) in channels:
        try:
            member = await context.bot.get_chat_member(ch, user.id)
            if member.status in ["left", "kicked"]:
                return False
        except:
            return False
    return True

# ================= START =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if not await check_joined(update, context):
        await update.message.reply_text(
            "🚫 Join required channels first:",
            reply_markup=must_join_keyboard()
        )
        return

    cursor.execute("SELECT 1 FROM users WHERE user_id=?", (user.id,))
    if not cursor.fetchone():
        ref = None
        if context.args:
            ref = int(context.args[0])
            cursor.execute(
                "UPDATE users SET points = points + 1 WHERE user_id=?",
                (ref,)
            )
        cursor.execute(
            "INSERT INTO users (user_id, ref_by) VALUES (?,?)",
            (user.id, ref)
        )
        db.commit()

    await update.message.reply_text(
        f"👋 Welcome!\n\n"
        f"Your referral link:\n"
        f"https://t.me/{context.bot.username}?start={user.id}"
    )

# ================= USER PANEL =================
async def profile(update, context):
    uid = update.effective_user.id
    cursor.execute("SELECT points FROM users WHERE user_id=?", (uid,))
    p = cursor.fetchone()[0]

    await update.message.reply_text(
        f"👤 Profile\n\n"
        f"Points: {p}",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🎟 Redeem Coupon", callback_data="redeem")]
        ])
    )

# ================= ADMIN PANEL =================
async def admin_panel(update, context):
    if not is_admin(update.effective_user.id):
        return

    await update.message.reply_text(
        "🛠 Admin Panel",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add Coupon", callback_data="add_coupon")],
            [InlineKeyboardButton("❌ Remove Coupon", callback_data="remove_coupon")],
            [InlineKeyboardButton("📢 Announcement", callback_data="announce")],
            [InlineKeyboardButton("➕ Add Channel", callback_data="add_channel")],
            [InlineKeyboardButton("❌ Remove Channel", callback_data="remove_channel")],
            [InlineKeyboardButton("➕ Add Admin", callback_data="add_admin")],
            [InlineKeyboardButton("❌ Remove Admin", callback_data="remove_admin")],
        ])
    )

# ================= CALLBACK HANDLER =================
user_states = {}

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if q.data == "check_join":
        if await check_joined(update, context):
            await q.message.edit_text("✅ Joined successfully! Send /start again.")
        else:
            await q.answer("❌ You must join all channels", show_alert=True)

    elif q.data == "redeem":
        user_states[uid] = "redeem"
        await q.message.reply_text("Send coupon code:")

    elif is_admin(uid):
        user_states[uid] = q.data
        await q.message.reply_text("Send input:")

# ================= MESSAGE HANDLER =================
async def messages(update, context):
    uid = update.effective_user.id
    if uid not in user_states:
        return

    state = user_states.pop(uid)
    text = update.message.text.strip()

    # USER REDEEM
    if state == "redeem":
        cursor.execute("SELECT points FROM coupons WHERE code=?", (text,))
        row = cursor.fetchone()
        if not row:
            await update.message.reply_text("❌ Invalid coupon")
            return

        need = row[0]
        cursor.execute("SELECT points FROM users WHERE user_id=?", (uid,))
        have = cursor.fetchone()[0]

        if have < need:
            await update.message.reply_text("❌ Not enough points")
            return

        cursor.execute("UPDATE users SET points = points - ? WHERE user_id=?", (need, uid))
        db.commit()
        await update.message.reply_text("✅ Coupon redeemed!")

    # ADMIN ACTIONS
    elif not is_admin(uid):
        return

    elif state == "add_coupon":
        code, pts = text.split()
        cursor.execute("INSERT INTO coupons VALUES (?,?)", (code, int(pts)))
        db.commit()
        await update.message.reply_text("✅ Coupon added")

    elif state == "remove_coupon":
        cursor.execute("DELETE FROM coupons WHERE code=?", (text,))
        db.commit()
        await update.message.reply_text("✅ Coupon removed")

    elif state == "add_channel":
        cursor.execute("INSERT OR IGNORE INTO channels VALUES (?)", (text,))
        db.commit()
        await update.message.reply_text("✅ Channel added")

    elif state == "remove_channel":
        cursor.execute("DELETE FROM channels WHERE channel=?", (text,))
        db.commit()
        await update.message.reply_text("✅ Channel removed")

    elif state == "add_admin":
        cursor.execute("INSERT OR IGNORE INTO admins VALUES (?)", (int(text),))
        db.commit()
        await update.message.reply_text("✅ Admin added")

    elif state == "remove_admin":
        cursor.execute("DELETE FROM admins WHERE user_id=?", (int(text),))
        db.commit()
        await update.message.reply_text("✅ Admin removed")

    elif state == "announce":
        cursor.execute("SELECT user_id FROM users")
        users = cursor.fetchall()
        for (u,) in users:
            try:
                await context.bot.send_message(u, f"📢 Announcement:\n\n{text}")
            except:
                pass
        await update.message.reply_text("✅ Announcement sent")

# ================= MAIN =================
app = ApplicationBuilder().token(BOT_TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("profile", profile))
app.add_handler(CommandHandler("admin", admin_panel))
app.add_handler(CallbackQueryHandler(callbacks))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages))

print("Bot running...")
app.run_polling()
