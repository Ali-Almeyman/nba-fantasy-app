/**
 * ============================================================================
 *  NBA FANTASY 2026-27 (FPL EDITION) - COMPLETE C++17 CONSOLE PROJECT v3.0
 *  - OWNER-ONLY ADMIN PANEL (Hidden from all other users)
 *  - OFFICIAL NBA WEEKLY LOCK SYSTEM (Week 9 Locked Snapshot vs Week 10 Draft)
 *  - ALL 500+ ACTIVE NBA PLAYERS (Dynamic Sync from sync_nba_apis.py v3.0)
 *  - PLAYER INSPECTOR (Last 3 Games Played + Next 3 Upcoming Fixtures)
 *  - DEDUPLICATED NEWS + EXPLICIT INJURY RETURN & REPORT DATES
 *  - EMAIL + OTP ACCOUNT PERSISTENCE, PURCHASE-PRICE PROTECTION & AUTO-SUB
 * ============================================================================
 *  طريقة التشغيل في Visual Studio Code (Terminal):
 *    g++ -std=c++17 nba_fantasy.cpp -o nba_fantasy.exe
 *    .\nba_fantasy.exe      (Windows PowerShell / CMD)
 *    ./nba_fantasy          (Linux / macOS / Git Bash)
 * ============================================================================
 */

#include <iostream>
#include <iomanip>
#include <string>
#include <vector>
#include <map>
#include <set>
#include <algorithm>
#include <cmath>
#include <cctype>
#include <fstream>
#include <sstream>
#include <limits>
#include <cstdlib>
#include <ctime>
#include <stdexcept>

#ifdef _WIN32
#include <windows.h>
#endif

using namespace std;

// ============================================================================
// 1. الثوابت، صلاحية المالك (الأدمن)، والتعدادات (Constants & Enums)
// ============================================================================

constexpr double BUDGET_LIMIT = 120.0;
constexpr int ROOKIE_ROTATION_LIMIT = 10;
const string LIVE_DATA_FILE = "nba_live_data.txt";
const string OWNER_CONFIG_FILE = "nba_owner_config.txt";

// ⚠️ مهم: ضع إيميلك هنا ليصبح تبويب الأدمن محصوراً بك أنت فقط!
// (إذا تركته فارغاً سيُعتمد أول إيميل يسجّل الدخول كمالك وحيد للدوري)
const string DEFAULT_OWNER_EMAIL = "";

enum class Position { PG = 0, SG = 1, SF = 2, PF = 3, C = 4 };
enum class InjuryStatus { Fit, Doubtful, Injured };
enum class ChipType { None, TripleCaptain, BenchBoost, RookieCard, FreeHit };

string posToString(Position pos) {
    switch (pos) {
        case Position::PG: return "PG";
        case Position::SG: return "SG";
        case Position::SF: return "SF";
        case Position::PF: return "PF";
        case Position::C:  return "C";
    }
    return "SF";
}

Position stringToPos(const string& raw) {
    string s = raw;
    transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(toupper(c)); });
    if (s == "PG") return Position::PG;
    if (s == "SG" || s == "G" || s == "G-F") return Position::SG;
    if (s == "SF" || s == "F" || s == "F-G") return Position::SF;
    if (s == "PF" || s == "F-C" || s == "C-F") return Position::PF;
    if (s == "C") return Position::C;
    return Position::SF;
}

string statusToString(InjuryStatus st) {
    switch (st) {
        case InjuryStatus::Fit:      return "FIT";
        case InjuryStatus::Doubtful: return "GTD (Doubtful)";
        case InjuryStatus::Injured:  return "OUT (Injured)";
    }
    return "FIT";
}

string statusShortTag(InjuryStatus st) {
    switch (st) {
        case InjuryStatus::Fit:      return "[OK]";
        case InjuryStatus::Doubtful: return "[?] ";
        case InjuryStatus::Injured:  return "[!] ";
    }
    return "[OK]";
}

string chipToString(ChipType chip) {
    switch (chip) {
        case ChipType::None:          return "None";
        case ChipType::TripleCaptain: return "Triple Captain (3xC)";
        case ChipType::BenchBoost:    return "Bench Boost (BB)";
        case ChipType::RookieCard:    return "Rookie Card (RK)";
        case ChipType::FreeHit:       return "Free Hit (FH)";
    }
    return "None";
}

string chipCode(ChipType chip) {
    switch (chip) {
        case ChipType::TripleCaptain: return "tc";
        case ChipType::BenchBoost:    return "bb";
        case ChipType::RookieCard:    return "rk";
        case ChipType::FreeHit:       return "fh";
        default:                      return "none";
    }
}

ChipType chipFromCode(const string& code) {
    if (code == "tc") return ChipType::TripleCaptain;
    if (code == "bb") return ChipType::BenchBoost;
    if (code == "rk") return ChipType::RookieCard;
    if (code == "fh") return ChipType::FreeHit;
    return ChipType::None;
}

string toLowerStr(string s) {
    transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(tolower(c)); });
    return s;
}

string toUpperStr(string s) {
    transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(toupper(c)); });
    return s;
}

string normalizeTeamCode(const string& code) {
    string c = toUpperStr(code);
    if (c == "GS")   return "GSW";
    if (c == "NY")   return "NYK";
    if (c == "NO")   return "NOP";
    if (c == "SA")   return "SAS";
    if (c == "UTAH") return "UTA";
    if (c == "WSH")  return "WAS";
    if (c == "PHO")  return "PHX";
    if (c == "BRK")  return "BKN";
    if (c == "CHO")  return "CHA";
    return c;
}

string normalizeName(const string& s) {
    string out;
    for (unsigned char c : s) {
        if (isalnum(c)) out.push_back(static_cast<char>(tolower(c)));
    }
    return out;
}

vector<string> splitPipeLine(const string& line) {
    vector<string> parts;
    string token;
    stringstream ss(line);
    while (getline(ss, token, '|')) {
        parts.push_back(token);
    }
    if (!line.empty() && line.back() == '|') {
        parts.push_back("");
    }
    return parts;
}

int safeStoi(const string& s, int defVal = 0) {
    try {
        if (s.empty()) return defVal;
        return stoi(s);
    } catch (...) {
        return defVal;
    }
}

double safeStod(const string& s, double defVal = 0.0) {
    try {
        if (s.empty()) return defVal;
        return stod(s);
    } catch (...) {
        return defVal;
    }
}

// ============================================================================
// 2. هياكل البيانات (Data Structures)
// ============================================================================

struct RecentGame {
    string dateLabel;
    string opp;
    bool isHome;
    int pts;
    int reb;
    int ast;
    int blk;
    int stl;
    double mins;
    int fpts;
    int threePm = 0;
    double rating = 0.0;
};

struct UpcomingFixture {
    string dateLabel;
    string timeKsa;
    string opp;
    bool isHome;
};

struct Player {
    string id;
    string name;
    string team;
    string number;
    Position pos;
    double price;
    double basePrice;
    int pts;          // نقاط الفانتازي للأسبوع الحالي
    double mpg;       // متوسط الدقائق MIN
    double ppg;       // متوسط النقاط PPG
    double apg;       // متوسط الأسيست APG
    double rpg;       // متوسط الريباوند RPG
    double def;       // متوسط الدفاع (BLK+STL)
    double threePm;   // متوسط الثلاثيات 3PM
    InjuryStatus status;
    string injuryNote;
    string returnDate;   // تاريخ العودة المتوقع بشكل صريح
    string reportDate;   // تاريخ التقرير الطبي بشكل صريح
    bool isRookie2026;
    double lastPriceChange = 0.0;
    int transfersIn = 0;
    int transfersOut = 0;
    vector<RecentGame> recentGames; // آخر 3 مباريات لعبها اللاعب
};

struct Match {
    string id;
    string round;
    string dateLabel;
    string timeKsa;
    string home;
    string away;
    string status; // Upcoming, LIVE, Finished
    string score;
    string notes;
};

struct NewsItem {
    string date;
    string tag;
    string title;
    string body;
};

struct GameRules {
    int ptsDivisor = 10;
    int ptsRemainderBonus = 1;
    int rebPerUnit = 5;
    int rebLowTierPts = 1;
    int rebTierPts = 1;
    int astPerUnit = 5;
    int astLowTierPts = 1;
    int astTierPts = 2;
    int blkPts = 1;
    int stlPts = 1;
    int threePmBonusThreshold = 5;
    int threePmBonusPts = 2;
    double ratingBonusThreshold = 8.0;
    int ratingBonusPts = 2;
    int freeTransfersCap = 2;
    int transferPenalty = 50;
    map<string, int> cooldowns = { {"tc", 4}, {"bb", 2}, {"rk", 3}, {"fh", 4} };
};

// لقطة مجمدة للأسبوع الحالي المقفل (تمنع تغيير الكابتن أو تفعيل تريبل كابتن على مباريات منتهية!)
struct LockedWeekSnapshot {
    bool valid = false;
    int weekNumber = 0;
    string starters[5] = {"", "", "", "", ""};
    string bench[3] = {"", "", ""};
    string rookieSlot = "";
    string captainId = "";
    string viceCaptainId = "";
    ChipType activeChip = ChipType::None;
};

struct Lineup {
    string starters[5] = {"", "", "", "", ""}; // [0]=PG, [1]=SG, [2]=SF, [3]=PF, [4]=C
    string bench[3] = {"", "", ""};
    string rookieSlot = "";
    string captainId = "";
    string viceCaptainId = "";

    // حماية الميزانية: حفظ سعر الشراء الأصلي لكل لاعب حتى لا يمنعك ارتفاع سعره من الحفظ
    map<string, double> purchasePrices;

    int freeTransfers = 2;
    bool initialSquadConfirmed = false;
    bool firstDeadlineLocked = false;

    vector<string> usedRookiesHistory;

    ChipType activeChip = ChipType::None;
    ChipType queuedNextChip = ChipType::None;
    map<string, int> chipCooldowns = { {"tc", 0}, {"bb", 0}, {"rk", 0}, {"fh", 0} };

    int roundPoints = 0;
    int totalPoints = 360;

    // اللقطة المجمدة للأسبوع المقفل حالياً
    LockedWeekSnapshot lockedSnapshot;
};

struct RivalManager {
    string id;
    string managerName;
    string teamName;
    int roundPoints;
    int totalPoints;
    Lineup lineup;
};

struct TransferImpact {
    int changes = 0;
    int extra = 0;
    int penalty = 0;
    bool isUnlimitedFree = true;
    vector<string> boughtIds;
    vector<string> soldIds;
};

struct ScoreBreakdown {
    int total = 0;
    string effectiveCaptainId = "";
    bool viceActivated = false;
    vector<string> autoSubIds;
};

// ============================================================================
// 3. دوال مساعدة للطباعة والقراءة الآمنة من الطرفية (Console I/O Helpers)
// ============================================================================

void printLine(char ch = '=', int len = 76) {
    cout << "  " << string(len, ch) << "\n";
}

void pauseConsole() {
    cout << "\n  Press Enter to continue...";
    string dummy;
    getline(cin, dummy);
}

int readInt(const string& prompt, int minVal, int maxVal) {
    while (true) {
        cout << prompt;
        string input;
        if (!getline(cin, input)) return minVal;
        try {
            size_t idx = 0;
            int val = stoi(input, &idx);
            if (idx != input.size()) throw invalid_argument("extra chars");
            if (val < minVal || val > maxVal) {
                cout << "  [!] Number must be between " << minVal << " and " << maxVal << ".\n";
                continue;
            }
            return val;
        } catch (...) {
            cout << "  [!] Invalid number. Try again.\n";
        }
    }
}

double readDouble(const string& prompt, double minVal, double maxVal) {
    while (true) {
        cout << prompt;
        string input;
        if (!getline(cin, input)) return minVal;
        try {
            size_t idx = 0;
            double val = stod(input, &idx);
            if (idx != input.size()) throw invalid_argument("extra chars");
            if (val < minVal || val > maxVal) {
                cout << "  [!] Value must be between " << minVal << " and " << maxVal << ".\n";
                continue;
            }
            return val;
        } catch (...) {
            cout << "  [!] Invalid decimal number. Try again.\n";
        }
    }
}

string readLineTrimmed(const string& prompt) {
    cout << prompt;
    string s;
    if (!getline(cin, s)) return "";
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

// ============================================================================
// 4. الكلاس الرئيسي لتطبيق فانتازي NBA (NBAFantasyApp Class)
// ============================================================================

class NBAFantasyApp {
private:
    // بيانات الدوري والحساب وصلاحية المالك (الأدمن فقط)
    string leagueName = "NBA Fantasy 2026-27 (FPL Edition v3.0)";
    string ownerAdminEmail = "";
    string managerEmail = "";
    bool emailVerified = false;
    string managerName = "Coach";
    string teamName = "Elite Ballers";
    string leagueCode = "NBA-2026";

    // نظام الأسابيع الرسمي للـ NBA (الأسبوع 9: 14-20 ديسمبر 2026)
    int currentWeek = 9;
    int nextWeekNumber = 10;
    string weekDateRange = "Dec 14 - Dec 20, 2026";
    string nextWeekDateRange = "Dec 21 - Dec 27, 2026";
    bool currentWeekLocked = true; // الأسبوع 9 بدأ بالفعل -> النقاط والكابتن والبطاقات مجمدة!
    string deadlineLockLabel = "Dec 22, 02:00 AM KSA (Week 10 Lock)";

    // وضع الصيانة والمزامنة الحية
    bool serverMaintenance = false;
    string maintenanceReason = "Updating official NBA rosters, injuries & syncing weekly scores. Your squad is 100% safe!";
    string lastSyncTimestamp = "Dec 16, 2026 (Built-in + Ready for Live Sync)";
    string lastSyncSources = "Built-in Dec 2026";
    int seasonAvgsUpdatedCount = 0;
    int injuriesRecoveredCount = 0;
    int importedExtraPlayers = 0;

    GameRules rules;
    vector<Player> players;
    vector<Match> matches;
    vector<NewsItem> newsFeed;
    vector<RivalManager> rivals;

    Lineup confirmedLineup;
    Lineup draftLineup;
    bool hasUnsavedChanges = false;

    // ------------------------------------------------------------------------
    // دوال الصلاحية (الأدمن للمالك فقط) وملفات الحفظ لكل إيميل
    // ------------------------------------------------------------------------
    bool isOwnerAdmin() const {
        if (managerEmail.empty() || ownerAdminEmail.empty()) return false;
        return toLowerStr(managerEmail) == toLowerStr(ownerAdminEmail);
    }

    void loadOrAssignOwnerAdmin(const string& email) {
        string cleanMail = toLowerStr(email);
        if (!DEFAULT_OWNER_EMAIL.empty()) {
            ownerAdminEmail = toLowerStr(DEFAULT_OWNER_EMAIL);
            return;
        }
        ifstream in(OWNER_CONFIG_FILE);
        if (in.is_open()) {
            string line;
            if (getline(in, line) && !line.empty()) {
                ownerAdminEmail = toLowerStr(line);
                return;
            }
        }
        // أول حساب ينشئ الدوري يصبح تلقائياً هو مالك الدوري (الأدمن الوحيد)
        ownerAdminEmail = cleanMail;
        ofstream out(OWNER_CONFIG_FILE);
        if (out.is_open()) {
            out << ownerAdminEmail << "\n";
        }
    }

    string getEmailSaveFilePath() const {
        if (managerEmail.empty()) return "nba_fantasy_save_guest.txt";
        string slug;
        for (unsigned char c : managerEmail) {
            if (isalnum(c)) slug.push_back(static_cast<char>(tolower(c)));
            else slug.push_back('_');
        }
        return "nba_save_" + slug + ".txt";
    }

    // بناء لقطة مجمدة من التشكيلة الحالية للأسبوع المحدد
    LockedWeekSnapshot createSnapshotFromLineup(const Lineup& l, int weekNum) const {
        LockedWeekSnapshot snap;
        snap.valid = true;
        snap.weekNumber = weekNum;
        for (int i = 0; i < 5; ++i) snap.starters[i] = l.starters[i];
        for (int i = 0; i < 3; ++i) snap.bench[i] = l.bench[i];
        snap.rookieSlot = l.rookieSlot;
        snap.captainId = l.captainId;
        snap.viceCaptainId = l.viceCaptainId;
        snap.activeChip = l.activeChip;
        return snap;
    }

    // تحويل اللقطة المجمدة إلى Lineup مؤقت لحساب النقاط
    Lineup snapshotToScoringLineup(const LockedWeekSnapshot& snap) const {
        Lineup tmp;
        for (int i = 0; i < 5; ++i) tmp.starters[i] = snap.starters[i];
        for (int i = 0; i < 3; ++i) tmp.bench[i] = snap.bench[i];
        tmp.rookieSlot = snap.rookieSlot;
        tmp.captainId = snap.captainId;
        tmp.viceCaptainId = snap.viceCaptainId;
        tmp.activeChip = snap.activeChip;
        return tmp;
    }

    // إرجاع التشكيلة الفعلية التي تُحسب عليها نقاط الأسبوع الحالي (المجمدة إن كان الأسبوع مقفلاً!)
    Lineup getActiveScoringLineup(const Lineup& l) const {
        if (currentWeekLocked) {
            if (l.lockedSnapshot.valid && l.lockedSnapshot.weekNumber == currentWeek) {
                return snapshotToScoringLineup(l.lockedSnapshot);
            }
            return Lineup(); // لم يؤكد تشكيلة قبل قفل الأسبوع الحالي
        }
        return l;
    }

    // ------------------------------------------------------------------------
    // دوال البحث وحساب النقاط والميزانية
    // ------------------------------------------------------------------------
    Player* findPlayer(const string& id) {
        if (id.empty()) return nullptr;
        for (auto& p : players) {
            if (p.id == id) return &p;
        }
        return nullptr;
    }

    const Player* findPlayerConst(const string& id) const {
        if (id.empty()) return nullptr;
        for (const auto& p : players) {
            if (p.id == id) return &p;
        }
        return nullptr;
    }

    Player* findPlayerByApiName(const string& apiName) {
        string target = normalizeName(apiName);
        if (target.empty()) return nullptr;
        for (auto& p : players) {
            if (normalizeName(p.name) == target) return &p;
        }
        return nullptr;
    }

    set<string> getSelectedPlayerIds(const Lineup& l) const {
        set<string> s;
        for (int i = 0; i < 5; ++i) if (!l.starters[i].empty()) s.insert(l.starters[i]);
        for (int i = 0; i < 3; ++i) if (!l.bench[i].empty()) s.insert(l.bench[i]);
        if (!l.rookieSlot.empty()) s.insert(l.rookieSlot);
        return s;
    }

    // حساب التكلفة المحمية للاعب (إذا اشتريته قبل ارتفاع سعره يُحسب بسعر شرائك الأصلي!)
    double getEffectivePlayerCost(const string& pid, const Lineup& l) const {
        const Player* p = findPlayerConst(pid);
        if (!p) return 0.0;
        auto it = l.purchasePrices.find(pid);
        if (it != l.purchasePrices.end()) {
            return min(it->second, p->price);
        }
        auto itConf = confirmedLineup.purchasePrices.find(pid);
        if (itConf != confirmedLineup.purchasePrices.end()) {
            return min(itConf->second, p->price);
        }
        return p->price;
    }

    double getBudgetUsed(const Lineup& l) const {
        double sum = 0.0;
        for (int i = 0; i < 5; ++i) {
            if (!l.starters[i].empty()) sum += getEffectivePlayerCost(l.starters[i], l);
        }
        for (int i = 0; i < 3; ++i) {
            if (!l.bench[i].empty()) sum += getEffectivePlayerCost(l.bench[i], l);
        }
        // خانة الروكي مجانية ($0.0M)
        return round(sum * 10.0) / 10.0;
    }

    int calculateFantasyGamePoints(int pts, int reb, int ast, int blk, int stl, int threePm = 0, double rating = 0.0) const {
        int total = 0;
        if (pts > 0) {
            int tens = pts / rules.ptsDivisor;
            int rem = pts % rules.ptsDivisor;
            total += tens + (rem > 0 ? rules.ptsRemainderBonus : 0);
        }
        if (reb > 0) {
            total += (reb < rules.rebPerUnit) ? rules.rebLowTierPts : (reb / rules.rebPerUnit) * rules.rebTierPts;
        }
        if (ast > 0) {
            total += (ast < rules.astPerUnit) ? rules.astLowTierPts : (ast / rules.astPerUnit) * rules.astTierPts;
        }
        total += blk * rules.blkPts + stl * rules.stlPts;
        if (threePm >= rules.threePmBonusThreshold) total += rules.threePmBonusPts;
        if (rating >= rules.ratingBonusThreshold) total += rules.ratingBonusPts;
        return total;
    }

    // حساب رقم الأسبوع الرسمي للـ NBA تلقائياً من تاريخ الجهاز (ينتقل تلقائياً 9->10->11->12...)
    void computeDynamicNbaWeek() {
        time_t nowUtc = time(nullptr);
        // بداية الأسبوع الأول: الاثنين 19 أكتوبر 2026
        tm startTm{};
        startTm.tm_year = 2026 - 1900;
        startTm.tm_mon = 9;
        startTm.tm_mday = 19;
        startTm.tm_isdst = -1;
        time_t week1Start = mktime(&startTm);
        if (week1Start == -1 || nowUtc < week1Start) return;

        long long diffSec = static_cast<long long>(difftime(nowUtc, week1Start));
        int weekNum = max(1, static_cast<int>(diffSec / (7LL * 86400LL)) + 1);
        long long secIntoWeek = diffSec % (7LL * 86400LL);
        currentWeek = weekNum;
        nextWeekNumber = weekNum + 1;
        // يقفل الأسبوع بعد مرور 23 ساعة من بدايته (فجر الثلاثاء بتوقيت السعودية)
        currentWeekLocked = (secIntoWeek >= 23LL * 3600LL);
        weekDateRange = "NBA Week " + to_string(currentWeek) + " (Auto Calendar)";
        nextWeekDateRange = "NBA Week " + to_string(nextWeekNumber) + " (Next Week)";
    }

    // حساب نقاط التشكيلة + نائب الكابتن التلقائي (2xV) + التبديل التلقائي من الدكة (Auto-Sub)
    ScoreBreakdown evaluateLineupScore(const Lineup& l) const {
        ScoreBreakdown res;
        bool isTripleCap = (l.activeChip == ChipType::TripleCaptain);
        bool isBenchBoost = (l.activeChip == ChipType::BenchBoost);
        bool isRookieActive = (l.activeChip == ChipType::RookieCard);

        const Player* capP = findPlayerConst(l.captainId);
        const Player* viceP = findPlayerConst(l.viceCaptainId);

        res.effectiveCaptainId = l.captainId;
        bool viceIsStarter = false;
        for (int i = 0; i < 5; ++i) {
            if (!l.viceCaptainId.empty() && l.starters[i] == l.viceCaptainId) {
                viceIsStarter = true;
                break;
            }
        }

        if ((!capP || capP->status == InjuryStatus::Injured || capP->pts == 0) &&
            viceP && viceP->status != InjuryStatus::Injured && viceP->pts > 0 && viceIsStarter) {
            res.effectiveCaptainId = viceP->id;
            res.viceActivated = true;
        }

        set<int> usedBenchIndices;
        for (int i = 0; i < 5; ++i) {
            const Player* p = findPlayerConst(l.starters[i]);
            if (!p) continue;
            bool didNotPlay = (p->status == InjuryStatus::Injured || p->pts == 0);

            if (didNotPlay && !isBenchBoost) {
                const Player* subP = nullptr;
                for (int b = 0; b < 3; ++b) {
                    if (usedBenchIndices.count(b)) continue;
                    const Player* bp = findPlayerConst(l.bench[b]);
                    if (bp && bp->status != InjuryStatus::Injured && bp->pts > 0) {
                        usedBenchIndices.insert(b);
                        subP = bp;
                        res.autoSubIds.push_back(bp->id);
                        break;
                    }
                }
                if (subP) res.total += subP->pts;
            } else {
                int mult = (res.effectiveCaptainId == p->id) ? (isTripleCap ? 3 : 2) : 1;
                res.total += p->pts * mult;
            }
        }

        if (isBenchBoost) {
            for (int b = 0; b < 3; ++b) {
                const Player* bp = findPlayerConst(l.bench[b]);
                if (bp) res.total += bp->pts;
            }
        }

        if (isRookieActive && !l.rookieSlot.empty()) {
            const Player* rk = findPlayerConst(l.rookieSlot);
            if (rk) res.total += rk->pts;
        }
        return res;
    }

    TransferImpact getTransferImpact(const Lineup& draft, const Lineup& confirmed) const {
        TransferImpact ti;
        if (!confirmed.initialSquadConfirmed || !confirmed.firstDeadlineLocked ||
            draft.activeChip == ChipType::FreeHit || draft.queuedNextChip == ChipType::FreeHit) {
            ti.isUnlimitedFree = true;
            return ti;
        }
        ti.isUnlimitedFree = false;
        set<string> oldSet, newSet;
        for (int i = 0; i < 5; ++i) {
            if (!confirmed.starters[i].empty()) oldSet.insert(confirmed.starters[i]);
            if (!draft.starters[i].empty()) newSet.insert(draft.starters[i]);
        }
        for (int i = 0; i < 3; ++i) {
            if (!confirmed.bench[i].empty()) oldSet.insert(confirmed.bench[i]);
            if (!draft.bench[i].empty()) newSet.insert(draft.bench[i]);
        }
        for (const auto& id : newSet) {
            if (!oldSet.count(id)) ti.boughtIds.push_back(id);
        }
        for (const auto& id : oldSet) {
            if (!newSet.count(id)) ti.soldIds.push_back(id);
        }
        ti.changes = static_cast<int>(ti.boughtIds.size());
        ti.extra = max(0, ti.changes - confirmed.freeTransfers);
        ti.penalty = ti.extra * rules.transferPenalty;
        return ti;
    }

    // استخراج الـ 3 مباريات القادمة لأي فريق من جدول المباريات المحمّل
    vector<UpcomingFixture> getTeamNext3Fixtures(const string& teamCode) const {
        vector<UpcomingFixture> out;
        string code = normalizeTeamCode(teamCode);
        for (const auto& m : matches) {
            if (toLowerStr(m.status) != "upcoming") continue;
            string h = normalizeTeamCode(m.home);
            string a = normalizeTeamCode(m.away);
            if (h == code || a == code) {
                out.push_back({m.dateLabel, m.timeKsa, (h == code ? a : h), (h == code)});
                if (out.size() >= 3) break;
            }
        }
        return out;
    }

    bool isNewsDuplicate(const string& title, const string& body) const {
        string n1 = normalizeName(title);
        string n2 = normalizeName(body);
        if (n2.empty()) return true;
        if (!n1.empty() && (n1 == n2 || n1.find(n2) != string::npos || n2.find(n1) != string::npos)) {
            return true;
        }
        return false;
    }

    // ------------------------------------------------------------------------
    // تهيئة قاعدة البيانات المحدثة بتاريخ 15-16 ديسمبر 2026 (بدون معتزلين!)
    // ------------------------------------------------------------------------
    void initPlayers() {
        players.clear();
        auto addP = [&](string id, string name, string team, string num, Position pos, double price,
                        int pts, double mpg, double ppg, double apg, double rpg, double def, double tpm,
                        InjuryStatus st, string injNote, string retDate, string repDate, bool isRook,
                        vector<RecentGame> rec = {}) {
            Player p;
            p.id = id; p.name = name; p.team = team; p.number = num; p.pos = pos;
            p.price = price; p.basePrice = price; p.pts = pts;
            p.mpg = mpg; p.ppg = ppg; p.apg = apg; p.rpg = rpg; p.def = def; p.threePm = tpm;
            p.status = st; p.injuryNote = injNote; p.returnDate = retDate; p.reportDate = repDate;
            p.isRookie2026 = isRook;
            p.recentGames = rec;
            players.push_back(p);
        };

        // Superstars (Dec 16, 2026 Active Rosters)
        addP("jokic", "Nikola Jokic", "DEN", "15", Position::C, 51.0, 14, 36.2, 29.4, 9.8, 12.6, 2.4, 1.8,
             InjuryStatus::Fit, "", "", "", false, {
                 {"Dec 14", "LAC", true, 32, 13, 10, 1, 2, 36.5, 14},
                 {"Dec 11", "SAC", false, 28, 12, 9, 1, 1, 35.0, 11},
                 {"Dec 08", "GSW", true, 34, 14, 11, 2, 1, 37.2, 15}
             });
        addP("wemby", "Victor Wembanyama", "SAS", "1", Position::C, 50.5, 18, 35.1, 27.2, 4.5, 12.1, 5.3, 2.3,
             InjuryStatus::Fit, "", "", "", false, {
                 {"Dec 12", "BOS", false, 29, 14, 4, 5, 2, 37.0, 14},
                 {"Dec 09", "MEM", true, 35, 14, 5, 4, 2, 35.4, 16},
                 {"Dec 06", "DAL", true, 26, 11, 4, 6, 1, 33.8, 13}
             });
        addP("luka", "Luka Doncic", "LAL", "77", Position::PG, 50.0, 13, 37.2, 31.1, 8.6, 8.8, 2.1, 3.8,
             InjuryStatus::Doubtful, "Mild Calf Strain (GTD)", "Game-time decision", "Dec 15, 2026", false, {
                 {"Dec 13", "PHX", true, 33, 9, 10, 0, 2, 38.0, 11},
                 {"Dec 10", "UTA", true, 31, 8, 8, 1, 2, 36.5, 10}
             });
        addP("giannis", "Giannis Antetokounmpo", "MIA", "7", Position::PF, 48.0, 16, 33.4, 28.9, 6.4, 12.4, 2.5, 0.6,
             InjuryStatus::Fit, "", "", "", false, {
                 {"Dec 15", "CHI", false, 28, 13, 10, 2, 1, 34.8, 16},
                 {"Dec 12", "ORL", true, 31, 12, 6, 2, 1, 33.1, 12},
                 {"Dec 09", "NYK", false, 27, 11, 5, 1, 2, 32.5, 11}
             });
        addP("sga", "Shai Gilgeous-Alexander", "OKC", "2", Position::SG, 47.5, 13, 35.0, 31.2, 6.0, 5.3, 2.9, 2.1,
             InjuryStatus::Fit, "", "", "", false, {
                 {"Dec 14", "HOU", true, 34, 6, 7, 1, 3, 35.2, 12},
                 {"Dec 11", "PHX", true, 32, 5, 6, 1, 2, 34.4, 10}
             });

        // All-Stars (2026 Trades Reflected: Trae & AD -> WAS, LeBron & Jaylen -> PHI, Harden -> CLE, Garland -> LAC, Dame/Ja/Jrue -> POR, Herro -> MIL, Bane -> ORL, LaMelo -> MIN, KD -> HOU, JJJ -> UTA)
        addP("ad", "Anthony Davis", "WAS", "23", Position::C, 27.5, 12, 34.4, 24.5, 2.8, 10.8, 3.4, 0.6, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "BOS", false, 25, 11, 3, 3, 1, 34.0, 12}
        });
        addP("tatum", "Jayson Tatum", "BOS", "0", Position::SF, 25.0, 15, 36.4, 27.4, 5.6, 8.3, 1.8, 3.3, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "WAS", true, 31, 9, 6, 1, 2, 35.0, 12},
            {"Dec 12", "SAS", true, 30, 10, 5, 1, 1, 38.2, 11}
        });
        addP("embiid", "Joel Embiid", "PHI", "21", Position::C, 24.5, 10, 32.1, 26.2, 4.1, 9.6, 2.1, 1.3, InjuryStatus::Doubtful, "Left Knee Management", "Game-time decision", "Dec 15, 2026", false);
        addP("sabonis", "Domantas Sabonis", "SAC", "11", Position::C, 24.0, 11, 36.0, 20.4, 6.4, 13.5, 1.2, 0.8, InjuryStatus::Fit, "", "", "", false);
        addP("edwards", "Anthony Edwards", "MIN", "5", Position::SG, 23.5, 0, 36.0, 26.4, 5.0, 5.7, 1.9, 3.6, InjuryStatus::Injured, "Right Knee Rehab", "Dec 31, 2026", "Dec 14, 2026", false);
        addP("kat", "Karl-Anthony Towns", "NYK", "32", Position::C, 22.0, 11, 34.5, 24.8, 3.2, 13.1, 1.5, 2.2, InjuryStatus::Fit, "", "", "", false);
        addP("curry", "Stephen Curry", "GSW", "30", Position::PG, 21.5, 14, 32.9, 25.1, 5.9, 4.5, 1.4, 4.7, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "MEM", false, 40, 5, 7, 0, 2, 34.6, 14}
        });
        addP("kd", "Kevin Durant", "HOU", "35", Position::PF, 21.5, 11, 34.5, 24.2, 4.1, 6.8, 1.8, 2.2, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "NYK", true, 27, 9, 4, 2, 1, 35.5, 11}
        });
        addP("trae", "Trae Young", "WAS", "3", Position::PG, 21.0, 10, 32.6, 18.4, 8.9, 2.8, 1.1, 2.8, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "BOS", false, 17, 3, 10, 0, 1, 33.1, 10}
        });
        addP("lebron", "LeBron James", "PHI", "23", Position::SF, 20.5, 9, 32.8, 21.4, 7.8, 6.9, 1.3, 2.0, InjuryStatus::Fit, "", "", "", false);
        addP("ja_morant", "Ja Morant", "POR", "1", Position::PG, 20.0, 9, 32.4, 22.8, 7.8, 4.3, 1.3, 1.5, InjuryStatus::Fit, "", "", "", false);
        addP("brunson", "Jalen Brunson", "NYK", "11", Position::PG, 19.5, 10, 35.4, 26.2, 7.4, 3.2, 0.9, 2.5, InjuryStatus::Fit, "", "", "", false);
        addP("booker", "Devin Booker", "PHX", "1", Position::SG, 19.5, 9, 36.8, 25.5, 6.8, 4.1, 1.2, 2.6, InjuryStatus::Fit, "", "", "", false);
        addP("haliburton", "Tyrese Haliburton", "IND", "0", Position::PG, 19.0, 10, 34.1, 19.6, 9.8, 3.9, 1.6, 2.9, InjuryStatus::Fit, "", "", "", false);
        addP("sengun", "Alperen Sengun", "HOU", "28", Position::C, 19.0, 10, 32.1, 19.4, 5.2, 10.6, 2.1, 0.4, InjuryStatus::Fit, "", "", "", false);
        addP("avdija", "Deni Avdija", "POR", "8", Position::SF, 18.5, 12, 32.6, 24.0, 6.2, 7.3, 1.6, 2.3, InjuryStatus::Fit, "", "", "", false);
        addP("mitchell", "Donovan Mitchell", "CLE", "45", Position::SG, 18.5, 9, 34.2, 24.7, 4.9, 4.7, 1.8, 3.3, InjuryStatus::Fit, "", "", "", false);
        addP("kyrie", "Kyrie Irving", "DAL", "11", Position::PG, 18.5, 8, 35.1, 24.1, 5.1, 4.5, 1.4, 3.1, InjuryStatus::Doubtful, "Left Thumb Fracture (No Surgery)", "Day-to-Day", "Dec 14, 2026", false);
        addP("cade", "Cade Cunningham", "DET", "2", Position::PG, 18.5, 0, 35.6, 23.4, 8.9, 6.5, 1.5, 2.2, InjuryStatus::Injured, "Hip Injury (2 Weeks)", "Dec 27, 2026", "Dec 13, 2026", false);
        addP("jjj", "Jaren Jackson Jr.", "UTA", "13", Position::PF, 18.0, 7, 27.5, 18.2, 2.0, 5.3, 2.1, 1.8, InjuryStatus::Fit, "", "", "", false, {
            {"Dec 15", "MIN", true, 13, 4, 1, 2, 1, 16.0, 7}
        });
        addP("jalen_williams", "Jalen Williams", "OKC", "8", Position::SF, 18.0, 0, 32.4, 21.4, 4.9, 5.4, 2.2, 1.9, InjuryStatus::Injured, "Left Ankle Surgery Rehab", "Re-eval Jan 2027", "Dec 12, 2026", false);
        addP("franz", "Franz Wagner", "ORL", "22", Position::SF, 18.0, 10, 33.8, 23.9, 5.4, 5.8, 1.9, 1.9, InjuryStatus::Fit, "", "", "", false);
        addP("banchero", "Paolo Banchero", "ORL", "5", Position::PF, 18.0, 0, 35.0, 25.1, 5.4, 8.1, 1.4, 1.9, InjuryStatus::Injured, "Ankle Sprain (On-court work)", "Dec 20, 2026", "Dec 14, 2026", false);
        addP("lamelo", "LaMelo Ball", "MIN", "1", Position::PG, 18.0, 8, 31.4, 17.3, 5.7, 4.4, 1.4, 3.1, InjuryStatus::Doubtful, "Ankle Sprain (Cleared for practice)", "Game-time decision", "Dec 15, 2026", false);
        addP("harden", "James Harden", "CLE", "1", Position::PG, 17.5, 10, 34.4, 20.8, 7.4, 5.1, 1.5, 2.9, InjuryStatus::Fit, "", "", "", false);
        addP("maxey", "Tyrese Maxey", "PHI", "0", Position::PG, 17.5, 9, 37.2, 25.9, 6.1, 3.6, 1.7, 3.2, InjuryStatus::Fit, "", "", "", false);
        addP("scottie", "Scottie Barnes", "TOR", "4", Position::SF, 17.5, 9, 34.5, 20.4, 6.5, 8.1, 2.4, 1.5, InjuryStatus::Fit, "", "", "", false);
        addP("dame", "Damian Lillard", "POR", "0", Position::PG, 17.5, 9, 29.9, 21.0, 6.3, 3.2, 1.0, 3.1, InjuryStatus::Doubtful, "Calf Soreness", "Game-time decision", "Dec 15, 2026", false);
        addP("garland", "Darius Garland", "LAC", "10", Position::PG, 17.0, 11, 33.4, 20.4, 7.1, 2.3, 1.2, 2.8, InjuryStatus::Fit, "", "", "", false);
        addP("jaylen", "Jaylen Brown", "PHI", "7", Position::SG, 17.0, 8, 34.8, 23.2, 4.5, 6.1, 1.5, 2.1, InjuryStatus::Fit, "", "", "", false);
        addP("fox", "De'Aaron Fox", "SAS", "4", Position::PG, 17.0, 8, 32.2, 18.8, 6.4, 4.3, 1.6, 1.8, InjuryStatus::Doubtful, "Right Hamstring Strain", "Game-time decision", "Dec 14, 2026", false);
        addP("flagg", "Cooper Flagg", "DAL", "32", Position::SF, 16.5, 9, 33.8, 19.4, 3.8, 6.7, 2.0, 1.6, InjuryStatus::Fit, "", "", "", false);
        addP("mobley", "Evan Mobley", "CLE", "4", Position::PF, 16.5, 9, 31.4, 18.6, 3.1, 9.4, 2.7, 1.0, InjuryStatus::Fit, "", "", "", false);
        addP("siakam", "Pascal Siakam", "IND", "43", Position::PF, 16.0, 8, 33.5, 20.6, 3.8, 7.3, 1.4, 1.6, InjuryStatus::Fit, "", "", "", false);
        addP("chet", "Chet Holmgren", "OKC", "7", Position::C, 15.5, 9, 31.2, 17.8, 2.4, 8.6, 3.3, 1.6, InjuryStatus::Fit, "", "", "", false);
        addP("markkanen", "Lauri Markkanen", "UTA", "23", Position::PF, 15.0, 8, 32.8, 21.8, 2.0, 7.1, 1.1, 3.0, InjuryStatus::Fit, "", "", "", false);
        addP("jalen_johnson", "Jalen Johnson", "ATL", "1", Position::PF, 14.5, 9, 35.7, 18.9, 5.4, 9.2, 2.1, 1.4, InjuryStatus::Fit, "", "", "", false);
        addP("herro", "Tyler Herro", "MIL", "11", Position::SG, 14.5, 8, 34.2, 20.3, 4.2, 4.2, 1.1, 2.7, InjuryStatus::Fit, "", "", "", false);
        addP("bane", "Desmond Bane", "ORL", "3", Position::SG, 14.0, 8, 34.5, 18.8, 3.0, 3.7, 1.4, 2.9, InjuryStatus::Fit, "", "", "", false);
        addP("bam", "Bam Adebayo", "MIA", "13", Position::C, 14.0, 8, 34.0, 17.2, 4.3, 10.1, 2.1, 0.7, InjuryStatus::Fit, "", "", "", false);
        addP("murray", "Jamal Murray", "DEN", "27", Position::PG, 14.0, 8, 34.4, 20.4, 6.2, 4.0, 1.3, 2.4, InjuryStatus::Fit, "", "", "", false);
        addP("jarrett_allen", "Jarrett Allen", "CLE", "31", Position::C, 13.5, 8, 30.5, 14.8, 2.1, 10.8, 2.1, 0.0, InjuryStatus::Fit, "", "", "", false);
        addP("dwhite", "Derrick White", "BOS", "9", Position::SG, 11.5, 8, 33.5, 17.2, 4.8, 4.5, 2.2, 3.4, InjuryStatus::Fit, "", "", "", false);
        addP("giddey", "Josh Giddey", "CHI", "3", Position::PG, 11.5, 8, 29.4, 14.4, 7.4, 7.1, 1.4, 1.4, InjuryStatus::Fit, "", "", "", false);
        addP("amen", "Amen Thompson", "HOU", "1", Position::SF, 11.0, 8, 31.8, 14.5, 3.9, 8.2, 2.8, 0.5, InjuryStatus::Fit, "", "", "", false);
        addP("reaves", "Austin Reaves", "LAL", "15", Position::SG, 10.5, 8, 34.7, 18.6, 5.4, 4.3, 1.3, 2.5, InjuryStatus::Fit, "", "", "", false);
        addP("jrue", "Jrue Holiday", "POR", "5", Position::PG, 9.0, 6, 30.8, 13.1, 5.1, 4.4, 1.8, 2.0, InjuryStatus::Doubtful, "Shoulder Soreness", "Dec 16, 2026", "Dec 15, 2026", false);
        addP("castle", "Stephon Castle", "SAS", "5", Position::PG, 8.5, 7, 28.4, 14.5, 4.7, 4.1, 1.8, 1.4, InjuryStatus::Fit, "", "", "", false);

        // Value & Budget Picks (Active 2026 players only - NO retired CP3 / Westbrook)
        addP("naz_reid", "Naz Reid", "MIN", "11", Position::C, 7.5, 7, 28.2, 14.8, 1.9, 6.1, 1.6, 2.4, InjuryStatus::Fit, "", "", "", false);
        addP("josh_hart", "Josh Hart", "NYK", "3", Position::SF, 7.5, 7, 37.1, 13.8, 5.6, 8.9, 1.7, 1.3, InjuryStatus::Fit, "", "", "", false);
        addP("camara", "Toumani Camara", "POR", "33", Position::PF, 7.0, 7, 31.2, 12.8, 1.6, 4.3, 1.7, 2.6, InjuryStatus::Fit, "", "", "", false);
        addP("wiggins", "Andrew Wiggins", "MIA", "22", Position::SF, 6.5, 6, 27.1, 15.1, 2.2, 4.8, 1.5, 2.0, InjuryStatus::Fit, "", "", "", false);
        addP("scoot", "Scoot Henderson", "POR", "00", Position::PG, 6.5, 6, 27.4, 13.9, 5.8, 3.3, 1.2, 1.5, InjuryStatus::Fit, "", "", "", false);
        addP("portis", "Bobby Portis", "MIA", "95", Position::PF, 6.0, 6, 25.4, 13.2, 1.8, 7.6, 1.1, 1.4, InjuryStatus::Fit, "", "", "", false);
        addP("klay", "Klay Thompson", "MIA", "11", Position::SG, 5.5, 5, 24.8, 12.6, 1.9, 3.1, 0.9, 3.0, InjuryStatus::Fit, "", "", "", false);
        addP("braun", "Christian Braun", "DEN", "0", Position::SG, 5.5, 6, 32.4, 14.8, 2.2, 5.2, 1.7, 1.3, InjuryStatus::Fit, "", "", "", false);
        addP("dyson", "Dyson Daniels", "ATL", "5", Position::SG, 5.0, 7, 33.6, 13.4, 3.6, 5.1, 3.7, 1.1, InjuryStatus::Fit, "", "", "", false);
        addP("caruso", "Alex Caruso", "OKC", "9", Position::SG, 5.0, 5, 23.8, 9.4, 2.9, 3.4, 2.4, 1.5, InjuryStatus::Fit, "", "", "", false);
        addP("gafford", "Daniel Gafford", "DAL", "21", Position::C, 5.0, 6, 22.9, 12.1, 1.5, 6.8, 2.3, 0.0, InjuryStatus::Fit, "", "", "", false);
        addP("pritchard", "Payton Pritchard", "BOS", "11", Position::PG, 4.0, 6, 27.8, 14.4, 3.6, 3.5, 1.0, 3.3, InjuryStatus::Fit, "", "", "", false);
        addP("drummond", "Andre Drummond", "NYK", "0", Position::C, 3.0, 4, 14.5, 4.8, 0.9, 7.4, 1.2, 0.0, InjuryStatus::Fit, "", "", "", false);
        addP("mcbride", "Miles McBride", "NYK", "2", Position::PG, 2.0, 4, 23.1, 8.8, 2.5, 2.3, 1.1, 1.8, InjuryStatus::Fit, "", "", "", false);

        // 2026-27 Top 10 Rookies (FREE $0.0M in Rookie Slot)
        addP("dybantsa", "AJ Dybantsa", "WAS", "4", Position::SF, 11.5, 8, 34.4, 17.2, 3.4, 7.2, 1.6, 1.5, InjuryStatus::Fit, "", "", "", true);
        addP("peterson", "Darryn Peterson", "UTA", "22", Position::SG, 11.0, 7, 31.1, 16.8, 3.9, 4.2, 1.5, 2.1, InjuryStatus::Fit, "", "", "", true);
        addP("boozer", "Cameron Boozer", "MEM", "12", Position::PF, 11.0, 0, 30.9, 16.6, 5.3, 9.2, 1.7, 1.1, InjuryStatus::Injured, "Ankle Injury", "Dec 21, 2026", "Dec 13, 2026", true);
        addP("wilson", "Caleb Wilson", "CHI", "8", Position::PF, 10.0, 0, 30.8, 18.9, 1.9, 6.2, 1.8, 1.2, InjuryStatus::Injured, "Hand Injury", "Dec 21, 2026", "Dec 13, 2026", true);
        addP("acuff", "Darius Acuff Jr.", "SAC", "0", Position::PG, 10.5, 9, 36.7, 24.9, 6.9, 3.5, 1.4, 2.4, InjuryStatus::Fit, "", "", "", true);
        addP("flemings", "Kingston Flemings", "ATL", "6", Position::PG, 7.0, 6, 24.1, 8.4, 4.9, 2.9, 1.3, 1.0, InjuryStatus::Fit, "", "", "", true);
        addP("wagler", "Keaton Wagler", "LAC", "1", Position::PG, 8.5, 5, 21.1, 11.2, 2.6, 3.2, 1.1, 1.6, InjuryStatus::Fit, "", "", "", true);
        addP("mikel_brown", "Mikel Brown Jr.", "BKN", "1", Position::PG, 8.5, 8, 25.4, 13.5, 4.1, 2.1, 1.2, 2.0, InjuryStatus::Fit, "", "", "", true);
        addP("burries", "Brayden Burries", "MIL", "11", Position::SG, 8.0, 7, 23.5, 12.0, 2.7, 5.6, 1.4, 1.5, InjuryStatus::Fit, "", "", "", true);
        addP("morez", "Morez Johnson Jr.", "DAL", "14", Position::PF, 6.5, 4, 18.2, 6.5, 1.5, 5.0, 1.6, 0.3, InjuryStatus::Fit, "", "", "", true);
    }

    void initMatches() {
        matches = {
            {"m01", "Week 9", "Dec 15, 2026", "Final", "BOS", "WAS", "Finished", "134 - 103", "AD 25pt | Trae 17pt | Dybantsa 15pt"},
            {"m02", "Week 9", "Dec 15, 2026", "Final", "CHI", "MIA", "Finished", "120 - 125", "Giannis Triple-Double (28/13/10) for MIA!"},
            {"m03", "Week 9", "Dec 15, 2026", "Final", "MEM", "GSW", "Finished", "135 - 129", "Curry drops 40 PTS"},
            {"m04", "Week 9", "Dec 15, 2026", "Final", "UTA", "MIN", "Finished", "115 - 119", "JJJ returns (13 PTS in 16m)"},
            {"m05", "Week 9", "Dec 16, 2026", "04:00 AM KSA", "CLE", "SAS", "Upcoming", "vs", "Wemby @ Harden & Mitchell"},
            {"m06", "Week 9", "Dec 16, 2026", "07:00 AM KSA", "POR", "DEN", "Upcoming", "vs", "Jokic @ Dame, Ja & Avdija"},
            {"m07", "Week 9", "Dec 17, 2026", "03:00 AM KSA", "BOS", "WAS", "Upcoming", "vs", "Tatum vs AD & Trae Young"},
            {"m08", "Week 9", "Dec 17, 2026", "04:00 AM KSA", "MEM", "MIA", "Upcoming", "vs", "Giannis & Bam @ Grizzlies"},
            {"m09", "Week 9", "Dec 18, 2026", "05:00 AM KSA", "DEN", "OKC", "Upcoming", "vs", "Jokic vs SGA & Chet"},
            {"m10", "Week 9", "Dec 19, 2026", "06:00 AM KSA", "SAS", "LAL", "Upcoming", "vs", "Wemby @ Luka & Reaves"}
        };
    }

    void initNewsAndRivals() {
        newsFeed = {
            {"Dec 16, 2026", "WEEK 9 LOCK", "Official NBA Week 9 (Dec 14 - Dec 20) is Active & Locked",
             "Captain changes & Triple Captain activations are now queued for Week 10 to preserve full fairness."},
            {"Dec 15, 2026", "COMEBACK", "Jaren Jackson Jr. Returns to Action for Utah Jazz",
             "JJJ posted 13 PTS, 4 REB and 2 BLK in 16 minutes against Minnesota and is officially FIT."},
            {"Dec 15, 2026", "HIGHLIGHTS", "Giannis Triple-Double for Miami & Curry Explodes for 40 PTS",
             "Giannis led MIA past CHI (125-120) with 28/13/10 while Stephen Curry poured in 40 points."}
        };

        rivals.clear();
        auto addRival = [&](string id, string mgr, string team, int rp, int tp,
                            vector<string> st, vector<string> bn, string rk, string cap, string vc, ChipType chip) {
            RivalManager r;
            r.id = id; r.managerName = mgr; r.teamName = team; r.roundPoints = rp; r.totalPoints = tp;
            for (int i = 0; i < 5 && i < (int)st.size(); ++i) r.lineup.starters[i] = st[i];
            for (int i = 0; i < 3 && i < (int)bn.size(); ++i) r.lineup.bench[i] = bn[i];
            r.lineup.rookieSlot = rk; r.lineup.captainId = cap; r.lineup.viceCaptainId = vc; r.lineup.activeChip = chip;
            rivals.push_back(r);
        };
        addRival("r1", "Abu Fahad", "3PT Kings", 64, 422, {"curry", "dwhite", "tatum", "jalen_johnson", "wemby"}, {"pritchard", "dyson", "gafford"}, "dybantsa", "wemby", "tatum", ChipType::None);
        addRival("r2", "Azooz", "Paint Monsters", 60, 410, {"brunson", "bane", "avdija", "kd", "jokic"}, {"mcbride", "wiggins", "naz_reid"}, "acuff", "jokic", "avdija", ChipType::RookieCard);
        addRival("r3", "Sultan", "City Thunders", 55, 394, {"haliburton", "sga", "josh_hart", "camara", "ad"}, {"scoot", "caruso", "drummond"}, "peterson", "sga", "ad", ChipType::None);
        addRival("r4", "Rakan", "Miami Fire", 53, 382, {"trae", "herro", "wiggins", "giannis", "bam"}, {"klay", "braun", "dyson"}, "mikel_brown", "giannis", "trae", ChipType::None);
    }

    // ------------------------------------------------------------------------
    // 5. المزامنة الحية من sync_nba_apis.py v3.0 (استيراد كل لاعبي الـ NBA الـ 500+)
    // ------------------------------------------------------------------------
    bool loadLiveSyncFile(bool verbose = true) {
        ifstream in(LIVE_DATA_FILE);
        if (!in.is_open()) {
            if (verbose) cout << "  [i] " << LIVE_DATA_FILE << " not found yet. Run option [18] or 'python sync_nba_apis.py'.\n";
            return false;
        }

        string line;
        bool injuriesSyncOk = false;
        int avgsUpdated = 0, statsUpdated = 0, injUpdated = 0, addedPlayers = 0;
        vector<Match> syncedMatches;
        vector<NewsItem> syncedNews;
        set<string> injuredNormNames;

        while (getline(in, line)) {
            if (line.empty()) continue;
            auto parts = splitPipeLine(line);
            if (parts.empty()) continue;
            const string& tag = parts[0];

            if (tag == "META" && parts.size() >= 3) {
                lastSyncTimestamp = parts[1];
                lastSyncSources = parts[2];
                if (parts.size() >= 4) injuriesSyncOk = (parts[3] == "1");
            }
            else if (tag == "NBA_WEEK" && parts.size() >= 6) {
                currentWeek = safeStoi(parts[1], currentWeek);
                currentWeekLocked = (parts[2] == "1");
                weekDateRange = parts[3];
                nextWeekNumber = safeStoi(parts[4], currentWeek + 1);
                nextWeekDateRange = parts[5];
            }
            else if (tag == "DEADLINE" && parts.size() >= 6) {
                deadlineLockLabel = parts[3];
            }
            else if (tag == "SEASON_AVG" && parts.size() >= 9) {
                string pName = parts[1];
                string pTeam = normalizeTeamCode(parts[2]);
                double mpg = safeStod(parts[3]);
                double ppg = safeStod(parts[4]);
                double apg = safeStod(parts[5]);
                double rpg = safeStod(parts[6]);
                double def = safeStod(parts[7]);
                double tpm = safeStod(parts[8]);
                Position pPos = (parts.size() >= 10) ? stringToPos(parts[9]) : Position::SF;
                string jersey = (parts.size() >= 11 && !parts[10].empty()) ? parts[10] : "0";
                double estPrice = (parts.size() >= 12) ? safeStod(parts[11], 3.0) : 3.0;

                Player* p = findPlayerByApiName(pName);
                if (p) {
                    if (!pTeam.empty() && pTeam != "NBA") p->team = pTeam;
                    if (mpg > 0) p->mpg = mpg;
                    if (ppg > 0) p->ppg = ppg;
                    p->apg = apg; p->rpg = rpg; p->def = def; p->threePm = tpm;
                    if (jersey != "0") p->number = jersey;
                    avgsUpdated++;
                } else if (!pName.empty() && !pTeam.empty() && pTeam != "NBA") {
                    // استيراد كل لاعبي الـ NBA النشطين الـ 500+ تلقائياً!
                    Player np;
                    np.id = "nba_" + normalizeName(pName);
                    np.name = pName;
                    np.team = pTeam;
                    np.number = jersey;
                    np.pos = pPos;
                    np.price = max(2.0, min(51.0, estPrice));
                    np.basePrice = np.price;
                    np.pts = 0;
                    np.mpg = mpg; np.ppg = ppg; np.apg = apg; np.rpg = rpg; np.def = def; np.threePm = tpm;
                    np.status = InjuryStatus::Fit;
                    np.isRookie2026 = false;
                    players.push_back(np);
                    addedPlayers++;
                    avgsUpdated++;
                }
            }
            else if (tag == "PLAYER_STAT" && parts.size() >= 9) {
                Player* p = findPlayerByApiName(parts[1]);
                if (p) {
                    int pts = safeStoi(parts[3]);
                    int reb = safeStoi(parts[4]);
                    int ast = safeStoi(parts[5]);
                    int blk = safeStoi(parts[6]);
                    int stl = safeStoi(parts[7]);
                    double mins = safeStod(parts[8]);
                    int threePm = (parts.size() >= 11) ? safeStoi(parts[10], 0) : 0;
                    double rating = (parts.size() >= 12) ? safeStod(parts[11], 0.0) : 0.0;
                    int gameFpts = calculateFantasyGamePoints(pts, reb, ast, blk, stl, threePm, rating);
                    int weekFpts = (parts.size() >= 10) ? safeStoi(parts[9], gameFpts) : gameFpts;
                    p->pts = weekFpts;
                    // إضافة آخر مباراة مسجلة لسجل اللاعب إن لم تكن مكررة
                    if (mins > 0 && (p->recentGames.empty() || p->recentGames[0].pts != pts || p->recentGames[0].reb != reb)) {
                        RecentGame rg{"Latest", "NBA", true, pts, reb, ast, blk, stl, mins, gameFpts, threePm, rating};
                        p->recentGames.insert(p->recentGames.begin(), rg);
                        if (p->recentGames.size() > 3) p->recentGames.resize(3);
                    }
                    statsUpdated++;
                }
            }
            else if (tag == "INJURY" && parts.size() >= 6) {
                string normN = normalizeName(parts[1]);
                injuredNormNames.insert(normN);
                Player* p = findPlayerByApiName(parts[1]);
                if (p) {
                    p->status = (parts[3] == "Injured") ? InjuryStatus::Injured : InjuryStatus::Doubtful;
                    p->injuryNote = parts[4];
                    p->returnDate = parts[5].empty() ? "TBD (Under Evaluation)" : parts[5];
                    p->reportDate = (parts.size() >= 7 && !parts[6].empty()) ? parts[6] : "Recent";
                    injUpdated++;
                }
            }
            else if (tag == "MATCH" && parts.size() >= 10) {
                Match m;
                m.id = parts[1]; m.round = parts[2]; m.dateLabel = parts[3]; m.timeKsa = parts[4];
                m.home = normalizeTeamCode(parts[5]); m.away = normalizeTeamCode(parts[6]);
                m.status = parts[7]; m.score = parts[8]; m.notes = parts[9];
                syncedMatches.push_back(m);
            }
            else if (tag == "NEWS" && parts.size() >= 5) {
                string title = parts[3];
                string body = parts[4];
                if (isNewsDuplicate(title, body)) {
                    body = "Breaking ESPN NBA league coverage and team updates.";
                }
                syncedNews.push_back({parts[1], parts[2], title, body});
            }
        }

        // الشفاء التلقائي للمصابين الذين اختفوا من تقرير ESPN الرسمي
        int recovered = 0;
        if (injuriesSyncOk) {
            for (auto& p : players) {
                if (p.status != InjuryStatus::Fit && !injuredNormNames.count(normalizeName(p.name))) {
                    p.status = InjuryStatus::Fit;
                    p.injuryNote = "";
                    p.returnDate = "";
                    p.reportDate = "";
                    recovered++;
                }
            }
        }
        injuriesRecoveredCount = recovered;
        seasonAvgsUpdatedCount = avgsUpdated;
        importedExtraPlayers = addedPlayers;

        if (!syncedMatches.empty()) matches = syncedMatches;
        if (!syncedNews.empty()) newsFeed = syncedNews;

        if (verbose) {
            printLine('-');
            cout << "  [OK] Live NBA Sync Applied Successfully!\n";
            cout << "       NBA Week       : Week " << currentWeek << " (" << weekDateRange << ") -> "
                 << (currentWeekLocked ? "LOCKED" : "OPEN") << "\n";
            cout << "       Total Roster   : " << players.size() << " active NBA players (+" << addedPlayers << " imported)\n";
            cout << "       Season Avgs    : " << avgsUpdated << " players | Live Stats: " << statsUpdated << "\n";
            cout << "       Injuries       : " << injUpdated << " updated | Auto-Recovered: " << recovered << "\n";
            printLine('-');
        }
        return true;
    }

    void runExternalPythonSync() {
        printLine('=');
        cout << "  SYNCING ALL 500+ NBA PLAYERS, WEEK LOCK, LAST 3 GAMES & NEWS...\n";
        printLine('=');
        int rc = system("python sync_nba_apis.py");
        if (rc != 0) rc = system("py sync_nba_apis.py");
        if (rc != 0) rc = system("python3 sync_nba_apis.py");
        if (rc == 0) {
            loadLiveSyncFile(true);
        } else {
            cout << "  [!] Could not run sync_nba_apis.py automatically. Trying existing file...\n";
            loadLiveSyncFile(true);
        }
        pauseConsole();
    }

    // ------------------------------------------------------------------------
    // 6. محرك الأسعار الديناميكية التلقائي (عند نهاية الأسبوع - محمي ضد التدبيل)
    // ------------------------------------------------------------------------
    void runDynamicPriceEngine() {
        int risers = 0, fallers = 0;
        for (auto& p : players) {
            int expectedPts = static_cast<int>(round(5.0 + (p.price / 5.5)));
            int delta = p.pts - expectedPts;
            double perfShift = 0.0;

            if (!(p.status == InjuryStatus::Injured && p.pts == 0)) {
                if (delta >= 4) perfShift = 0.5;
                else if (delta <= -4) perfShift = -0.5;
            }
            int netTr = p.transfersIn - p.transfersOut;
            double mktShift = (netTr >= 4) ? 0.5 : (netTr <= -4 ? -0.5 : 0.0);

            double totalShift = max(-0.5, min(0.5, perfShift + mktShift));
            double minP = max(1.5, p.basePrice - 3.0);
            double maxP = min(55.0, p.basePrice + 3.0);
            double newPrice = max(minP, min(maxP, round((p.price + totalShift) * 2.0) / 2.0));
            p.lastPriceChange = round((newPrice - p.price) * 10.0) / 10.0;
            p.price = newPrice;
            p.transfersIn = 0;
            p.transfersOut = 0;
            if (p.lastPriceChange > 0) risers++;
            else if (p.lastPriceChange < 0) fallers++;
        }
        cout << "  [PRICE ENGINE] Updated market prices: +" << risers << " risers, -" << fallers << " fallers.\n";
    }

    // ------------------------------------------------------------------------
    // 7. الحفظ والتحميل المرتبط بالإيميل (Per-Email Save & Load)
    // ------------------------------------------------------------------------
    void saveAccountToFile() const {
        if (managerEmail.empty()) return;
        ofstream out(getEmailSaveFilePath());
        if (!out.is_open()) return;

        out << "PROFILE|" << managerEmail << "|" << managerName << "|" << teamName << "|" << leagueCode << "\n";
        out << "WEEK|" << currentWeek << "|" << (currentWeekLocked ? 1 : 0) << "\n";
        out << "LINEUP|"
            << confirmedLineup.starters[0] << "|" << confirmedLineup.starters[1] << "|"
            << confirmedLineup.starters[2] << "|" << confirmedLineup.starters[3] << "|"
            << confirmedLineup.starters[4] << "|"
            << confirmedLineup.bench[0] << "|" << confirmedLineup.bench[1] << "|" << confirmedLineup.bench[2] << "|"
            << confirmedLineup.rookieSlot << "|" << confirmedLineup.captainId << "|" << confirmedLineup.viceCaptainId << "\n";
        out << "META_L|" << confirmedLineup.freeTransfers << "|"
            << (confirmedLineup.initialSquadConfirmed ? 1 : 0) << "|"
            << (confirmedLineup.firstDeadlineLocked ? 1 : 0) << "|"
            << chipCode(confirmedLineup.activeChip) << "|"
            << chipCode(confirmedLineup.queuedNextChip) << "|"
            << confirmedLineup.roundPoints << "|" << confirmedLineup.totalPoints << "\n";
        out << "COOLDOWNS|"
            << confirmedLineup.chipCooldowns.at("tc") << "|"
            << confirmedLineup.chipCooldowns.at("bb") << "|"
            << confirmedLineup.chipCooldowns.at("rk") << "|"
            << confirmedLineup.chipCooldowns.at("fh") << "\n";
        out << "SNAPSHOT|" << (confirmedLineup.lockedSnapshot.valid ? 1 : 0) << "|"
            << confirmedLineup.lockedSnapshot.weekNumber << "|"
            << confirmedLineup.lockedSnapshot.starters[0] << "|" << confirmedLineup.lockedSnapshot.starters[1] << "|"
            << confirmedLineup.lockedSnapshot.starters[2] << "|" << confirmedLineup.lockedSnapshot.starters[3] << "|"
            << confirmedLineup.lockedSnapshot.starters[4] << "|"
            << confirmedLineup.lockedSnapshot.bench[0] << "|" << confirmedLineup.lockedSnapshot.bench[1] << "|"
            << confirmedLineup.lockedSnapshot.bench[2] << "|"
            << confirmedLineup.lockedSnapshot.rookieSlot << "|"
            << confirmedLineup.lockedSnapshot.captainId << "|"
            << confirmedLineup.lockedSnapshot.viceCaptainId << "|"
            << chipCode(confirmedLineup.lockedSnapshot.activeChip) << "\n";
        for (const auto& kv : confirmedLineup.purchasePrices) {
            out << "PPRICE|" << kv.first << "|" << kv.second << "\n";
        }
        for (const auto& rk : confirmedLineup.usedRookiesHistory) {
            out << "USED_ROOKIE|" << rk << "\n";
        }
    }

    bool loadAccountFromFile() {
        ifstream in(getEmailSaveFilePath());
        if (!in.is_open()) return false;

        confirmedLineup = Lineup();
        string line;
        while (getline(in, line)) {
            auto parts = splitPipeLine(line);
            if (parts.empty()) continue;
            if (parts[0] == "PROFILE" && parts.size() >= 5) {
                managerName = parts[2]; teamName = parts[3]; leagueCode = parts[4];
            } else if (parts[0] == "LINEUP" && parts.size() >= 12) {
                for (int i = 0; i < 5; ++i) confirmedLineup.starters[i] = parts[1 + i];
                for (int i = 0; i < 3; ++i) confirmedLineup.bench[i] = parts[6 + i];
                confirmedLineup.rookieSlot = parts[9];
                confirmedLineup.captainId = parts[10];
                confirmedLineup.viceCaptainId = parts[11];
            } else if (parts[0] == "META_L" && parts.size() >= 8) {
                confirmedLineup.freeTransfers = safeStoi(parts[1], 2);
                confirmedLineup.initialSquadConfirmed = (parts[2] == "1");
                confirmedLineup.firstDeadlineLocked = (parts[3] == "1");
                confirmedLineup.activeChip = chipFromCode(parts[4]);
                confirmedLineup.queuedNextChip = chipFromCode(parts[5]);
                confirmedLineup.roundPoints = safeStoi(parts[6], 0);
                confirmedLineup.totalPoints = safeStoi(parts[7], 360);
            } else if (parts[0] == "COOLDOWNS" && parts.size() >= 5) {
                confirmedLineup.chipCooldowns["tc"] = safeStoi(parts[1]);
                confirmedLineup.chipCooldowns["bb"] = safeStoi(parts[2]);
                confirmedLineup.chipCooldowns["rk"] = safeStoi(parts[3]);
                confirmedLineup.chipCooldowns["fh"] = safeStoi(parts[4]);
            } else if (parts[0] == "SNAPSHOT" && parts.size() >= 15) {
                confirmedLineup.lockedSnapshot.valid = (parts[1] == "1");
                confirmedLineup.lockedSnapshot.weekNumber = safeStoi(parts[2]);
                for (int i = 0; i < 5; ++i) confirmedLineup.lockedSnapshot.starters[i] = parts[3 + i];
                for (int i = 0; i < 3; ++i) confirmedLineup.lockedSnapshot.bench[i] = parts[8 + i];
                confirmedLineup.lockedSnapshot.rookieSlot = parts[11];
                confirmedLineup.lockedSnapshot.captainId = parts[12];
                confirmedLineup.lockedSnapshot.viceCaptainId = parts[13];
                confirmedLineup.lockedSnapshot.activeChip = chipFromCode(parts[14]);
            } else if (parts[0] == "PPRICE" && parts.size() >= 3) {
                confirmedLineup.purchasePrices[parts[1]] = safeStod(parts[2]);
            } else if (parts[0] == "USED_ROOKIE" && parts.size() >= 2) {
                confirmedLineup.usedRookiesHistory.push_back(parts[1]);
            }
        }

        // ترحيل تلقائي إذا كان لدى المدرب تشكيلة مؤكدة بدون لقطة مجمدة للأسبوع المقفل
        if (currentWeekLocked && confirmedLineup.initialSquadConfirmed && !confirmedLineup.lockedSnapshot.valid) {
            confirmedLineup.lockedSnapshot = createSnapshotFromLineup(confirmedLineup, currentWeek);
        }
        draftLineup = confirmedLineup;
        hasUnsavedChanges = false;
        return true;
    }

    // ------------------------------------------------------------------------
    // 8. تسجيل الدخول بالإيميل + رمز التحقق OTP
    // ------------------------------------------------------------------------
    void loginWithEmailOTP() {
        printLine('=');
        cout << "  " << leagueName << "\n";
        cout << "  EMAIL LOGIN & VERIFICATION (Saves your squad per email)\n";
        printLine('=');

        while (true) {
            string em = toLowerStr(readLineTrimmed("  Enter your Email (e.g., ali@gmail.com): "));
            if (em.find('@') == string::npos || em.find('.') == string::npos) {
                cout << "  [!] Please enter a valid email address.\n";
                continue;
            }
            managerEmail = em;
            break;
        }

        srand(static_cast<unsigned int>(time(nullptr)));
        int otpCode = 100000 + (rand() % 900000);
        cout << "\n  [LOCAL OTP] Verification Code for " << managerEmail << " is: " << otpCode << "\n";
        while (true) {
            int entered = readInt("  Enter the 6-digit OTP code: ", 100000, 999999);
            if (entered == otpCode) {
                emailVerified = true;
                break;
            }
            cout << "  [!] Wrong OTP code. Try again.\n";
        }

        loadOrAssignOwnerAdmin(managerEmail);

        if (loadAccountFromFile()) {
            cout << "\n  [OK] Welcome back, " << managerName << " (" << teamName << ")! Saved squad loaded.\n";
        } else {
            string mName = readLineTrimmed("  Manager Name (default Coach): ");
            string tName = readLineTrimmed("  Team Name (default Elite Ballers): ");
            string lCode = readLineTrimmed("  League Code (default NBA-2026): ");
            if (!mName.empty()) managerName = mName;
            if (!tName.empty()) teamName = tName;
            if (!lCode.empty()) leagueCode = toUpperStr(lCode);
            saveAccountToFile();
            cout << "\n  [OK] Account linked to " << managerEmail << "!\n";
        }

        if (isOwnerAdmin()) {
            cout << "  [OWNER ADMIN] You are recognized as the League Owner (Admin Panel Unlocked).\n";
        } else {
            cout << "  [MEMBER] Standard Manager Mode (Admin Panel is hidden & restricted to Owner).\n";
        }
    }

    // ------------------------------------------------------------------------
    // 9. عرض التشكيلة (الأسبوع المقفل vs تحضير الأسبوع القادم) + معاينة لاعب
    // ------------------------------------------------------------------------
    void printLineupTable(const Lineup& l, const string& heading, bool showCurrentPoints) const {
        ScoreBreakdown sc = evaluateLineupScore(l);
        printLine('=');
        cout << "  " << heading << "\n";
        printLine('-');
        cout << left << setw(7) << "SLOT" << setw(24) << "PLAYER" << setw(6) << "TEAM"
             << setw(9) << "PRICE" << setw(9) << "STATUS" << setw(9) << "ROLE" << "PTS\n";
        printLine('-');

        for (int i = 0; i < 5; ++i) {
            const Player* p = findPlayerConst(l.starters[i]);
            cout << left << setw(7) << posToString(static_cast<Position>(i));
            if (!p) {
                cout << setw(24) << "[EMPTY SLOT]" << "\n";
                continue;
            }
            string role = "-";
            int dPts = p->pts;
            if (l.captainId == p->id) {
                role = (l.activeChip == ChipType::TripleCaptain) ? "3xC" : "C (2x)";
            } else if (l.viceCaptainId == p->id) {
                role = sc.viceActivated ? "2xV*" : "V";
            }
            if (sc.effectiveCaptainId == p->id) {
                dPts = p->pts * (l.activeChip == ChipType::TripleCaptain ? 3 : 2);
            }
            cout << setw(24) << p->name.substr(0, 22)
                 << setw(6) << p->team
                 << "$" << setw(8) << fixed << setprecision(1) << p->price
                 << setw(9) << statusShortTag(p->status)
                 << setw(9) << role
                 << (showCurrentPoints ? (to_string(dPts) + " PTS") : ("W" + to_string(nextWeekNumber))) << "\n";
        }

        printLine('-');
        cout << "  BENCH (3 Slots)" << (l.activeChip == ChipType::BenchBoost ? " [BENCH BOOST ACTIVE!]" : "") << "\n";
        for (int b = 0; b < 3; ++b) {
            const Player* p = findPlayerConst(l.bench[b]);
            cout << left << setw(7) << ("BN" + to_string(b + 1));
            if (!p) { cout << "[EMPTY BENCH]\n"; continue; }
            bool isAutoSub = (find(sc.autoSubIds.begin(), sc.autoSubIds.end(), p->id) != sc.autoSubIds.end());
            cout << setw(24) << p->name.substr(0, 22)
                 << setw(6) << p->team
                 << "$" << setw(8) << fixed << setprecision(1) << p->price
                 << setw(9) << statusShortTag(p->status)
                 << setw(9) << (isAutoSub ? "AUTO-SUB" : "BENCH")
                 << (showCurrentPoints ? (to_string(p->pts) + " PTS") : "-") << "\n";
        }

        printLine('-');
        const Player* rk = findPlayerConst(l.rookieSlot);
        cout << left << setw(7) << "ROOKIE";
        if (!rk) {
            cout << "[EMPTY - FREE $0.0M SLOT]\n";
        } else {
            cout << setw(24) << rk->name.substr(0, 22)
                 << setw(6) << rk->team
                 << setw(9) << "$0.0M"
                 << setw(9) << statusShortTag(rk->status)
                 << setw(9) << (l.activeChip == ChipType::RookieCard ? "ACTIVE" : "OFF")
                 << (showCurrentPoints ? (l.activeChip == ChipType::RookieCard ? to_string(rk->pts) + " PTS" : "0 (Card Off)") : "-") << "\n";
        }
        printLine('=');
        if (showCurrentPoints) {
            cout << "  WEEK " << currentWeek << " SCORE: " << sc.total << " PTS | Active Chip: " << chipToString(l.activeChip) << "\n";
            if (sc.viceActivated) cout << "  [*] Vice-Captain 2x automatically activated because Captain did not play!\n";
            if (!sc.autoSubIds.empty()) cout << "  [*] Auto-Sub triggered from bench (" << sc.autoSubIds.size() << " player).\n";
        } else {
            cout << "  NEXT WEEK (" << nextWeekNumber << ") BUDGET USED: $" << fixed << setprecision(1) << getBudgetUsed(l)
                 << "M / $" << BUDGET_LIMIT << "M | Queued Chip: " << chipToString(l.queuedNextChip) << "\n";
        }
    }

    void viewSquadMenu() {
        if (currentWeekLocked) {
            cout << "\n  [WEEK " << currentWeek << " IS LOCKED] Choose view:\n";
            cout << "   1. View LOCKED Week " << currentWeek << " Scoring Squad (Read-Only, Anti-Cheat Frozen)\n";
            cout << "   2. View Week " << nextWeekNumber << " Preparation Draft\n";
            int ch = readInt("  Select (1-2): ", 1, 2);
            if (ch == 1) {
                Lineup scoring = getActiveScoringLineup(confirmedLineup);
                printLineupTable(scoring, "LOCKED WEEK " + to_string(currentWeek) + " (" + weekDateRange + ") - FROZEN POINTS", true);
                if (!confirmedLineup.lockedSnapshot.valid) {
                    cout << "  [i] You had no confirmed squad before Week " << currentWeek << " locked.\n";
                }
            } else {
                printLineupTable(draftLineup, "WEEK " + to_string(nextWeekNumber) + " PREPARATION DRAFT (" + nextWeekDateRange + ")", false);
            }
        } else {
            printLineupTable(draftLineup, "WEEK " + to_string(currentWeek) + " ACTIVE SQUAD (OPEN BEFORE DEADLINE)", true);
        }
        pauseConsole();
    }

    // معاينة تفاصيل اللاعب: متوسطات الموسم + آخر 3 مباريات + الـ 3 مباريات القادمة!
    void inspectPlayerCard(const Player& p) const {
        printLine('=');
        cout << "  PLAYER CARD: " << p.name << "  [" << p.team << " | " << posToString(p.pos) << " #" << p.number << "]\n";
        printLine('-');
        cout << "  Price      : $" << fixed << setprecision(1) << p.price << "M";
        if (p.lastPriceChange != 0.0) {
            cout << " (" << (p.lastPriceChange > 0 ? "+" : "") << p.lastPriceChange << "M)";
        }
        cout << "  |  Week " << currentWeek << " Fantasy PTS: " << p.pts << "\n";
        cout << "  Status     : " << statusToString(p.status);
        if (p.status != InjuryStatus::Fit) {
            cout << "\n  Medical    : " << (p.injuryNote.empty() ? "Under Evaluation" : p.injuryNote);
            cout << "\n  Exp Return : " << (p.returnDate.empty() ? "TBD" : p.returnDate)
                 << "  |  Report Date: " << (p.reportDate.empty() ? "Recent" : p.reportDate);
        }
        cout << "\n  Season Avg : MIN " << p.mpg << " | PPG " << p.ppg << " | RPG " << p.rpg
             << " | APG " << p.apg << " | DEF " << p.def << " | 3PM " << p.threePm << "\n";

        printLine('-');
        cout << "  LAST 3 GAMES PLAYED (Box Score & Fantasy Points):\n";
        if (p.recentGames.empty()) {
            cout << "    (No recent games recorded in last 6 days - Run Sync [18] to fetch latest)\n";
        } else {
            for (const auto& g : p.recentGames) {
                cout << "    - " << setw(8) << left << g.dateLabel
                     << (g.isHome ? "vs " : "@  ") << setw(4) << g.opp
                     << " | " << g.pts << "P, " << g.reb << "R, " << g.ast << "A, "
                     << g.blk << "B, " << g.stl << "S, " << g.threePm << " 3PM (" << g.mins << "m)";
                if (g.rating > 0.0) cout << " | Rating: " << fixed << setprecision(1) << g.rating << "/10";
                cout << " ==> " << g.fpts << " FPTS";
                if (g.threePm >= 5) cout << " [+2 3PM]";
                if (g.rating >= 8.0) cout << " [+2 RAT]";
                cout << "\n";
            }
        }

        printLine('-');
        cout << "  NEXT 3 UPCOMING FIXTURES FOR " << p.team << " (KSA Time):\n";
        auto next3 = getTeamNext3Fixtures(p.team);
        if (next3.empty()) {
            cout << "    (No upcoming fixtures cached - Run Sync [18] to fetch 15-day schedule)\n";
        } else {
            for (const auto& fx : next3) {
                cout << "    - " << setw(13) << left << fx.dateLabel
                     << setw(14) << fx.timeKsa
                     << (fx.isHome ? "vs " : "@  ") << fx.opp
                     << (fx.isHome ? " (Home)" : " (Away)") << "\n";
            }
        }
        printLine('=');
    }

    void searchAndInspectPlayerMenu() {
        string q = toLowerStr(readLineTrimmed("  Search player name or team (e.g., Wemby, Jokic, WAS): "));
        vector<const Player*> results;
        for (const auto& p : players) {
            string hay = toLowerStr(p.name + " " + p.team + " " + posToString(p.pos));
            if (q.empty() || hay.find(q) != string::npos) {
                results.push_back(&p);
            }
        }
        if (results.empty()) {
            cout << "  [!] No players matched '" << q << "'.\n";
            pauseConsole();
            return;
        }
        sort(results.begin(), results.end(), [](const Player* a, const Player* b) { return a->price > b->price; });

        int page = 0;
        const int pageSize = 15;
        while (true) {
            int start = page * pageSize;
            int end = min(static_cast<int>(results.size()), start + pageSize);
            printLine('-');
            cout << "  ALL NBA PLAYERS (" << results.size() << " matches | Showing " << (start + 1) << "-" << end << ")\n";
            printLine('-');
            for (int i = start; i < end; ++i) {
                const Player* p = results[i];
                cout << "  " << setw(3) << right << (i - start + 1) << ". "
                     << left << setw(23) << p->name.substr(0, 22)
                     << setw(5) << p->team << setw(4) << posToString(p->pos)
                     << "$" << setw(6) << fixed << setprecision(1) << p->price
                     << setw(6) << statusShortTag(p->status)
                     << "PPG:" << setw(5) << p->ppg << " FPTS:" << p->pts << "\n";
            }
            cout << "  [1-" << (end - start) << "] Inspect Player | [88] Next Page | [77] Prev Page | [0] Back\n";
            int ch = readInt("  Choice: ", 0, 88);
            if (ch == 0) break;
            if (ch == 88 && end < (int)results.size()) { page++; continue; }
            if (ch == 77 && page > 0) { page--; continue; }
            if (ch >= 1 && ch <= (end - start)) {
                inspectPlayerCard(*results[start + ch - 1]);
                pauseConsole();
            }
        }
    }

    // ------------------------------------------------------------------------
    // 10. اختيار اللاعبين، التبديل الداخلي، الكابتن، البطاقات، والحفظ
    // ------------------------------------------------------------------------
    void pickPlayerForSlot() {
        cout << "\n  Choose slot to edit (" << (currentWeekLocked ? ("Week " + to_string(nextWeekNumber) + " Draft") : ("Week " + to_string(currentWeek))) << "):\n";
        cout << "   1-5: Starters (1:PG, 2:SG, 3:SF, 4:PF, 5:C)\n";
        cout << "   6-8: Bench (6:BN1, 7:BN2, 8:BN3)\n";
        cout << "   9  : Free Rookie Slot ($0.0M)\n";
        cout << "   0  : Cancel\n";
        int slot = readInt("  Slot: ", 0, 9);
        if (slot == 0) return;

        bool isStarter = (slot >= 1 && slot <= 5);
        bool isRookie = (slot == 9);
        Position reqPos = isStarter ? static_cast<Position>(slot - 1) : Position::PG;

        string q = toLowerStr(readLineTrimmed("  Filter by name/team (or press Enter for all): "));
        set<string> selected = getSelectedPlayerIds(draftLineup);

        vector<Player*> pool;
        for (auto& p : players) {
            if (selected.count(p.id)) continue;
            if (isRookie && !p.isRookie2026) continue;
            if (isStarter && p.pos != reqPos) continue;
            if (!q.empty()) {
                string hay = toLowerStr(p.name + " " + p.team);
                if (hay.find(q) == string::npos) continue;
            }
            pool.push_back(&p);
        }
        sort(pool.begin(), pool.end(), [](const Player* a, const Player* b) { return a->price > b->price; });

        if (pool.empty()) {
            cout << "  [!] No eligible players found.\n";
            pauseConsole();
            return;
        }

        int page = 0;
        const int pageSize = 15;
        while (true) {
            int start = page * pageSize;
            int end = min(static_cast<int>(pool.size()), start + pageSize);
            double remBudget = BUDGET_LIMIT - getBudgetUsed(draftLineup);
            printLine('-');
            cout << "  Available (" << pool.size() << " players) | Remaining Budget: $" << fixed << setprecision(1) << remBudget << "M\n";
            printLine('-');
            for (int i = start; i < end; ++i) {
                Player* p = pool[i];
                bool usedRk = isRookie && (find(draftLineup.usedRookiesHistory.begin(), draftLineup.usedRookiesHistory.end(), p->id) != draftLineup.usedRookiesHistory.end());
                cout << "  " << setw(2) << right << (i - start + 1) << ". "
                     << left << setw(22) << p->name.substr(0, 21)
                     << setw(5) << p->team << setw(4) << posToString(p->pos)
                     << "$" << setw(6) << (isRookie ? 0.0 : p->price)
                     << setw(6) << statusShortTag(p->status)
                     << "PPG:" << setw(5) << p->ppg << (usedRk ? " [USED]" : "") << "\n";
            }
            cout << "  [1-" << (end - start) << "] Select | [88] Next Page | [77] Prev Page | [0] Cancel\n";
            int ch = readInt("  Choice: ", 0, 88);
            if (ch == 0) return;
            if (ch == 88 && end < (int)pool.size()) { page++; continue; }
            if (ch == 77 && page > 0) { page--; continue; }
            if (ch >= 1 && ch <= (end - start)) {
                Player* chosen = pool[start + ch - 1];
                if (isRookie && find(draftLineup.usedRookiesHistory.begin(), draftLineup.usedRookiesHistory.end(), chosen->id) != draftLineup.usedRookiesHistory.end()) {
                    cout << "  [!] You already used this rookie in this 10-rookie rotation!\n";
                    continue;
                }
                inspectPlayerCard(*chosen);
                int ok = readInt("  Add this player to slot? (1 = Yes, 0 = Back): ", 0, 1);
                if (ok == 1) {
                    if (isStarter) {
                        draftLineup.starters[slot - 1] = chosen->id;
                        if (draftLineup.captainId.empty()) draftLineup.captainId = chosen->id;
                    } else if (isRookie) {
                        draftLineup.rookieSlot = chosen->id;
                    } else {
                        draftLineup.bench[slot - 6] = chosen->id;
                    }
                    if (!isRookie && !draftLineup.purchasePrices.count(chosen->id)) {
                        draftLineup.purchasePrices[chosen->id] = chosen->price;
                    }
                    hasUnsavedChanges = true;
                    cout << "  [OK] Added " << chosen->name << " (Remember to Confirm & Save!).\n";
                    pauseConsole();
                    return;
                }
            }
        }
    }

    void setCaptainOrViceMenu() {
        cout << "\n  SET CAPTAIN / VICE-CAPTAIN";
        if (currentWeekLocked) {
            cout << " [LOCKED WEEK " << currentWeek << " -> APPLIES TO WEEK " << nextWeekNumber << " ONLY!]\n";
        } else {
            cout << " [WEEK " << currentWeek << "]\n";
        }
        for (int i = 0; i < 5; ++i) {
            const Player* p = findPlayerConst(draftLineup.starters[i]);
            cout << "   " << (i + 1) << ". " << posToString(static_cast<Position>(i)) << ": "
                 << (p ? (p->name + " (" + p->team + ")") : "[Empty]") << "\n";
        }
        int idx = readInt("  Select starter (1-5, 0 cancel): ", 0, 5);
        if (idx == 0) return;
        string pid = draftLineup.starters[idx - 1];
        if (pid.empty()) {
            cout << "  [!] That starter slot is empty.\n";
            pauseConsole();
            return;
        }
        int role = readInt("  Assign as: [1] Captain (C)  |  [2] Vice-Captain (V): ", 1, 2);
        if (role == 1) {
            draftLineup.captainId = pid;
            if (draftLineup.viceCaptainId == pid) draftLineup.viceCaptainId = "";
        } else {
            draftLineup.viceCaptainId = pid;
            if (draftLineup.captainId == pid) draftLineup.captainId = "";
        }
        hasUnsavedChanges = true;
        if (currentWeekLocked) {
            cout << "  [OK] Saved for WEEK " << nextWeekNumber << " — Week " << currentWeek << " points remain frozen & fair!\n";
        } else {
            cout << "  [OK] Captain/Vice updated for Week " << currentWeek << ".\n";
        }
        pauseConsole();
    }

    void manageChipsMenu() {
        printLine('=');
        cout << "  CHIPS MANAGEMENT\n";
        if (currentWeekLocked) {
            cout << "  [LOCKED] Week " << currentWeek << " is locked! Chips selected here are QUEUED for Week "
                 << nextWeekNumber << "\n           and CANNOT multiply already-played Week " << currentWeek << " points!\n";
        }
        printLine('-');
        cout << "  1. Triple Captain (3xC) | Cooldown: " << draftLineup.chipCooldowns["tc"] << "\n";
        cout << "  2. Bench Boost (BB)     | Cooldown: " << draftLineup.chipCooldowns["bb"] << "\n";
        cout << "  3. Rookie Card (RK)     | Cooldown: " << draftLineup.chipCooldowns["rk"] << "\n";
        cout << "  4. Free Hit (FH)        | Cooldown: " << draftLineup.chipCooldowns["fh"] << "\n";
        cout << "  5. Clear Active / Queued Chip\n";
        cout << "  0. Back\n";
        int ch = readInt("  Select: ", 0, 5);
        if (ch == 0) return;

        ChipType picked = ChipType::None;
        if (ch == 1) picked = ChipType::TripleCaptain;
        else if (ch == 2) picked = ChipType::BenchBoost;
        else if (ch == 3) picked = ChipType::RookieCard;
        else if (ch == 4) picked = ChipType::FreeHit;

        if (picked != ChipType::None && draftLineup.chipCooldowns[chipCode(picked)] > 0) {
            cout << "  [!] Chip is on cooldown (" << draftLineup.chipCooldowns[chipCode(picked)] << " weeks left).\n";
            pauseConsole();
            return;
        }

        if (currentWeekLocked) {
            draftLineup.queuedNextChip = picked;
            cout << "  [OK] Queued chip for Week " << nextWeekNumber << ": " << chipToString(picked) << "\n";
        } else {
            draftLineup.activeChip = picked;
            cout << "  [OK] Active chip for Week " << currentWeek << ": " << chipToString(picked) << "\n";
        }
        hasUnsavedChanges = true;
        pauseConsole();
    }

    void aiAutoFillSquad() {
        double rem = BUDGET_LIMIT;
        set<string> used;
        Lineup nextL = draftLineup;
        for (int i = 0; i < 5; ++i) nextL.starters[i] = "";
        for (int i = 0; i < 3; ++i) nextL.bench[i] = "";

        auto scoreP = [](const Player* p) {
            if (!p || p->status == InjuryStatus::Injured) return -100.0;
            double hf = (p->status == InjuryStatus::Doubtful) ? 0.7 : 1.0;
            return (p->ppg + p->rpg * 1.15 + p->apg * 1.45 + p->def * 2.5 + p->pts * 1.2) * hf;
        };

        vector<Player*> fitPool;
        for (auto& p : players) if (!p.isRookie2026 && p.status == InjuryStatus::Fit) fitPool.push_back(&p);

        // 1) اختيار أفضل سوبر ستار
        sort(fitPool.begin(), fitPool.end(), [&](const Player* a, const Player* b) { return scoreP(a) > scoreP(b); });
        for (auto* p : fitPool) {
            if (p->price >= 45.0 && p->price <= rem) {
                int idx = static_cast<int>(p->pos);
                nextL.starters[idx] = p->id;
                used.insert(p->id);
                rem -= p->price;
                nextL.purchasePrices[p->id] = p->price;
                break;
            }
        }

        // 2) دكة اقتصادية ذكية
        vector<Player*> benchPool;
        for (auto* p : fitPool) if (!used.count(p->id) && p->price <= 7.5) benchPool.push_back(p);
        sort(benchPool.begin(), benchPool.end(), [&](const Player* a, const Player* b) { return (scoreP(a) / a->price) > (scoreP(b) / b->price); });
        for (int b = 0; b < 3; ++b) {
            for (auto* p : benchPool) {
                if (!used.count(p->id) && p->price <= min(7.5, rem - 35.0)) {
                    nextL.bench[b] = p->id;
                    used.insert(p->id);
                    rem -= p->price;
                    nextL.purchasePrices[p->id] = p->price;
                    break;
                }
            }
        }

        // 3) إكمال باقي الأساسيين
        for (int i = 0; i < 5; ++i) {
            if (!nextL.starters[i].empty()) continue;
            Position req = static_cast<Position>(i);
            Player* best = nullptr;
            for (auto* p : fitPool) {
                if (!used.count(p->id) && p->pos == req && p->price <= rem - 4.0) {
                    if (!best || scoreP(p) > scoreP(best)) best = p;
                }
            }
            if (!best) {
                for (auto& p : players) {
                    if (!used.count(p.id) && !p.isRookie2026 && p.pos == req && p.price <= rem) {
                        if (!best || p.price < best->price) best = &p;
                    }
                }
            }
            if (best) {
                nextL.starters[i] = best->id;
                used.insert(best->id);
                rem -= best->price;
                nextL.purchasePrices[best->id] = best->price;
            }
        }

        // 4) أفضل روكي مجاني غير مستخدم
        for (auto& p : players) {
            if (p.isRookie2026 && p.status == InjuryStatus::Fit && !used.count(p.id) &&
                find(nextL.usedRookiesHistory.begin(), nextL.usedRookiesHistory.end(), p.id) == nextL.usedRookiesHistory.end()) {
                nextL.rookieSlot = p.id;
                break;
            }
        }

        // تعيين الكابتن ونائبه تلقائياً
        vector<const Player*> stList;
        for (int i = 0; i < 5; ++i) if (auto* p = findPlayerConst(nextL.starters[i])) stList.push_back(p);
        sort(stList.begin(), stList.end(), [&](const Player* a, const Player* b) { return scoreP(a) > scoreP(b); });
        if (!stList.empty()) nextL.captainId = stList[0]->id;
        if (stList.size() >= 2) nextL.viceCaptainId = stList[1]->id;

        draftLineup = nextL;
        hasUnsavedChanges = true;
        cout << "  [AI] Smart balanced squad built! Budget used: $" << fixed << setprecision(1)
             << getBudgetUsed(draftLineup) << "M / $" << BUDGET_LIMIT << "M. Press [5] to Confirm & Save!\n";
        pauseConsole();
    }

    void confirmAndSaveSquad() {
        double used = getBudgetUsed(draftLineup);
        if (used > BUDGET_LIMIT + 0.01) {
            cout << "  [!] Over budget! Used $" << fixed << setprecision(1) << used << "M / $" << BUDGET_LIMIT << "M.\n";
            pauseConsole();
            return;
        }

        TransferImpact ti = getTransferImpact(draftLineup, confirmedLineup);
        for (const auto& id : ti.boughtIds) {
            if (Player* p = findPlayer(id)) {
                p->transfersIn++;
                draftLineup.purchasePrices[id] = p->price;
            }
        }
        for (const auto& id : ti.soldIds) {
            if (Player* p = findPlayer(id)) p->transfersOut++;
            draftLineup.purchasePrices.erase(id);
        }

        if (!ti.isUnlimitedFree) {
            draftLineup.freeTransfers = max(0, confirmedLineup.freeTransfers - ti.changes);
            if (ti.penalty > 0) {
                draftLineup.totalPoints = max(0, draftLineup.totalPoints - ti.penalty);
                cout << "  [!] Applied -" << ti.penalty << " PTS transfer penalty.\n";
            }
        }

        if (currentWeekLocked) {
            // حماية اللقطة المجمدة للأسبوع المقفل — لا يُسمح بتغيير بطاقة أو كابتن الأسبوع الحالي!
            draftLineup.activeChip = confirmedLineup.activeChip;
            draftLineup.lockedSnapshot = confirmedLineup.lockedSnapshot;
        } else {
            if (draftLineup.activeChip != ChipType::None && draftLineup.activeChip != confirmedLineup.activeChip) {
                draftLineup.chipCooldowns[chipCode(draftLineup.activeChip)] = rules.cooldowns[chipCode(draftLineup.activeChip)];
            }
            draftLineup.lockedSnapshot = createSnapshotFromLineup(draftLineup, currentWeek);
        }

        if (!draftLineup.rookieSlot.empty()) {
            if (find(draftLineup.usedRookiesHistory.begin(), draftLineup.usedRookiesHistory.end(), draftLineup.rookieSlot) == draftLineup.usedRookiesHistory.end()) {
                draftLineup.usedRookiesHistory.push_back(draftLineup.rookieSlot);
            }
            if ((int)draftLineup.usedRookiesHistory.size() >= ROOKIE_ROTATION_LIMIT) {
                draftLineup.usedRookiesHistory.clear();
                cout << "  [ROOKIE RESET] All 10 rookies used! Pool reset.\n";
            }
        }

        draftLineup.initialSquadConfirmed = true;
        draftLineup.roundPoints = evaluateLineupScore(getActiveScoringLineup(draftLineup)).total;
        confirmedLineup = draftLineup;
        hasUnsavedChanges = false;
        saveAccountToFile();

        cout << "  [OK] Squad confirmed & saved to " << managerEmail << "!\n";
        if (currentWeekLocked) {
            cout << "       Saved for WEEK " << nextWeekNumber << " (Week " << currentWeek << " points remain locked & untouched).\n";
        }
        pauseConsole();
    }

    // ------------------------------------------------------------------------
    // 11. المباريات، جدول الدوري، الأخبار والإصابات، ولوحة الأدمن (للمالك فقط)
    // ------------------------------------------------------------------------
    void viewMatchesMenu() const {
        printLine('=');
        cout << "  NBA SCHEDULE (WEEK " << currentWeek << ": " << weekDateRange << ")\n";
        printLine('-');
        for (const auto& m : matches) {
            cout << "  [" << setw(8) << left << m.status << "] " << setw(13) << m.dateLabel
                 << setw(14) << m.timeKsa << " | " << setw(4) << m.away << " @ " << setw(4) << m.home
                 << " (" << m.score << ")  " << m.notes << "\n";
        }
        printLine('=');
        pauseConsole();
    }

    void viewLeagueStandings() const {
        struct Row { string team; string mgr; int wPts; int tot; bool isMe; };
        vector<Row> tbl;
        for (const auto& r : rivals) tbl.push_back({r.teamName, r.managerName, r.roundPoints, r.totalPoints, false});
        int myW = evaluateLineupScore(getActiveScoringLineup(confirmedLineup)).total;
        tbl.push_back({teamName + " (YOU)", managerName, myW, confirmedLineup.totalPoints + myW, true});
        sort(tbl.begin(), tbl.end(), [](const Row& a, const Row& b) { return a.tot > b.tot; });

        printLine('=');
        cout << "  LEAGUE STANDINGS (" << leagueCode << " - WEEK " << currentWeek << ")\n";
        printLine('-');
        cout << left << setw(5) << "#" << setw(26) << "TEAM" << setw(16) << "MANAGER"
             << setw(10) << "WEEK PTS" << "TOTAL\n";
        printLine('-');
        for (size_t i = 0; i < tbl.size(); ++i) {
            cout << left << setw(5) << (i + 1) << setw(26) << tbl[i].team << setw(16) << tbl[i].mgr
                 << setw(10) << tbl[i].wPts << tbl[i].tot << " PTS\n";
        }
        printLine('=');
        pauseConsole();
    }

    void viewNewsAndInjuries() const {
        printLine('=');
        cout << "  INJURY REPORT (Explicit Expected Return Date & Report Date)\n";
        printLine('-');
        int count = 0;
        for (const auto& p : players) {
            if (p.status == InjuryStatus::Fit) continue;
            cout << "  " << statusShortTag(p.status) << " " << left << setw(22) << p.name.substr(0, 21)
                 << " (" << p.team << ") | " << p.injuryNote << "\n"
                 << "       Expected Return: " << (p.returnDate.empty() ? "TBD" : p.returnDate)
                 << "  |  Report Date: " << (p.reportDate.empty() ? "Recent" : p.reportDate) << "\n";
            if (++count >= 25) {
                cout << "  ... (Use Player Search [6] to inspect more injured players)\n";
                break;
            }
        }

        printLine('=');
        cout << "  LATEST NBA NEWS (Deduplicated Headlines & Summaries)\n";
        printLine('-');
        for (const auto& n : newsFeed) {
            cout << "  [" << n.tag << " | " << n.date << "]\n";
            cout << "   Title: " << n.title << "\n";
            cout << "   Body : " << n.body << "\n\n";
        }
        printLine('=');
        pauseConsole();
    }

    void ownerAdminPanel() {
        if (!isOwnerAdmin()) {
            cout << "\n  [ACCESS DENIED] Admin Panel is strictly restricted to League Owner (" << ownerAdminEmail << ").\n";
            pauseConsole();
            return;
        }
        while (true) {
            printLine('=');
            cout << "  OWNER ADMIN PANEL (Visible ONLY to " << ownerAdminEmail << ")\n";
            printLine('-');
            cout << "  1. Advance to Next Week (Week " << nextWeekNumber << ") + Run Dynamic Price Engine\n";
            cout << "  2. Toggle Current Week Lock (Now: " << (currentWeekLocked ? "LOCKED" : "OPEN") << ")\n";
            cout << "  3. Toggle Clash Royale Maintenance Mode (Now: " << (serverMaintenance ? "ON" : "OFF") << ")\n";
            cout << "  4. Fantasy Points Calculator\n";
            cout << "  0. Back to Main Menu\n";
            int ch = readInt("  Admin Choice: ", 0, 4);
            if (ch == 0) break;

            if (ch == 1) {
                runDynamicPriceEngine();
                int earned = evaluateLineupScore(getActiveScoringLineup(confirmedLineup)).total;
                confirmedLineup.totalPoints += earned;
                confirmedLineup.roundPoints = 0;

                currentWeek++;
                nextWeekNumber = currentWeek + 1;
                currentWeekLocked = false;
                if (confirmedLineup.initialSquadConfirmed) confirmedLineup.firstDeadlineLocked = true;
                for (auto& kv : confirmedLineup.chipCooldowns) if (kv.second > 0) kv.second--;
                confirmedLineup.freeTransfers = min(rules.freeTransfersCap, confirmedLineup.freeTransfers + 1);

                ChipType promoted = confirmedLineup.queuedNextChip;
                confirmedLineup.activeChip = promoted;
                confirmedLineup.queuedNextChip = ChipType::None;
                if (promoted != ChipType::None) {
                    confirmedLineup.chipCooldowns[chipCode(promoted)] = rules.cooldowns[chipCode(promoted)];
                }
                for (auto& p : players) p.pts = 0;
                confirmedLineup.lockedSnapshot = createSnapshotFromLineup(confirmedLineup, currentWeek);
                draftLineup = confirmedLineup;
                hasUnsavedChanges = false;
                saveAccountToFile();
                cout << "  [OK] Advanced to Week " << currentWeek << "! Added " << earned << " PTS.\n";
                pauseConsole();
            } else if (ch == 2) {
                currentWeekLocked = !currentWeekLocked;
                if (currentWeekLocked && confirmedLineup.initialSquadConfirmed) {
                    confirmedLineup.lockedSnapshot = createSnapshotFromLineup(confirmedLineup, currentWeek);
                    saveAccountToFile();
                }
                cout << "  [OK] Week " << currentWeek << " is now " << (currentWeekLocked ? "LOCKED (Frozen)." : "OPEN.") << "\n";
                pauseConsole();
            } else if (ch == 3) {
                serverMaintenance = !serverMaintenance;
                cout << "  [OK] Maintenance Mode is now " << (serverMaintenance ? "ON" : "OFF") << ".\n";
                pauseConsole();
            } else if (ch == 4) {
                int pts = readInt("  PTS: ", 0, 120);
                int reb = readInt("  REB: ", 0, 40);
                int ast = readInt("  AST: ", 0, 35);
                int blk = readInt("  BLK: ", 0, 20);
                int stl = readInt("  STL: ", 0, 20);
                int tpm = readInt("  3PM (5+ gives +2 Bonus): ", 0, 25);
                double rat = readDouble("  Match Rating 0.0-10.0 (8.0+ gives +2 Bonus): ", 0.0, 10.0);
                cout << "  ==> Fantasy Score: " << calculateFantasyGamePoints(pts, reb, ast, blk, stl, tpm, rat) << " PTS"
                     << (tpm >= 5 ? " [Includes +2 3PM Bonus]" : "")
                     << (rat >= 8.0 ? " [Includes +2 Rating Bonus]" : "") << "\n";
                pauseConsole();
            }
        }
    }

public:
    NBAFantasyApp() {
        computeDynamicNbaWeek();
        initPlayers();
        initMatches();
        initNewsAndRivals();
        loadLiveSyncFile(false);
    }

    void run() {
        loginWithEmailOTP();

        while (true) {
            if (serverMaintenance && !isOwnerAdmin()) {
                printLine('=');
                cout << "  [SERVER MAINTENANCE] " << maintenanceReason << "\n";
                printLine('=');
                pauseConsole();
                return;
            }

            ScoreBreakdown currScore = evaluateLineupScore(getActiveScoringLineup(confirmedLineup));
            printLine('=');
            cout << "  " << teamName << " (" << managerName << " | " << managerEmail << ")";
            if (isOwnerAdmin()) cout << " [OWNER]";
            cout << "\n";
            cout << "  NBA Week " << currentWeek << " (" << weekDateRange << ") : "
                 << (currentWeekLocked ? "LOCKED [Edits apply to Week " + to_string(nextWeekNumber) + "]" : "OPEN") << "\n";
            cout << "  Week " << currentWeek << " PTS: " << currScore.total
                 << " | Total: " << (confirmedLineup.totalPoints + currScore.total)
                 << " | Roster DB: " << players.size() << " NBA Players\n";
            if (hasUnsavedChanges) cout << "  [*] UNSAVED CHANGES PENDING - Press [5] to Confirm & Save!\n";
            printLine('-');
            cout << "   1. View Squad (Week " << currentWeek << " Locked Points / Week " << nextWeekNumber << " Draft)\n";
            cout << "   2. Transfers / Pick Player for Slot\n";
            cout << "   3. Set Captain & Vice-Captain\n";
            cout << "   4. Manage Chips (Triple Captain / Bench Boost / Rookie / Free Hit)\n";
            cout << "   5. Confirm & Save Squad\n";
            cout << "   6. Search & Inspect Any NBA Player (Last 3 Games + Next 3 Fixtures)\n";
            cout << "   7. AI Smart Auto-Fill Squad ($120M Optimizer)\n";
            cout << "   8. NBA Match Schedule\n";
            cout << "   9. League Standings\n";
            cout << "  10. News & Injury Report (Return + Report Dates)\n";
            cout << "  18. Sync Live NBA Data (Runs sync_nba_apis.py -> 500+ Players)\n";
            if (isOwnerAdmin()) {
                cout << "  19. [OWNER ONLY] Admin Control Panel\n";
            }
            cout << "   0. Exit\n";
            printLine('=');

            int choice = readInt("  Select option: ", 0, 19);
            if (choice == 0) {
                if (hasUnsavedChanges) {
                    int sv = readInt("  You have unsaved changes! Save before exit? (1=Yes, 0=No): ", 0, 1);
                    if (sv == 1) confirmAndSaveSquad();
                }
                cout << "  Goodbye & good luck in your exams!\n";
                break;
            }

            switch (choice) {
                case 1:  viewSquadMenu(); break;
                case 2:  pickPlayerForSlot(); break;
                case 3:  setCaptainOrViceMenu(); break;
                case 4:  manageChipsMenu(); break;
                case 5:  confirmAndSaveSquad(); break;
                case 6:  searchAndInspectPlayerMenu(); break;
                case 7:  aiAutoFillSquad(); break;
                case 8:  viewMatchesMenu(); break;
                case 9:  viewLeagueStandings(); break;
                case 10: viewNewsAndInjuries(); break;
                case 18: runExternalPythonSync(); break;
                case 19: ownerAdminPanel(); break;
                default:
                    cout << "  [!] Invalid option.\n";
                    break;
            }
        }
    }
};

// ============================================================================
// 12. نقطة البداية (Main Entry Point)
// ============================================================================
int main() {
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);
#endif
    try {
        NBAFantasyApp app;
        app.run();
    } catch (const exception& ex) {
        cerr << "Fatal Error: " << ex.what() << "\n";
        return 1;
    }
    return 0;
}