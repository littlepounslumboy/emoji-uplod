import os
import sys
import json
import asyncio
from typing import Optional, List, Tuple

try:
    import discord
except Exception:
    print("กรุณาติดตั้งไลบรารี discord.py: pip install -U discord.py")
    sys.exit(1)

try:
    import readchar
except Exception:
    print("กรุณาติดตั้งไลบรารี readchar: pip install readchar")
    sys.exit(1)

try:
    from dotenv import load_dotenv
except Exception:
    # dotenv ไม่จำเป็น แต่จะช่วยเก็บ token ได้สะดวก
    def load_dotenv():
        return

# สี ANSI (ธีมแดง)
RED = "\u001b[31m"
BOLD = "\u001b[1m"
RESET = "\u001b[0m"

CONFIG_FILE = "config.json"
ENV_FILE = ".env"

DEFAULT_CONFIG = {
    "BOT_TOKEN": "",  # ใส่ใน .env หรือ config.json
    "GUILD_ID": 0,     # ใส่ Guild ID ที่ต้องการจัดการ (int)
    "EMOJI_FOLDER": "emojis",  # โฟลเดอร์ที่เก็บรูปอิโมจิ
    "DEFAULT_EMOJI_PREFIX": "up_",  # prefix ชื่ออิโมจิ
    "DRY_RUN": False   # ถ้า True จะไม่อัพจริง แค่แสดงว่าจะอัพอะไร
}

# ----- helpers: config -----

def load_config() -> dict:
    cfg = DEFAULT_CONFIG.copy()
    # โหลดจาก config.json ถ้ามี
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                cfg.update(data)
        except Exception as e:
            print(f"{RED}อ่านไฟล์ config.json ผิดพลาด: {e}{RESET}")
    # โหลดจาก .env ถ้ามี
    load_dotenv()
    # หากมีตัวแปรใน environment ให้ override
    bot_token = os.environ.get("BOT_TOKEN")
    if bot_token:
        cfg["BOT_TOKEN"] = bot_token
    return cfg


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

# ----- Terminal UI (ลูกศร) -----

MENU_ITEMS = [
    "ตั้งค่า (Config)",
    "อัปโหลดอิโมจิจากโฟลเดอร์",
    "ดูสถานะ Guild / จำนวนอิโมจิ",
    "ออก",
]


def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')


def print_header():
    print(BOLD + RED + "=== DISCORD EMOJI BOT (ธีมแดง) ===" + RESET)
    print(RED + "ใช้งานง่ายด้วยลูกศร — ภาษาไทยทั้งหมด + chat gpt " + RESET)
    print()


def menu_select(items: List[str]) -> int:
    idx = 0
    while True:
        clear_screen()
        print_header()
        for i, it in enumerate(items):
            prefix = "→ " if i == idx else "  "
            marker = RED + BOLD + it + RESET if i == idx else it
            print(f"{prefix}{marker}")
        print()
        print("ใช้ลูกศรขึ้น/ลง เพื่อเลือก, Enter ยืนยัน")
        ch = readchar.readkey()
        if ch == readchar.key.UP:
            idx = (idx - 1) % len(items)
        elif ch == readchar.key.DOWN:
            idx = (idx + 1) % len(items)
        elif ch == readchar.key.ENTER:
            return idx
        else:
            # ignore other keys
            pass

# ----- Discord logic -----

intents = discord.Intents.default()
intents.guilds = True
intents.emojis = True

class EmojiBot(discord.Client):
    def __init__(self, cfg: dict, **kwargs):
        super().__init__(intents=intents, **kwargs)
        self.cfg = cfg
        self.ready_event = asyncio.Event()

    async def on_ready(self):
        print(f"{RED}เชื่อมต่อกับ Discord แล้ว: {self.user} (ID: {self.user.id}){RESET}")
        self.ready_event.set()

    async def get_guild_by_id(self) -> Optional[discord.Guild]:
        gid = int(self.cfg.get("GUILD_ID", 0) or 0)
        if gid == 0:
            return None
        return self.get_guild(gid) or await self.fetch_guild(gid)

    async def upload_emojis_from_folder(self, folder: str, prefix: str = "up_") -> Tuple[int, List[str]]:
        """Upload all image/gif files from folder, return (uploaded_count, failures)"""
        failures = []
        uploaded = 0
        guild = await self.get_guild_by_id()
        if not guild:
            failures.append("ไม่พบ Guild โปรดตรวจสอบ GUILD_ID ใน config")
            return uploaded, failures

        # คำนวนจำนวนที่เหลือ
        try:
            limit = guild.emoji_limit
        except Exception:
            # fallback
            limit = 50
        current = len(guild.emojis)
        remain = limit - current

        if remain <= 0:
            failures.append(f"Guild นี้เต็มแล้ว (limit={limit}, ใช้แล้ว={current})")
            return uploaded, failures

        # อ่านไฟล์ในโฟลเดอร์
        files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
        # filter by extension
        exts = ('.png', '.jpg', '.jpeg', '.gif', '.webp')
        files = [f for f in files if f.lower().endswith(exts)]

        if not files:
            failures.append("ไม่พบไฟล์รูปในโฟลเดอร์")
            return uploaded, failures

        # ถ้ dry run ให้แสดงรายการเท่านั้น
        if self.cfg.get("DRY_RUN"):
            print(RED + "--- DRY RUN ---" + RESET)
            for i, fn in enumerate(files[:remain], start=1):
                print(f"{i}. จะอัป: {fn}")
            return 0, []

        for fn in files:
            if remain <= 0:
                failures.append("ถึงจำนวนจำกัดของ Guild แล้ว — หยุดอัปโหลด")
                break
            path = os.path.join(folder, fn)
            name_base, _ = os.path.splitext(fn)
            # sanitize name: discord emoji name rules - [a-zA-Z0-9_]
            suggested_name = (prefix + name_base).lower()
            suggested_name = ''.join(c if c.isalnum() or c == '_' else '_' for c in suggested_name)
            try:
                with open(path, 'rb') as imgf:
                    b = imgf.read()
                # create emoji
                # discord.py จะเดา animated จากไฟล์ .gif เอง
                new_emoji = await guild.create_custom_emoji(name=suggested_name, image=b)
                uploaded += 1
                remain -= 1
                print(RED + f"อัปโหลดสำเร็จ: {fn} -> :{new_emoji.name}: (ID {new_emoji.id})" + RESET)
            except discord.HTTPException as he:
                failures.append(f"{fn} => HTTPException: {he}")
            except Exception as e:
                failures.append(f"{fn} => เกิดข้อผิดพลาด: {e}")
        return uploaded, failures

    async def show_guild_status(self) -> str:
        guild = await self.get_guild_by_id()
        if not guild:
            return "ไม่พบ Guild — ตรวจสอบ GUILD_ID ใน config.json"
        try:
            limit = guild.emoji_limit
        except Exception:
            limit = 50
        current = len(guild.emojis)
        remain = limit - current
        s = (
            f"ชื่อ Guild: {guild.name}\n"
            f"ID Guild: {guild.id}\n"
            f"อิโมจิทั้งหมด: {current}/{limit}\n"
            f"ที่ยังเพิ่มได้: {remain}\n"
        )
        return s

# ----- เมนูย่อย: ตั้งค่า -----

def menu_config(cfg: dict):
    while True:
        clear_screen()
        print_header()
        print("ตั้งค่า (แก้ไขค่าในโปรแกรม)\n")
        print(f"1) BOT_TOKEN: {'(ตั้งแล้ว)' if cfg.get('BOT_TOKEN') else '(ยังไม่ตั้ง)'}")
        print(f"2) GUILD_ID: {cfg.get('GUILD_ID')}")
        print(f"3) EMOJI_FOLDER: {cfg.get('EMOJI_FOLDER')}")
        print(f"4) DEFAULT_EMOJI_PREFIX: {cfg.get('DEFAULT_EMOJI_PREFIX')}")
        print(f"5) DRY_RUN: {cfg.get('DRY_RUN')}")
        print("6) บันทึกและกลับ")
        print("7) ยกเลิกและกลับ")
        print("เลือกหมายเลขเพื่อแก้ไข:")
        ch = input("> ").strip()
        if ch == '1':
            t = input("ใส่ BOT_TOKEN: ").strip()
            cfg['BOT_TOKEN'] = t
        elif ch == '2':
            v = input("ใส่ GUILD ID (ตัวเลข): ").strip()
            try:
                cfg['GUILD_ID'] = int(v)
            except:
                print("ต้องเป็นตัวเลข")
                input("กด Enter เพื่อกลับ")
        elif ch == '3':
            v = input("ใส่ชื่อโฟลเดอร์ที่เก็บไฟล์อิโมจิ: ").strip()
            cfg['EMOJI_FOLDER'] = v
        elif ch == '4':
            v = input("ใส่ prefix สำหรับชื่ออิโมจิ (ไม่ต้องมีช่องว่าง): ").strip()
            cfg['DEFAULT_EMOJI_PREFIX'] = v
        elif ch == '5':
            v = input("DRY_RUN (True/False): ").strip().lower()
            cfg['DRY_RUN'] = v in ('true', '1', 'y', 'yes')
        elif ch == '6':
            save_config(cfg)
            print("บันทึก config เรียบร้อย")
            input("กด Enter เพื่อกลับเมนูหลัก")
            return
        elif ch == '7':
            return
        else:
            print("ไม่รองรับคำสั่ง")
            input("กด Enter เพื่อกลับ")

# ----- เมนูหลัก (ผสาน Discord client) -----

async def main_loop():
    cfg = load_config()
    client = EmojiBot(cfg)

    # Start client login in background
    token = cfg.get('BOT_TOKEN')
    if not token:
        print(RED + "ยังไม่ได้ตั้ง BOT_TOKEN — ให้ไปที่เมนู ตั้งค่า เพื่อใส่ token ก่อน" + RESET)
    else:
        # run login in background so we can still show UI
        asyncio.create_task(client.start(token))
        await client.ready_event.wait()

    while True:
        sel = menu_select(MENU_ITEMS)
        if sel == 0:  # ตั้งค่า
            menu_config(cfg)
            # update cfg on client
            client.cfg = cfg
        elif sel == 1:  # อัปโหลด
            folder = cfg.get('EMOJI_FOLDER')
            prefix = cfg.get('DEFAULT_EMOJI_PREFIX', 'up_')
            clear_screen()
            print_header()
            print(f"โฟลเดอร์ที่จะอัป: {folder}")
            print("กด y เพื่อเริ่มอัปโหลด, อื่นๆ เพื่อยกเลิก")
            c = input('> ').strip().lower()
            if c == 'y':
                if not os.path.isdir(folder):
                    print(RED + f"โฟลเดอร์ไม่พบ: {folder}" + RESET)
                    input("กด Enter เพื่อกลับ")
                    continue
                print(RED + "เริ่มอัปโหลด..." + RESET)
                uploaded, failures = await client.upload_emojis_from_folder(folder, prefix)
                print(RED + f"อัปโหลดสำเร็จทั้งหมด: {uploaded}" + RESET)
                if failures:
                    print(RED + "ข้อผิดพลาด/การแจ้งเตือน:" + RESET)
                    for f in failures:
                        print(" - ", f)
                input("กด Enter เพื่อกลับ")
        elif sel == 2:  # ดูสถานะ
            clear_screen()
            print_header()
            status = await client.show_guild_status()
            print(status)
            input("กด Enter เพื่อกลับ")
        elif sel == 3:  # ออก
            clear_screen()
            print(RED + "ออกจากโปรแกรม..." + RESET)
            try:
                await client.close()
            except:
                pass
            break

if __name__ == '__main__':
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        print('\n' + RED + 'หยุดโดยผู้ใช้' + RESET)
    except Exception as e:
        print(RED + f"เกิดข้อผิดพลาด: {e}" + RESET)
