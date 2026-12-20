#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 NBA FANTASY 2026-27 - UNIFIED LIVE DATA SYNC SCRIPT (v3.1)
================================================================================
 المهام التي ينفذها السكربت تلقائياً:
 1. حساب رقم الأسبوع الرسمي لدوري NBA تلقائياً (9 -> 10 -> 11 -> 12...) مع قفل الديدلاين.
 2. سحب جميع لاعبي الـ NBA النشطين (500+ لاعب من الـ 30 فريقاً) مع الصور والأرقام والمتوسطات.
 3. سحب جدول المباريات وآخر 3 مباريات لعبها كل لاعب (Box Score) + الـ 3 مباريات القادمة لكل فريق.
 4. حساب نقاط الفانتازي شاملاً:
    - بونص 5+ ثلاثيات في المباراة (+2 PTS)
    - بونص تقييم المباراة العالي >= 8.0 / 10 عبر معادلة Hollinger GmSc (+2 PTS)
 5. سحب تقارير الإصابات الرسمية (تاريخ العودة المتوقع + تاريخ التقرير) وتفعيل الشفاء التلقائي.
 6. سحب الأخبار من 4 مصادر متنوعة (ESPN + CBS Sports + Yahoo Sports + Google News NBA)
    مع منع تكرار العنوان والترجمة التلقائية للعربية.
 7. حفظ البيانات لملفين معاً:
    - nba_live_data.txt (لبرنامج C++: nba_fantasy.cpp)
    - nba_live_data.js  (لواجهة الويب: index.html)
================================================================================
"""

import json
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


def normalize_pos(raw_pos):
    p = clean(raw_pos).upper()
    if p in VALID_POSITIONS:
        return p
    if "PG" in p:
        return "PG"
    if "SG" in p or p == "G" or p == "G-F":
        return "SG"
    if "PF" in p or p == "F-C" or p == "C-F":
        return "PF"
    if "C" in p:
        return "C"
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


def parse_iso_to_ksa(iso_str):
    """تحويل تاريخ ISO إلى كائن datetime بتوقيت السعودية (UTC+3)"""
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
        return dt.astimezone(KSA_TZ)
    except Exception:
        return None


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


def _fallback_ar_dictionary(text):
    """قاموس احتياطي سريع لمصطلحات الإصابات والأخبار عند تعذر خدمة الترجمة"""
    replacements = [
        (r"\bquestionable\b", "مشكوك في مشاركته"),
        (r"\bdoubtful\b", "فرصته ضعيفة"),
        (r"\bout for\b", "خارج التشكيلة لمباراة"),
        (r"\bruled out\b", "تم استبعاده"),
        (r"\bday-to-day\b", "تقييم يومي"),
        (r"\bsurgery\b", "عملية جراحية"),
        (r"\binjury\b", "إصابة"),
        (r"\bknee\b", "الركبة"),
        (r"\bankle\b", "الكاحل"),
        (r"\bhamstring\b", "العضلة الخلفية"),
        (r"\bshoulder\b", "الكتف"),
        (r"\bcalf\b", "عضلة الساق"),
        (r"\bfoot\b", "القدم"),
        (r"\bhand\b", "اليد"),
        (r"\bback\b", "الظهر"),
        (r"\bhip\b", "الورك"),
        (r"\bwrist\b", "المعصم"),
        (r"\billness\b", "وعكة صحية"),
    ]
    out = text
    for pat, repl in replacements:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


def translate_en_to_ar(text):
    """ترجمة إنجليزي->عربي آمنة للخيوط مع ذاكرة تخزين وقاطع حماية (Circuit Breaker)"""
    global _TRANS_FAIL_COUNT, _TRANS_DISABLED
    s = clean(text)
    if not s or not is_mostly_english(s):
        return s

    with _TRANS_LOCK:
        if s in _TRANS_CACHE:
            return _TRANS_CACHE[s]
        if _TRANS_DISABLED:
            return _fallback_ar_dictionary(s)

    try:
        q = urllib.parse.quote(s[:450])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ar&dt=t&q={q}"
        data = fetch_json(url, timeout=6)
        if isinstance(data, list) and data and isinstance(data[0], list):
            translated = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0])
            translated = clean(translated)
            if translated:
                with _TRANS_LOCK:
                    _TRANS_CACHE[s] = translated
                    _TRANS_FAIL_COUNT = 0
                return translated
    except Exception:
        with _TRANS_LOCK:
            _TRANS_FAIL_COUNT += 1
            if _TRANS_FAIL_COUNT >= 4:
                _TRANS_DISABLED = True

    return _fallback_ar_dictionary(s)


# ============================================================================
# 3. نظام الأسابيع التلقائي ومعادلات النقاط والتقييم (Week & Scoring Engine)
# ============================================================================

def compute_nba_week_info():
    """
    حساب رقم الأسبوع الرسمي لموسم NBA 2026-27 تلقائياً حسب التاريخ الحقيقي:
    - الأسبوع 1 يبدأ الاثنين 19 أكتوبر 2026.
    - ينتقل تلقائياً كل أسبوع (9 -> 10 -> 11 -> 12...) بدون أي تعديل يدوي.
    - يقفل الأسبوع الحالي الثلاثاء 02:00 فجراً بتوقيت السعودية (الاثنين 23:00 UTC).
    """
    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET_TZ)
    week1_start_utc = datetime(2026, 10, 19, 0, 0, 0, tzinfo=timezone.utc)
    et_day_utc = datetime(now_et.year, now_et.month, now_et.day, 0, 0, 0, tzinfo=timezone.utc)

    diff_days = (et_day_utc - week1_start_utc).days
    week_num = max(1, (diff_days // 7) + 1)
    next_week_num = week_num + 1

    w_start = week1_start_utc + timedelta(days=(week_num - 1) * 7)
    w_end = w_start + timedelta(days=6)
    n_start = w_end + timedelta(days=1)
    n_end = n_start + timedelta(days=6)

    curr_lock_utc = w_start + timedelta(hours=23)
    next_lock_utc = n_start + timedelta(hours=23)
    is_locked = now_utc >= curr_lock_utc

    active_lock_utc = next_lock_utc if is_locked else curr_lock_utc
    active_lock_ksa = active_lock_utc.astimezone(KSA_TZ)

    def fmt_ar_range(s_dt, e_dt):
        return f"{s_dt.day} {AR_MONTHS[s_dt.month]} – {e_dt.day} {AR_MONTHS[e_dt.month]} {e_dt.year}"

    def fmt_en_range(s_dt, e_dt):
        return f"{EN_MONTHS[s_dt.month]} {s_dt.day:02d} - {EN_MONTHS[e_dt.month]} {e_dt.day:02d}, {e_dt.year}"

    target_wk = next_week_num if is_locked else week_num
    lock_label_ar = f"{active_lock_ksa.day} {AR_MONTHS[active_lock_ksa.month]} • 02:00 ص KSA (الأسبوع {target_wk})"
    lock_label_en = f"{EN_MONTHS[active_lock_ksa.month]} {active_lock_ksa.day:02d}, 02:00 AM KSA (Week {target_wk} Lock)"

    return {
        "weekNumber": week_num,
        "dateRangeAr": fmt_ar_range(w_start, w_end),
        "dateRangeEn": fmt_en_range(w_start, w_end),
        "nextWeekNumber": next_week_num,
        "nextDateRangeAr": fmt_ar_range(n_start, n_end),
        "nextDateRangeEn": fmt_en_range(n_start, n_end),
        "isCurrentWeekLocked": is_locked,
        "currentWeekLockIso": curr_lock_utc.isoformat(),
        "nextWeekLockIso": next_lock_utc.isoformat(),
        "weekStartDate": w_start.date(),
        "weekEndDate": w_end.date(),
        "deadline": {
            "open": not is_locked,
            "lockIso": active_lock_utc.isoformat(),
            "lockLabel": lock_label_ar,
            "lockLabelEn": lock_label_en,
            "currentRoundName": f"الأسبوع {week_num} ({fmt_ar_range(w_start, w_end)})",
            "nextRoundName": f"الأسبوع {next_week_num} ({fmt_ar_range(n_start, n_end)})",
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
            pos = normalize_pos(pos_obj.get("abbreviation", "SF"))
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

    # ب) سحب قوائم جميع فرق الـ NBA الـ 30 لضمان تواجد كل الـ 500+ لاعب وأنديتهم الحالية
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
            pos = normalize_pos(pos_obj.get("abbreviation", "SF"))
            jersey = clean(ath.get("jersey", "0")) or "0"
            exp_obj = ath.get("experience") if isinstance(ath.get("experience"), dict) else {}
            is_rookie = safe_int(exp_obj.get("years", 1), 1) == 0
            hs_obj = ath.get("headshot") if isinstance(ath.get("headshot"), dict) else {}
            headshot = clean(hs_obj.get("href", "")) or (
                f"https://a.espncdn.com/i/headshots/nba/players/full/{espn_id}.png" if espn_id else ""
            )

            if norm in players_by_norm:
                p = players_by_norm[norm]
                p["team"] = team_code
                if jersey != "0":
                    p["jersey"] = jersey
                if pos in VALID_POSITIONS:
                    p["pos"] = pos
                if espn_id:
                    p["espnId"] = espn_id
                if headshot:
                    p["headshot"] = headshot
                p["isRookie"] = is_rookie
            else:
                players_by_norm[norm] = {
                    "espnId": espn_id,
                    "name": name,
                    "team": team_code,
                    "pos": pos,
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

    if roster_teams_ok > 0:
        sources_ok.append(f"ESPN_Rosters_{roster_teams_ok}Teams")

    all_players_list = sorted(
        players_by_norm.values(),
        key=lambda x: (-x["price"], -x["ppg"], x["name"]),
    )
    print(f"        -> Loaded {len(all_players_list)} active NBA players from {roster_teams_ok}/30 teams.")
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


def fetch_schedule_and_boxscores(week_info, stats_out, player_recent_out, team_upcoming_out, matches_out, sources_ok):
    print("  [2/4] Fetching Schedule (Last 6 Days + Next 10 Days) & Box Scores (3PM + Rating Bonus)...")
    now_et = datetime.now(ET_TZ).date()
    day_offsets = list(range(-6, 11))

    def fetch_day_scoreboard(offset):
        d_str = (now_et + timedelta(days=offset)).strftime("%Y%m%d")
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d_str}"
        return (offset, d_str, fetch_json(url, timeout=12))

    day_results = run_parallel(fetch_day_scoreboard, day_offsets, max_workers=8)
    boxscore_events = []
    seen_event_ids = set()
    w_start = week_info["weekStartDate"]
    w_end = week_info["weekEndDate"]

    for offset, d_str, data in day_results:
        if not isinstance(data, dict):
            continue
        for ev in (data.get("events") or []):
            if not isinstance(ev, dict):
                continue
            ev_id = clean(ev.get("id", ""))
            if not ev_id or ev_id in seen_event_ids:
                continue
            seen_event_ids.add(ev_id)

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
            short_detail = clean(st_type.get("shortDetail", ""))

            ev_iso_raw = clean(ev.get("date", ""))
            en_date, time_ksa, iso_ksa = to_ksa_time_label(ev_iso_raw)
            date_ar = format_date_arabic_short(iso_ksa or ev_iso_raw)

            status_lbl = "Upcoming" if state == "pre" else ("LIVE" if state == "in" else "Finished")
            score_str = "vs" if state == "pre" else f"{clean(home_c.get('score', '0'))} - {clean(away_c.get('score', '0'))}"

            ev_dt_et = parse_iso_to_ksa(ev_iso_raw)
            ev_date_et = (ev_dt_et.astimezone(ET_TZ).date()) if ev_dt_et else (now_et + timedelta(days=offset))
            in_current_week = (w_start <= ev_date_et <= w_end)

            match_entry = {
                "id": f"espn_{ev_id}",
                "round": f"الأسبوع {week_info['weekNumber']}" if in_current_week else f"NBA {en_date}",
                "date": en_date,
                "dateAr": date_ar,
                "isoKsa": iso_ksa or ev_iso_raw,
                "time": time_ksa if state == "pre" else (short_detail or "Final"),
                "home": h_code,
                "away": a_code,
                "status": status_lbl,
                "score": score_str,
                "notes": short_detail,
            }

            # حفظ مباريات الأيام القريبة (-1 إلى +3) للعرض في جدول المباريات الرئيسي
            if -1 <= offset <= 3:
                matches_out[ev_id] = match_entry

            # تجميع جدول الـ 3 مباريات القادمة لكل فريق
            if state == "pre":
                team_upcoming_out.setdefault(h_code, []).append({
                    "opp": a_code, "isHome": True, "date": date_ar or en_date,
                    "time": time_ksa, "isoKsa": iso_ksa or ev_iso_raw,
                })
                team_upcoming_out.setdefault(a_code, []).append({
                    "opp": h_code, "isHome": False, "date": date_ar or en_date,
                    "time": time_ksa, "isoKsa": iso_ksa or ev_iso_raw,
                })

            # تجميع المباريات المنتهية أو الجارية في آخر 6 أيام لسحب Box Score
            if state in ("in", "post") and offset <= 0:
                boxscore_events.append({
                    "evId": ev_id,
                    "home": h_code,
                    "away": a_code,
                    "date": en_date,
                    "dateAr": date_ar,
                    "isoKsa": iso_ksa or ev_iso_raw,
                    "inCurrentWeek": in_current_week,
                    "score": score_str,
                })

    # ترتيب الـ 3 مباريات القادمة لكل فريق من الأقرب للأبعد
    for t_code, fxs in list(team_upcoming_out.items()):
        fxs.sort(key=lambda x: x.get("isoKsa", ""))
        team_upcoming_out[t_code] = fxs[:3]

    if matches_out or team_upcoming_out:
        sources_ok.append("ESPN_Schedule")

    # سحب Box Score للمباريات المنتهية/الحية (لآخر 3 مباريات ونقاط الأسبوع مع البونص)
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
                    "name": name,
                    "team": t_code,
                    "opp": opp_code,
                    "isHome": is_home,
                    "date": ev["dateAr"] or ev["date"],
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
                    "inCurrentWeek": ev["inCurrentWeek"],
                    "score": ev["score"],
                })

    # ترتيب آخر 3 مباريات لكل لاعب من الأحدث للأقدم + حساب نقاط الأسبوع الحالي
    for key, games_list in player_recent_out.items():
        games_list.sort(key=lambda g: g.get("isoKsa", ""), reverse=True)
        week_games = [g for g in games_list if g.get("inCurrentWeek")]
        week_pts_sum = sum(g["fpts"] for g in week_games)
        latest = games_list[0]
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
            "weekFpts": week_pts_sum,
            "weekGamesPlayed": len(week_games),
        }
        player_recent_out[key] = games_list[:3]

    if stats_out:
        sources_ok.append("ESPN_BoxScores")

    print(
        f"        -> Box Scores OK ({len(stats_out)} players with recent games, "
        f"{len(team_upcoming_out)} teams upcoming, {len(matches_out)} matches)."
    )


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
            note_ar = translate_en_to_ar(note_en)
            return (p_name, t_code, st_norm, note_ar, ret_ar, rep_ar)

        # ترجمة أول 60 إصابة بالتوازي والباقي بالقاموس السريع للحفاظ على السرعة
        translated_head = run_parallel(translate_inj_row, raw_injuries[:60], max_workers=6)
        translated_tail = [
            (r[0], r[1], r[2], _fallback_ar_dictionary(r[3]), r[4], r[5])
            for r in raw_injuries[60:]
        ]
        for row in translated_head + translated_tail:
            injuries_out[normalize_name(row[0])] = row

        injuries_ok = len(injuries_out) > 0
        if injuries_ok:
            sources_ok.append("ESPN_Injuries")
        print(f"        -> Injuries OK ({len(injuries_out)} official injury reports with Return & Report dates).")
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

def main():
    print("======================================================================")
    print("  NBA FANTASY 2026-27 • UNIFIED LIVE SYNC ENGINE (v3.1)")
    print("======================================================================")

    now_ksa_str = datetime.now(KSA_TZ).strftime("%Y-%m-%d %I:%M %p KSA")
    week_info = compute_nba_week_info()
    deadline_info = week_info["deadline"]

    sources_ok = []
    stats_out = {}
    player_recent_out = {}
    team_upcoming_out = {}
    injuries_out = {}
    matches_out = {}
    news_out = []

    all_players_list = fetch_all_nba_players_and_averages(sources_ok)
    fetch_schedule_and_boxscores(week_info, stats_out, player_recent_out, team_upcoming_out, matches_out, sources_ok)
    injuries_sync_ok = fetch_injuries_and_news(injuries_out, news_out, sources_ok)

    sorted_matches = sorted(matches_out.values(), key=lambda m: m.get("isoKsa", ""))
    src_summary = ", ".join(sources_ok) if sources_ok else "Local_Fallback"

    print(f"  [4/4] Writing unified outputs to {OUTPUT_FILE} and {WEB_OUTPUT_FILE}...")
    try:
        # 1) كتابة ملف النص لبرنامج C++ (nba_fantasy.cpp)
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write(f"META|{clean(now_ksa_str)}|{clean(src_summary)}|{1 if injuries_sync_ok else 0}\n")
            f.write(
                f"NBA_WEEK|{week_info['weekNumber']}|{1 if week_info['isCurrentWeekLocked'] else 0}|"
                f"{clean(week_info['dateRangeEn'])}|{week_info['nextWeekNumber']}|{clean(week_info['nextDateRangeEn'])}\n"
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
                    f"{st['ast']}|{st['blk']}|{st['stl']}|{st['mins']}|{st['weekFpts']}|"
                    f"{st.get('threePm', 0)}|{st.get('rating', 0.0)}\n"
                )

            for row in injuries_out.values():
                f.write(
                    f"INJURY|{clean(row[0])}|{clean(row[1])}|{clean(row[2])}|"
                    f"{clean(row[3])}|{clean(row[4])}|{clean(row[5])}\n"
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

        # 2) كتابة ملف JavaScript لواجهة الويب (index.html)
        web_payload = {
            "version": "3.0",
            "timestamp": now_ksa_str,
            "sources": src_summary,
            "injuriesSyncOk": injuries_sync_ok,
            "weekInfo": {
                "weekNumber": week_info["weekNumber"],
                "dateRangeAr": week_info["dateRangeAr"],
                "nextWeekNumber": week_info["nextWeekNumber"],
                "nextDateRangeAr": week_info["nextDateRangeAr"],
                "isCurrentWeekLocked": week_info["isCurrentWeekLocked"],
                "currentWeekLockIso": week_info["currentWeekLockIso"],
                "nextWeekLockIso": week_info["nextWeekLockIso"],
            },
            "deadline": {
                "open": deadline_info["open"],
                "lockIso": deadline_info["lockIso"],
                "lockLabel": deadline_info["lockLabel"],
                "currentRoundName": deadline_info["currentRoundName"],
                "nextRoundName": deadline_info["nextRoundName"],
            },
            "allPlayers": all_players_list,
            "seasonAverages": all_players_list,
            "stats": list(stats_out.values()),
            "playerRecentGames": player_recent_out,
            "teamUpcomingFixtures": team_upcoming_out,
            "injuries": [
                {
                    "name": row[0],
                    "team": row[1],
                    "status": row[2],
                    "note": row[3],
                    "returnDate": row[4],
                    "reportDate": row[5],
                }
                for row in injuries_out.values()
            ],
            "matches": sorted_matches,
            "news": news_out,
        }

        with open(WEB_OUTPUT_FILE, "w", encoding="utf-8") as wf:
            wf.write("// Auto-generated by sync_nba_apis.py v3.1 for index.html\n")
            wf.write("window.NBA_LIVE_SYNC_DATA = ")
            wf.write(json.dumps(web_payload, ensure_ascii=False, indent=2))
            wf.write(";\n")

        # 3) كتابة ملف JSON نظيف للتحميل المباشر عبر GitHub Raw (0 Netlify credits)
        with open(JSON_OUTPUT_FILE, "w", encoding="utf-8") as jf:
            json.dump(web_payload, jf, ensure_ascii=False, indent=2)

        print("----------------------------------------------------------------------")
        print(f"  [OK] Saved unified live data to: {OUTPUT_FILE}, {WEB_OUTPUT_FILE} & {JSON_OUTPUT_FILE}")
        print(f"       NBA Week       : Week {week_info['weekNumber']} ({'LOCKED - Active Week' if week_info['isCurrentWeekLocked'] else 'OPEN'})")
        print(f"       Next Lock      : {deadline_info['lockLabelEn']}")
        print(f"       Total Players  : {len(all_players_list)} active NBA players (ALL 30 Teams)")
        print(f"       Recent 3-Games : {len(player_recent_out)} players w/ BoxScore + 3PM & Rating Bonus")
        print(f"       Next 3-Games   : {len(team_upcoming_out)} NBA teams scheduled")
        print(f"       Injury Reports : {len(injuries_out)} players (Return + Report Dates)")
        print(f"       Arabic News    : {len(news_out)} deduplicated articles (4 sources)")
        print("----------------------------------------------------------------------\n")
        return 0
    except Exception as ex:
        print(f"  [ERROR] Failed writing live data files: {ex}")
        return 1


if __name__ == "__main__":
    main()