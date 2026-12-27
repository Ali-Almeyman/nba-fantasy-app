#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 NBA FANTASY 2026-27 - UNIFIED LIVE DATA SYNC SCRIPT (v4.0 - Auto-Rounds & B2B/2G)
================================================================================
 المهام التي ينفذها السكربت تلقائياً:
 1. نظام الجولات التلقائي (Auto-Rounds): تقسيم جدول NBA الرسمي إلى جولات متكاملة
    (2-3 أيام مباريات متتالية) مع قفل الديدلاين قبل أول مباراة في الجولة بـ 15 دقيقة
    والانتقال التلقائي للجولة التالية فور انتهاء آخر مباراة في الجولة.
 2. كشف ووسم مباريات الباك تو باك (⚡ B2B) ودبل الجولة (🔥 2G) لكل فريق، وجمع نقاط
    المباراتين معاً في رصيد الجولة (roundFpts = game1 + game2) مع حفظ currentRoundGames.
 3. سحب جميع لاعبي الـ NBA النشطين (500+ لاعب من الـ 30 فريقاً) مع الصور والأرقام والمتوسطات.
 4. سحب جدول المباريات وآخر 3 مباريات لعبها كل لاعب (Box Score) + الـ 3 مباريات القادمة لكل فريق.
 5. حساب نقاط الفانتازي شاملاً:
    - بونص 5+ ثلاثيات في المباراة (+2 PTS)
    - بونص تقييم المباراة العالي >= 8.0 / 10 عبر معادلة Hollinger GmSc (+2 PTS)
 6. سحب تقارير الإصابات الرسمية (تاريخ العودة المتوقع + تاريخ التقرير) وتفعيل الشفاء التلقائي.
 7. سحب الأخبار من 4 مصادر متنوعة (ESPN + CBS Sports + Yahoo Sports + Google News NBA)
    مع منع تكرار العنوان والترجمة التلقائية للعربية.
 8. حفظ البيانات لـ 3 ملفات موحدة:
    - nba_live_data.txt  (لبرنامج C++: nba_fantasy.cpp)
    - nba_live_data.js   (لواجهة الويب المحلية: index.html)
    - nba_live_data.json (للمزامنة السريعة المباشرة عبر GitHub Raw)
================================================================================
"""

import json
import os
import re
import ssl
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

# تفعيل الطباعة العربية UTF-8 على طرفية ويندوز بدون أخطاء ترميز
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ============================================================================
# 1. الثوابت وخرائط الفرق والأشهر (Constants & Mappings)
# ============================================================================

OUTPUT_FILE = "nba_live_data.txt"
WEB_OUTPUT_FILE = "nba_live_data.js"
JSON_OUTPUT_FILE = "nba_live_data.json"
RENDERS_CACHE_FILE = "player_renders_cache.json"
ACTION_MEDIA_CACHE_FILE = "player_action_media_cache.json"
KSA_TZ = timezone(timedelta(hours=3))
ET_TZ = timezone(timedelta(hours=-5))

# رموز الـ 30 فريقاً في ESPN API وتوحيدها لرموز الـ NBA الرسمية
ALL_30_ESPN_TEAMS = [
    "atl", "bos", "bkn", "cha", "chi", "cle", "dal", "den", "det", "gs",
    "hou", "ind", "lac", "lal", "mem", "mia", "mil", "min", "no", "ny",
    "okc", "orl", "phi", "phx", "por", "sac", "sa", "tor", "utah", "wsh",
]

ESPN_TEAM_NORM = {
    "GS": "GSW",
    "NY": "NYK",
    "NO": "NOP",
    "SA": "SAS",
    "UTAH": "UTA",
    "WSH": "WAS",
    "PHO": "PHX",
    "BRK": "BKN",
    "CHO": "CHA",
}

ALL_30_NBA_CODES = sorted({ESPN_TEAM_NORM.get(t.upper(), t.upper()) for t in ALL_30_ESPN_TEAMS})

VALID_POSITIONS = {"PG", "SG", "SF", "PF", "C"}

AR_MONTHS = {
    1: "يناير", 2: "فبراير", 3: "مارس", 4: "أبريل",
    5: "مايو", 6: "يونيو", 7: "يوليو", 8: "أغسطس",
    9: "سبتمبر", 10: "أكتوبر", 11: "نوفمبر", 12: "ديسمبر",
}

EN_MONTHS = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr",
    5: "May", 6: "Jun", 7: "Jul", 8: "Aug",
    9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}

# قفل ومتغيرات الحماية للترجمة المتوازية (Circuit Breaker + Cache)
_TRANS_LOCK = threading.Lock()
_TRANS_CACHE = {}
_TRANS_FAIL_COUNT = 0
_TRANS_DISABLED = False


# ============================================================================
# 2. دوال التنظيف، الشبكة، والترجمة الآمنة (Utilities & Networking)
# ============================================================================

def clean(val):
    """تنظيف النصوص من الفواصل الرأسية والأسطر الجديدة حتى لا تكسر ملف txt"""
    if val is None:
        return ""
    s = str(val).replace("|", "/").replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip()


def safe_int(val, default=0):
    try:
        if val is None or val == "":
            return default
        return int(float(str(val).strip()))
    except Exception:
        return default


def safe_float(val, default=0.0):
    try:
        if val is None or val == "":
            return default
        return float(str(val).strip())
    except Exception:
        return default


def normalize_team_code(code):
    c = clean(code).upper()
    return ESPN_TEAM_NORM.get(c, c)


def normalize_name(name):
    return re.sub(r"[^a-z0-9]", "", clean(name).lower())


def normalize_pos(raw_pos, raw_name="", height_in=0.0, weight_lb=0.0, apg=0.0, rpg=0.0, three_pm=0.0):
    """
    تطبيع مركز اللاعب بدقة إلى أحد المراكز الخمسة الأساسية فقط (PG, SG, SF, PF, C)
    اعتماداً على اسم/اختصار المركز أولاً ثم الطول والوزن ومعدلات اللعب للرموز العامة (G, F, G-F, F-C).
    """
    p = clean(raw_pos).upper().replace("/", "-")
    p_name = clean(raw_name).upper()

    for token in (p, p_name):
        if token in VALID_POSITIONS:
            return token
        if token in ("POINT GUARD", "PG"):
            return "PG"
        if token in ("SHOOTING GUARD", "SG"):
            return "SG"
        if token in ("SMALL FORWARD", "SF"):
            return "SF"
        if token in ("POWER FORWARD", "PF"):
            return "PF"
        if token in ("CENTER", "C"):
            return "C"

    h = safe_float(height_in, 0.0)
    w = safe_float(weight_lb, 0.0)
    a = safe_float(apg, 0.0)
    r = safe_float(rpg, 0.0)
    t3 = safe_float(three_pm, 0.0)

    if p in ("G-F", "F-G", "GUARD-FORWARD", "FORWARD-GUARD", "GF"):
        if h > 0 and h <= 77.5:
            return "SG"
        return "SF"

    if p in ("F-C", "C-F", "FORWARD-CENTER", "CENTER-FORWARD", "FC"):
        if h >= 83.0 or w >= 250.0:
            return "C"
        return "PF"

    if p in ("G", "GUARD") or "GUARD" in p_name:
        if a >= 3.5:
            return "PG"
        if h > 0 and h <= 75.0:
            return "PG"
        if h >= 77.0:
            return "SG"
        if a >= 2.1:
            return "PG"
        return "SG"

    if p in ("F", "FORWARD") or "FORWARD" in p_name:
        if h >= 80.5 or w >= 232.0:
            return "PF"
        if h > 0 and h <= 78.5 and (w <= 0 or w < 226.0):
            return "SF"
        if r >= 4.8 and t3 < 1.8:
            return "PF"
        return "SF"

    if "C" in p or "CENTER" in p_name:
        return "C"

    # Fallback عام يعتمد على الطول إذا لم يتوفر اختصار واضح
    if h >= 82.5:
        return "C"
    if h >= 80.0:
        return "PF"
    if h >= 78.0:
        return "SF"
    if h >= 75.5:
        return "SG"
    if h > 0:
        return "PG"
    return "SF"


def parse_nba_minutes(raw_min):
    """تحويل صيغة الدقائق مثل '34:12' أو '34' إلى رقم عشري"""
    s = clean(raw_min)
    if not s or s in ("--", "DNP", "N/A"):
        return 0.0
    if ":" in s:
        p1, p2 = s.split(":", 1)
        return round(safe_int(p1, 0) + safe_int(p2, 0) / 60.0, 1)
    return round(safe_float(s, 0.0), 1)


def _parse_made_attempted(raw_val):
    """تحويل صيغة مثل '5-11' إلى (5, 11)"""
    s = clean(raw_val)
    if "-" in s:
        p1, p2 = s.split("-", 1)
        return safe_int(p1, 0), safe_int(p2, 0)
    return safe_int(s, 0), 0


def fetch_json(url, timeout=12):
    """جلب JSON من الإنترنت مع دعم تخطي أخطاء شهادة SSL تلقائياً على ويندوز"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.URLError as err:
        if isinstance(err.reason, ssl.SSLError):
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        raise


def run_parallel(func, items, max_workers=8):
    """تشغيل المهام بالتوازي السريع مع تراجع آمن للتشغيل التسلسلي عند الحاجة"""
    results = []
    if not items:
        return results
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(func, it) for it in items]
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res is not None:
                        results.append(res)
                except Exception:
                    pass
    except Exception:
        for it in items:
            try:
                res = func(it)
                if res is not None:
                    results.append(res)
            except Exception:
                pass
    return results


def parse_iso_to_utc(iso_str):
    """تحويل تاريخ ISO إلى كائن datetime بتوقيت UTC"""
    s = clean(iso_str)
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            s = s + "T12:00:00+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def parse_iso_to_ksa(iso_str):
    """تحويل تاريخ ISO إلى كائن datetime بتوقيت السعودية (UTC+3)"""
    dt_utc = parse_iso_to_utc(iso_str)
    return dt_utc.astimezone(KSA_TZ) if dt_utc else None


def to_ksa_time_label(iso_str):
    """إرجاع (تاريخ إنجليزي مختصر، وقت KSA، صيغة ISO KSA)"""
    dt = parse_iso_to_ksa(iso_str)
    if not dt:
        return ("TBD", "TBD", "")
    en_date = f"{EN_MONTHS.get(dt.month, 'Dec')} {dt.day:02d}, {dt.year}"
    time_12 = dt.strftime("%I:%M %p").lstrip("0") + " KSA"
    return (en_date, time_12, dt.isoformat())


def format_date_arabic_short(raw_date):
    """تحويل تاريخ ISO أو YYYY-MM-DD إلى صيغة عربية واضحة مثل '17 ديسمبر 2026'"""
    dt = parse_iso_to_ksa(raw_date)
    if not dt:
        return clean(raw_date)
    return f"{dt.day} {AR_MONTHS.get(dt.month, '')} {dt.year}"


def is_mostly_english(text):
    s = clean(text)
    if not s:
        return False
    ar_cnt = len(re.findall(r"[\u0600-\u06FF]", s))
    en_cnt = len(re.findall(r"[A-Za-z]", s))
    return en_cnt > 6 and ar_cnt < en_cnt * 0.4


def are_texts_duplicate(t1, t2):
    n1 = normalize_name(t1)
    n2 = normalize_name(t2)
    if not n2:
        return True
    if n1 and (n1 == n2 or n1 in n2 or n2 in n1):
        return True
    return False


def translate_en_to_ar(text, return_empty_on_fail=False):
    """ترجمة كاملة إنجليزي->عربي آمنة للخيوط بدون أي دمج عشوائي لكلمات عربية داخل جملة إنجليزية"""
    global _TRANS_FAIL_COUNT, _TRANS_DISABLED
    s = clean(text)
    if not s:
        return ""
    if not is_mostly_english(s):
        return s

    with _TRANS_LOCK:
        if s in _TRANS_CACHE:
            return _TRANS_CACHE[s]
        if _TRANS_DISABLED:
            return "" if return_empty_on_fail else s

    for attempt in range(2):
        try:
            q = urllib.parse.quote(s[:480])
            url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ar&dt=t&q={q}"
            data = fetch_json(url, timeout=7)
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0])
                translated = clean(translated)
                # التأكد أن الترجمة عربية حقيقية مكتملة وليست جملة إنجليزية مشوهة
                ar_chars = len(re.findall(r"[\u0600-\u06FF]", translated))
                if translated and ar_chars >= 6 and not is_mostly_english(translated):
                    with _TRANS_LOCK:
                        _TRANS_CACHE[s] = translated
                        _TRANS_FAIL_COUNT = 0
                    return translated
        except Exception:
            if attempt == 0:
                continue
            with _TRANS_LOCK:
                _TRANS_FAIL_COUNT += 1
                if _TRANS_FAIL_COUNT >= 12:
                    _TRANS_DISABLED = True

    return "" if return_empty_on_fail else s


# ============================================================================
# 3. نظام الجولات التلقائي ومعادلات النقاط والتقييم (Auto-Rounds & Scoring Engine)
# ============================================================================

REGULAR_SEASON_START_ET = datetime(2026, 10, 20).date()
DEADLINE_LEAD_MINUTES = 15


def format_date_range_ar(s_date, e_date):
    if s_date == e_date:
        return f"{s_date.day} {AR_MONTHS[s_date.month]} {s_date.year}"
    return f"{s_date.day} {AR_MONTHS[s_date.month]} – {e_date.day} {AR_MONTHS[e_date.month]} {e_date.year}"


def format_date_range_en(s_date, e_date):
    if s_date == e_date:
        return f"{EN_MONTHS[s_date.month]} {s_date.day:02d}, {s_date.year}"
    return f"{EN_MONTHS[s_date.month]} {s_date.day:02d} – {EN_MONTHS[e_date.month]} {e_date.day:02d}, {e_date.year}"


def format_ksa_lock_labels(lock_utc, target_round_num):
    lock_ksa = lock_utc.astimezone(KSA_TZ)
    hour_12 = lock_ksa.strftime("%I:%M").lstrip("0") or "12:00"
    am_pm_en = lock_ksa.strftime("%p")
    am_pm_ar = "ص" if am_pm_en == "AM" else "م"
    lock_label_ar = f"{lock_ksa.day} {AR_MONTHS[lock_ksa.month]} • {hour_12} {am_pm_ar} KSA (الجولة {target_round_num})"
    lock_label_en = f"{EN_MONTHS[lock_ksa.month]} {lock_ksa.day:02d} • {hour_12} {am_pm_en} KSA (Round {target_round_num} Lock)"
    return lock_label_ar, lock_label_en


def partition_calendar_into_rounds(game_dates):
    """
    تقسيم أيام مباريات موسم الـ NBA الفعلي إلى جولات نظيفة بدون أي تداخل:
    - تُفصل السلاسل المتواصلة تلقائياً عند أيام التوقف الرسمية (مثل ليلة الكريسماس أو All-Star).
    - كل جولة تتكون من يومي مباريات متتاليين فقط (2 Game Days) لمنع أي تداخل بين الجولات نهائياً.
    - الفريق الوحيد الذي يلعب مباراتين في نفس الجولة هو من لديه باك تو باك حقيقي (⚡ B2B) في اليومين المتتاليين.
    - أي فريق بدون مباراة في يومي الجولة يُوسم بـ (😴 راحة / Blank) وتبدأ مباراته القادمة في الجولة التالية.
    """
    sorted_dates = sorted(set(game_dates))
    if not sorted_dates:
        return []

    runs = []
    for d in sorted_dates:
        if not runs or (d - runs[-1][-1]).days > 1:
            runs.append([d])
        else:
            runs[-1].append(d)

    rounds = []
    seq_num = 1
    for run in runs:
        for i in range(0, len(run), 2):
            rounds.append({"seqNumber": seq_num, "roundNumber": seq_num, "dates": run[i:i + 2]})
            seq_num += 1
    return rounds


def fetch_nba_standings_gp_stats(sources_ok):
    """
    استخراج متوسط ووسيط عدد المباريات الملعوبة (GP) عبر فرق الـ NBA الـ 30
    من جدول الترتيب الرسمي لحساب رقم الجولة الفعلي (1..82).
    """
    try:
        data = fetch_json("https://site.api.espn.com/apis/v2/sports/basketball/nba/standings", timeout=12)
        team_gps = {}
        team_win_pct = {}
        for conf in (data.get("children") or []):
            if not isinstance(conf, dict):
                continue
            entries = (conf.get("standings") or {}).get("entries") or []
            for ent in entries:
                if not isinstance(ent, dict):
                    continue
                t_obj = ent.get("team") if isinstance(ent.get("team"), dict) else {}
                code = normalize_team_code(t_obj.get("abbreviation", ""))
                if not code:
                    continue
                smap = {}
                for s in (ent.get("stats") or []):
                    if isinstance(s, dict) and s.get("name"):
                        smap[s["name"]] = safe_float(s.get("value"), 0.0)
                wins = smap.get("wins", 0.0)
                losses = smap.get("losses", 0.0)
                gp = int(round(wins + losses))
                if gp >= 0:
                    team_gps[code] = gp
                if gp > 0:
                    team_win_pct[code] = round(wins / gp, 3)
        if len(team_gps) >= 20:
            vals = sorted(team_gps.values())
            avg_gp = sum(vals) / len(vals)
            mid = len(vals) // 2
            median_gp = vals[mid] if len(vals) % 2 == 1 else (vals[mid - 1] + vals[mid]) / 2.0
            sources_ok.append("ESPN_Standings_GP")
            return {
                "ok": True,
                "avgGp": round(avg_gp, 2),
                "medianGp": round(median_gp, 1),
                "minGp": vals[0],
                "maxGp": vals[-1],
                "teamsCount": len(vals),
                "teamWinPct": team_win_pct,
            }
    except Exception:
        pass
    return {"ok": False, "avgGp": 0.0, "medianGp": 0.0, "minGp": 0, "maxGp": 0, "teamsCount": 0, "teamWinPct": {}}


def build_season_rounds_from_espn(now_et_date):
    """جلب تقويم الموسم الرسمي من ESPN وتقسيمه لجولات مع تراجع آمن عند انقطاع الاتصال"""
    today_str = now_et_date.strftime("%Y%m%d")
    today_data = None
    game_dates = []
    try:
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={today_str}"
        today_data = fetch_json(url, timeout=12)
        leagues = (today_data.get("leagues") or []) if isinstance(today_data, dict) else []
        cal = (leagues[0].get("calendar") or []) if leagues and isinstance(leagues[0], dict) else []
        for entry in cal:
            s = clean(entry)[:10]
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                try:
                    d = datetime.strptime(s, "%Y-%m-%d").date()
                    if d >= REGULAR_SEASON_START_ET:
                        game_dates.append(d)
                except Exception:
                    pass
    except Exception:
        today_data = None

    if not game_dates:
        # تقويم احتياطي لموسم 2026-27 (يستثني أيام التوقف المعروفة)
        off_days = {
            datetime(2026, 11, 3).date(),
            datetime(2026, 11, 26).date(),
            datetime(2026, 12, 9).date(),
            datetime(2026, 12, 24).date(),
        }
        cur = REGULAR_SEASON_START_ET
        end = datetime(2027, 4, 15).date()
        while cur <= end:
            if cur not in off_days:
                game_dates.append(cur)
            cur += timedelta(days=1)

    return partition_calendar_into_rounds(game_dates), today_data


def build_fallback_round_info(now_utc=None):
    """معلومات جولة احتياطية آمنة (دورة يومين) في حال تعذر جلب جدول ESPN"""
    now_utc = now_utc or datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET_TZ).date()
    diff_days = max(0, (now_et - REGULAR_SEASON_START_ET).days)
    r_num = max(1, min(82, (diff_days // 2) + 1))
    r_start = REGULAR_SEASON_START_ET + timedelta(days=(r_num - 1) * 2)
    r_end = r_start + timedelta(days=1)
    n_start = r_end + timedelta(days=1)
    n_end = n_start + timedelta(days=1)

    curr_first = datetime(r_start.year, r_start.month, r_start.day, 23, 0, tzinfo=timezone.utc)
    curr_last = datetime(r_end.year, r_end.month, r_end.day, 23, 0, tzinfo=timezone.utc) + timedelta(hours=5)
    curr_lock = curr_first - timedelta(minutes=DEADLINE_LEAD_MINUTES)
    next_first = datetime(n_start.year, n_start.month, n_start.day, 23, 0, tzinfo=timezone.utc)
    next_lock = next_first - timedelta(minutes=DEADLINE_LEAD_MINUTES)
    is_locked = now_utc >= curr_lock
    active_lock = next_lock if is_locked else curr_lock
    target_r = (r_num + 1) if is_locked else r_num
    lock_ar, lock_en = format_ksa_lock_labels(active_lock, target_r)
    dr_ar = format_date_range_ar(r_start, r_end)
    dr_en = format_date_range_en(r_start, r_end)
    ndr_ar = format_date_range_ar(n_start, n_end)
    ndr_en = format_date_range_en(n_start, n_end)

    return {
        "roundNumber": r_num,
        "currentRoundNumber": r_num,
        "nextRoundNumber": r_num + 1,
        "prevRoundNumber": max(0, r_num - 1),
        "displayScoreRoundNumber": r_num if is_locked else max(1, r_num - 1),
        "scoresFromPreviousRound": not is_locked,
        "status": "LOCKED" if is_locked else "OPEN",
        "isCurrentRoundLocked": is_locked,
        "hasLiveGames": False,
        "startDateEt": r_start.isoformat(),
        "endDateEt": r_end.isoformat(),
        "gameDatesEt": [r_start.isoformat(), r_end.isoformat()],
        "nextGameDatesEt": [n_start.isoformat(), n_end.isoformat()],
        "dateRangeAr": dr_ar,
        "dateRangeEn": dr_en,
        "nextDateRangeAr": ndr_ar,
        "nextDateRangeEn": ndr_en,
        "firstGameIso": curr_first.isoformat(),
        "lastGameIso": curr_last.isoformat(),
        "currentRoundLockIso": curr_lock.isoformat(),
        "nextRoundFirstGameIso": next_first.isoformat(),
        "nextRoundLockIso": next_lock.isoformat(),
        "totalGames": 0,
        "finishedGames": 0,
        "liveGames": 0,
        "upcomingGames": 0,
        "eventIds": [],
        "standingsAvgGp": 0.0,
        "standingsMedianGp": 0.0,
        "teamRoundSchedule": {},
        "nextTeamRoundSchedule": {},
        "nextRoundTeamSchedule": {},
        "upcomingRounds": [],
        "deadline": {
            "open": not is_locked,
            "lockIso": active_lock.isoformat(),
            "lockLabel": lock_ar,
            "lockLabelEn": lock_en,
            "currentRoundName": f"الجولة {r_num} ({dr_ar})",
            "currentRoundNameEn": f"Round {r_num} ({dr_en})",
            "nextRoundName": f"الجولة {r_num + 1} ({ndr_ar})",
            "nextRoundNameEn": f"Round {r_num + 1} ({ndr_en})",
        },
    }


def compute_match_rating(pts, reb, ast, blk, stl, fgm=0, fga=0, ftm=0, fta=0, tov=0, pf=0):
    """
    حساب تقييم المباراة (من 10.0 بأسلوب Sofascore) اعتماداً على معادلة
    John Hollinger Game Score (GmSc) الرسمية من Box Score المباراة:
    - تقييم >= 8.0 (أداء رائع / نجم المباراة) يمنح +2 نقطة بونص تلقائياً.
    """
    gmsc = (
        pts
        + 0.4 * fgm
        - 0.7 * fga
        - 0.4 * max(0, fta - ftm)
        + 0.45 * reb
        + stl
        + 0.7 * ast
        + 0.7 * blk
        - 0.4 * pf
        - tov
    )
    if gmsc >= 0:
        rating = 5.0 + (gmsc * 0.165)
    else:
        rating = 5.0 + (gmsc * 0.25)
    return round(max(3.0, min(10.0, rating)), 1)


def calculate_fantasy_points(pts, reb, ast, blk, stl, three_pm=0, rating=0.0):
    """حساب نقاط الفانتازي حسب قانون الدوري + بونص 5+ ثلاثيات (+2) وبونص تقييم المباراة 8.0+ (+2)"""
    total = 0
    if pts > 0:
        tens = pts // 10
        rem = pts % 10
        total += tens + (1 if rem > 0 else 0)
    if reb > 0:
        total += 1 if reb < 5 else (reb // 5)
    if ast > 0:
        total += 1 if ast < 5 else (ast // 5) * 2
    total += blk + stl
    if three_pm >= 5:
        total += 2
    if rating >= 8.0:
        total += 2
    return total


def estimate_player_price(ppg, rpg, apg, def_stat, three_pm, is_rookie=False):
    """تقدير سعر منطقي متوازن للاعبين الجدد ضمن سقف $120M"""
    score = ppg + (rpg * 0.72) + (apg * 0.95) + (def_stat * 1.75) + (three_pm * 0.55)
    if score <= 0.1:
        return 2.5 if is_rookie else 3.0
    if score >= 44.0:
        raw = 42.0 + (score - 44.0) * 1.1
    elif score >= 34.0:
        raw = 18.0 + (score - 34.0) * 1.4
    elif score >= 22.0:
        raw = 9.0 + (score - 22.0) * 0.75
    elif score >= 12.0:
        raw = 4.0 + (score - 12.0) * 0.5
    else:
        raw = 2.0 + score * 0.18
    rounded = round(raw * 2.0) / 2.0
    return max(2.0, min(51.0, rounded))


# ============================================================================
# 4. [المرحلة 1/4] سحب جميع لاعبي الـ NBA النشطين (500+ لاعب من الـ 30 فريقاً)
# ============================================================================

def fetch_all_nba_players_and_averages(sources_ok):
    print("  [1/4] Fetching ALL active NBA players (30 Teams Rosters + Season Averages)...")
    players_by_norm = {}

    # أ) سحب متوسطات الموسم لأفضل 450 لاعب في الـ NBA عبر 3 صفحات متوازية
    def fetch_stats_page(page_num):
        url = (
            "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/"
            f"statistics/byathlete?region=us&lang=en&contentorigin=espn&isqualified=false"
            f"&page={page_num}&limit=150&sort=offensive.avgPoints:desc"
        )
        return fetch_json(url, timeout=14)

    pages = run_parallel(fetch_stats_page, [1, 2, 3], max_workers=3)
    stats_fetched = 0
    for data in pages:
        if not isinstance(data, dict):
            continue
        cat_map = {}
        for cat in (data.get("categories") or []):
            if isinstance(cat, dict) and cat.get("name"):
                cat_map[cat["name"]] = cat.get("names") or []

        for item in (data.get("athletes") or []):
            if not isinstance(item, dict):
                continue
            ath = item.get("athlete") if isinstance(item.get("athlete"), dict) else {}
            name = clean(ath.get("displayName", ""))
            if not name:
                continue

            raw_team = ath.get("teamShortName", "")
            if not raw_team and isinstance(ath.get("teams"), list) and ath["teams"]:
                t0 = ath["teams"][0]
                if isinstance(t0, dict):
                    raw_team = t0.get("abbreviation", "")
            team_code = normalize_team_code(raw_team) or "NBA"

            stat_vals = {}
            for cat in (item.get("categories") or []):
                if not isinstance(cat, dict):
                    continue
                keys = cat.get("names") or cat_map.get(cat.get("name", ""), [])
                vals = cat.get("values") or cat.get("totals") or []
                for k, v in zip(keys, vals):
                    stat_vals[k] = safe_float(v, 0.0)

            mpg = round(stat_vals.get("avgMinutes", 0.0), 1)
            ppg = round(stat_vals.get("avgPoints", 0.0), 1)
            apg = round(stat_vals.get("avgAssists", 0.0), 1)
            rpg = round(stat_vals.get("avgRebounds", 0.0), 1)
            def_s = round(stat_vals.get("avgSteals", 0.0) + stat_vals.get("avgBlocks", 0.0), 1)
            tpm = round(stat_vals.get("avgThreePointFieldGoalsMade", 0.0), 1)

            pos_obj = ath.get("position") if isinstance(ath.get("position"), dict) else {}
            raw_pos_abbr = clean(pos_obj.get("abbreviation", ""))
            raw_pos_name = clean(pos_obj.get("displayName") or pos_obj.get("name") or "")
            pos = normalize_pos(raw_pos_abbr, raw_pos_name, 0.0, 0.0, apg, rpg, tpm)
            espn_id = clean(ath.get("id", ""))
            hs_obj = ath.get("headshot") if isinstance(ath.get("headshot"), dict) else {}
            headshot = clean(hs_obj.get("href", "")) or (
                f"https://a.espncdn.com/i/headshots/nba/players/full/{espn_id}.png" if espn_id else ""
            )

            norm = normalize_name(name)
            players_by_norm[norm] = {
                "espnId": espn_id,
                "name": name,
                "team": team_code,
                "pos": pos,
                "_rawPos": raw_pos_abbr,
                "_rawPosName": raw_pos_name,
                "_heightIn": 0.0,
                "_weightLb": 0.0,
                "jersey": clean(ath.get("jersey", "0")) or "0",
                "headshot": headshot,
                "mpg": mpg,
                "ppg": ppg,
                "apg": apg,
                "rpg": rpg,
                "def": def_s,
                "threePm": tpm,
                "price": estimate_player_price(ppg, rpg, apg, def_s, tpm, False),
                "isRookie": False,
            }
            stats_fetched += 1

    if stats_fetched > 0:
        sources_ok.append("ESPN_SeasonAvgs")

    # ب) سحب خرائط المراكز الخمسة الرسمية (Depth Charts: PG/SG/SF/PF/C) لجميع الـ 30 فريقاً بالتوازي
    def fetch_team_depthchart(abbr):
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{abbr}/depthcharts"
        try:
            return (abbr, fetch_json(url, timeout=12))
        except Exception:
            return (abbr, None)

    depth_pos_by_id = {}    # espnId -> (rank_idx, exact_5_pos)
    depth_pos_by_norm = {}  # normName -> (rank_idx, exact_5_pos)
    dc_results = run_parallel(fetch_team_depthchart, ALL_30_ESPN_TEAMS, max_workers=10)
    dc_teams_ok = 0
    for abbr, dc_data in dc_results:
        if not isinstance(dc_data, dict):
            continue
        charts = dc_data.get("depthchart") or dc_data.get("items") or []
        team_has_dc = False
        for chart in charts:
            if not isinstance(chart, dict):
                continue
            positions_map = chart.get("positions") if isinstance(chart.get("positions"), dict) else {}
            for pos_key, pos_block in positions_map.items():
                if not isinstance(pos_block, dict):
                    continue
                p_meta = pos_block.get("position") if isinstance(pos_block.get("position"), dict) else {}
                exact_p = clean(p_meta.get("abbreviation") or pos_key).upper()
                if exact_p not in VALID_POSITIONS:
                    continue
                athletes_list = pos_block.get("athletes") or []
                for rank_idx, entry in enumerate(athletes_list):
                    if not isinstance(entry, dict):
                        continue
                    ath = entry.get("athlete") if isinstance(entry.get("athlete"), dict) else entry
                    eid = clean(ath.get("id", ""))
                    dname = clean(ath.get("displayName") or ath.get("fullName") or "")
                    if not eid and not dname:
                        continue
                    team_has_dc = True
                    # أولوية للمركز الذي يكون فيه اللاعب بترتيب أعلى في العمق (مثلاً Starter = 0 يتغلب على Backup = 2)
                    if eid and (eid not in depth_pos_by_id or rank_idx < depth_pos_by_id[eid][0]):
                        depth_pos_by_id[eid] = (rank_idx, exact_p)
                    if dname:
                        nk = normalize_name(dname)
                        if nk and (nk not in depth_pos_by_norm or rank_idx < depth_pos_by_norm[nk][0]):
                            depth_pos_by_norm[nk] = (rank_idx, exact_p)
        if team_has_dc:
            dc_teams_ok += 1

    if dc_teams_ok > 0:
        sources_ok.append(f"ESPN_DepthCharts_{dc_teams_ok}Teams")

    # ج) سحب قوائم جميع فرق الـ NBA الـ 30 لضمان تواجد كل الـ 500+ لاعب وأنديتهم وأطوالهم وأوزانهم الحالية
    def fetch_team_roster(abbr):
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{abbr}/roster"
        return (abbr, fetch_json(url, timeout=12))

    rosters = run_parallel(fetch_team_roster, ALL_30_ESPN_TEAMS, max_workers=10)
    roster_teams_ok = 0
    for abbr, data in rosters:
        if not isinstance(data, dict):
            continue
        team_obj = data.get("team") if isinstance(data.get("team"), dict) else {}
        team_code = normalize_team_code(team_obj.get("abbreviation", abbr))
        raw_athletes = data.get("athletes") or []
        flat_athletes = []
        for entry in raw_athletes:
            if isinstance(entry, dict) and isinstance(entry.get("items"), list):
                flat_athletes.extend(entry["items"])
            elif isinstance(entry, dict) and (entry.get("displayName") or entry.get("fullName")):
                flat_athletes.append(entry)

        if flat_athletes:
            roster_teams_ok += 1

        for ath in flat_athletes:
            if not isinstance(ath, dict):
                continue
            name = clean(ath.get("displayName") or ath.get("fullName") or "")
            if not name:
                continue
            norm = normalize_name(name)
            espn_id = clean(ath.get("id", ""))
            pos_obj = ath.get("position") if isinstance(ath.get("position"), dict) else {}
            raw_pos_abbr = clean(pos_obj.get("abbreviation", ""))
            raw_pos_name = clean(pos_obj.get("displayName") or pos_obj.get("name") or "")
            height_in = safe_float(ath.get("height", 0.0), 0.0)
            weight_lb = safe_float(ath.get("weight", 0.0), 0.0)
            jersey = clean(ath.get("jersey", "0")) or "0"
            exp_obj = ath.get("experience") if isinstance(ath.get("experience"), dict) else {}
            is_rookie = safe_int(exp_obj.get("years", 1), 1) == 0
            hs_obj = ath.get("headshot") if isinstance(ath.get("headshot"), dict) else {}
            headshot = clean(hs_obj.get("href", "")) or (
                f"https://a.espncdn.com/i/headshots/nba/players/full/{espn_id}.png" if espn_id else ""
            )

            existing = players_by_norm.get(norm)
            apg_hint = existing["apg"] if existing else 0.0
            rpg_hint = existing["rpg"] if existing else 0.0
            tpm_hint = existing["threePm"] if existing else 0.0

            # الأولوية 1: المركز الرسمي الدقيق من ESPN Depth Chart (PG / SG / SF / PF / C)
            dc_hit = depth_pos_by_id.get(espn_id) or depth_pos_by_norm.get(norm)
            if dc_hit and dc_hit[1] in VALID_POSITIONS:
                pos = dc_hit[1]
            else:
                pos = normalize_pos(raw_pos_abbr, raw_pos_name, height_in, weight_lb, apg_hint, rpg_hint, tpm_hint)

            if existing:
                existing["team"] = team_code
                if jersey != "0":
                    existing["jersey"] = jersey
                if pos in VALID_POSITIONS:
                    existing["pos"] = pos
                existing["_heightIn"] = height_in
                existing["_weightLb"] = weight_lb
                if espn_id:
                    existing["espnId"] = espn_id
                if headshot:
                    existing["headshot"] = headshot
                existing["isRookie"] = is_rookie
            else:
                players_by_norm[norm] = {
                    "espnId": espn_id,
                    "name": name,
                    "team": team_code,
                    "pos": pos,
                    "_rawPos": raw_pos_abbr,
                    "_rawPosName": raw_pos_name,
                    "_heightIn": height_in,
                    "_weightLb": weight_lb,
                    "jersey": jersey,
                    "headshot": headshot,
                    "mpg": 0.0,
                    "ppg": 0.0,
                    "apg": 0.0,
                    "rpg": 0.0,
                    "def": 0.0,
                    "threePm": 0.0,
                    "price": 2.5 if is_rookie else 3.0,
                    "isRookie": is_rookie,
                }

    # د) تمريرة نهائية على جميع اللاعبين لضمان تطبيق Depth Chart أو التطبيع الدقيق وتنظيف الحقول المؤقتة
    for norm, p in players_by_norm.items():
        dc_hit = depth_pos_by_id.get(p.get("espnId", "")) or depth_pos_by_norm.get(norm)
        if dc_hit and dc_hit[1] in VALID_POSITIONS:
            p["pos"] = dc_hit[1]
        elif p.get("pos") not in VALID_POSITIONS:
            p["pos"] = normalize_pos(
                p.get("_rawPos", ""),
                p.get("_rawPosName", ""),
                p.get("_heightIn", 0.0),
                p.get("_weightLb", 0.0),
                p.get("apg", 0.0),
                p.get("rpg", 0.0),
                p.get("threePm", 0.0),
            )
        for tmp_k in ("_rawPos", "_rawPosName", "_heightIn", "_weightLb"):
            p.pop(tmp_k, None)

    if roster_teams_ok > 0:
        sources_ok.append(f"ESPN_Rosters_{roster_teams_ok}Teams")

    all_players_list = sorted(
        players_by_norm.values(),
        key=lambda x: (-x["price"], -x["ppg"], x["name"]),
    )
    pos_counts = {k: sum(1 for x in all_players_list if x["pos"] == k) for k in ("PG", "SG", "SF", "PF", "C")}
    print(f"        -> Loaded {len(all_players_list)} active NBA players from {roster_teams_ok}/30 teams | Pos: {pos_counts}")
    return all_players_list


# ============================================================================
# 5. [المرحلة 2/4] سحب المباريات + آخر 3 مباريات (Box Score) + الـ 3 القادمة
# ============================================================================

def parse_boxscore_stat_row(labels, stats_vals):
    """استخراج PTS, REB, AST, BLK, STL, MIN, 3PM وحساب تقييم المباراة (0-10) من Box Score"""
    m = {str(lbl).upper(): val for lbl, val in zip(labels, stats_vals)}
    pts = safe_int(m.get("PTS", 0))
    reb = safe_int(m.get("REB", 0))
    ast = safe_int(m.get("AST", 0))
    blk = safe_int(m.get("BLK", 0))
    stl = safe_int(m.get("STL", 0))
    tov = safe_int(m.get("TO", m.get("TOV", 0)))
    pf = safe_int(m.get("PF", 0))
    fgm, fga = _parse_made_attempted(m.get("FG", "0-0"))
    three_pm, _ = _parse_made_attempted(m.get("3PT", m.get("3PM", "0-0")))
    ftm, fta = _parse_made_attempted(m.get("FT", "0-0"))
    mins = parse_nba_minutes(m.get("MIN", "0"))
    rating = compute_match_rating(pts, reb, ast, blk, stl, fgm, fga, ftm, fta, tov, pf)
    return pts, reb, ast, blk, stl, mins, three_pm, rating


def _is_event_finished(ev_rec):
    if ev_rec.get("state") == "post" or ev_rec.get("completed"):
        return True
    st_name = str(ev_rec.get("statusName") or "").upper()
    if "POSTPONED" in st_name or "CANCEL" in st_name:
        return True
    return False


def _compute_opp_difficulty(opp_code, is_home=True, team_win_pct=None):
    pct_map = team_win_pct if isinstance(team_win_pct, dict) else {}
    wp = pct_map.get(opp_code)
    if wp is None:
        if opp_code in ("OKC", "BOS", "CLE", "DEN", "MIN", "NYK", "HOU", "SAS", "LAL", "MEM", "MIL"):
            wp = 0.62
        elif opp_code in ("WAS", "UTA", "CHA", "BKN", "NOP", "POR", "TOR", "CHI"):
            wp = 0.35
        else:
            wp = 0.50
    adj = wp + (0.04 if not is_home else -0.02)
    if adj >= 0.58:
        return "hard"
    if adj <= 0.43:
        return "easy"
    return "medium"


def _build_team_round_schedule(round_events, is_round_locked=False, team_win_pct=None):
    """
    بناء جدول جميع فرق الـ NBA الـ 30 داخل جولة اليومين وكشف:
    1) باك تو باك (⚡ B2B): مباراتان في اليومين المتتاليين (الفرق = يوم واحد)
    2) راحة (😴 Blank): لا توجد للفريق أي مباراة في يومي الجولة (غير مقفل ويمكن تعديل لاعبيه)
    3) حالة انتهاء مباريات الفريق رسمياً (allGamesFinal) وحالة قفل لاعبي الفريق (isTeamLocked)
    """
    team_games = {t_code: [] for t_code in ALL_30_NBA_CODES}
    for ev in sorted(round_events, key=lambda x: x["evUtc"]):
        for t_code, opp_code, is_home in (
            (ev["home"], ev["away"], True),
            (ev["away"], ev["home"], False),
        ):
            team_games.setdefault(t_code, []).append({
                "evId": ev["evId"],
                "dateEt": ev["dateEtStr"],
                "dateEtObj": ev["dateEt"],
                "date": ev["date"],
                "dateAr": ev["dateAr"],
                "isoKsa": ev["isoKsa"],
                "time": ev["time"],
                "opp": opp_code,
                "isHome": is_home,
                "status": ev["status"],
                "state": ev["state"],
                "completed": ev.get("completed", False),
                "statusName": ev.get("statusName", ""),
                "score": ev["score"],
                "notes": ev["notes"],
            })

    schedule = {}
    for t_code, games in team_games.items():
        games.sort(key=lambda g: (g["isoKsa"], g["dateEt"]))
        unique_dates = sorted({g["dateEtObj"] for g in games})
        round_games_count = len(games)
        is_blank = (round_games_count == 0)
        is_b2b = any(
            (unique_dates[i + 1] - unique_dates[i]).days == 1
            for i in range(len(unique_dates) - 1)
        )
        is_double = (round_games_count >= 2) and (not is_b2b)
        all_games_final = True if is_blank else all(_is_event_finished(g) for g in games)
        is_team_locked = bool(is_round_locked and (not is_blank) and (not all_games_final))

        b2b_date_set = set()
        for i in range(len(unique_dates) - 1):
            if (unique_dates[i + 1] - unique_dates[i]).days == 1:
                b2b_date_set.add(unique_dates[i])
                b2b_date_set.add(unique_dates[i + 1])

        clean_games = []
        opponents = []
        for idx_g, g in enumerate(games, 1):
            diff_lvl = _compute_opp_difficulty(g["opp"], g["isHome"], team_win_pct)
            clean_games.append({
                "gameNum": idx_g,
                "evId": g["evId"],
                "dateEt": g["dateEt"],
                "date": g["date"],
                "dateAr": g["dateAr"],
                "isoKsa": g["isoKsa"],
                "time": g["time"],
                "opp": g["opp"],
                "isHome": g["isHome"],
                "difficulty": diff_lvl,
                "status": g["status"],
                "state": g["state"],
                "isFinal": _is_event_finished(g),
                "score": g["score"],
                "notes": g["notes"],
                "isB2BGame": g["dateEtObj"] in b2b_date_set,
            })
            opponents.append({
                "opp": g["opp"],
                "isHome": g["isHome"],
                "difficulty": diff_lvl,
                "dateEt": g["dateEt"],
                "isoKsa": g["isoKsa"],
            })

        schedule[t_code] = {
            "gamesCount": round_games_count,
            "roundGamesCount": round_games_count,
            "isBlank": is_blank,
            "isBackToBack": is_b2b,
            "isDoubleRound": is_double,
            "allGamesFinal": all_games_final,
            "isTeamLocked": is_team_locked,
            "opponents": opponents,
            "badgeType": "blank" if is_blank else ("b2b" if is_b2b else ("double" if is_double else "single")),
            "badgeAr": "😴 راحة" if is_blank else ("⚡ باك تو باك" if is_b2b else ("🔥 دبل (مباراتين)" if is_double else "")),
            "badgeEn": "😴 Blank" if is_blank else ("⚡ B2B" if is_b2b else ("🔥 2G Double" if is_double else "")),
            "games": clean_games,
        }
    return schedule


def fetch_schedule_and_boxscores(
    stats_out,
    player_recent_out,
    player_round_games_out,
    prev_round_fpts_out,
    team_upcoming_out,
    matches_out,
    sources_ok,
):
    print("  [2/4] Fetching 2-Day Clean Rounds, Real 30-Team GP Round Number, B2B/Blank & Box Scores...")
    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET_TZ).date()

    standings_gp = fetch_nba_standings_gp_stats(sources_ok)
    season_rounds, today_sb_data = build_season_rounds_from_espn(now_et)
    if not season_rounds:
        return build_fallback_round_info(now_utc)

    # تحديد الجولة المرتكزة حول تاريخ اليوم (أو أقرب جولة قادمة في أيام التوقف)
    anchor_idx = 0
    for idx, rd in enumerate(season_rounds):
        if rd["dates"][0] <= now_et <= rd["dates"][-1]:
            anchor_idx = idx
            break
        if rd["dates"][0] > now_et:
            anchor_idx = max(0, idx - 1) if idx > 0 and (now_et - season_rounds[idx - 1]["dates"][-1]).days <= 2 else idx
            break
    else:
        anchor_idx = len(season_rounds) - 1

    # خريطة مؤقتة تاريخ -> مؤشر الجولة (idx) في تقويم الـ 2-Day Rounds
    date_to_round_idx = {}
    for idx, rd in enumerate(season_rounds):
        for d in rd["dates"]:
            date_to_round_idx[d] = idx

    # تجميع كل التواريخ المطلوب جلبها: الجولات المجاورة (-3..+4) + نافذة (-6..+10) يوم
    dates_to_fetch = set()
    for off in range(-6, 11):
        dates_to_fetch.add(now_et + timedelta(days=off))
    for idx in range(max(0, anchor_idx - 3), min(len(season_rounds), anchor_idx + 5)):
        for d in season_rounds[idx]["dates"]:
            dates_to_fetch.add(d)

    sorted_fetch_dates = sorted(dates_to_fetch)

    def fetch_day_scoreboard(d_obj):
        if d_obj == now_et and isinstance(today_sb_data, dict):
            return (d_obj, today_sb_data)
        d_str = d_obj.strftime("%Y%m%d")
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d_str}"
        return (d_obj, fetch_json(url, timeout=12))

    day_results = run_parallel(fetch_day_scoreboard, sorted_fetch_dates, max_workers=8)
    all_events_by_id = {}
    events_by_ridx = {}
    all_team_dates = {}

    for d_obj, data in day_results:
        if not isinstance(data, dict):
            continue
        r_idx = date_to_round_idx.get(d_obj)
        for ev in (data.get("events") or []):
            if not isinstance(ev, dict):
                continue
            ev_id = clean(ev.get("id", ""))
            if not ev_id or ev_id in all_events_by_id:
                continue

            comps_list = ev.get("competitions") or []
            comp = comps_list[0] if comps_list and isinstance(comps_list[0], dict) else {}
            competitors = comp.get("competitors") or []
            home_c = next((c for c in competitors if isinstance(c, dict) and c.get("homeAway") == "home"), {})
            away_c = next((c for c in competitors if isinstance(c, dict) and c.get("homeAway") == "away"), {})

            h_team = home_c.get("team") if isinstance(home_c.get("team"), dict) else {}
            a_team = away_c.get("team") if isinstance(away_c.get("team"), dict) else {}
            h_code = normalize_team_code(h_team.get("abbreviation", "HOM"))
            a_code = normalize_team_code(a_team.get("abbreviation", "AWY"))

            st_obj = ev.get("status") if isinstance(ev.get("status"), dict) else {}
            st_type = st_obj.get("type") if isinstance(st_obj.get("type"), dict) else {}
            state = clean(st_type.get("state", "pre")).lower()
            status_name = clean(st_type.get("name", ""))
            completed = bool(st_type.get("completed", False))
            short_detail = clean(st_type.get("shortDetail", ""))

            ev_iso_raw = clean(ev.get("date", ""))
            ev_utc = parse_iso_to_utc(ev_iso_raw) or datetime(d_obj.year, d_obj.month, d_obj.day, 23, 0, tzinfo=timezone.utc)
            en_date, time_ksa, iso_ksa = to_ksa_time_label(ev_iso_raw)
            date_ar = format_date_arabic_short(iso_ksa or ev_iso_raw)

            status_lbl = "Upcoming" if state == "pre" else ("LIVE" if state == "in" else "Finished")
            score_str = "vs" if state == "pre" else f"{clean(home_c.get('score', '0'))} - {clean(away_c.get('score', '0'))}"

            ev_rec = {
                "evId": ev_id,
                "dateEt": d_obj,
                "dateEtStr": d_obj.isoformat(),
                "roundIdx": r_idx,
                "roundNumber": None,
                "evUtc": ev_utc,
                "evIsoRaw": ev_iso_raw,
                "date": en_date,
                "dateAr": date_ar,
                "isoKsa": iso_ksa or ev_iso_raw,
                "time": time_ksa if state == "pre" else (short_detail or "Final"),
                "timeKsa": time_ksa,
                "home": h_code,
                "away": a_code,
                "state": state,
                "statusName": status_name,
                "completed": completed,
                "status": status_lbl,
                "score": score_str,
                "notes": short_detail,
            }
            all_events_by_id[ev_id] = ev_rec
            if r_idx is not None:
                events_by_ridx.setdefault(r_idx, []).append(ev_rec)

            all_team_dates.setdefault(h_code, set()).add(d_obj)
            all_team_dates.setdefault(a_code, set()).add(d_obj)

    if not all_events_by_id:
        return build_fallback_round_info(now_utc)

    # تحديد الجولة النشطة الحالية: أول جولة (يومين) في النطاق لم تنتهِ جميع مبارياتها بعد
    candidate_indices = list(range(max(0, anchor_idx - 1), min(len(season_rounds), anchor_idx + 3)))
    curr_round_idx = None
    for idx in candidate_indices:
        r_evs = events_by_ridx.get(idx, [])
        if r_evs and not all(_is_event_finished(e) for e in r_evs):
            curr_round_idx = idx
            break

    if curr_round_idx is None:
        for idx in reversed(candidate_indices):
            if events_by_ridx.get(idx):
                curr_round_idx = idx
                break
        if curr_round_idx is None:
            curr_round_idx = anchor_idx

    curr_rd = season_rounds[curr_round_idx]
    prev_rd = season_rounds[curr_round_idx - 1] if curr_round_idx > 0 else None
    next_rd = season_rounds[curr_round_idx + 1] if (curr_round_idx + 1) < len(season_rounds) else None

    curr_events = sorted(events_by_ridx.get(curr_round_idx, []), key=lambda e: e["evUtc"])
    next_events = sorted(events_by_ridx.get(curr_round_idx + 1, []), key=lambda e: e["evUtc"]) if next_rd else []

    live_count = sum(1 for e in curr_events if e["state"] == "in")
    finished_count = sum(1 for e in curr_events if _is_event_finished(e))
    upcoming_count = max(0, len(curr_events) - live_count - finished_count)
    all_curr_done = len(curr_events) > 0 and finished_count == len(curr_events)

    # حساب رقم الجولة الفعلي للـ NBA (1..82) من واقع متوسط المباريات الملعوبة (GP) عبر الـ 30 فريقاً
    # نطرح أثر المباريات المنتهية داخل الجولة الجارية (2/30 لكل مباراة) حتى يبقى رقم الجولة ثابتاً طوال يومي الجولة!
    if standings_gp.get("ok"):
        avg_gp_now = float(standings_gp["avgGp"])
        if all_curr_done:
            curr_round_num = max(1, min(82, int(round(avg_gp_now))))
        else:
            avg_gp_before_round = avg_gp_now - (2.0 * finished_count / 30.0)
            curr_round_num = max(1, min(82, int(round(avg_gp_before_round)) + 1))
    else:
        curr_round_num = max(1, min(82, curr_rd["seqNumber"]))

    # ترقيم كل الجولات في الموسم تسلسلياً انطلاقاً من رقم الجولة الفعلي
    for idx, rd in enumerate(season_rounds):
        rd["roundNumber"] = max(1, min(82, curr_round_num + (idx - curr_round_idx)))
    for ev in all_events_by_id.values():
        if ev["roundIdx"] is not None:
            ev["roundNumber"] = season_rounds[ev["roundIdx"]]["roundNumber"]
        else:
            ev["roundNumber"] = curr_round_num

    prev_round_num = prev_rd["roundNumber"] if prev_rd else max(0, curr_round_num - 1)
    next_round_num = next_rd["roundNumber"] if next_rd else min(82, curr_round_num + 1)

    # حساب مواعيد الديدلاين الدقيقة: قبل انطلاق أول مباراة في الجولة بـ 15 دقيقة
    def _round_timing(rd_obj, r_evs):
        if r_evs:
            first_u = min(e["evUtc"] for e in r_evs)
            last_u = max(e["evUtc"] for e in r_evs)
        else:
            d0 = rd_obj["dates"][0] if rd_obj else now_et
            d1 = rd_obj["dates"][-1] if rd_obj else now_et
            first_u = datetime(d0.year, d0.month, d0.day, 23, 0, tzinfo=timezone.utc)
            last_u = datetime(d1.year, d1.month, d1.day, 23, 0, tzinfo=timezone.utc) + timedelta(hours=5)
        lock_u = first_u - timedelta(minutes=DEADLINE_LEAD_MINUTES)
        return first_u, last_u, lock_u

    curr_first_utc, curr_last_utc, curr_lock_utc = _round_timing(curr_rd, curr_events)
    next_first_utc, next_last_utc, next_lock_utc = _round_timing(next_rd, next_events)

    is_curr_locked = (now_utc >= curr_lock_utc) or live_count > 0 or finished_count > 0
    has_curr_round_tipped_off = (now_utc >= curr_first_utc) or live_count > 0 or finished_count > 0

    if all_curr_done:
        round_status = "FINISHED"
    elif live_count > 0:
        round_status = "LIVE"
    elif is_curr_locked:
        round_status = "LOCKED"
    else:
        round_status = "OPEN"

    # لا نُصفّر نقاط الجولة المنتهية قبل انطلاق أول مباراة في الجولة الجديدة!
    scores_from_prev_round = (not has_curr_round_tipped_off) and (prev_round_num > 0)
    display_score_round_num = prev_round_num if scores_from_prev_round else curr_round_num

    active_lock_utc = next_lock_utc if is_curr_locked else curr_lock_utc
    target_round_for_lock = next_round_num if is_curr_locked else curr_round_num
    lock_label_ar, lock_label_en = format_ksa_lock_labels(active_lock_utc, target_round_for_lock)

    dr_ar = format_date_range_ar(curr_rd["dates"][0], curr_rd["dates"][-1])
    dr_en = format_date_range_en(curr_rd["dates"][0], curr_rd["dates"][-1])
    if next_rd:
        ndr_ar = format_date_range_ar(next_rd["dates"][0], next_rd["dates"][-1])
        ndr_en = format_date_range_en(next_rd["dates"][0], next_rd["dates"][-1])
    else:
        n0 = curr_rd["dates"][-1] + timedelta(days=1)
        n1 = n0 + timedelta(days=1)
        ndr_ar = format_date_range_ar(n0, n1)
        ndr_en = format_date_range_en(n0, n1)

    # جداول الـ 30 فريقاً مع كشف B2B و Blank وحالة القفل الصارم والخصوم لكل جولة منفصلة تماماً
    team_win_pct = standings_gp.get("teamWinPct") or {}
    curr_team_schedule = _build_team_round_schedule(curr_events, is_round_locked=is_curr_locked, team_win_pct=team_win_pct)
    next_team_schedule = _build_team_round_schedule(next_events, is_round_locked=False, team_win_pct=team_win_pct)

    # كشف هل مباراة محددة لفريق جزء من B2B على مستوى الجدول الكامل (يومين متتاليين)
    def is_team_game_b2b_global(team_code, d_obj):
        ds = all_team_dates.get(team_code) or set()
        return ((d_obj - timedelta(days=1)) in ds) or ((d_obj + timedelta(days=1)) in ds)

    # حفظ قائمة الجولات القادمة (الحالية + 4 قادمة) للانتقال التلقائي في المتصفح
    upcoming_rounds_meta = []
    for idx in range(curr_round_idx, min(len(season_rounds), curr_round_idx + 5)):
        rd = season_rounds[idx]
        r_evs = sorted(events_by_ridx.get(idx, []), key=lambda e: e["evUtc"])
        f_u, l_u, lk_u = _round_timing(rd, r_evs)
        upcoming_rounds_meta.append({
            "roundNumber": rd["roundNumber"],
            "datesEt": [d.isoformat() for d in rd["dates"]],
            "dateRangeAr": format_date_range_ar(rd["dates"][0], rd["dates"][-1]),
            "dateRangeEn": format_date_range_en(rd["dates"][0], rd["dates"][-1]),
            "firstGameIso": f_u.isoformat(),
            "lastGameIso": l_u.isoformat(),
            "lockIso": lk_u.isoformat(),
            "totalGames": len(r_evs),
        })

    round_info = {
        "roundNumber": curr_round_num,
        "currentRoundNumber": curr_round_num,
        "nextRoundNumber": next_round_num,
        "prevRoundNumber": prev_round_num,
        "displayScoreRoundNumber": display_score_round_num,
        "scoresFromPreviousRound": scores_from_prev_round,
        "status": round_status,
        "isCurrentRoundLocked": is_curr_locked,
        "hasLiveGames": live_count > 0,
        "startDateEt": curr_rd["dates"][0].isoformat(),
        "endDateEt": curr_rd["dates"][-1].isoformat(),
        "gameDatesEt": [d.isoformat() for d in curr_rd["dates"]],
        "nextGameDatesEt": [d.isoformat() for d in (next_rd["dates"] if next_rd else [])],
        "dateRangeAr": dr_ar,
        "dateRangeEn": dr_en,
        "nextDateRangeAr": ndr_ar,
        "nextDateRangeEn": ndr_en,
        "firstGameIso": curr_first_utc.isoformat(),
        "lastGameIso": curr_last_utc.isoformat(),
        "currentRoundLockIso": curr_lock_utc.isoformat(),
        "nextRoundFirstGameIso": next_first_utc.isoformat(),
        "nextRoundLockIso": next_lock_utc.isoformat(),
        "totalGames": len(curr_events),
        "finishedGames": finished_count,
        "liveGames": live_count,
        "upcomingGames": upcoming_count,
        "eventIds": [e["evId"] for e in curr_events],
        "standingsAvgGp": standings_gp.get("avgGp", 0.0),
        "standingsMedianGp": standings_gp.get("medianGp", 0.0),
        "teamRoundSchedule": curr_team_schedule,
        "nextTeamRoundSchedule": next_team_schedule,
        "nextRoundTeamSchedule": next_team_schedule,
        "upcomingRounds": upcoming_rounds_meta,
        "deadline": {
            "open": not is_curr_locked,
            "lockIso": active_lock_utc.isoformat(),
            "lockLabel": lock_label_ar,
            "lockLabelEn": lock_label_en,
            "currentRoundName": f"الجولة {curr_round_num} ({dr_ar})",
            "currentRoundNameEn": f"Round {curr_round_num} ({dr_en})",
            "nextRoundName": f"الجولة {next_round_num} ({ndr_ar})",
            "nextRoundNameEn": f"Round {next_round_num} ({ndr_en})",
        },
    }

    # تجهيز قائمة المباريات الرئيسية مع رقم الجولة الدقيق ووسم B2B
    boxscore_events = []
    for ev in sorted(all_events_by_id.values(), key=lambda x: x["evUtc"]):
        r_num = ev["roundNumber"]
        in_curr_round = (ev["roundIdx"] == curr_round_idx)
        in_next_round = (ev["roundIdx"] == curr_round_idx + 1)
        in_prev_round = (ev["roundIdx"] == curr_round_idx - 1)
        in_display_score_round = in_prev_round if scores_from_prev_round else in_curr_round

        h_code = ev["home"]
        a_code = ev["away"]
        d_obj = ev["dateEt"]

        h_sched = (curr_team_schedule if in_curr_round else (next_team_schedule if in_next_round else {})).get(h_code, {})
        a_sched = (curr_team_schedule if in_curr_round else (next_team_schedule if in_next_round else {})).get(a_code, {})
        h_b2b = bool(h_sched.get("isBackToBack") if (in_curr_round or in_next_round) else is_team_game_b2b_global(h_code, d_obj))
        a_b2b = bool(a_sched.get("isBackToBack") if (in_curr_round or in_next_round) else is_team_game_b2b_global(a_code, d_obj))
        h_dbl = bool(h_sched.get("isDoubleRound"))
        a_dbl = bool(a_sched.get("isDoubleRound"))

        r_label_ar = f"الجولة {r_num}" if r_num else f"NBA {ev['date']}"
        r_label_en = f"Round {r_num}" if r_num else f"NBA {ev['date']}"

        if in_curr_round or in_next_round or (-1 <= (d_obj - now_et).days <= 3):
            matches_out[ev["evId"]] = {
                "id": f"espn_{ev['evId']}",
                "evId": ev["evId"],
                "roundNumber": r_num or curr_round_num,
                "round": r_label_ar,
                "roundEn": r_label_en,
                "inCurrentRound": in_curr_round,
                "dateEt": ev["dateEtStr"],
                "date": ev["date"],
                "dateAr": ev["dateAr"],
                "isoKsa": ev["isoKsa"],
                "time": ev["time"],
                "home": h_code,
                "away": a_code,
                "status": ev["status"],
                "state": ev["state"],
                "score": ev["score"],
                "notes": ev["notes"],
                "homeB2B": h_b2b,
                "awayB2B": a_b2b,
                "isB2B": bool(h_b2b or a_b2b),
                "homeDouble": h_dbl,
                "awayDouble": a_dbl,
            }

        # تجميع الـ 3 مباريات القادمة لكل فريق مع رقم الجولة ووسم الباك تو باك (⚡ B2B)
        if ev["state"] == "pre":
            h_up_b2b = bool(is_team_game_b2b_global(h_code, d_obj) or h_b2b)
            a_up_b2b = bool(is_team_game_b2b_global(a_code, d_obj) or a_b2b)
            team_upcoming_out.setdefault(h_code, []).append({
                "evId": ev["evId"],
                "opp": a_code,
                "isHome": True,
                "dateEt": ev["dateEtStr"],
                "date": ev["dateAr"] or ev["date"],
                "dateEn": ev["date"],
                "time": ev["timeKsa"],
                "isoKsa": ev["isoKsa"],
                "roundNumber": r_num,
                "isB2B": h_up_b2b,
                "isBackToBack": h_up_b2b,
                "isDoubleRound": h_dbl,
            })
            team_upcoming_out.setdefault(a_code, []).append({
                "evId": ev["evId"],
                "opp": h_code,
                "isHome": False,
                "dateEt": ev["dateEtStr"],
                "date": ev["dateAr"] or ev["date"],
                "dateEn": ev["date"],
                "time": ev["timeKsa"],
                "isoKsa": ev["isoKsa"],
                "roundNumber": r_num,
                "isB2B": a_up_b2b,
                "isBackToBack": a_up_b2b,
                "isDoubleRound": a_dbl,
            })

        # تجميع المباريات المنتهية أو الجارية في آخر 6 أيام أو الجولة الحالية أو السابقة لسحب Box Score
        if ev["state"] in ("in", "post") and (in_curr_round or in_prev_round or (d_obj <= now_et and (now_et - d_obj).days <= 6)):
            boxscore_events.append({
                "evId": ev["evId"],
                "home": h_code,
                "away": a_code,
                "dateEt": ev["dateEtStr"],
                "date": ev["date"],
                "dateAr": ev["dateAr"],
                "isoKsa": ev["isoKsa"],
                "roundNumber": r_num,
                "inCurrentRound": in_curr_round,
                "inPrevRound": in_prev_round,
                "inDisplayScoreRound": in_display_score_round,
                "state": ev["state"],
                "status": ev["status"],
                "clock": ev["notes"],
                "score": ev["score"],
            })

    # ترتيب الـ 3 مباريات القادمة لكل فريق من الأقرب للأبعد
    for t_code, fxs in list(team_upcoming_out.items()):
        fxs.sort(key=lambda x: x.get("isoKsa", ""))
        team_upcoming_out[t_code] = fxs[:3]

    if matches_out or team_upcoming_out:
        sources_ok.append("ESPN_Schedule")

    # سحب Box Score للمباريات المنتهية/الحية
    def fetch_boxscore(ev_meta):
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev_meta['evId']}"
        return (ev_meta, fetch_json(url, timeout=12))

    box_results = run_parallel(fetch_boxscore, boxscore_events, max_workers=8)
    for ev, summary in box_results:
        if not isinstance(summary, dict):
            continue
        box = summary.get("boxscore") if isinstance(summary.get("boxscore"), dict) else {}
        for team_block in (box.get("players") or []):
            if not isinstance(team_block, dict):
                continue
            t_info = team_block.get("team") if isinstance(team_block.get("team"), dict) else {}
            t_code = normalize_team_code(t_info.get("abbreviation", ""))
            is_home = (t_code == ev["home"])
            opp_code = ev["away"] if is_home else ev["home"]
            t_round_sched = curr_team_schedule.get(t_code, {})

            stat_groups = team_block.get("statistics") or []
            if not stat_groups or not isinstance(stat_groups[0], dict):
                continue
            labels = stat_groups[0].get("labels") or stat_groups[0].get("names") or []
            for ath_row in (stat_groups[0].get("athletes") or []):
                if not isinstance(ath_row, dict):
                    continue
                ath_obj = ath_row.get("athlete") if isinstance(ath_row.get("athlete"), dict) else {}
                name = clean(ath_obj.get("displayName", ""))
                stat_vals = ath_row.get("stats") or []
                if not name or not stat_vals:
                    continue

                pts, reb, ast, blk, stl, mins, three_pm, rating = parse_boxscore_stat_row(labels, stat_vals)
                if mins <= 0 and pts == 0 and reb == 0 and ast == 0:
                    continue
                fpts = calculate_fantasy_points(pts, reb, ast, blk, stl, three_pm, rating)

                key = normalize_name(name)
                player_recent_out.setdefault(key, []).append({
                    "evId": ev["evId"],
                    "name": name,
                    "team": t_code,
                    "opp": opp_code,
                    "isHome": is_home,
                    "dateEt": ev["dateEt"],
                    "date": ev["dateAr"] or ev["date"],
                    "dateEn": ev["date"],
                    "isoKsa": ev["isoKsa"],
                    "pts": pts,
                    "reb": reb,
                    "ast": ast,
                    "blk": blk,
                    "stl": stl,
                    "threePm": three_pm,
                    "rating": rating,
                    "threePtBonus": 2 if three_pm >= 5 else 0,
                    "ratingBonus": 2 if rating >= 8.0 else 0,
                    "mins": mins,
                    "fpts": fpts,
                    "roundNumber": ev["roundNumber"],
                    "inCurrentRound": ev["inCurrentRound"],
                    "inPrevRound": ev["inPrevRound"],
                    "inDisplayScoreRound": ev["inDisplayScoreRound"],
                    "status": ev["status"],
                    "state": ev["state"],
                    "clock": ev["clock"],
                    "score": ev["score"],
                    "isBackToBack": bool(t_round_sched.get("isBackToBack")) if ev["inCurrentRound"] else False,
                    "isDoubleRound": bool(t_round_sched.get("isDoubleRound")) if ev["inCurrentRound"] else False,
                    "roundGamesCount": int(t_round_sched.get("roundGamesCount", 1)) if ev["inCurrentRound"] else 1,
                })

    # تجميع نقاط الجولة المعروضة (جمع مباراتي B2B) + آخر 3 مباريات (برقم الجولة) + نقاط الجولة السابقة
    for key, games_list in player_recent_out.items():
        dedup_map = {}
        for g in games_list:
            dedup_map[g["evId"]] = g
        games_list = sorted(dedup_map.values(), key=lambda g: g.get("isoKsa", ""), reverse=True)

        display_round_games = sorted(
            [g for g in games_list if g.get("inDisplayScoreRound")],
            key=lambda g: g.get("isoKsa", ""),
        )
        prev_round_games = [g for g in games_list if g.get("inPrevRound")]
        if prev_round_games:
            prev_round_fpts_out[key] = sum(g["fpts"] for g in prev_round_games)

        round_pts_sum = sum(g["fpts"] for g in display_round_games)
        latest = games_list[0]
        t_sched = curr_team_schedule.get(latest["team"], {})
        is_b2b = bool(t_sched.get("isBackToBack", False))
        is_dbl = bool(t_sched.get("isDoubleRound", False))
        is_blank = bool(t_sched.get("isBlank", False))
        r_games_cnt = int(t_sched.get("roundGamesCount", 0))

        compact_round_games = [
            {
                "evId": g["evId"],
                "roundNumber": g["roundNumber"],
                "dateEt": g["dateEt"],
                "date": g["date"],
                "dateEn": g["dateEn"],
                "isoKsa": g["isoKsa"],
                "opp": g["opp"],
                "isHome": g["isHome"],
                "status": g["status"],
                "state": g["state"],
                "clock": g["clock"],
                "score": g["score"],
                "pts": g["pts"],
                "reb": g["reb"],
                "ast": g["ast"],
                "blk": g["blk"],
                "stl": g["stl"],
                "threePm": g["threePm"],
                "rating": g["rating"],
                "threePtBonus": g["threePtBonus"],
                "ratingBonus": g["ratingBonus"],
                "mins": g["mins"],
                "fpts": g["fpts"],
                "isBackToBack": is_b2b if not scores_from_prev_round else (len(display_round_games) >= 2),
                "isDoubleRound": False,
            }
            for g in display_round_games
        ]
        if compact_round_games:
            player_round_games_out[key] = compact_round_games

        stats_out[key] = {
            "name": latest["name"],
            "team": latest["team"],
            "pts": latest["pts"],
            "reb": latest["reb"],
            "ast": latest["ast"],
            "blk": latest["blk"],
            "stl": latest["stl"],
            "threePm": latest.get("threePm", 0),
            "rating": latest.get("rating", 0.0),
            "mins": latest["mins"],
            "latestFpts": latest["fpts"],
            "roundNumber": display_score_round_num,
            "roundFpts": round_pts_sum,
            "weekFpts": round_pts_sum,
            "roundGamesPlayed": len(display_round_games),
            "roundGamesCount": r_games_cnt,
            "isBlank": is_blank,
            "isBackToBack": is_b2b,
            "isDoubleRound": is_dbl,
            "currentRoundGames": compact_round_games,
        }
        player_recent_out[key] = games_list[:3]

    if stats_out:
        sources_ok.append("ESPN_BoxScores")

    b2b_cnt = sum(1 for v in curr_team_schedule.values() if v.get("isBackToBack"))
    blank_teams = sorted([t for t, v in curr_team_schedule.items() if v.get("isBlank")])
    locked_teams_cnt = sum(1 for v in curr_team_schedule.values() if v.get("isTeamLocked"))
    print(
        f"        -> Round {curr_round_num} (avgGP={standings_gp.get('avgGp', 0)}, {round_status}: {finished_count}/{len(curr_events)} done, {live_count} LIVE) | "
        f"B2B: {b2b_cnt}, Blank: {len(blank_teams)} {blank_teams}, LockedTeams: {locked_teams_cnt} | "
        f"BoxScores: {len(stats_out)} players, {len(matches_out)} matches."
    )
    return round_info


# ============================================================================
# 6. [المرحلة 3/4] سحب الإصابات الرسمية + الأخبار المتنوعة من 4 مصادر وترجمتها
# ============================================================================

def fetch_article_real_summary(art):
    """استخراج نص الخبر الحقيقي وتجنب تكرار العنوان"""
    title = clean(art.get("headline", ""))
    desc = clean(art.get("description", ""))
    if desc and not are_texts_duplicate(title, desc):
        return desc
    # محاولة جلب الفقرة الأولى إن كانت متاحة داخل المقال
    story = clean(re.sub(r"<[^>]+>", " ", str(art.get("story", "") or "")))
    if story and not are_texts_duplicate(title, story):
        return story[:220] + ("..." if len(story) > 220 else "")
    return "تغطية رياضية عاجلة من شبكة ESPN لأحدث مجريات فرق ولاعبي دوري NBA اليوم."


def fetch_rss_news_items(rss_url, source_tag, limit=6):
    """جلب الأخبار من خلاصات RSS (CBS Sports / Yahoo Sports / Google News NBA)"""
    items = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    req = urllib.request.Request(rss_url, headers=headers)
    try:
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                xml_bytes = resp.read()
        except urllib.error.URLError as err:
            if isinstance(err.reason, ssl.SSLError):
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    xml_bytes = resp.read()
            else:
                raise

        root = ET.fromstring(xml_bytes)
        for node in root.findall(".//item")[:limit]:
            title = clean(node.findtext("title", ""))
            desc_raw = node.findtext("description", "") or ""
            desc = clean(re.sub(r"<[^>]+>", " ", desc_raw))
            if len(desc) > 220:
                desc = desc[:217] + "..."
            link = clean(node.findtext("link", ""))
            pub = clean(node.findtext("pubDate", ""))
            if not title:
                continue
            if not desc or are_texts_duplicate(title, desc):
                desc = f"تغطية رياضية محدثة من {source_tag} حول آخر أخبار ومستجدات فرق ولاعبي دوري NBA."
            items.append({
                "pubRaw": pub,
                "tag": source_tag,
                "titleEn": title,
                "bodyEn": desc,
                "url": link,
            })
    except Exception:
        pass
    return items


def fetch_injuries_and_news(injuries_out, news_out, sources_ok):
    print("  [3/4] Fetching Official ESPN Injuries + Multi-Source NBA News (ESPN, CBS, Yahoo, Google News)...")
    injuries_ok = False

    # أ) تقرير الإصابات الرسمي من ESPN (مع توضيح تاريخ العودة وتاريخ التقرير)
    raw_injuries = []
    try:
        inj_data = fetch_json("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries", timeout=14)
        team_groups = (inj_data.get("injuries") or []) if isinstance(inj_data, dict) else []
        for tg in team_groups:
            if not isinstance(tg, dict):
                continue
            t_name = clean(tg.get("displayName", ""))
            for it in (tg.get("injuries") or []):
                if not isinstance(it, dict):
                    continue
                ath = it.get("athlete") if isinstance(it.get("athlete"), dict) else {}
                p_name = clean(ath.get("displayName", ""))
                if not p_name:
                    continue
                ath_team = ath.get("team") if isinstance(ath.get("team"), dict) else {}
                t_code = normalize_team_code(ath_team.get("abbreviation", "")) or t_name

                raw_st = clean(it.get("status", "")).lower()
                st_norm = "Injured" if ("out" in raw_st or "inj" in raw_st or "susp" in raw_st) else "Doubtful"
                note_en = clean(it.get("shortComment") or it.get("longComment") or it.get("status") or "Under evaluation")
                details = it.get("details") if isinstance(it.get("details"), dict) else {}
                ret_raw = clean(details.get("returnDate", ""))
                rep_raw = clean(it.get("date", ""))

                ret_ar = format_date_arabic_short(ret_raw) if ret_raw else "غير محدد (تحت التقييم)"
                rep_ar = format_date_arabic_short(rep_raw) if rep_raw else "تحديث حديث"
                raw_injuries.append((p_name, t_code, st_norm, note_en, ret_ar, rep_ar))

        def translate_inj_row(row):
            p_name, t_code, st_norm, note_en, ret_ar, rep_ar = row
            comment_ar = translate_en_to_ar(note_en, return_empty_on_fail=True)
            return (p_name, t_code, st_norm, comment_ar, ret_ar, rep_ar, note_en)

        # ترجمة جميع التقارير الطبية بالكامل إلى عربية سليمة (مع حفظ النص الإنجليزي الأصلي النظيف في commentEn بدون أي خلط)
        translated_all = run_parallel(translate_inj_row, raw_injuries, max_workers=8)
        for row in translated_all:
            injuries_out[normalize_name(row[0])] = row

        injuries_ok = len(injuries_out) > 0
        if injuries_ok:
            sources_ok.append("ESPN_Injuries")
        ar_ok_cnt = sum(1 for r in injuries_out.values() if r[3])
        print(f"        -> Injuries OK ({len(injuries_out)} official injury reports | {ar_ok_cnt} full Arabic translations).")
    except Exception as ex:
        print(f"        -> ESPN Injuries error ({ex})")

    # ب) الأخبار الحية من 4 مصادر متنوعة (ESPN + CBS Sports + Yahoo Sports + Google News NBA)
    raw_multi_news = []
    try:
        news_data = fetch_json("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/news?limit=12", timeout=12)
        articles = (news_data.get("articles") or []) if isinstance(news_data, dict) else []
        for art in articles[:12]:
            if not isinstance(art, dict):
                continue
            pub_date, pub_time, pub_iso = to_ksa_time_label(art.get("published", ""))
            pub_ar = f"{format_date_arabic_short(pub_iso) or pub_date} • {pub_time}"
            links_obj = art.get("links") if isinstance(art.get("links"), dict) else {}
            web_obj = links_obj.get("web") if isinstance(links_obj.get("web"), dict) else {}
            raw_multi_news.append({
                "dateAr": pub_ar,
                "tag": "ESPN NBA",
                "titleEn": clean(art.get("headline", "NBA Update")),
                "bodyEn": fetch_article_real_summary(art),
                "url": clean(web_obj.get("href", "")),
            })
        sources_ok.append("ESPN_News")
    except Exception as ex:
        print(f"        -> ESPN News error ({ex})")

    extra_rss_feeds = [
        ("https://www.cbssports.com/rss/headlines/nba/", "CBS Sports NBA"),
        ("https://sports.yahoo.com/nba/rss.xml", "Yahoo Sports NBA"),
        ("https://news.google.com/rss/search?q=NBA+basketball&hl=en-US&gl=US&ceid=US:en", "Google News NBA"),
    ]
    for feed_url, feed_tag in extra_rss_feeds:
        rss_items = fetch_rss_news_items(feed_url, feed_tag, limit=6)
        if rss_items:
            sources_ok.append(feed_tag.replace(" ", "_"))
            for it in rss_items:
                raw_multi_news.append({
                    "dateAr": it["pubRaw"][:22] if it["pubRaw"] else "تحديث اليوم",
                    "tag": it["tag"],
                    "titleEn": it["titleEn"],
                    "bodyEn": it["bodyEn"],
                    "url": it["url"],
                })

    # إزالة الأخبار المكررة بين المصادر والترجمة المتوازية للعربية (حتى 24 خبراً متنوعاً)
    unique_news = []
    seen_titles = set()
    for it in raw_multi_news:
        norm_t = normalize_name(it["titleEn"])[:42]
        if not norm_t or norm_t in seen_titles:
            continue
        seen_titles.add(norm_t)
        unique_news.append(it)
        if len(unique_news) >= 24:
            break

    def translate_news_row(it):
        title_ar = translate_en_to_ar(it["titleEn"])
        body_ar = translate_en_to_ar(it["bodyEn"])
        if normalize_name(title_ar) == normalize_name(body_ar) or not body_ar:
            body_ar = f"تحديث عاجل من {it['tag']} حول آخر أخبار ومستجدات فرق ولاعبي دوري NBA اليوم."
        return {
            "date": it["dateAr"],
            "tag": it["tag"],
            "title": title_ar,
            "body": body_ar,
            "url": it["url"],
        }

    for item in run_parallel(translate_news_row, unique_news, max_workers=6):
        if item:
            news_out.append(item)

    print(f"        -> Multi-Source News OK ({len(news_out)} deduplicated Arabic articles from ESPN/CBS/Yahoo/Google).")
    return injuries_ok


# ============================================================================
# 7. [المرحلة 4/4] الحفظ الموحد إلى nba_live_data.txt و nba_live_data.js
# ============================================================================

def attach_action_renders_to_players(all_players_list, top_n=120, max_new_per_run=35):
    """
    جلب وتخزين الصور الحركية المقصوصة (actionRenderUrl: strRender / strCutout)
    وصور اللعب الحقيقية داخل صالة الـ NBA (arenaPhotoUrl: strThumb / strFanart1)
    في ملف كاش دائم (player_action_media_cache.json) بدون مشاكل CORS أو إعادة جلب مكرر.
    """
    import time
    cache = {}
    # ترحيل الكاش القديم تلقائياً إن وُجد ثم دمج الكاش الدائم الجديد
    for cpath in (RENDERS_CACHE_FILE, ACTION_MEDIA_CACHE_FILE):
        if os.path.exists(cpath):
            try:
                with open(cpath, "r", encoding="utf-8") as cf:
                    loaded = json.load(cf)
                    if isinstance(loaded, dict):
                        for k, v in loaded.items():
                            if isinstance(v, dict):
                                prev = cache.get(k, {})
                                cache[k] = {
                                    "renderUrl": v.get("renderUrl") or prev.get("renderUrl", ""),
                                    "renderType": v.get("renderType") or prev.get("renderType", ""),
                                    "arenaPhotoUrl": v.get("arenaPhotoUrl") or v.get("thumbUrl") or v.get("fanartUrl") or prev.get("arenaPhotoUrl", ""),
                                    "fanartUrl": v.get("fanartUrl") or prev.get("fanartUrl", ""),
                                    "thumbUrl": v.get("thumbUrl") or v.get("arenaPhotoUrl") or prev.get("thumbUrl", ""),
                                }
            except Exception:
                pass

    ranked = sorted(
        all_players_list,
        key=lambda x: (float(x.get("price", 0) or 0), float(x.get("ppg", 0) or 0)),
        reverse=True,
    )
    to_fetch = []
    for p in ranked[:top_n]:
        nk = normalize_name(p.get("name", ""))
        if nk and (nk not in cache or (not cache[nk].get("renderUrl") and not cache[nk].get("arenaPhotoUrl"))):
            to_fetch.append((nk, p.get("name", "")))

    updated = False
    rate_limited = False
    for nk, pname in to_fetch[:max_new_per_run]:
        if rate_limited:
            break
        matched = None
        for api_key in ("3", "123"):
            url = f"https://www.thesportsdb.com/api/v1/json/{api_key}/searchplayers.php?p={urllib.parse.quote(pname)}"
            try:
                data = fetch_json(url, timeout=7)
            except urllib.error.HTTPError as he:
                if he.code == 429:
                    rate_limited = True
                    break
                continue
            except Exception:
                continue
            players = (data or {}).get("player") or []
            if isinstance(players, list) and players:
                matched = next((x for x in players if str(x.get("strSport") or "").lower() == "basketball"), players[0])
                break
        if rate_limited:
            break
        if matched:
            r_render = str(matched.get("strRender") or "").strip()
            r_cutout = str(matched.get("strCutout") or "").strip()
            r_url = r_render or r_cutout
            r_type = "render" if r_render else ("cutout" if r_cutout else "")
            t_url = str(matched.get("strThumb") or "").strip()
            f_url = str(matched.get("strFanart1") or matched.get("strFanart2") or "").strip()
            arena_url = t_url or f_url
            cache[nk] = {
                "renderUrl": r_url,
                "renderType": r_type,
                "arenaPhotoUrl": arena_url,
                "fanartUrl": f_url,
                "thumbUrl": t_url,
            }
            updated = True
        else:
            if nk not in cache:
                cache[nk] = {"renderUrl": "", "renderType": "", "arenaPhotoUrl": "", "fanartUrl": "", "thumbUrl": ""}
                updated = True
        time.sleep(0.35)

    if updated or not os.path.exists(ACTION_MEDIA_CACHE_FILE):
        try:
            with open(ACTION_MEDIA_CACHE_FILE, "w", encoding="utf-8") as cf:
                json.dump(cache, cf, ensure_ascii=False, indent=2)
        except Exception:
            pass

    attached_renders = 0
    attached_arenas = 0
    for p in all_players_list:
        nk = normalize_name(p.get("name", ""))
        entry = cache.get(nk)
        if isinstance(entry, dict):
            if entry.get("renderUrl"):
                p["actionRenderUrl"] = entry["renderUrl"]
                p["actionRenderType"] = entry.get("renderType", "cutout")
                attached_renders += 1
            arena_u = entry.get("arenaPhotoUrl") or entry.get("thumbUrl") or entry.get("fanartUrl") or ""
            if arena_u:
                p["arenaPhotoUrl"] = arena_u
                p["actionThumbUrl"] = arena_u
                attached_arenas += 1
            if entry.get("fanartUrl"):
                p["arenaFanartUrl"] = entry["fanartUrl"]
    return attached_renders, attached_arenas


def main():
    print("======================================================================")
    print("  NBA FANTASY 2026-27 • UNIFIED LIVE SYNC ENGINE (v4.0 - AUTO ROUNDS)")
    print("======================================================================")

    now_ksa_str = datetime.now(KSA_TZ).strftime("%Y-%m-%d %I:%M %p KSA")

    sources_ok = []
    stats_out = {}
    player_recent_out = {}
    player_round_games_out = {}
    prev_round_fpts_out = {}
    team_upcoming_out = {}
    injuries_out = {}
    matches_out = {}
    news_out = []

    all_players_list = fetch_all_nba_players_and_averages(sources_ok)
    round_info = fetch_schedule_and_boxscores(
        stats_out,
        player_recent_out,
        player_round_games_out,
        prev_round_fpts_out,
        team_upcoming_out,
        matches_out,
        sources_ok,
    )
    deadline_info = round_info["deadline"]
    injuries_sync_ok = fetch_injuries_and_news(injuries_out, news_out, sources_ok)

    # إرفاق حالة الباك تو باك والراحة (Blank) والقفل لكل لاعب في القائمة الكاملة
    curr_team_sched = round_info.get("teamRoundSchedule") or {}
    next_team_sched = round_info.get("nextTeamRoundSchedule") or {}
    for p in all_players_list:
        ts = curr_team_sched.get(p["team"], {})
        nts = next_team_sched.get(p["team"], {})
        p["roundGamesCount"] = int(ts.get("roundGamesCount", 0))
        p["isBlankRound"] = bool(ts.get("isBlank", p["roundGamesCount"] == 0))
        p["isBackToBack"] = bool(ts.get("isBackToBack", False))
        p["isDoubleRound"] = bool(ts.get("isDoubleRound", False))
        p["isTeamLocked"] = bool(ts.get("isTeamLocked", False))
        p["nextRoundGamesCount"] = int(nts.get("roundGamesCount", 0))
        p["nextIsBlankRound"] = bool(nts.get("isBlank", p["nextRoundGamesCount"] == 0))
        p["nextIsBackToBack"] = bool(nts.get("isBackToBack", False))
        p["nextIsDoubleRound"] = bool(nts.get("isDoubleRound", False))

    renders_attached, arenas_attached = attach_action_renders_to_players(all_players_list, top_n=120, max_new_per_run=35)
    print(f"  [3.5/4] Attached {renders_attached} action cutout renders & {arenas_attached} arena photos ({ACTION_MEDIA_CACHE_FILE}).")

    sorted_matches = sorted(matches_out.values(), key=lambda m: m.get("isoKsa", ""))
    src_summary = ", ".join(sources_ok) if sources_ok else "Local_Fallback"

    print(f"  [4/4] Writing unified outputs to {OUTPUT_FILE}, {WEB_OUTPUT_FILE} & {JSON_OUTPUT_FILE}...")
    try:
        # 1) كتابة ملف النص لبرنامج C++ (nba_fantasy.cpp) مع توافق كامل
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write(f"META|{clean(now_ksa_str)}|{clean(src_summary)}|{1 if injuries_sync_ok else 0}\n")
            f.write(
                f"NBA_WEEK|{round_info['roundNumber']}|{1 if round_info['isCurrentRoundLocked'] else 0}|"
                f"{clean(round_info['dateRangeEn'])}|{round_info['nextRoundNumber']}|{clean(round_info['nextDateRangeEn'])}\n"
            )
            f.write(
                f"DEADLINE|{1 if deadline_info['open'] else 0}|{clean(deadline_info['lockIso'])}|"
                f"{clean(deadline_info['lockLabelEn'])}|{clean(deadline_info['currentRoundName'])}|"
                f"{clean(deadline_info['nextRoundName'])}\n"
            )

            for p in all_players_list:
                f.write(
                    f"SEASON_AVG|{clean(p['name'])}|{clean(p['team'])}|{p['mpg']}|{p['ppg']}|"
                    f"{p['apg']}|{p['rpg']}|{p['def']}|{p['threePm']}|{clean(p['pos'])}|"
                    f"{clean(p['jersey'])}|{p['price']}\n"
                )

            for st in stats_out.values():
                f.write(
                    f"PLAYER_STAT|{clean(st['name'])}|{clean(st['team'])}|{st['pts']}|{st['reb']}|"
                    f"{st['ast']}|{st['blk']}|{st['stl']}|{st['mins']}|{st['roundFpts']}|"
                    f"{st.get('threePm', 0)}|{st.get('rating', 0.0)}\n"
                )

            for row in injuries_out.values():
                note_txt = row[3] or (row[6] if len(row) > 6 else "")
                f.write(
                    f"INJURY|{clean(row[0])}|{clean(row[1])}|{clean(row[2])}|"
                    f"{clean(note_txt)}|{clean(row[4])}|{clean(row[5])}\n"
                )

            for m in sorted_matches:
                f.write(
                    f"MATCH|{clean(m['id'])}|{clean(m['round'])}|{clean(m['date'])}|{clean(m['time'])}|"
                    f"{clean(m['home'])}|{clean(m['away'])}|{clean(m['status'])}|{clean(m['score'])}|"
                    f"{clean(m['notes'])}\n"
                )

            for n in news_out:
                f.write(
                    f"NEWS|{clean(n['date'])}|{clean(n['tag'])}|{clean(n['title'])}|{clean(n['body'])}\n"
                )

        # 2) بناء الحمولة الموحدة لواجهة الويب (2-Day Clean Rounds + Real GP Round Number + B2B/Blank + Strict Lock)
        round_payload_clean = {k: v for k, v in round_info.items() if k != "deadline"}
        web_payload = {
            "version": "4.1",
            "timestamp": now_ksa_str,
            "sources": src_summary,
            "injuriesSyncOk": injuries_sync_ok,
            "currentRoundNumber": round_info["roundNumber"],
            "nextRoundNumber": round_info["nextRoundNumber"],
            "nextRoundTeamSchedule": next_team_sched,
            "roundInfo": round_payload_clean,
            "weekInfo": {
                "weekNumber": round_info["roundNumber"],
                "roundNumber": round_info["roundNumber"],
                "dateRangeAr": round_info["dateRangeAr"],
                "dateRangeEn": round_info["dateRangeEn"],
                "nextWeekNumber": round_info["nextRoundNumber"],
                "nextRoundNumber": round_info["nextRoundNumber"],
                "nextDateRangeAr": round_info["nextDateRangeAr"],
                "nextDateRangeEn": round_info["nextDateRangeEn"],
                "isCurrentWeekLocked": round_info["isCurrentRoundLocked"],
                "isCurrentRoundLocked": round_info["isCurrentRoundLocked"],
                "status": round_info["status"],
                "currentWeekLockIso": round_info["currentRoundLockIso"],
                "nextWeekLockIso": round_info["nextRoundLockIso"],
            },
            "deadline": {
                "open": deadline_info["open"],
                "lockIso": deadline_info["lockIso"],
                "lockLabel": deadline_info["lockLabel"],
                "lockLabelEn": deadline_info["lockLabelEn"],
                "currentRoundName": deadline_info["currentRoundName"],
                "currentRoundNameEn": deadline_info["currentRoundNameEn"],
                "nextRoundName": deadline_info["nextRoundName"],
                "nextRoundNameEn": deadline_info["nextRoundNameEn"],
            },
            "allPlayers": all_players_list,
            "seasonAverages": all_players_list,
            "stats": list(stats_out.values()),
            "playerRecentGames": player_recent_out,
            "playerRoundGames": player_round_games_out,
            "previousRoundFpts": {
                "roundNumber": round_info["prevRoundNumber"],
                "scores": prev_round_fpts_out,
            },
            "teamUpcomingFixtures": team_upcoming_out,
            "injuries": [
                {
                    "name": row[0],
                    "team": row[1],
                    "status": row[2],
                    "note": row[3] or (row[6] if len(row) > 6 else ""),
                    "commentAr": row[3],
                    "commentEn": row[6] if len(row) > 6 else row[3],
                    "returnDate": row[4],
                    "reportDate": row[5],
                }
                for row in injuries_out.values()
            ],
            "matches": sorted_matches,
            "news": news_out,
        }

        with open(WEB_OUTPUT_FILE, "w", encoding="utf-8") as wf:
            wf.write("// Auto-generated by sync_nba_apis.py v4.0 (Auto-Rounds + B2B/Double) for index.html\n")
            wf.write("window.NBA_LIVE_SYNC_DATA = ")
            wf.write(json.dumps(web_payload, ensure_ascii=False, indent=2))
            wf.write(";\n")

        # 3) كتابة ملف JSON نظيف للتحميل المباشر عبر GitHub Raw (0 Netlify credits)
        with open(JSON_OUTPUT_FILE, "w", encoding="utf-8") as jf:
            json.dump(web_payload, jf, ensure_ascii=False, indent=2)

        b2b_teams = [t for t, v in curr_team_sched.items() if v.get("isBackToBack")]
        blank_teams = [t for t, v in curr_team_sched.items() if v.get("isBlank")]
        print("----------------------------------------------------------------------")
        print(f"  [OK] Saved unified live data to: {OUTPUT_FILE}, {WEB_OUTPUT_FILE} & {JSON_OUTPUT_FILE}")
        print(f"       NBA Round      : Round {round_info['roundNumber']} (avgGP={round_info.get('standingsAvgGp', 0)}, {round_info['status']} • {round_info['finishedGames']}/{round_info['totalGames']} games done)")
        print(f"       Round Window   : {round_info['dateRangeEn']} (2 Game Days) | Next: Round {round_info['nextRoundNumber']} ({round_info['nextDateRangeEn']})")
        print(f"       Next Lock      : {deadline_info['lockLabelEn']}")
        print(f"       B2B / Blank    : {len(b2b_teams)} B2B teams, {len(blank_teams)} Blank teams {blank_teams}")
        print(f"       Total Players  : {len(all_players_list)} active NBA players (ALL 30 Teams)")
        print(f"       Round BoxScore : {len(player_round_games_out)} players with Round {round_info['displayScoreRoundNumber']} games")
        print(f"       Next 3-Games   : {len(team_upcoming_out)} NBA teams scheduled (with Round # & B2B flags)")
        print(f"       Injury Reports : {len(injuries_out)} players (Return + Report Dates)")
        print(f"       Arabic News    : {len(news_out)} deduplicated articles (4 sources)")
        print("----------------------------------------------------------------------\n")
        return 0
    except Exception as ex:
        print(f"  [ERROR] Failed writing live data files: {ex}")
        return 1


if __name__ == "__main__":
    main()