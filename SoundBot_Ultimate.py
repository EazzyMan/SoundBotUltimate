# === АВТОМАТИЧЕСКИЙ СИСТЕМНЫЙ УСТАНОВЩИК ГОЛОСОВОГО ШИФРОВАНИЯ ===
try:
    import nacl
    import _cffi_backend
except ImportError:
    print("⏳ Обнаружено отсутствие голосового шифратора PyNaCl. Запускается принудительная установка...")
    import sys
    import subprocess
    try:
        # Вызываем встроенный исполняемый файл Python текущего запущенного проекта
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pynacl", "cffi"])
        print("✅ Все голосовые шифраторы успешно установлены! Пожалуйста, перезапустите программу!")
    except Exception as pip_err:
        print(f"❌ Не удалось автоматически установить библиотеки: {pip_err}")
# ===============================================================

import os
import sys
import re
import glob
import json
import math
import time
import shutil
import ctypes
import asyncio
import threading

import requests
import keyboard
import winsound
import discord
from discord.ext import commands
from flask import Flask, jsonify, request
import tkinter as tk
from tkinter import ttk, messagebox, colorchooser, filedialog
import _cffi_backend
import nacl
import nacl.bindings
import nacl.bindings.crypto_secretbox

# === ИНИЦИАЛИЗАЦИЯ ГОЛОСОВОГО КОДЕКА OPUS ДЛЯ EXE И PYCHARM ===
try:
    if hasattr(sys, "_MEIPASS"):
        opus_path = os.path.join(sys._MEIPASS, "libopus.dll")
        if os.path.exists(opus_path):
            discord.opus.load_opus(opus_path)
            print("🎙️ Кодек Opus успешно загружен из папки сборки .exe")
    else:
        current_dir = os.path.abspath(os.path.dirname(__file__))
        if hasattr(os, 'add_dll_directory'):
            os.add_dll_directory(current_dir)
        try:
            ctypes.CDLL(os.path.join(current_dir, "libopus.dll"))
            discord.opus.load_opus(os.path.join(current_dir, "libopus.dll"))
            print("🎙️ Кодек Opus успешно загружен через прямой путь в PyCharm!")
        except Exception:
            discord.opus.load_opus("libopus.dll")
            print("🎙️ Кодек Opus успешно загружен из стандартного системного пути.")
except Exception as opus_err:
    print(f"⚠️ Предупреждение по кодеку Opus: {opus_err}")

# ----------------------------------------------------
# 1. ИНИЦИАЛИЗАЦИЯ И НАСТРОЙКИ СИСТЕМЫ
# ----------------------------------------------------
CONFIG_FILE = "config.json"
STATS_FILE = "stats.json"
SOUNDS_DIR = "sounds"
APP_VERSION = "1.1.0"
GITHUB_REPO = "EazzyMAN/SoundBotUltimate"

app = Flask(__name__)
bot = None
current_volume = 0.5
is_app_running = False
flask_server_instance = None

OVERLAY_SOUNDS = []
current_selected_idx = -1
root = None
canvas = None
active_audio_stream = None
previous_game_hwnd = None

MENU_SIZE = 850
CENTER = MENU_SIZE // 2
INNER_RADIUS = 160
OUTER_RADIUS = 400


def detect_local_discord_username():
    """Автоматически извлекает никнейм пользователя из локального клиента Discord на ПК"""
    appdata = os.environ.get("APPDATA", "")
    discord_branches = ["discord", "discordptb", "discordcanary"]

    for branch in discord_branches:
        ldb_path = os.path.join(appdata, branch, "Local Storage", "leveldb")
        if not os.path.exists(ldb_path):
            continue

        # Ищем самые свежие .ldb и .log файлы кэша Discord
        files = sorted(
            glob.glob(os.path.join(ldb_path, "*.ldb")) + glob.glob(os.path.join(ldb_path, "*.log")),
            key=os.path.getmtime,
            reverse=True
        )
        for fpath in files[:5]:
            try:
                with open(fpath, "rb") as f:
                    raw = f.read().decode("utf-8", errors="ignore")
                # Ищем отображаемое имя (global_name) или логин (username) в хранилище Discord
                g_matches = re.findall(r'"global_name"\s*:\s*"([^"\\]{2,32})"', raw)
                if g_matches:
                    return g_matches[-1]
                u_matches = re.findall(r'"username"\s*:\s*"([^"\\]{2,32})"', raw)
                if u_matches:
                    return u_matches[-1]
            except Exception:
                continue

    return os.environ.get("USERNAME", "Игрок")


def resolve_discord_member_name(raw_name):
    """Сопоставляет ник отправителя с реальным участником голосового канала бота"""
    if not raw_name:
        return "Неизвестный"
    if bot and bot.voice_clients:
        vc = bot.voice_clients[0]
        if vc and vc.channel:
            raw_lower = raw_name.lower()
            for member in vc.channel.members:
                if member.bot:
                    continue
                if raw_lower in (member.name.lower(), member.display_name.lower(), (member.global_name or "").lower()):
                    return member.display_name
    return raw_name


def init_project_folders():
    if not os.path.exists(SOUNDS_DIR):
        os.makedirs(SOUNDS_DIR)
        print(f"📁 Создана корневая папка '{SOUNDS_DIR}'")
        default_categories = ["Категория 1", "Категория 2", "Категория 3", "Категория 4"]
        for cat in default_categories:
            os.makedirs(os.path.join(SOUNDS_DIR, cat))
            print(f"  └─ Создана подпапка: {cat}")


def load_config():
    init_project_folders()
    real_categories = []
    if os.path.exists(SOUNDS_DIR):
        real_categories = [f for f in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, f))]

    default_colors = ["#FF4B4B", "#23A55A", "#5865F2", "#747F8D"]
    initial_colors_dict = {}
    for idx, cat_name in enumerate(real_categories):
        initial_colors_dict[cat_name] = default_colors[idx] if idx < len(default_colors) else "#747F8D"

    default_config = {
        "ROLE": "client",
        "DISCORD_TOKEN": "",
        "SERVER_IP": "127.0.0.1",
        "SERVER_PORT": 5000,
        "OVERLAY_HOTKEY": "ctrl+`",
        "COLORS": initial_colors_dict,
        "VOLUME": 0.5,
        "GREETING_ENABLED": True,
        "SOUND_EFFECTS": True,
        "SELECTOR_SOUND": "Классический клик",
        "DISCORD_PANEL_ENABLED": True
    }

    if not os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(default_config, f, indent=4, ensure_ascii=False)
        return default_config

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(config_data):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=4, ensure_ascii=False)


# ----------------------------------------------------
# МОДУЛЬ СТАТИСТИКИ ИСПОЛЬЗОВАНИЯ ЗВУКОВ
# ----------------------------------------------------
stats_lock = threading.Lock()


def load_stats():
    if not os.path.exists(STATS_FILE):
        return {"users": {}, "sounds": {}}
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"users": {}, "sounds": {}}


def save_stats(stats_data):
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(stats_data, f, indent=4, ensure_ascii=False)


def record_sound_stat(username, category, filename):
    """Записывает факт воспроизведения звука в stats.json"""
    resolved_user = resolve_discord_member_name(username)
    clean_name, _ = os.path.splitext(filename)
    clean_name = re.sub(r"^__([a-zA-Z0-9_]+)__", "", clean_name).strip()
    sound_label = f"[{category}] {clean_name}"

    with stats_lock:
        stats = load_stats()
        if "users" not in stats:
            stats["users"] = {}
        if "sounds" not in stats:
            stats["sounds"] = {}

        stats["sounds"][sound_label] = stats["sounds"].get(sound_label, 0) + 1

        if resolved_user not in stats["users"]:
            stats["users"][resolved_user] = {"total": 0, "sounds": {}}
        stats["users"][resolved_user]["total"] += 1
        stats["users"][resolved_user]["sounds"][sound_label] = stats["users"][resolved_user]["sounds"].get(sound_label, 0) + 1

        save_stats(stats)


def reset_all_stats():
    with stats_lock:
        save_stats({"users": {}, "sounds": {}})


# ----------------------------------------------------
# 2. СЕТЕВОЙ СЕРВЕР (FLASK) — ДЛЯ РЕЖИМА ХОСТА
# ----------------------------------------------------
@app.route('/get_sounds', methods=['GET'])
def get_stats_endpoint():
    with stats_lock:
        data = load_stats()
    return jsonify({"status": "success", "stats": data})

def get_sounds():
    if not os.path.exists(SOUNDS_DIR):
        return jsonify({"status": "error", "message": "Папка не найдена"}), 404

    sound_tree = {}
    for cat_name in sorted(os.listdir(SOUNDS_DIR)):
        cat_path = os.path.join(SOUNDS_DIR, cat_name)
        if os.path.isdir(cat_path):
            files = sorted([f for f in os.listdir(cat_path) if f.lower().endswith(('.mp3', '.wav'))])
            sound_tree[cat_name] = files

    return jsonify({"status": "success", "categories": sound_tree})


@app.route('/play_sound', methods=['POST'])
def play_sound_endpoint():
    data = request.get_json(force=True, silent=True) or {}
    action = data.get('action', '')
    sender_nick = data.get('username', '').strip() or request.remote_addr

    if not bot or not bot.voice_clients:
        print("📡 Сетевой мост: Ошибка! Друг пытается включить мем, но бот не подключен к каналу!")
        return jsonify({"status": "error", "message": "Бот не в канале"}), 400

    vc = bot.voice_clients[0]

    if vc and vc.is_connected():
        if action == "stop":
            asyncio.run_coroutine_threadsafe(async_stop_bot(vc), bot.loop)
        elif action == "play":
            category = data.get('category', '')
            filename = data.get('filename', '')
            file_path = os.path.join(SOUNDS_DIR, category, filename)

            if os.path.exists(file_path):
                record_sound_stat(sender_nick, category, filename)
                display_nick = resolve_discord_member_name(sender_nick)
                asyncio.run_coroutine_threadsafe(async_play_bot(vc, file_path, display_nick), bot.loop)
            else:
                print(f"📡 Сетевой мост: Файл не найден на диске Хоста: {file_path}")

    return jsonify({"status": "ok"})


async def async_stop_bot(vc):
    if vc.is_playing():
        vc.stop()
        print("🛑 Воспроизведение остановлено.")


async def async_play_bot(vc, file_path, triggered_by=""):
    global current_volume, active_audio_stream
    if vc.is_playing():
        vc.stop()
        await asyncio.sleep(0.15)
    if not vc.is_connected():
        return

    ffmpeg_executable = os.path.join(sys._MEIPASS, "ffmpeg.exe") if hasattr(sys, "_MEIPASS") else "ffmpeg.exe"
    source = discord.FFmpegPCMAudio(file_path, executable=ffmpeg_executable)
    active_audio_stream = discord.PCMVolumeTransformer(source, volume=current_volume)

    vc.play(active_audio_stream, after=lambda e: source.cleanup())
    who = f" ({triggered_by})" if triggered_by else ""
    print(f"🔊 Запущен звук{who}: {os.path.basename(file_path)}")


def run_flask_server(ip, port):
    global flask_server_instance
    try:
        import logging
        log = logging.getLogger('werkzeug')
        log.setLevel(logging.ERROR)
        os.environ["WERKZEUG_RUN_MAIN"] = "true"

        from werkzeug.serving import make_server
        print(f"🌐 Сетевой мост SoundBot запущен на http://{ip}:{port}")
        flask_server_instance = make_server('0.0.0.0', port, app, threaded=True)
        flask_server_instance.serve_forever()
    except Exception as e:
        print(f"[Ошибка Сервера]: {e}")


# ----------------------------------------------------
# 3. DISCORD БОТ С PYNACL — ДЛЯ РЕЖИМА ХОСТА
# ----------------------------------------------------
def run_discord_bot(token):
    global bot
    if not token:
        print("⚠️ Токен Discord пуст! Бот запущен не будет.")
        return

    bot = commands.Bot(command_prefix='!', intents=discord.Intents.all())

    @bot.event
    async def on_ready():
        print(f'🤖 {bot.user.name} успешно запущен!')
        config = load_config()
        if not config.get("DISCORD_PANEL_ENABLED", True):
            return
        if not os.path.exists(SOUNDS_DIR):
            return
        categories = sorted([d for d in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, d))])
        if not categories:
            return

        for guild in bot.guilds:
            panel_channel_name = "soundbot"
            channel = discord.utils.get(guild.text_channels, name=panel_channel_name)
            if channel is None:
                try:
                    channel = await guild.create_text_channel(name=panel_channel_name, position=0, topic="Саундборд")
                except Exception:
                    continue
            try:
                await channel.purge(limit=100)
                await channel.send("🎛 **Интерактивная звуковая панель SoundBot Ultimate**",
                                   view=SoundboardView(categories))
            except Exception:
                pass

    @bot.event
    async def on_message(message):
        if message.author.bot:
            return
        if message.channel.name == "soundbot":
            try:
                await message.delete()
            except Exception:
                pass
        await bot.process_commands(message)

    @bot.event
    async def on_voice_state_update(member, before, after):
        if member.bot:
            return
        vc = discord.utils.get(bot.voice_clients, guild=member.guild)
        if before.channel is None and after.channel is not None and (vc is None or not vc.is_connected()):
            voice_channel = after.channel

            async def safe_voice_join_task():
                global current_volume, active_audio_stream
                try:
                    local_vc = await voice_channel.connect()
                    print(f'SoundBot влетел в канал "{voice_channel.name}" вслед за {member.name}')
                    await asyncio.sleep(0.5)
                    greeting_file = os.path.join(SOUNDS_DIR, "hello.mp3")
                    config = load_config()
                    if os.path.exists(greeting_file) and config.get("GREETING_ENABLED", True):
                        if local_vc and local_vc.is_connected():
                            if local_vc.is_playing():
                                local_vc.stop()
                            ffmpeg_executable = os.path.join(sys._MEIPASS, "ffmpeg.exe") if hasattr(sys, "_MEIPASS") else "ffmpeg.exe"
                            source = discord.FFmpegPCMAudio(greeting_file, executable=ffmpeg_executable)
                            active_audio_stream = discord.PCMVolumeTransformer(source, volume=current_volume)
                            local_vc.play(active_audio_stream, after=lambda e: source.cleanup())
                            print("👋 Автоматическое приветствие hello.mp3 воспроизведено!")
                except Exception as e:
                    print(f"❌ Ошибка авто-входа: {e}")

            asyncio.run_coroutine_threadsafe(safe_voice_join_task(), bot.loop)

        vc = discord.utils.get(bot.voice_clients, guild=member.guild)
        if before.channel is not None and vc is not None and vc.channel == before.channel:
            if len([m for m in before.channel.members if not m.bot]) == 0:
                async def safe_voice_leave_task():
                    try:
                        print(f'В канале "{before.channel.name}" никого не осталось. Отключение...')
                        await asyncio.sleep(3)
                        if vc.is_connected() and len([m for m in vc.channel.members if not m.bot]) == 0:
                            await vc.disconnect()
                            print('🚪 Бот успешно покинул пустой канал.')
                    except Exception:
                        pass

                asyncio.run_coroutine_threadsafe(safe_voice_leave_task(), bot.loop)

    @bot.command(name='панель', aliases=['board', 'panel', 'саундборд'])
    async def show_panel(ctx):
        config = load_config()
        if not config.get("DISCORD_PANEL_ENABLED", True):
            return
        categories = sorted([d for d in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, d))])
        await ctx.send("🎛 **Интерактивная звуковая панель**", view=SoundboardView(categories))

    @bot.command(name='стоп', aliases=['stop'])
    async def stop_sound(ctx):
        vc = discord.utils.get(bot.voice_clients, guild=ctx.guild)
        if vc and vc.is_connected() and vc.is_playing():
            vc.stop()

    @bot.command(name='громкость', aliases=['vol', 'volume'])
    async def set_volume(ctx, volume_level: int = None):
        global current_volume
        config = load_config()
        if volume_level is None:
            return await ctx.send(f"🔊 Громкость: **{int(float(config.get('VOLUME', 0.5)) * 100)}%**")
        current_volume = volume_level / 100
        config["VOLUME"] = current_volume
        save_config(config)
        try:
            app_gui.volume_scale.set(volume_level)
        except Exception:
            pass
        vc = discord.utils.get(bot.voice_clients, guild=ctx.guild)
        if vc and vc.source:
            vc.source.volume = current_volume

    @bot.command(name='досвидос', aliases=['bye', 'goodbye', 'гудбай', 'пакет'])
    async def leave_channel(ctx):
        vc = discord.utils.get(bot.voice_clients, guild=ctx.guild)
        if vc and vc.is_connected():
            await vc.disconnect()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(bot.start(token))
    except Exception as e:
        print(f"[Ошибка Бота]: {e}")


# ----------------------------------------------------
# 4. КРУГОВОЙ ОВЕРЛЕЙ С ПЕРЕХВАТОМ ФОКУСА И НЕБЛОКИРУЮЩИМ КЛИКОМ
# ----------------------------------------------------
OVERLAY_CACHE_BACKUP = []
is_server_connected = True


def play_click_sound_non_blocking():
    """Проигрывает щелчок через winsound асинхронно, не прерывая микрофон"""
    config = load_config()
    if not config.get("SOUND_EFFECTS", True):
        return

    current_preset = config.get("SELECTOR_SOUND", "Классический клик")
    sound_map = {
        "Классический клик": "C:/Windows/Media/Windows Navigation Start.wav",
        "Механический щелчок": "C:/Windows/Media/Speech Misrecognition.wav",
        "Мягкий затвор": "C:/Windows/Media/Speech Disambiguation.wav",
        "Быстрый дабл-клик": "C:/Windows/Media/Windows Feed Discovered.wav",
    }

    if current_preset == "Пользовательский...":
        sys_click_path = config.get("CUSTOM_SELECTOR_SOUND", "")
    else:
        sys_click_path = sound_map.get(current_preset, "C:/Windows/Media/Windows Navigation Start.wav")

    if not sys_click_path or not os.path.exists(sys_click_path):
        sys_click_path = "C:/Windows/Media/Windows Navigation Start.wav"

    try:
        winsound.PlaySound(sys_click_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


def capture_focus_for_overlay():
    """Забирает фокус у игры на окно оверлея, чтобы мышь перестала вращать камеру"""
    global root, previous_game_hwnd
    if not root:
        return
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        fg_hwnd = user32.GetForegroundWindow()
        overlay_hwnd = int(root.wm_frame(), 16)

        if fg_hwnd and fg_hwnd != overlay_hwnd:
            previous_game_hwnd = fg_hwnd

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        user32.SetCursorPos(screen_w // 2, screen_h // 2)

        fg_thread = user32.GetWindowThreadProcessId(fg_hwnd, None)
        cur_thread = kernel32.GetCurrentThreadId()

        if fg_thread != cur_thread:
            user32.AttachThreadInput(fg_thread, cur_thread, True)
            user32.SetForegroundWindow(overlay_hwnd)
            user32.SetFocus(overlay_hwnd)
            user32.AttachThreadInput(fg_thread, cur_thread, False)
        else:
            user32.SetForegroundWindow(overlay_hwnd)

        root.focus_force()
    except Exception:
        pass


def restore_focus_to_game():
    """Возвращает фокус обратно окну игры после закрытия оверлея"""
    global previous_game_hwnd
    if previous_game_hwnd:
        try:
            user32 = ctypes.windll.user32
            user32.SetForegroundWindow(previous_game_hwnd)
        except Exception:
            pass
        previous_game_hwnd = None


def sync_sounds_for_overlay():
    global OVERLAY_SOUNDS, OVERLAY_CACHE_BACKUP, is_server_connected
    config = load_config()
    OVERLAY_SOUNDS = []

    if config.get("ROLE") == "server":
        if not os.path.exists(SOUNDS_DIR):
            return
        categories = sorted([d for d in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, d))])
        for cat_idx, category in enumerate(categories):
            cat_path = os.path.join(SOUNDS_DIR, category)
            files = sorted([f for f in os.listdir(cat_path) if f.lower().endswith(('.mp3', '.wav'))])
            for file in files:
                OVERLAY_SOUNDS.append((category, file, cat_idx))
        is_server_connected = True
    else:
        server_ip = config.get("SERVER_IP", "127.0.0.1")
        server_port = config.get("SERVER_PORT", 5000)

        try:
            response = requests.get(f"http://{server_ip}:{server_port}/get_sounds", timeout=2)
            if response.status_code == 200 and response.json().get("status") == "success":
                new_sounds = []
                sound_tree = response.json().get("categories", {})
                for cat_idx, (category, files) in enumerate(sound_tree.items()):
                    for file in sorted(files):
                        new_sounds.append((category, file, cat_idx))

                OVERLAY_SOUNDS = new_sounds
                OVERLAY_CACHE_BACKUP = new_sounds.copy()

                if not is_server_connected:
                    print("🌐 Сеть: Соединение с SoundBot сервером восстановлено!")
                is_server_connected = True
            else:
                raise requests.exceptions.RequestException
        except Exception:
            if is_server_connected:
                print("📡 Сеть: Потеряно соединение с сервером. Включен автономный режим оверлея.")
            is_server_connected = False
            if OVERLAY_CACHE_BACKUP:
                OVERLAY_SOUNDS = OVERLAY_CACHE_BACKUP.copy()


def play_sound_by_index(idx):
    if idx == -1 or not OVERLAY_SOUNDS:
        return
    config = load_config()
    nickname = detect_local_discord_username()

    if config.get("ROLE") == "server":
        if not bot or not bot.voice_clients:
            return
        vc = bot.voice_clients[0]
        if vc and vc.is_connected():
            if idx == -2:
                asyncio.run_coroutine_threadsafe(async_stop_bot(vc), bot.loop)
            elif idx < len(OVERLAY_SOUNDS):
                category, full_filename, _ = OVERLAY_SOUNDS[idx]
                record_sound_stat(nickname, category, full_filename)
                display_nick = resolve_discord_member_name(nickname)
                asyncio.run_coroutine_threadsafe(
                    async_play_bot(vc, os.path.join(SOUNDS_DIR, category, full_filename), display_nick),
                    bot.loop
                )
    else:
        server_ip = config.get("SERVER_IP", "127.0.0.1")
        server_port = config.get("SERVER_PORT", 5000)

        if idx == -2:
            payload = {"action": "stop", "username": nickname}
        elif idx < len(OVERLAY_SOUNDS):
            category, full_filename, _ = OVERLAY_SOUNDS[idx]
            payload = {"action": "play", "category": category, "filename": full_filename, "username": nickname}
        else:
            return

        try:
            requests.post(f"http://{server_ip}:{server_port}/play_sound", json=payload, timeout=2)
        except Exception as e:
            print(f"📡 Ошибка отправки команды на сервер: {e}")
# --- КОНЕЦ ЧАСТИ 1 ---
def draw_radial_menu():
    global current_selected_idx, canvas, root
    if not canvas or not root or not OVERLAY_SOUNDS:
        return

    canvas.delete("all")
    num_sectors = len(OVERLAY_SOUNDS)

    mx = root.winfo_pointerx() - root.winfo_rootx()
    my = root.winfo_pointery() - root.winfo_rooty()
    dx, dy = mx - CENTER, my - CENTER
    distance = math.sqrt(dx * dx + dy * dy)

    if distance < INNER_RADIUS:
        current_selected_idx = -2 if dy < 0 else -1
    else:
        angle = math.degrees(math.atan2(-dy, dx))
        if angle < 0:
            angle += 360
        angle_from_top = (360 - angle + 90) % 360
        sector_span = 360 / num_sectors
        angle_with_offset = (angle_from_top + (sector_span / 2)) % 360
        current_selected_idx = int(angle_with_offset // sector_span) % num_sectors

    if not hasattr(draw_radial_menu, "last_played_idx"):
        draw_radial_menu.last_played_idx = -1

    if current_selected_idx != draw_radial_menu.last_played_idx:
        draw_radial_menu.last_played_idx = current_selected_idx
        if current_selected_idx >= 0:
            play_click_sound_non_blocking()

    sector_span = 360 / num_sectors
    selected_sound_text = "ОТМЕНА" if current_selected_idx == -1 else ("СТОП" if current_selected_idx == -2 else "")

    config = load_config()
    user_colors = config.get("COLORS", {})

    for i in range(num_sectors):
        start_angle = 90 - (i * sector_span) - (sector_span / 2)
        fill_color = "#3d3d3d" if i == current_selected_idx else "#2c2c2c"
        canvas.create_arc(CENTER - OUTER_RADIUS, CENTER - OUTER_RADIUS, CENTER + OUTER_RADIUS, CENTER + OUTER_RADIUS,
                          start=start_angle, extent=sector_span, fill=fill_color, outline="#1c1c1c", width=1)

    EDGE_RADIUS = OUTER_RADIUS + 6
    for i in range(num_sectors):
        category, full_name, _ = OVERLAY_SOUNDS[i]
        start_angle = 90 - (i * sector_span) - (sector_span / 2)
        edge_color = user_colors.get(category, "#747F8D")
        line_width = 8 if i == current_selected_idx else 3

        canvas.create_arc(
            CENTER - EDGE_RADIUS, CENTER - EDGE_RADIUS,
            CENTER + EDGE_RADIUS, CENTER + EDGE_RADIUS,
            start=start_angle, extent=sector_span,
            fill="", outline=edge_color, width=line_width,
            style=tk.ARC
        )

        text_angle_deg = 90 - (i * sector_span)
        math_angle = math.radians(text_angle_deg)
        text_radius = INNER_RADIUS + (OUTER_RADIUS - INNER_RADIUS) * 0.58
        tx = CENTER + text_radius * math.cos(math_angle)
        ty = CENTER - text_radius * math.sin(math_angle)

        clean_name, _ = os.path.splitext(full_name)
        clean_name = re.sub(r"^__([a-zA-Z0-9_]+)__", "", clean_name).strip()

        if i == current_selected_idx:
            selected_sound_text = clean_name

        font_size = 10 if num_sectors <= 8 else (9 if num_sectors <= 14 else 8)
        text_color = "#ffffff" if i == current_selected_idx else "#888888"
        display_sector_text = clean_name[:16] + "..." if len(clean_name) > 16 else clean_name

        canvas.create_text(tx, ty, text=display_sector_text, fill=text_color, font=("Arial", font_size, "bold"),
                           justify=tk.CENTER, width=130)

    bg_top = "#ED4245" if current_selected_idx == -2 else "#141414"
    bg_bottom = "#5865F2" if current_selected_idx == -1 else "#141414"
    canvas.create_arc(CENTER - INNER_RADIUS, CENTER - INNER_RADIUS, CENTER + INNER_RADIUS, CENTER + INNER_RADIUS,
                      start=0, extent=180, fill=bg_top, outline="#2c2c2c", width=2)
    canvas.create_arc(CENTER - INNER_RADIUS, CENTER - INNER_RADIUS, CENTER + INNER_RADIUS, CENTER + INNER_RADIUS,
                      start=180, extent=180, fill=bg_bottom, outline="#2c2c2c", width=2)
    canvas.create_line(CENTER - INNER_RADIUS, CENTER, CENTER + INNER_RADIUS, CENTER, fill="#2c2c2c", width=2)

    if current_selected_idx < 0:
        text_top_color = "#ffffff" if current_selected_idx == -2 else "#888888"
        text_bottom_color = "#ffffff" if current_selected_idx == -1 else "#888888"
        canvas.create_text(CENTER, CENTER - (INNER_RADIUS // 2), text="🛑 СТОП", fill=text_top_color,
                           font=("Arial", 11, "bold"))
        canvas.create_text(CENTER, CENTER + (INNER_RADIUS // 2), text="❌ ОТМЕНА", fill=text_bottom_color,
                           font=("Arial", 11, "bold"))
    else:
        canvas.create_text(CENTER, CENTER, text=selected_sound_text, fill="#ffffff", font=("Arial", 12, "bold"),
                           justify=tk.CENTER, width=INNER_RADIUS * 1.7)


def track_mouse_in_menu():
    if root and root.winfo_viewable():
        draw_radial_menu()
        root.after(25, track_mouse_in_menu)


def open_overlay_ui():
    global root, current_selected_idx
    current_selected_idx = -1
    draw_radial_menu.last_played_idx = -1
    root.deiconify()
    root.update_idletasks()
    capture_focus_for_overlay()
    track_mouse_in_menu()


def close_overlay_ui():
    global root
    root.withdraw()
    restore_focus_to_game()


def init_overlay_window():
    global root, canvas
    sync_sounds_for_overlay()

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.92)
    root.configure(bg="#1a1a1a")
    root.wm_attributes("-transparentcolor", "#1a1a1a")

    screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{MENU_SIZE}x{MENU_SIZE}+{(screen_width // 2) - (CENTER)}+{(screen_height // 2) - (CENTER)}")

    canvas = tk.Canvas(root, width=MENU_SIZE, height=MENU_SIZE, bg="#1a1a1a", highlightthickness=0)
    canvas.pack()
    root.withdraw()
    root.mainloop()


def handle_hotkey_events():
    global current_selected_idx, root
    while root is None:
        time.sleep(0.1)

    print("⌨️ Низкоуровневый перехват клавиатуры активирован!")
    currently_pressed_scancodes = set()
    is_menu_active = False

    def keyboard_callback(event):
        global current_selected_idx
        nonlocal is_menu_active

        if event.event_type == "down":
            currently_pressed_scancodes.add(event.scan_code)
        elif event.event_type == "up":
            currently_pressed_scancodes.discard(event.scan_code)

        config = load_config()
        active_hotkey_str = config.get("OVERLAY_HOTKEY", "ctrl+`")

        target_scancodes = set()
        for key_name in active_hotkey_str.split('+'):
            key_name = key_name.strip().lower()
            if key_name == '`':
                target_scancodes.add(41)
            else:
                try:
                    codes = keyboard.key_to_scan_codes(key_name)
                    if codes:
                        target_scancodes.add(codes[0])
                except Exception:
                    pass

        if not target_scancodes:
            return

        is_hotkey_matching = target_scancodes.issubset(currently_pressed_scancodes)

        if is_hotkey_matching:
            if is_app_running and not is_menu_active:
                is_menu_active = True
                sync_sounds_for_overlay()
                if OVERLAY_SOUNDS:
                    root.after(0, open_overlay_ui)

        elif not is_hotkey_matching and is_menu_active:
            is_menu_active = False
            root.after(0, close_overlay_ui)
            if is_app_running:
                play_sound_by_index(current_selected_idx)

    keyboard.hook(keyboard_callback)
    while True:
        time.sleep(1)


import subprocess

def check_for_updates(gui_root):
    """Тихо проверяет наличие новой версии на GitHub Releases при запуске"""
    if not getattr(sys, 'frozen', False):
        return

    api_url = "https://" + "api." + "github.com" + "/repos/" + GITHUB_REPO + "/releases/latest"
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "SoundBotUltimate-Updater"
    }
    try:
        response = requests.get(api_url, headers=headers, timeout=5)
        if response.status_code != 200:
            return

        release_data = response.json()
        latest_version = release_data.get("tag_name", "").lstrip("vV").strip()

        current_tuple = tuple(map(int, APP_VERSION.split(".")))
        latest_tuple = tuple(map(int, latest_version.split(".")))

        if latest_tuple > current_tuple:
            download_url = None
            for asset in release_data.get("assets", []):
                if asset["name"].lower().endswith(".exe"):
                    download_url = asset["browser_download_url"]
                    break

            if not download_url:
                return

            changelog = release_data.get("body") or "Исправления ошибок и улучшения."
            msg = (
                f"Доступна новая версия: v{latest_version} (у вас v{APP_VERSION})\n\n"
                f"Что нового:\n{changelog}\n\n"
                f"Скачать и установить обновление сейчас?"
            )

            def ask_user():
                if messagebox.askyesno("Доступно обновление!", msg):
                    start_update_download(gui_root, download_url)

            gui_root.after(0, ask_user)

    except Exception:
        pass


def start_update_download(gui_root, url):
    """Создает окно прогресса в главном потоке и запускает скачивание в фоне"""
    progress_win = tk.Toplevel(gui_root)
    progress_win.title("Загрузка обновления")
    progress_win.geometry("350x110")
    progress_win.configure(bg="#2f3136")
    progress_win.resizable(False, False)
    progress_win.attributes("-topmost", True)

    lbl = tk.Label(progress_win, text="Скачивание новой версии...", bg="#2f3136", fg="#ffffff", font=("Arial", 10))
    lbl.pack(pady=(15, 10))

    pb = ttk.Progressbar(progress_win, orient="horizontal", length=280, mode="determinate")
    pb.pack(pady=5)

    def worker():
        current_exe = sys.executable
        exe_dir = os.path.dirname(current_exe)
        new_exe = os.path.join(exe_dir, "update_temp.exe")
        bat_script = os.path.join(exe_dir, "updater.bat")

        try:
            with requests.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                total_size = int(r.headers.get('content-length', 0))
                downloaded = 0

                with open(new_exe, "wb") as f:
                    for chunk in r.iter_content(chunk_size=16384):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total_size > 0:
                                pct = int((downloaded / total_size) * 100)
                                gui_root.after(0, lambda p=pct: pb.configure(value=p))

            bat_content = f"""@echo off
            chcp 65001 > nul
            timeout /t 2 /nobreak > nul
            set _MEIPASS=
            set _MEIPASS2=
            set _PYI_PARENT_PROCESS_LEVEL=
            set _PYI_APPLICATION_HOME_DIR=
            set _PYI_ARCHIVE_FILE=
            move /y "{new_exe}" "{current_exe}"
            start "" "{current_exe}"
            del "%~f0"
            """
            with open(bat_script, "w", encoding="utf-8") as f:
                f.write(bat_content)

            # Передаем чистое окружение без переменных PyInstaller
            clean_env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI_", "_MEIPASS"))}
            subprocess.Popen(
                ["cmd.exe", "/c", bat_script],
                env=clean_env,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
            )
            os._exit(0)


        except Exception as e:

            err_msg = str(e)

            gui_root.after(0, progress_win.destroy)

            if os.path.exists(new_exe):

                try:

                    os.remove(new_exe)

                except Exception:

                    pass

            gui_root.after(0, lambda: messagebox.showerror("Ошибка", f"Сбой при загрузке:\n{err_msg}"))

    threading.Thread(target=worker, daemon=True).start()



# ----------------------------------------------------
# 5. ГРАФИЧЕСКИЙ GUI И ПАНЕЛЬ DISCORD
# ----------------------------------------------------
class ConsoleLogRedirector:
    def __init__(self, text_widget):
        self.text_widget = text_widget
        self.stdout = sys.stdout

    def write(self, string):
        if self.stdout is not None:
            try:
                self.stdout.write(string)
            except Exception:
                pass
        try:
            if self.text_widget is not None and self.text_widget.winfo_exists():
                self.text_widget.configure(state="normal")
                self.text_widget.insert(tk.END, string)
                self.text_widget.see(tk.END)
                self.text_widget.configure(state="disabled")
        except Exception:
            pass

    def flush(self):
        if self.stdout is not None:
            try:
                self.stdout.flush()
            except Exception:
                pass


class SoundboardView(discord.ui.View):
    def __init__(self, categories):
        super().__init__(timeout=None)
        self.categories = categories
        self.current_cat_index = 0
        self.create_panel()

    def create_panel(self):
        self.clear_items()
        if not self.categories:
            return

        current_category = self.categories[self.current_cat_index]

        stop_button = discord.ui.Button(label="STOP", style=discord.ButtonStyle.danger, custom_id="sb_stop", row=0)
        stop_button.callback = self.stop_callback
        self.add_item(stop_button)

        prev_button = discord.ui.Button(label="◀️", style=discord.ButtonStyle.secondary, custom_id="sb_prev", row=0,
                                        disabled=(self.current_cat_index == 0))
        prev_button.callback = self.prev_category_callback
        self.add_item(prev_button)

        folder_button = discord.ui.Button(label=f"{current_category}", style=discord.ButtonStyle.secondary,
                                          custom_id="sb_folder", row=0, disabled=True)
        self.add_item(folder_button)

        next_button = discord.ui.Button(label="▶️", style=discord.ButtonStyle.secondary, custom_id="sb_next", row=0,
                                        disabled=(self.current_cat_index == len(self.categories) - 1))
        next_button.callback = self.next_category_callback
        self.add_item(next_button)

        cat_path = os.path.join(SOUNDS_DIR, current_category)
        sound_files = sorted([f for f in os.listdir(cat_path) if f.lower().endswith(('.mp3', '.wav'))]) if os.path.exists(cat_path) else []
        visible_files = sound_files[:20]

        if visible_files:
            buttons_data = []
            max_len = 12

            for index, item in enumerate(visible_files):
                file_name_without_ext, _ = os.path.splitext(item)
                button_emoji = None
                display_name = file_name_without_ext.strip()

                custom_emoji_match = re.match(r"^__([a-zA-Z0-9_]+)__", display_name)
                if custom_emoji_match:
                    emoji_name = custom_emoji_match.group(1)
                    discord_emoji = discord.utils.get(bot.emojis, name=emoji_name)
                    if discord_emoji:
                        button_emoji = discord_emoji
                        display_name = display_name[custom_emoji_match.end():].strip()
                elif display_name:
                    emoji_match = re.match(r"^([\U00010000-\U0010ffff]|\d\ufe0f?\|[\u2600-\u27bf])", display_name)
                    if emoji_match:
                        button_emoji = emoji_match.group(1)
                        display_name = display_name[len(button_emoji):].strip()

                display_name = display_name[:14].strip() or "Звук"
                if len(display_name) > max_len:
                    max_len = len(display_name)

                buttons_data.append({
                    'original_name': item,
                    'display_name': display_name,
                    'emoji': button_emoji,
                    'index': index
                })

            styles = [discord.ButtonStyle.danger, discord.ButtonStyle.success, discord.ButtonStyle.blurple]
            current_style = styles[self.current_cat_index] if self.current_cat_index < 3 else discord.ButtonStyle.secondary

            for data in buttons_data:
                current_row = (data['index'] // 5) + 1
                missing = max_len - len(data['display_name'])
                if data['emoji']:
                    equal_label = " " + data['display_name'] + (missing * "\u200b")
                else:
                    left_pad = missing // 2
                    right_pad = missing - left_pad
                    equal_label = (left_pad * "\u200b\u2800") + data['display_name'] + (right_pad * "\u2800\u200b")

                button = discord.ui.Button(label=equal_label, style=current_style, emoji=data['emoji'],
                                           custom_id=f"sound_{current_category}_{data['original_name']}_{data['index']}",
                                           row=current_row)
                button.callback = self.create_callback(current_category, data['original_name'])
                self.add_item(button)

    async def prev_category_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.current_cat_index -= 1
        self.create_panel()
        await interaction.followup.edit_message(message_id=interaction.message.id, view=self)

    async def next_category_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.current_cat_index += 1
        self.create_panel()
        await interaction.followup.edit_message(message_id=interaction.message.id, view=self)

    async def stop_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        vc = discord.utils.get(bot.voice_clients, guild=interaction.guild)
        if vc and vc.is_connected() and vc.is_playing():
            vc.stop()

    def create_callback(self, category_name, sound_name):
        async def button_callback(interaction: discord.Interaction):
            if not interaction.user.voice:
                await interaction.response.send_message("❌ Сначала зайдите в голосовой канал!", ephemeral=True)
                return
            await interaction.response.defer()
            voice_channel = interaction.user.voice.channel
            vc = discord.utils.get(bot.voice_clients, guild=interaction.guild)

            if vc is None:
                vc = await voice_channel.connect()
            elif vc.channel != voice_channel:
                await vc.move_to(voice_channel)

            found_file = os.path.join(SOUNDS_DIR, category_name, sound_name)
            if not os.path.exists(found_file):
                return

            if vc.is_playing():
                vc.stop()
                await asyncio.sleep(0.15)
            if not vc.is_connected():
                return

            discord_user = interaction.user.display_name
            record_sound_stat(discord_user, category_name, sound_name)

            ffmpeg_executable = os.path.join(sys._MEIPASS, "ffmpeg.exe") if hasattr(sys, "_MEIPASS") else "ffmpeg.exe"
            source = discord.FFmpegPCMAudio(found_file, executable=ffmpeg_executable)
            transformed_source = discord.PCMVolumeTransformer(source, volume=current_volume)
            vc.play(transformed_source, after=lambda e: source.cleanup())
            print(f"🎛️ Панель Discord ({discord_user}): запущен звук {sound_name}")

        return button_callback


class MainControlPanel:
    def __init__(self, root_gui):
        self.root = root_gui
        self.root.title(f"SoundBot Ultimate Control Panel (v{APP_VERSION})")
        self.root.geometry("620x630")
        try:
            icon_path = os.path.join(sys._MEIPASS, "logo.ico") if hasattr(sys, "_MEIPASS") else "logo.ico"
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception:
            pass
        self.root.configure(bg="#2f3136")
        self.config = load_config()
        self.start_app = False

        def add_cyrillic_hotkeys(widget):
            widget.bind("<Control-KeyPress>", lambda e: widget.event_generate("<<Paste>>") if e.keycode == 86 else None, add="+")
            widget.bind("<Control-KeyPress>", lambda e: widget.event_generate("<<Copy>>") if e.keycode == 67 else None, add="+")
            widget.bind("<Control-KeyPress>", lambda e: widget.event_generate("<<SelectAll>>") if e.keycode == 65 else None, add="+")

        self.fix_hotkeys = add_cyrillic_hotkeys

        global current_volume
        try:
            raw_vol = self.config.get("VOLUME", 0.5)
            current_volume = float(raw_vol) if raw_vol != '' else 0.5
        except Exception:
            current_volume = 0.5

        self.setup_styles()
        self.create_widgets()
        # Тихая проверка обновлений при запуске программы
        threading.Thread(target=check_for_updates, args=(self.root,), daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use('default')
        style.configure('TNotebook', background='#202225', borderwidth=0)
        style.configure('TNotebook.Tab', background='#2f3136', foreground='#b9bbbe', font=('Arial', 9, 'bold'), padding=6, width=12, justify="center")
        style.map('TNotebook.Tab', background=[('selected', '#36393f')], foreground=[('selected', '#ffffff')])

    def create_widgets(self):
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # --- ВКЛАДКА 1: РЕЖИМ РАБОТЫ ---
        tab_main = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_main, text="🏠 Режим")

        tk.Label(tab_main, text="Режим работы приложения:", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(anchor="w", padx=20, pady=10)

        self.role_var = tk.StringVar(value=self.config["ROLE"])
        rb_server = tk.Radiobutton(tab_main, text="Хост (Запустить Сервер + Discord Бот)", variable=self.role_var,
                                   value="server", bg="#36393f", fg="#ffffff", selectcolor="#202225", font=("Arial", 10))
        rb_server.pack(anchor="w", padx=30, pady=(2, 10))

        tk.Label(tab_main, text="Discord Token (Для Хоста):", bg="#36393f", fg="#b9bbbe", font=("Arial", 10)).pack(
            anchor="w", padx=50, pady=(0, 2))
        self.token_entry = tk.Entry(tab_main, bg="#202225", fg="#ffffff", insertbackground="white", bd=0, width=75,
                                    font=("Arial", 10))
        self.token_entry.pack(anchor="w", padx=50, ipady=8)
        self.token_entry.insert(0, self.config.get("DISCORD_TOKEN", ""))
        self.fix_hotkeys(self.token_entry)

        volume_frame = tk.Frame(tab_main, bg="#36393f")
        volume_frame.pack(anchor="w", padx=50, pady=(15, 0), fill=tk.X)

        tk.Label(volume_frame, text="Громкость бота:", bg="#36393f", fg="#b9bbbe", font=("Arial", 10)).pack(side=tk.LEFT)
        initial_volume_pct = int(float(self.config.get("VOLUME", 0.5)) * 100)

        self.volume_scale = tk.Scale(
            volume_frame, from_=0, to=100, orient=tk.HORIZONTAL, bg="#36393f", fg="#ffffff",
            troughcolor="#202225", activebackground="#5865F2", bd=0, highlightthickness=0,
            font=("Arial", 9, "bold"), length=200
        )
        self.volume_scale.pack(side=tk.LEFT, padx=15)
        self.volume_scale.set(initial_volume_pct)

        self.greeting_var = tk.BooleanVar(value=self.config.get("GREETING_ENABLED", True))
        chk_greeting = tk.Checkbutton(
            tab_main, text="Включить приветствие (hello.mp3) при входе", variable=self.greeting_var,
            bg="#36393f", fg="#ffffff", selectcolor="#202225", activebackground="#36393f", activeforeground="#ffffff",
            font=("Arial", 10)
        )
        chk_greeting.pack(anchor="w", padx=50, pady=(15, 20))

        self.discord_panel_var = tk.BooleanVar(value=self.config.get("DISCORD_PANEL_ENABLED", True))
        chk_discord_panel = tk.Checkbutton(
            tab_main, text="Включить интерактивную панель кнопок в Discord",
            variable=self.discord_panel_var, bg="#36393f", fg="#ffffff", selectcolor="#202225",
            activebackground="#36393f", activeforeground="#ffffff", font=("Arial", 10)
        )
        chk_discord_panel.pack(anchor="w", padx=50, pady=(0, 15))

        lbl_separator = tk.Label(
            tab_main,
            text="--------------------------------------------------------------------------------------------------------------------------------------------------",
            bg="#36393f", fg="#202225", font=("Arial", 10, "bold")
        )
        lbl_separator.pack(anchor="w", padx=20, pady=(10, 20))

        rb_client = tk.Radiobutton(tab_main, text="Клиент (Только Оверлей для подключения к другу)",
                                   variable=self.role_var, value="client", bg="#36393f", fg="#ffffff",
                                   selectcolor="#202225", font=("Arial", 10))
        rb_client.pack(anchor="w", padx=30, pady=(0, 10))

        tk.Label(tab_main, text="IP Адрес Сервера (Для Клиента):", bg="#36393f", fg="#b9bbbe",
                 font=("Arial", 10)).pack(anchor="w", padx=50, pady=(0, 2))
        self.ip_entry = tk.Entry(tab_main, bg="#202225", fg="#ffffff", insertbackground="white", bd=0, width=25,
                                 font=("Arial", 10))
        self.ip_entry.pack(anchor="w", padx=50, ipady=8)
        self.ip_entry.insert(0, self.config.get("SERVER_IP", "127.0.0.1"))
        self.fix_hotkeys(self.ip_entry)


        def auto_save_main(*args):
            global current_volume, active_audio_stream
            self.config["ROLE"] = self.role_var.get()
            self.config["DISCORD_TOKEN"] = self.token_entry.get().strip()
            self.config["SERVER_IP"] = self.ip_entry.get().strip()
            self.config["GREETING_ENABLED"] = self.greeting_var.get()
            self.config["DISCORD_PANEL_ENABLED"] = self.discord_panel_var.get()

            calculated_vol = round(self.volume_scale.get() / 100, 2)
            self.config["VOLUME"] = calculated_vol
            current_volume = calculated_vol

            if active_audio_stream is not None:
                try:
                    active_audio_stream.volume = calculated_vol
                except Exception:
                    pass

            if hasattr(self, "btn_reset_stats"):
                if self.config["ROLE"] == "server":
                    self.btn_reset_stats.pack(side=tk.LEFT, padx=10)
                else:
                    self.btn_reset_stats.pack_forget()

            save_config(self.config)

        self.role_var.trace_add("write", auto_save_main)
        self.greeting_var.trace_add("write", auto_save_main)
        self.token_entry.bind("<FocusOut>", auto_save_main)
        self.ip_entry.bind("<FocusOut>", auto_save_main)
        self.volume_scale.configure(command=lambda e: auto_save_main())
        self.discord_panel_var.trace_add("write", auto_save_main)

        # --- ВКЛАДКА 2: СЕЛЕКТОР ---
        tab_keys = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_keys, text="⚙️ Селектор")

        tk.Label(tab_keys, text="Кликните по полю ниже, чтобы изменить комбинацию:", bg="#36393f", fg="#b9bbbe",
                 font=("Arial", 10)).pack(anchor="w", padx=20, pady=(15, 5))
        row_frame = tk.Frame(tab_keys, bg="#36393f")
        row_frame.pack(anchor="w", padx=20, pady=5, fill=tk.X)

        self.hotkey_entry = tk.Entry(row_frame, bg="#202225", fg="#ffffff", readonlybackground="#202225", bd=0,
                                     font=("Arial", 10, "bold"), width=25, justify="center", cursor="hand2")
        self.hotkey_entry.pack(side=tk.LEFT, ipady=8)
        self.hotkey_entry.insert(0, self.config.get("OVERLAY_HOTKEY", "ctrl+`"))
        self.hotkey_entry.configure(state="readonly")

        tk.Label(row_frame, text="Комбинация клавиш для вызова селектора", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=15)

        def record_new_hotkey(event):
            old_hotkey = self.hotkey_entry.get()
            self.hotkey_entry.configure(state="normal")
            self.hotkey_entry.delete(0, tk.END)
            self.hotkey_entry.insert(0, "⌛ Нажмите клавиши... (Esc - отмена)")
            self.hotkey_entry.configure(bg="#FAA61A", fg="#000000")
            self.root.update()
            time.sleep(0.2)

            pressed_keys = set()
            final_hotkey = ""
            while True:
                ev = keyboard.read_event(suppress=True)
                if ev.name == 'esc' and ev.event_type == keyboard.KEY_DOWN:
                    final_hotkey = old_hotkey
                    break
                if ev.event_type == keyboard.KEY_DOWN:
                    pressed_keys.add(ev.name)
                elif ev.event_type == keyboard.KEY_UP and pressed_keys:
                    final_hotkey = "+".join(sorted(list(pressed_keys)))
                    break

            self.hotkey_entry.delete(0, tk.END)
            self.hotkey_entry.insert(0, final_hotkey)
            self.hotkey_entry.configure(state="readonly", bg="#202225", fg="#ffffff", readonlybackground="#202225")
            self.config["OVERLAY_HOTKEY"] = final_hotkey
            save_config(self.config)

        self.hotkey_entry.bind("<Button-1>", record_new_hotkey)

        style_row_frame = tk.Frame(tab_keys, bg="#36393f")
        style_row_frame.pack(anchor="w", padx=20, pady=15, fill=tk.X)

        self.sound_effects_var = tk.BooleanVar(value=self.config.get("SOUND_EFFECTS", True))
        chk_sound = tk.Checkbutton(
            style_row_frame, text="Звуковые щелчки при переходе между сегментами",
            variable=self.sound_effects_var, bg="#36393f", fg="#ffffff", selectcolor="#202225",
            activebackground="#36393f", activeforeground="#ffffff", font=("Arial", 10)
        )
        chk_sound.pack(side=tk.LEFT, anchor="w")

        self.sound_preset_var = tk.StringVar()
        current_preset = self.config.get("SELECTOR_SOUND", "Классический клик")
        self.sound_preset_var.set(current_preset)
        self.sound_presets = ["Классический клик", "Механический щелчок", "Мягкий затвор", "Быстрый дабл-клик",
                              "Пользовательский..."]

        self.preset_dropdown = ttk.Combobox(
            style_row_frame, textvariable=self.sound_preset_var, values=self.sound_presets,
            state="readonly", font=("Arial", 10), width=22
        )
        self.preset_dropdown.pack(side=tk.LEFT, padx=30)

        self.root.option_add('*TCombobox*Listbox.background', '#202225')
        self.root.option_add('*TCombobox*Listbox.foreground', '#ffffff')

        self.custom_click_path = tk.StringVar(
            value=self.config.get("CUSTOM_SELECTOR_SOUND", "Кликните сюда, чтобы выбрать файл .wav ..."))
        self.custom_sound_frame = tk.Frame(tab_keys, bg="#36393f")

        def choose_custom_click_file(event):
            filepath = filedialog.askopenfilename(title="Выберите звук переключения секторов",
                                                  filetypes=[("Аудиофайлы WAV", "*.wav")])
            if filepath:
                self.custom_click_path.set(filepath)
                lbl_custom_click.configure(fg="#ffffff")
                self.config["CUSTOM_SELECTOR_SOUND"] = filepath
                save_config(self.config)

        lbl_custom_click = tk.Label(
            self.custom_sound_frame, textvariable=self.custom_click_path, bg="#202225",
            fg="#b9bbbe" if "Кликните" in self.custom_click_path.get() else "#ffffff",
            font=("Arial", 10, "italic"), width=80, anchor="w", padx=1, pady=8, cursor="hand2"
        )
        lbl_custom_click.pack(anchor="w", pady=5)
        lbl_custom_click.bind("<Button-1>", choose_custom_click_file)

        def toggle_custom_sound_visibility(*args):
            if self.sound_preset_var.get() == "Пользовательский...":
                self.custom_sound_frame.pack(anchor="w", padx=20, pady=5)
            else:
                self.custom_sound_frame.pack_forget()

        self.sound_preset_var.trace_add("write", toggle_custom_sound_visibility)
        self.root.after(150, toggle_custom_sound_visibility)

        def auto_save_selector(*args):
            self.config["SOUND_EFFECTS"] = self.sound_effects_var.get()
            self.config["SELECTOR_SOUND"] = self.sound_preset_var.get()
            save_config(self.config)

        self.sound_effects_var.trace_add("write", auto_save_selector)
        self.preset_dropdown.bind("<<ComboboxSelected>>", auto_save_selector)

        # --- ВКЛАДКА 3: ЦВЕТА КАТЕГОРИЙ ---
        tab_colors = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_colors, text="🎨 Цвета")

        list_container = tk.Frame(tab_colors, bg="#36393f", height=330)
        list_container.pack(side="top", fill="both", expand=True, padx=10, pady=(10, 0))
        list_container.pack_propagate(False)

        canvas_scroll = tk.Canvas(list_container, bg="#36393f", highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_container, orient="vertical", command=canvas_scroll.yview)
        scrollable_frame = tk.Frame(canvas_scroll, bg="#36393f")
        scrollable_frame.bind("<Configure>", lambda e: canvas_scroll.configure(scrollregion=canvas_scroll.bbox("all")))
        canvas_scroll.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas_scroll.configure(yscrollcommand=scrollbar.set)
        canvas_scroll.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        list_container.bind("<Enter>", lambda e: canvas_scroll.bind_all("<MouseWheel>", lambda ev: canvas_scroll.yview_scroll(int(-1 * (ev.delta / 120)), "units")))
        list_container.bind("<Leave>", lambda e: canvas_scroll.unbind_all("<MouseWheel>"))

        if "COLORS" not in self.config:
            self.config["COLORS"] = {}
        self.color_buttons = {}

        def render_color_rows():
            for widget in scrollable_frame.winfo_children():
                widget.destroy()
            self.color_buttons.clear()

            current_cats = []
            if self.config.get("ROLE") == "server":
                if os.path.exists(SOUNDS_DIR):
                    current_cats = sorted([f for f in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, f))])
            else:
                server_ip = self.config.get("SERVER_IP", "127.0.0.1")
                server_port = self.config.get("SERVER_PORT", 5000)
                try:
                    res = requests.get(f"http://{server_ip}:{server_port}/get_sounds", timeout=1.5)
                    if res.status_code == 200:
                        current_cats = list(res.json().get("categories", {}).keys())
                except Exception:
                    pass

            if not current_cats:
                current_cats = ["Категория 1", "Категория 2", "Категория 3"]

            for row_idx, name in enumerate(current_cats):
                if name not in self.config["COLORS"]:
                    self.config["COLORS"][name] = "#747F8D"

                lbl = tk.Label(scrollable_frame, text=f"📁 {name}: ", bg="#36393f", fg="#ffffff", font=("Arial", 10, "bold"))
                lbl.grid(row=row_idx, column=0, padx=10, pady=8, sticky="w")

                btn = tk.Button(scrollable_frame, text="Выбрать цвет", bg=self.config["COLORS"][name], fg="#000000",
                                width=15, command=lambda n=name: self.pick_category_color(n))
                btn.grid(row=row_idx, column=1, padx=20, pady=8)
                self.color_buttons[name] = btn

        render_color_rows()

        bottom_container = tk.Frame(tab_colors, bg="#36393f")
        bottom_container.pack(side="bottom", fill="x", padx=20, pady=20)

        self.new_cat_entry = tk.Entry(bottom_container, bg="#202225", fg="#ffffff", insertbackground="white", bd=0,
                                      font=("Arial", 10, "bold"), width=25)
        self.new_cat_entry.pack(side=tk.LEFT, ipady=8)
        self.fix_hotkeys(self.new_cat_entry)

        def add_new_category_folder():
            cat_name = self.new_cat_entry.get().strip()
            if not cat_name:
                return
            for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']:
                if char in cat_name:
                    messagebox.showwarning("Внимание", "Имя категории содержит запрещенные символы Windows!")
                    return

            new_folder_path = os.path.join(SOUNDS_DIR, cat_name)
            if os.path.exists(new_folder_path):
                messagebox.showwarning("Внимание", f"Категория '{cat_name}' уже существует!")
                return

            try:
                os.makedirs(new_folder_path)
                self.config["COLORS"][cat_name] = "#747F8D"
                save_config(self.config)
                self.new_cat_entry.delete(0, tk.END)
                render_color_rows()
                updated_cats = sorted([f for f in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, f))])
                self.category_dropdown.configure(values=updated_cats)
            except Exception as err:
                messagebox.showerror("Ошибка", f"Не удалось создать категорию: {err}")

        btn_add_cat = tk.Button(
            bottom_container, text="📁 Новая папка", bg="#4f545c", fg="#ffffff", font=("Arial", 10, "bold"), bd=0,
            activebackground="#686d73", activeforeground="white", command=add_new_category_folder, width=15, height=2
        )
        btn_add_cat.pack(side=tk.LEFT, padx=10)

        def delete_category_folder():
            cat_name = self.new_cat_entry.get().strip()
            if not cat_name:
                messagebox.showwarning("Внимание", "Введите название категории для удаления в поле слева!")
                return
            folder_to_delete = os.path.join(SOUNDS_DIR, cat_name)
            if not os.path.exists(folder_to_delete):
                messagebox.showwarning("Внимание", f"Категория '{cat_name}' не найдена на диске!")
                return

            if messagebox.askyesno("Удаление категории", f"Навсегда удалить категорию '{cat_name}' и ВСЕ звуки внутри?"):
                try:
                    winsound.PlaySound(None, winsound.SND_PURGE)
                    time.sleep(0.1)

                    def remove_readonly(func, path, excinfo):
                        import stat
                        os.chmod(path, stat.S_IWRITE)
                        func(path)

                    shutil.rmtree(folder_to_delete, onerror=remove_readonly)
                    if "COLORS" in self.config and cat_name in self.config["COLORS"]:
                        del self.config["COLORS"][cat_name]
                    save_config(self.config)
                    self.new_cat_entry.delete(0, tk.END)
                    render_color_rows()
                    updated_cats = sorted([f for f in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, f))])
                    self.category_dropdown.configure(values=updated_cats)
                    print(f"🗑️ Удалена категория: {cat_name}")
                except Exception as err:
                    messagebox.showerror("Ошибка", f"Не удалось удалить категорию: {err}")

        btn_delete_cat = tk.Button(
            bottom_container, text="🗑️ Удалить", bg="#4f545c", fg="#ffffff", font=("Arial", 10, "bold"), bd=0,
            activebackground="#686d73", activeforeground="white", command=delete_category_folder, width=15, height=2
        )
        btn_delete_cat.pack(side=tk.LEFT, padx=10)

        # --- ВКЛАДКА 4: ДОБАВЛЕНИЕ ЗВУКОВ ---
        tab_sounds = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_sounds, text="📁 Звуки")
        self.selected_file_path = tk.StringVar(value="Кликните сюда, чтобы выбрать аудиофайл... (.mp3 / .wav)")

        tk.Label(tab_sounds, text="Шаг 1: Выберите аудиофайл", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(anchor="w", padx=20, pady=(15, 5))

        def choose_audio_file(event):
            filepath = filedialog.askopenfilename(title="Выберите звук", filetypes=[("Аудиофайлы", "*.mp3 *.wav")])
            if filepath:
                self.selected_file_path.set(filepath)
                lbl_file_path.configure(fg="#ffffff")
                raw_filename = os.path.basename(filepath)
                clean_name_without_ext, _ = os.path.splitext(raw_filename)
                self.name_entry.delete(0, tk.END)
                self.name_entry.insert(0, clean_name_without_ext)

        lbl_file_path = tk.Label(tab_sounds, textvariable=self.selected_file_path, bg="#202225", fg="#b9bbbe",
                                 font=("Arial", 10, "italic"), width=55, anchor="w", padx=15, pady=8, cursor="hand2")
        lbl_file_path.pack(anchor="w", padx=20, pady=5)
        lbl_file_path.bind("<Button-1>", choose_audio_file)

        tk.Label(tab_sounds, text="Шаг 1.5: Кастомизация звука (Опционально)", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(anchor="w", padx=20, pady=(15, 5))

        emoji_frame = tk.Frame(tab_sounds, bg="#36393f")
        emoji_frame.pack(anchor="w", padx=20, fill=tk.X, pady=5)

        self.emoji_entry = tk.Entry(emoji_frame, bg="#202225", fg="#ffffff", insertbackground="white", bd=0,
                                    font=("Arial", 11, "bold"), width=8, justify="center")
        self.emoji_entry.pack(side=tk.LEFT, ipady=8)
        self.fix_hotkeys(self.emoji_entry)

        tk.Label(emoji_frame, text="Эмодзи", bg="#36393f", fg="#b9bbbe", font=("Arial", 9)).pack(side=tk.LEFT, padx=(5, 20))

        self.name_entry = tk.Entry(emoji_frame, bg="#202225", fg="#ffffff", insertbackground="white", bd=0,
                                   font=("Arial", 11, "bold"), width=25, justify="left")
        self.name_entry.pack(side=tk.LEFT, ipady=8)
        self.fix_hotkeys(self.name_entry)

        tk.Label(emoji_frame, text="Новое название (без .mp3)", bg="#36393f", fg="#b9bbbe", font=("Arial", 9)).pack(side=tk.LEFT, padx=5)

        tk.Label(tab_sounds, text="Шаг 2: Выберите категорию", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(anchor="w", padx=20, pady=(15, 5))

        categories = sorted([f for f in os.listdir(SOUNDS_DIR) if os.path.isdir(os.path.join(SOUNDS_DIR, f))]) if os.path.exists(SOUNDS_DIR) else ["Категория 1"]
        self.category_var = tk.StringVar(value=categories[0] if categories else "")

        self.category_dropdown = ttk.Combobox(tab_sounds, textvariable=self.category_var, values=categories,
                                              state="readonly", font=("Arial", 10), width=25)
        self.category_dropdown.pack(anchor="w", padx=20, pady=5)

        tk.Label(tab_sounds, text="Файлы в выбранной категории:", bg="#36393f", fg="#b9bbbe",
                 font=("Arial", 9, "bold")).pack(anchor="w", padx=20, pady=(10, 2))

        listbox_frame = tk.Frame(tab_sounds, bg="#36393f")
        listbox_frame.pack(anchor="w", padx=20, pady=2, fill=tk.X)
        listbox_frame.pack_propagate(False)
        listbox_frame.configure(height=150, width=440)

        self.sounds_listbox = tk.Listbox(
            listbox_frame, bg="#202225", fg="#ffffff", bd=0, highlightthickness=0,
            font=("Arial", 9), selectbackground="#5865F2", selectforeground="#ffffff"
        )
        list_scroll = ttk.Scrollbar(listbox_frame, orient="vertical", command=self.sounds_listbox.yview)
        self.sounds_listbox.configure(yscrollcommand=list_scroll.set)
        self.sounds_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        list_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        def refresh_category_files(event=None):
            self.sounds_listbox.delete(0, tk.END)
            selected_cat = self.category_var.get()
            if not selected_cat:
                return
            cat_path = os.path.join(SOUNDS_DIR, selected_cat)
            if os.path.exists(cat_path):
                files = sorted([f for f in os.listdir(cat_path) if f.lower().endswith(('.mp3', '.wav'))])
                for idx, file in enumerate(files):
                    self.sounds_listbox.insert(tk.END, f"  {idx + 1}. {file}")
            if self.sounds_listbox.size() == 0:
                self.sounds_listbox.insert(tk.END, "  [ Категория пока пуста. Добавьте первый звук! ]")

        self.category_dropdown.bind("<<ComboboxSelected>>", refresh_category_files)
        self.root.after(100, refresh_category_files)

        bottom_sounds_frame = tk.Frame(tab_sounds, bg="#36393f")
        bottom_sounds_frame.pack(side="bottom", anchor="w", padx=20, pady=20, fill=tk.X)
        lbl_status_sounds = tk.Label(bottom_sounds_frame, text="", bg="#36393f", font=("Arial", 10, "bold"))

        def upload_sound():
            src_file = self.selected_file_path.get()
            target_cat = self.category_var.get()
            user_emoji = self.emoji_entry.get().strip()
            user_name = self.name_entry.get().strip()

            if "Кликните сюда" in src_file or not src_file:
                lbl_status_sounds.configure(text="⚠ Сначала выберите аудиофайл!", fg="#FAA61A")
                return
            try:
                orig_basename = os.path.basename(src_file)
                _, file_extension = os.path.splitext(orig_basename)
                final_name_without_ext = user_name if user_name else os.path.splitext(orig_basename)[0]
                final_filename = f"{user_emoji} {final_name_without_ext}{file_extension}" if user_emoji else f"{final_name_without_ext}{file_extension}"
                dest_file = os.path.join(SOUNDS_DIR, target_cat, final_filename)

                if os.path.exists(dest_file):
                    if not messagebox.askyesno("Файл уже существует", f"Заменить '{final_filename}' в категории '{target_cat}'?"):
                        lbl_status_sounds.configure(text="❌ Загрузка отменена", fg="#FF4B4B")
                        self.root.after(3000, lambda: lbl_status_sounds.configure(text=""))
                        return

                shutil.copy(src_file, dest_file)
                lbl_status_sounds.configure(text="✓ Звук успешно добавлен!", fg="#23A55A")
                refresh_category_files()
                self.selected_file_path.set("Кликните сюда, чтобы выбрать аудиофайл... (.mp3 / .wav)")
                lbl_file_path.configure(fg="#b9bbbe")
                self.emoji_entry.delete(0, tk.END)
                self.name_entry.delete(0, tk.END)
            except Exception as e:
                lbl_status_sounds.configure(text=f"❌ Ошибка: {str(e)[:20]}", fg="#FF4B4B")
            self.root.after(3000, lambda: lbl_status_sounds.configure(text=""))

        def delete_selected_sound():
            selected_indices = self.sounds_listbox.curselection()
            if not selected_indices:
                lbl_status_sounds.configure(text="⚠ Сначала выберите звук!", fg="#FAA61A")
                self.root.after(3000, lambda: lbl_status_sounds.configure(text=""))
                return
            selected_text = self.sounds_listbox.get(selected_indices)
            if "[ Категория пока пуста" in selected_text:
                return
            try:
                filename_clean = selected_text.split(". ", 1)[1].strip()
            except IndexError:
                filename_clean = selected_text.strip()

            file_to_delete = os.path.join(SOUNDS_DIR, self.category_var.get(), filename_clean)
            if messagebox.askyesno("Подтверждение", f"Навсегда удалить файл:\n{filename_clean}?"):
                try:
                    if os.path.exists(file_to_delete):
                        os.remove(file_to_delete)
                        lbl_status_sounds.configure(text="🗑 Файл удален!", fg="#23A55A")
                        refresh_category_files()
                except Exception as e:
                    lbl_status_sounds.configure(text=f"❌ Ошибка: {str(e)[:20]}", fg="#FF4B4B")
                self.root.after(3000, lambda: lbl_status_sounds.configure(text=""))

        tk.Button(bottom_sounds_frame, text="📥 Загрузить", bg="#5865F2", fg="#ffffff",
                  font=("Arial", 10, "bold"), bd=0, command=upload_sound, width=15, height=2).pack(side=tk.LEFT)
        tk.Button(bottom_sounds_frame, text="🗑 Удалить", bg="#4f545c", fg="#ffffff",
                  font=("Arial", 10, "bold"), bd=0, command=delete_selected_sound, width=15, height=2).pack(side=tk.LEFT, padx=10)
        lbl_status_sounds.pack(side=tk.LEFT, padx=15)

        # --- ВКЛАДКА 5: СТАТИСТИКА ИСПОЛЬЗОВАНИЯ ---
        tab_stats = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_stats, text="📈 Статистика")

        top_stats_bar = tk.Frame(tab_stats, bg="#36393f")
        top_stats_bar.pack(anchor="w", padx=20, pady=(15, 5), fill=tk.X)

        tk.Label(top_stats_bar, text="Выберите участника:", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(side=tk.LEFT)

        ALL_USERS_OPTION = "📊 Общий рейтинг"
        self.stats_user_var = tk.StringVar(value=ALL_USERS_OPTION)
        self.stats_user_dropdown = ttk.Combobox(
            top_stats_bar, textvariable=self.stats_user_var,
            values=[ALL_USERS_OPTION], state="readonly", font=("Arial", 10), width=32
        )
        self.stats_user_dropdown.pack(side=tk.LEFT, padx=15)

        bottom_stats_frame = tk.Frame(tab_stats, bg="#36393f")
        bottom_stats_frame.pack(side="bottom", anchor="w", padx=20, pady=20, fill=tk.X)

        stats_frame = tk.Frame(tab_stats, bg="#36393f")
        stats_frame.pack(anchor="w", padx=20, pady=5, fill=tk.BOTH, expand=True)

        stats_text = tk.Text(stats_frame, bg="#202225", fg="#dcddde", bd=0, highlightthickness=0,
                             font=("Consolas", 9), state="disabled", padx=10, pady=10)
        stats_scroll = ttk.Scrollbar(stats_frame, orient="vertical", command=stats_text.yview)
        stats_text.configure(yscrollcommand=stats_scroll.set)

        stats_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        stats_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        def refresh_stats_view(event=None):
            if self.config.get("ROLE") == "server":
                data = load_stats()
            else:
                server_ip = self.config.get("SERVER_IP", "127.0.0.1")
                server_port = self.config.get("SERVER_PORT", 5000)
                try:
                    res = requests.get(f"http://{server_ip}:{server_port}/get_stats", timeout=2)
                    if res.status_code == 200 and res.json().get("status") == "success":
                        data = res.json().get("stats", {"users": {}, "sounds": {}})
                    else:
                        raise Exception("Неверный ответ сервера")
                except Exception:
                    stats_text.configure(state="normal")
                    stats_text.delete("1.0", tk.END)
                    stats_text.insert(tk.END, "📡 Нет связи с сервером Хоста.\nСтатистика недоступна в автономном режиме.")
                    stats_text.configure(state="disabled")
                    return

            users = data.get("users", {})
            sounds = data.get("sounds", {})

            # Обновляем выпадающий список участников
            sorted_user_names = sorted(
                users.keys(),
                key=lambda u: users[u].get("total", 0),
                reverse=True
            )
            dropdown_values = [ALL_USERS_OPTION] + sorted_user_names
            self.stats_user_dropdown.configure(values=dropdown_values)

            selected_target = self.stats_user_var.get()
            if selected_target not in dropdown_values:
                selected_target = ALL_USERS_OPTION
                self.stats_user_var.set(ALL_USERS_OPTION)

            lines = []
            grand_total = sum(u.get("total", 0) for u in users.values())

            if selected_target == ALL_USERS_OPTION:
                lines.append("🏆 ТОП УЧАСТНИКОВ (кто чаще всего запускает звуки):")
                lines.append("-" * 60)
                if not users:
                    lines.append("  Пока нет данных. Запустите любой звук!")
                else:
                    for rank, uname in enumerate(sorted_user_names, 1):
                        uinfo = users[uname]
                        total_cnt = uinfo.get("total", 0)
                        share_pct = round((total_cnt / grand_total) * 100, 1) if grand_total > 0 else 0
                        usounds = uinfo.get("sounds", {})
                        fav_sound = max(usounds.items(), key=lambda x: x[1])[0] if usounds else "-"
                        lines.append(f"  {rank}. {uname} — {total_cnt} раз(а) ({share_pct}%) | Топ: {fav_sound}")

                lines.append("\n🔥 ОБЩИЙ ТОП ПОПУЛЯРНЫХ ЗВУКОВ:")
                lines.append("-" * 60)
                if not sounds:
                    lines.append("  Список пуст.")
                else:
                    sorted_sounds = sorted(sounds.items(), key=lambda x: x[1], reverse=True)[:25]
                    for rank, (sname, cnt) in enumerate(sorted_sounds, 1):
                        lines.append(f"  {rank}. {sname} — {cnt} запуск(ов)")
            else:
                # Детальная статистика по выбранному участнику
                uinfo = users.get(selected_target, {"total": 0, "sounds": {}})
                user_total = uinfo.get("total", 0)
                usounds = uinfo.get("sounds", {})
                share_pct = round((user_total / grand_total) * 100, 1) if grand_total > 0 else 0

                lines.append(f"👤 ПРОФИЛЬ УЧАСТНИКА: {selected_target}")
                lines.append("=" * 60)
                lines.append(f"  • Всего запущено звуков: {user_total} ({share_pct}% от всех запусков)")
                lines.append(f"  • Уникальных звуков использовано: {len(usounds)}")
                lines.append("\n🎵 РЕЙТИНГ ЗВУКОВ ЭТОГО УЧАСТНИКА:")
                lines.append("-" * 60)

                if not usounds:
                    lines.append("  У этого участника пока нет запусков.")
                else:
                    sorted_user_sounds = sorted(usounds.items(), key=lambda x: x[1], reverse=True)
                    for rank, (sname, cnt) in enumerate(sorted_user_sounds, 1):
                        s_pct = round((cnt / user_total) * 100, 1) if user_total > 0 else 0
                        lines.append(f"  {rank}. {sname} — {cnt} раз(а) ({s_pct}%)")

            stats_text.configure(state="normal")
            stats_text.delete("1.0", tk.END)
            stats_text.insert(tk.END, "\n".join(lines))
            stats_text.configure(state="disabled")

        self.stats_user_dropdown.bind("<<ComboboxSelected>>", refresh_stats_view)

        def handle_reset_stats():
            if messagebox.askyesno("Сброс статистики", "Вы уверены, что хотите полностью обнулить всю статистику?"):
                reset_all_stats()
                self.stats_user_var.set(ALL_USERS_OPTION)
                refresh_stats_view()
                print("📊 Статистика использования звуков полностью сброшена.")

        tk.Button(bottom_stats_frame, text="🔄 Обновить", bg="#5865F2", fg="#ffffff",
                  font=("Arial", 10, "bold"), bd=0, command=refresh_stats_view, width=15, height=2).pack(side=tk.LEFT)

        self.btn_reset_stats = tk.Button(
            bottom_stats_frame, text="🗑 Сбросить", bg="#4f545c", fg="#ffffff",
            font=("Arial", 10, "bold"), bd=0, activebackground="#686d73", activeforeground="white",
            command=handle_reset_stats, width=15, height=2
        )
        if self.config.get("ROLE") == "server":
            self.btn_reset_stats.pack(side=tk.LEFT, padx=10)

        # --- ВКЛАДКА 6: КОНСОЛЬ ЛОГОВ ---
        tab_logs = tk.Frame(notebook, bg="#36393f")
        notebook.add(tab_logs, text="📊 Консоль")

        tk.Label(tab_logs, text="Логи работы приложения в реальном времени:", bg="#36393f", fg="#ffffff",
                 font=("Arial", 10, "bold")).pack(anchor="w", padx=20, pady=(15, 5))

        log_frame = tk.Frame(tab_logs, bg="#36393f")
        log_frame.pack(anchor="w", padx=20, pady=5, fill=tk.BOTH, expand=True)

        self.log_text = tk.Text(log_frame, bg="#202225", fg="#8e9297", bd=0, highlightthickness=0, font=("Consolas", 9),
                                state="disabled")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        sys.stdout = ConsoleLogRedirector(self.log_text)

        def on_tab_changed(event):
            idx = notebook.index("current")
            if idx == 2:
                render_color_rows()
            elif idx == 4:
                refresh_stats_view()

        notebook.bind("<<NotebookTabChanged>>", on_tab_changed)

        # === ГЛОБАЛЬНАЯ КНОПКА ЗАПУСКА / ОСТАНОВКИ ===
        def global_toggle_application():
            global is_app_running, flask_server_instance, active_audio_stream

            if not is_app_running:
                is_app_running = True
                btn_global_start.configure(text="🛑 ОСТАНОВИТЬ SOUNDBOT ULTIMATE", bg="#ED4245", activebackground="#bc3438")
                notebook.select(tab_logs)

                auto_save_main()
                final_config = self.config
                print(f"🚀 Инициализация режима: {final_config['ROLE'].upper()}")

                if final_config["ROLE"] == "server":
                    threading.Thread(
                        target=run_flask_server,
                        args=(final_config.get("SERVER_IP", "127.0.0.1"), final_config.get("SERVER_PORT", 5000)),
                        daemon=True
                    ).start()
                    threading.Thread(
                        target=run_discord_bot,
                        args=(final_config.get("DISCORD_TOKEN", ""),),
                        daemon=True
                    ).start()
            else:
                print("\n⏳ Начинается процесс остановки фоновых служб...")
                is_app_running = False

                if self.config.get("ROLE") == "server" and bot is not None:
                    try:
                        if bot.voice_clients:
                            vc = bot.voice_clients[0]
                            asyncio.run_coroutine_threadsafe(vc.disconnect(), bot.loop)
                        asyncio.run_coroutine_threadsafe(bot.close(), bot.loop)
                        print("🤖 Discord Бот: Сессия закрыта, бот ушёл в оффлайн.")
                    except Exception as e:
                        print(f"⚠️ Не удалось отключить бота: {e}")

                if flask_server_instance is not None:
                    try:
                        flask_server_instance.shutdown()
                        flask_server_instance = None
                        print("🌐 Сетевой сервер Flask остановлен.")
                    except Exception as e:
                        print(f"⚠️ Ошибка при остановке веб-сервера: {e}")

                if root is not None:
                    try:
                        root.after(0, root.withdraw)
                    except Exception:
                        pass

                active_audio_stream = None
                btn_global_start.configure(text="🚀 ЗАПУСТИТЬ SOUNDBOT ULTIMATE", bg="#23A55A", activebackground="#1a7a42")
                print("✅ Все службы успешно остановлены.\n")

        btn_global_start = tk.Button(
            self.root, text="🚀 ЗАПУСТИТЬ SOUNDBOT ULTIMATE", bg="#23A55A", fg="#ffffff",
            font=("Arial", 11, "bold"), bd=0, activebackground="#1a7a42", activeforeground="white",
            command=global_toggle_application, height=2
        )
        btn_global_start.pack(side="bottom", fill=tk.X, padx=10, pady=(0, 10))

    def pick_category_color(self, category_name):
        color = colorchooser.askcolor(title=f"Цвет для '{category_name}'", initialcolor=self.config["COLORS"].get(category_name, "#747F8D"))
        if color and color[1]:
            hex_color = color[1]
            self.config["COLORS"][category_name] = hex_color
            self.color_buttons[category_name].configure(bg=hex_color)
            save_config(self.config)
            self.root.update_idletasks()


# ----------------------------------------------------
# 6. ДИСПЕТЧЕР ПОТОКОВ (ГЛАВНЫЙ СТАРТ)
# ----------------------------------------------------
if __name__ == "__main__":
    root_gui = tk.Tk()
    app_gui = MainControlPanel(root_gui)

    threading.Thread(target=init_overlay_window, daemon=True).start()
    threading.Thread(target=handle_hotkey_events, daemon=True).start()

    root_gui.mainloop()
    print("\nПрограмма успешно завершена.")
