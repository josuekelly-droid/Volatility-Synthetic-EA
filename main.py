# ============================================================
# VOLATILITY SYNTHETIC EA V12.3 (INSTITUTIONAL + HEARTBEAT)
# MetaTrader 5 - Deriv Synthetic Indices
#
# CONTEXTE : D1 / H4 / H1
# SETUP    : M15 (Chart Patterns + Smart Money Concepts)
# CONFIRM. : M5
#
# ------------------------------------------------------------
# AMELIORATIONS V12 vs V11
# ------------------------------------------------------------
# [P0] Ancrage SL/TP/Volume sur le prix reel d'execution
# [P0] Anti-signaux "collants" : BOS / CHoCH / Sweeps filtres
# [P0] last_signal_bars n'est plus marque avant succes
# [P0] Re-check du spread + retry sur requote/invalid_fill
# [P0] position.ticket corrige (identifier n'existe pas)
# [P0] Limitation de l'age des pivots utilises pour BOS
# [P1] Daily loss limit / weekly loss limit
# [P1] Intraday equity kill-switch (drawdown)
# [P1] Cooldown apres N pertes consecutives
# [P1] Base de risque = min(balance, equity)
# [P1] SL structurel = swing 20 barres, clampe [min,max] ATR
# [P1] Journal de trading CSV (audit / optimisation)
# [P1] Vol-targeting (adaptation du risque a la volatilite)
# [P2] Cache des rates (D1/H4/H1/M15/M5)
# [P2] Seuil minimum de deplacement pour modifier le SL
# [P2] Cup & Handle : overlap corrige
# [P2] Score normalise (0-10)
#
# ------------------------------------------------------------
# NOUVEAU V12.1
# ------------------------------------------------------------
# [V12.1] Heartbeat diagnostic : rapport periodique
# [V12.1] SignalState accepte dry_run
#
# ------------------------------------------------------------
# NOUVEAU V12.2 - FIX BUG ANTI-COLLANT
# ------------------------------------------------------------
# [V12.2] BUG CORRIGE : les evenements SMC (BOS/CHoCH/Sweep) etaient
#         marques "casses" DES LA DETECTION, ce qui bloquait tout trade
#         si la confirmation M5 n'etait pas encore validee.
#         -> Detection : aucun marquage
#         -> Trade execute : marquage (via process_symbol)
#         -> Trade echoue : rien marque -> retry possible
#
# ------------------------------------------------------------
# NOUVEAU V12.3 - FIX EXECUTION MT5 / DERIV
# ------------------------------------------------------------
# [V12.3] Filling mode : interroge symbol_info.filling_mode (bitmask)
#         pour n'utiliser QUE les modes supportes par le broker.
#         Avant : 3 modes tentes a l'aveugle -> 10030 sur chacun.
#         Apres : uniquement les modes autorises (typiquement FOK seul
#         sur Deriv synthetics).
#
# [V12.3] Check AutoTrading :
#         - Au demarrage : avertit si trade_allowed=False
#         - Avant chaque signal : skip proprement + log UNE FOIS
#         - Detection retcode 10027 (AutoTrading disabled) avec
#           alerte explicite pour arreter le spam de logs
#
# TESTER EXCLUSIVEMENT EN DEMO AVANT TOUT USAGE REEL.
# ============================================================

import os
import sys
import csv
import json
import time
import logging
import traceback
import urllib.parse
import urllib.request

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import MetaTrader5 as mt5


# ============================================================
# CONFIGURATION / IO
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(BASE_DIR, "ea_state_v12.json")
SIGNAL_STATE_PATH = os.path.join(BASE_DIR, "signal_state_v12.json")
RISK_STATE_PATH = os.path.join(BASE_DIR, "risk_state_v12.json")
JOURNAL_PATH = os.path.join(BASE_DIR, "journal_v12.csv")


def load_json(path, default=None):
    if default is None:
        default = {}
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    os.replace(temp, path)


def load_config():
    if not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(
            f"config.json introuvable : {CONFIG_PATH}"
        )
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)
    required = [
        "mt5", "symbols", "strategy", "risk",
        "execution", "management", "logging", "telegram"
    ]
    for section in required:
        if section not in config:
            raise ValueError(
                f"Section manquante dans config.json : {section}"
            )
    return config


CONFIG = load_config()

LOG_CONFIG = CONFIG["logging"]
LOG_DIR = os.path.join(BASE_DIR, LOG_CONFIG.get("directory", "logs"))
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, f"ea_v12_{datetime.now():%Y%m%d}.log")

logging.basicConfig(
    level=getattr(logging, LOG_CONFIG.get("level", "INFO").upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("VOLATILITY_EA_V12")

MT5_CONFIG = CONFIG["mt5"]
STRATEGY = CONFIG["strategy"]
RISK_CONFIG = CONFIG["risk"]
EXECUTION = CONFIG["execution"]
MANAGEMENT = CONFIG["management"]
TELEGRAM = CONFIG["telegram"]

HEARTBEAT_SECONDS = float(LOG_CONFIG.get("heartbeat_seconds", 300))

MAGIC = int(EXECUTION.get("magic", 752501))
POLL_SECONDS = float(EXECUTION.get("poll_seconds", 2.0))

BARS = max(250, int(STRATEGY.get("bars", 500)))
ATR_PERIOD = int(STRATEGY.get("atr_period", 14))
EMA_FAST = int(STRATEGY.get("ema_fast", 20))
EMA_SLOW = int(STRATEGY.get("ema_slow", 50))
RSI_PERIOD = int(STRATEGY.get("rsi_period", 14))
MINIMUM_SCORE = float(STRATEGY.get("minimum_score", 4.0))
REWARD_RISK = float(STRATEGY.get("reward_risk", 2.0))

RISK_PER_TRADE = float(RISK_CONFIG.get("risk_per_trade_percent", 1.0))
MAX_POSITIONS = int(RISK_CONFIG.get("max_total_positions", 2))
MAX_TOTAL_RISK = float(RISK_CONFIG.get("max_total_open_risk_percent", 2.0))

DAILY_LOSS_LIMIT_PCT = float(RISK_CONFIG.get("daily_loss_limit_percent", 0.0))
WEEKLY_LOSS_LIMIT_PCT = float(RISK_CONFIG.get("weekly_loss_limit_percent", 0.0))
INTRADAY_DD_KILL_PCT = float(RISK_CONFIG.get("intraday_drawdown_kill_percent", 0.0))
MAX_CONSEC_LOSSES = int(RISK_CONFIG.get("max_consecutive_losses", 0))
CONSEC_LOSS_COOLDOWN_MIN = float(
    RISK_CONFIG.get("consecutive_loss_cooldown_minutes", 240.0)
)
VOL_TARGETING_CFG = RISK_CONFIG.get("vol_targeting", {}) or {}

DEVIATION = int(EXECUTION.get("deviation_points", 100))
ORDER_RETRY_MAX = int(EXECUTION.get("order_retry_max", 3))
ORDER_RETRY_DELAY_S = float(EXECUTION.get("order_retry_delay_seconds", 0.4))

PATTERN_CONFIG = STRATEGY.get("patterns", {}) or {}
SMC_CONFIG = STRATEGY.get("smc", {}) or {}

SMC_MAX_PIVOT_AGE_BARS = int(SMC_CONFIG.get("max_pivot_age_bars", 20))
SMC_CHOCH_COOLDOWN_BARS = int(SMC_CONFIG.get("choch_cooldown_bars", 8))
SMC_SWEEP_COOLDOWN_BARS = int(SMC_CONFIG.get("sweep_cooldown_bars", 4))

SL_STRUCTURAL_LOOKBACK = int(STRATEGY.get("sl_structural_lookback", 20))
SL_MIN_ATR_MULT = float(STRATEGY.get("sl_atr_multiplier", 2.0))
SL_MAX_ATR_MULT = float(STRATEGY.get("max_sl_atr", 4.0))

MIN_SL_MOVE_POINTS = int(MANAGEMENT.get("min_sl_move_points", 20))

TIMEFRAMES = {
    "D1": mt5.TIMEFRAME_D1,
    "H4": mt5.TIMEFRAME_H4,
    "H1": mt5.TIMEFRAME_H1,
    "M15": mt5.TIMEFRAME_M15,
    "M5": mt5.TIMEFRAME_M5
}

RATE_CACHE_TTL = {
    mt5.TIMEFRAME_M5: 3,
    mt5.TIMEFRAME_M15: 15,
    mt5.TIMEFRAME_H1: 60,
    mt5.TIMEFRAME_H4: 120,
    mt5.TIMEFRAME_D1: 300,
}

# [V12.3] Anti-spam : memorise si on a deja averti pour AutoTrading
_autotrading_warned = False


# ============================================================
# TELEGRAM
# ============================================================

def telegram_send(message, notification_type="errors"):

    if not TELEGRAM.get("enabled", False):
        return

    token = TELEGRAM.get("bot_token", "")
    chat_id = TELEGRAM.get("chat_id", "")

    if not token or not chat_id:
        return

    options = {
        "open": "notify_open",
        "close": "notify_close",
        "sl": "notify_sl",
        "tp": "notify_tp",
        "partial_close": "notify_partial_close",
        "sl_update": "notify_sl_update",
        "errors": "notify_errors",
        "daily_summary": "notify_daily_summary",
        "lifecycle": "notify_errors",
    }

    option = options.get(notification_type, "notify_errors")
    if not TELEGRAM.get(option, True):
        return

    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": message
        }).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST")
        with urllib.request.urlopen(
            request,
            timeout=float(TELEGRAM.get("request_timeout_seconds", 10))
        ) as response:
            response.read()
    except Exception as error:
        logger.warning("Erreur Telegram : %s", error)


# ============================================================
# CONNEXION MT5
# ============================================================

def connect_mt5():

    terminal_path = (
        MT5_CONFIG.get("terminal_path")
        or MT5_CONFIG.get("path")
        or ""
    )

    if terminal_path and not os.path.isfile(terminal_path):
        raise FileNotFoundError(
            f"Terminal MT5 introuvable : {terminal_path}"
        )

    initialized = mt5.initialize(
        path=terminal_path if terminal_path else None,
        timeout=int(MT5_CONFIG.get("timeout_ms", 60000))
    )

    if not initialized:
        raise RuntimeError(
            f"Initialisation MT5 impossible : {mt5.last_error()}"
        )

    login = MT5_CONFIG.get("login")
    password = MT5_CONFIG.get("password", "")
    server = MT5_CONFIG.get("server", "")

    if login not in (None, "", 0, "0"):
        if not password or not server:
            mt5.shutdown()
            raise ValueError("Login, password et server sont necessaires.")
        connected = mt5.login(
            int(login),
            password=password,
            server=server,
            timeout=int(MT5_CONFIG.get("timeout_ms", 60000))
        )
        if not connected:
            error = mt5.last_error()
            mt5.shutdown()
            raise RuntimeError(f"Connexion MT5 impossible : {error}")

    account = mt5.account_info()
    if account is None:
        mt5.shutdown()
        raise RuntimeError(
            "Impossible de recuperer les informations du compte."
        )

    logger.info(
        "Connexion MT5 reussie | serveur=%s | equity=%.2f",
        account.server, account.equity
    )

    server_name = str(account.server).lower()
    is_demo = ("demo" in server_name or "practice" in server_name)

    if not is_demo and not EXECUTION.get("allow_live_trading", False):
        mt5.shutdown()
        raise RuntimeError("Compte non identifie DEMO. Trading bloque.")

    # [V12.3] Verifie que le trading algo est autorise dans MT5
    terminal = mt5.terminal_info()
    if terminal is not None and not terminal.trade_allowed:
        logger.warning(
            "=" * 60
        )
        logger.warning(
            "ATTENTION : AutoTrading est DESACTIVE dans MetaTrader 5 !"
        )
        logger.warning(
            "Aucun ordre ne pourra etre envoye tant que ce n'est pas active."
        )
        logger.warning(
            "-> Clique sur le bouton 'AutoTrading' (barre d'outils MT5)"
        )
        logger.warning(
            "-> Menu Outils > Options > Expert Advisors :"
        )
        logger.warning(
            "   cocher 'Autoriser le trading automatique'"
        )
        logger.warning(
            "=" * 60
        )
    elif terminal is not None and terminal.trade_allowed:
        logger.info("AutoTrading MT5 : ACTIVE")

    return account


def ensure_symbol(symbol):

    info = mt5.symbol_info(symbol)
    if info is None:
        logger.error("Symbole indisponible : %s", symbol)
        return False

    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            logger.error("Impossible d'activer le symbole : %s", symbol)
            return False

    logger.info("Symbole active : %s", symbol)
    return True


# ============================================================
# CACHE DES RATES
# ============================================================

_rate_cache = {}


def get_rates(symbol, timeframe, count=BARS):

    key = (symbol, timeframe, int(count))
    now = time.monotonic()
    ttl = RATE_CACHE_TTL.get(timeframe, 5)

    cached = _rate_cache.get(key)
    if cached is not None:
        ts, data = cached
        if now - ts < ttl:
            return data

    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, count)
    if rates is None:
        return None

    if len(rates) < max(EMA_SLOW + 10, ATR_PERIOD + 10):
        return None

    processed = rates[:-1]
    _rate_cache[key] = (now, processed)
    return processed


def invalidate_rate_cache(symbol=None):
    if symbol is None:
        _rate_cache.clear()
        return
    for key in list(_rate_cache.keys()):
        if key[0] == symbol:
            del _rate_cache[key]


def get_array(data, field):
    return np.asarray(data[field], dtype=float)


# ============================================================
# INDICATEURS
# ============================================================

def ema(values, period):

    values = np.asarray(values, dtype=float)
    if len(values) < period:
        return None

    alpha = 2.0 / (period + 1.0)
    result = np.zeros(len(values))
    result[0] = values[0]
    for i in range(1, len(values)):
        result[i] = alpha * values[i] + (1.0 - alpha) * result[i - 1]
    return result


def calculate_atr(data, period=ATR_PERIOD):

    highs = get_array(data, "high")
    lows = get_array(data, "low")
    closes = get_array(data, "close")

    if len(closes) < period + 1:
        return None

    previous_close = np.roll(closes, 1)
    tr = np.maximum(
        highs - lows,
        np.maximum(
            np.abs(highs - previous_close),
            np.abs(lows - previous_close)
        )
    )
    tr[0] = highs[0] - lows[0]

    value = float(np.mean(tr[:period]))
    for i in range(period, len(tr)):
        value = (value * (period - 1) + tr[i]) / period

    if not np.isfinite(value) or value <= 0:
        return None
    return float(value)


def calculate_rsi(values, period=RSI_PERIOD):

    values = np.asarray(values, dtype=float)
    if len(values) < period + 2:
        return None

    differences = np.diff(values)
    gains = np.maximum(differences, 0)
    losses = np.maximum(-differences, 0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - 100 / (1 + rs))


# ============================================================
# TENDANCE MULTI-TIMEFRAME
# ============================================================

def get_trend(data):

    closes = get_array(data, "close")
    fast = ema(closes, EMA_FAST)
    slow = ema(closes, EMA_SLOW)

    if fast is None or slow is None:
        return "NEUTRAL"

    if fast[-1] > slow[-1] and closes[-1] > fast[-1]:
        return "BUY"
    if fast[-1] < slow[-1] and closes[-1] < fast[-1]:
        return "SELL"
    return "NEUTRAL"


def get_multi_timeframe_trend(symbol):

    trends = {}
    for tf in ("D1", "H4", "H1"):
        data = get_rates(symbol, TIMEFRAMES[tf])
        if data is None:
            return None
        trends[tf] = get_trend(data)

    if all(trends[x] == "BUY" for x in trends):
        return "BUY"
    if all(trends[x] == "SELL" for x in trends):
        return "SELL"
    return "NEUTRAL"


# ============================================================
# PIVOTS / SWINGS
# ============================================================

def find_pivots(highs, lows, left=3, right=3):

    pivot_highs = []
    pivot_lows = []

    for i in range(left, len(highs) - right):

        high_window = highs[i - left:i + right + 1]
        low_window = lows[i - left:i + right + 1]

        if (highs[i] == np.max(high_window)
                and np.count_nonzero(high_window == highs[i]) == 1):
            pivot_highs.append((i, float(highs[i])))

        if (lows[i] == np.min(low_window)
                and np.count_nonzero(low_window == lows[i]) == 1):
            pivot_lows.append((i, float(lows[i])))

    return pivot_highs, pivot_lows


def near_level(a, b, tolerance):
    return abs(a - b) <= tolerance


def slope_between(p1, p2):
    return (p2[1] - p1[1]) / max(1, p2[0] - p1[0])


# ============================================================
# CHART PATTERNS
# ============================================================

def detect_chart_patterns(data, atr):

    highs = get_array(data, "high")
    lows = get_array(data, "low")
    closes = get_array(data, "close")

    pivot_highs, pivot_lows = find_pivots(
        highs, lows,
        left=int(PATTERN_CONFIG.get("pivot_left", 3)),
        right=int(PATTERN_CONFIG.get("pivot_right", 3))
    )

    patterns = []
    if len(pivot_highs) < 2 or len(pivot_lows) < 2:
        return patterns

    tolerance = atr * float(PATTERN_CONFIG.get("level_tolerance_atr", 0.45))
    buffer = atr * float(PATTERN_CONFIG.get("breakout_buffer_atr", 0.08))

    H = pivot_highs[-8:]
    L = pivot_lows[-8:]

    last_index = len(closes) - 1
    last_close = float(closes[-1])

    # --- HEAD AND SHOULDERS ---
    if len(H) >= 3:
        left_shoulder, head, right_shoulder = H[-3:]
        valid = (
            left_shoulder[0] < head[0] < right_shoulder[0]
            and head[1] > left_shoulder[1]
            and head[1] > right_shoulder[1]
            and near_level(left_shoulder[1], right_shoulder[1], tolerance)
        )
        if valid:
            neckline_points = [p for p in L
                               if left_shoulder[0] < p[0] < right_shoulder[0]]
            if len(neckline_points) >= 2:
                neckline = (neckline_points[0][1] + neckline_points[-1][1]) / 2
                if last_close < neckline - buffer:
                    patterns.append(("HEAD_AND_SHOULDERS", "SELL", neckline))

    # --- INVERSE HEAD AND SHOULDERS ---
    if len(L) >= 3:
        left_shoulder, head, right_shoulder = L[-3:]
        valid = (
            left_shoulder[0] < head[0] < right_shoulder[0]
            and head[1] < left_shoulder[1]
            and head[1] < right_shoulder[1]
            and near_level(left_shoulder[1], right_shoulder[1], tolerance)
        )
        if valid:
            neckline_points = [p for p in H
                               if left_shoulder[0] < p[0] < right_shoulder[0]]
            if len(neckline_points) >= 2:
                neckline = (neckline_points[0][1] + neckline_points[-1][1]) / 2
                if last_close > neckline + buffer:
                    patterns.append(("INVERSE_HEAD_AND_SHOULDERS", "BUY", neckline))

    # --- DOUBLE TOP ---
    if len(H) >= 2:
        first, second = H[-2:]
        middle = [p for p in L if first[0] < p[0] < second[0]]
        if (second[0] - first[0] >= 6
                and near_level(first[1], second[1], tolerance)
                and middle):
            neckline = min(p[1] for p in middle)
            if last_close < neckline - buffer:
                patterns.append(("DOUBLE_TOP", "SELL", neckline))

    # --- DOUBLE BOTTOM ---
    if len(L) >= 2:
        first, second = L[-2:]
        middle = [p for p in H if first[0] < p[0] < second[0]]
        if (second[0] - first[0] >= 6
                and near_level(first[1], second[1], tolerance)
                and middle):
            neckline = max(p[1] for p in middle)
            if last_close > neckline + buffer:
                patterns.append(("DOUBLE_BOTTOM", "BUY", neckline))

    # --- TRIANGLES / WEDGES ---
    if len(H) >= 3 and len(L) >= 3:
        upper = H[-3:]
        lower = L[-3:]
        slope_high = slope_between(upper[0], upper[-1])
        slope_low = slope_between(lower[0], lower[-1])

        upper_now = upper[-1][1] + slope_high * (last_index - upper[-1][0])
        lower_now = lower[-1][1] + slope_low * (last_index - lower[-1][0])

        initial_width = upper[0][1] - lower[0][1]
        current_width = upper_now - lower_now
        converging = (current_width > 0 and initial_width > 0
                      and current_width < initial_width * 0.85)

        if converging:
            if (abs(slope_high) < atr * 0.025
                    and slope_low > atr * 0.015
                    and last_close > upper_now + buffer):
                patterns.append(("ASCENDING_TRIANGLE", "BUY", upper_now))

            elif (abs(slope_low) < atr * 0.025
                    and slope_high < -atr * 0.015
                    and last_close < lower_now - buffer):
                patterns.append(("DESCENDING_TRIANGLE", "SELL", lower_now))

            elif slope_high < 0 and slope_low > 0:
                if last_close > upper_now + buffer:
                    patterns.append(("SYMMETRICAL_TRIANGLE", "BUY", upper_now))
                elif last_close < lower_now - buffer:
                    patterns.append(("SYMMETRICAL_TRIANGLE", "SELL", lower_now))

            elif (slope_high > 0 and slope_low > 0
                    and slope_high < slope_low
                    and last_close < lower_now - buffer):
                patterns.append(("RISING_WEDGE", "SELL", lower_now))

            elif (slope_high < 0 and slope_low < 0
                    and slope_low < slope_high
                    and last_close > upper_now + buffer):
                patterns.append(("FALLING_WEDGE", "BUY", upper_now))

    # --- FLAGS / PENNANTS ---
    if len(closes) >= 60:
        impulse_start = float(closes[-40])
        impulse_end = float(closes[-18])
        impulse = impulse_end - impulse_start

        recent_highs = highs[-18:]
        recent_lows = lows[-18:]
        consolidation_range = np.max(recent_highs) - np.min(recent_lows)
        compact = consolidation_range <= atr * 5.0

        if abs(impulse) >= atr * 4.0 and compact:
            mid_prices = (recent_highs + recent_lows) / 2
            x = np.arange(len(mid_prices))
            consolidation_slope = np.polyfit(x, mid_prices, 1)[0]
            ranges = recent_highs - recent_lows
            contraction = (np.mean(ranges[-6:]) < np.mean(ranges[:6]) * 0.80)

            if impulse > 0:
                if consolidation_slope < 0 and last_close > highs[-2] + buffer:
                    patterns.append(("BULL_FLAG", "BUY", float(highs[-2])))
                if contraction and last_close > highs[-2] + buffer:
                    patterns.append(("BULL_PENNANT", "BUY", float(highs[-2])))
            else:
                if consolidation_slope > 0 and last_close < lows[-2] - buffer:
                    patterns.append(("BEAR_FLAG", "SELL", float(lows[-2])))
                if contraction and last_close < lows[-2] - buffer:
                    patterns.append(("BEAR_PENNANT", "SELL", float(lows[-2])))

    # --- CUP AND HANDLE ---
    if len(closes) >= 60:
        segment_highs = highs[-60:]
        segment_lows = lows[-60:]

        left_rim = float(np.max(segment_highs[:15]))
        right_rim = float(np.max(segment_highs[40:48]))
        cup_low = float(np.min(segment_lows[15:40]))
        handle_low = float(np.min(segment_lows[52:]))

        rim_tolerance = atr * float(PATTERN_CONFIG.get("cup_rim_tolerance_atr", 0.8))
        cup_depth = min(left_rim, right_rim) - cup_low
        handle_depth = right_rim - handle_low

        if (near_level(left_rim, right_rim, rim_tolerance)
                and cup_depth >= atr * 2.0
                and 0 < handle_depth < cup_depth * 0.5
                and last_close > right_rim + buffer):
            patterns.append(("CUP_AND_HANDLE", "BUY", right_rim))

    return patterns


# ============================================================
# SIGNAL STATE (anti-signaux collants)
# ============================================================

class SignalState:

    def __init__(self, path, dry_run=False):
        self.path = path
        self.dry_run = dry_run
        if dry_run:
            self.state = {"symbols": {}}
            return
        self.state = load_json(path, {"symbols": {}})
        if not isinstance(self.state.get("symbols"), dict):
            self.state = {"symbols": {}}

    def save(self):
        if self.dry_run:
            return
        save_json(self.path, self.state)

    def _sym(self, symbol):
        if symbol not in self.state["symbols"]:
            self.state["symbols"][symbol] = {
                "broken_highs": [],
                "broken_lows": [],
                "last_choch_bar": {"BUY": 0, "SELL": 0},
                "last_sweep_bar": {"BUY": 0, "SELL": 0},
            }
        return self.state["symbols"][symbol]

    def is_level_broken(self, symbol, side, level, atr):
        sym = self._sym(symbol)
        key = "broken_highs" if side == "high" else "broken_lows"
        tol = max(atr * 0.15, 1e-9)
        for item in sym[key]:
            if abs(item.get("level", 0.0) - level) <= tol:
                return True
        return False

    def mark_level_broken(self, symbol, side, level):
        sym = self._sym(symbol)
        key = "broken_highs" if side == "high" else "broken_lows"
        sym[key].append({"level": float(level)})
        if len(sym[key]) > 40:
            sym[key] = sym[key][-40:]

    def choch_allowed(self, symbol, direction, current_bar_time):
        sym = self._sym(symbol)
        last = int(sym["last_choch_bar"].get(direction, 0))
        if last == 0:
            return True
        return (current_bar_time - last) >= SMC_CHOCH_COOLDOWN_BARS * 900

    def mark_choch(self, symbol, direction, bar_time):
        sym = self._sym(symbol)
        sym["last_choch_bar"][direction] = int(bar_time)

    def sweep_allowed(self, symbol, direction, current_bar_time):
        sym = self._sym(symbol)
        last = int(sym["last_sweep_bar"].get(direction, 0))
        if last == 0:
            return True
        return (current_bar_time - last) >= SMC_SWEEP_COOLDOWN_BARS * 900

    def mark_sweep(self, symbol, direction, bar_time):
        sym = self._sym(symbol)
        sym["last_sweep_bar"][direction] = int(bar_time)


# ============================================================
# SMART MONEY CONCEPTS
# [V12.2] : plus AUCUN marquage dans la phase de detection.
# [V12.3] : inchange.
# ============================================================

def detect_smc(symbol, data, atr, signal_state, bar_time):

    highs = get_array(data, "high")
    lows = get_array(data, "low")
    closes = get_array(data, "close")
    opens = get_array(data, "open")

    pivot_highs, pivot_lows = find_pivots(highs, lows, left=3, right=3)
    events = []

    if len(pivot_highs) < 2 or len(pivot_lows) < 2:
        return events

    last_close = float(closes[-1])
    buffer = atr * float(SMC_CONFIG.get("break_buffer_atr", 0.05))
    tolerance = atr * float(SMC_CONFIG.get("equal_level_tolerance_atr", 0.15))

    last_index = len(closes) - 1

    def pivot_recent(p):
        return (last_index - p[0]) <= SMC_MAX_PIVOT_AGE_BARS

    recent_high_pivots = [p for p in pivot_highs if pivot_recent(p)]
    recent_low_pivots = [p for p in pivot_lows if pivot_recent(p)]

    if not recent_high_pivots or not recent_low_pivots:
        return events

    last_high = recent_high_pivots[-1][1]
    last_low = recent_low_pivots[-1][1]

    if len(recent_high_pivots) >= 2 and len(recent_low_pivots) >= 2:
        hh = recent_high_pivots[-1][1] > recent_high_pivots[-2][1]
        hl = recent_low_pivots[-1][1] > recent_low_pivots[-2][1]
        lh = recent_high_pivots[-1][1] < recent_high_pivots[-2][1]
        ll = recent_low_pivots[-1][1] < recent_low_pivots[-2][1]

        if hh and hl:
            previous_bias = "BUY"
        elif lh and ll:
            previous_bias = "SELL"
        else:
            previous_bias = "NEUTRAL"
    else:
        previous_bias = "NEUTRAL"

    if last_close > last_high + buffer:
        if not signal_state.is_level_broken(symbol, "high", last_high, atr):
            events.append(("BOS_BULLISH", "BUY", last_high))
            if (previous_bias == "SELL"
                    and signal_state.choch_allowed(symbol, "BUY", bar_time)):
                events.append(("CHOCH_BULLISH", "BUY", last_high))

    if last_close < last_low - buffer:
        if not signal_state.is_level_broken(symbol, "low", last_low, atr):
            events.append(("BOS_BEARISH", "SELL", last_low))
            if (previous_bias == "BUY"
                    and signal_state.choch_allowed(symbol, "SELL", bar_time)):
                events.append(("CHOCH_BEARISH", "SELL", last_low))

    if len(pivot_highs) >= 2 and near_level(
            pivot_highs[-1][1], pivot_highs[-2][1], tolerance):
        level = (pivot_highs[-1][1] + pivot_highs[-2][1]) / 2
        events.append(("EQUAL_HIGHS", "SELL", level))

    if len(pivot_lows) >= 2 and near_level(
            pivot_lows[-1][1], pivot_lows[-2][1], tolerance):
        level = (pivot_lows[-1][1] + pivot_lows[-2][1]) / 2
        events.append(("EQUAL_LOWS", "BUY", level))

    if (highs[-1] > last_high + buffer
            and last_close < last_high
            and signal_state.sweep_allowed(symbol, "SELL", bar_time)):
        events.append(("LIQUIDITY_SWEEP_HIGH", "SELL", last_high))

    if (lows[-1] < last_low - buffer
            and last_close > last_low
            and signal_state.sweep_allowed(symbol, "BUY", bar_time)):
        events.append(("LIQUIDITY_SWEEP_LOW", "BUY", last_low))

    if len(closes) >= 3:
        if lows[-1] > highs[-3]:
            events.append(("FVG_BULLISH", "BUY", (lows[-1] + highs[-3]) / 2))
        if highs[-1] < lows[-3]:
            events.append(("FVG_BEARISH", "SELL", (highs[-1] + lows[-3]) / 2))

    lookback = int(SMC_CONFIG.get("order_block_lookback", 12))

    if last_close > last_high + buffer:
        for i in range(len(closes) - 2,
                       max(-1, len(closes) - lookback - 2), -1):
            if closes[i] < opens[i]:
                events.append(("ORDER_BLOCK_BULLISH", "BUY", float(lows[i])))
                break

    if last_close < last_low - buffer:
        for i in range(len(closes) - 2,
                       max(-1, len(closes) - lookback - 2), -1):
            if closes[i] > opens[i]:
                events.append(("ORDER_BLOCK_BEARISH", "SELL", float(highs[i])))
                break

    range_size = min(50, len(closes))
    dealing_high = float(np.max(highs[-range_size:]))
    dealing_low = float(np.min(lows[-range_size:]))
    equilibrium = (dealing_high + dealing_low) / 2

    if last_close < equilibrium:
        events.append(("DISCOUNT_ZONE", "BUY", equilibrium))
    elif last_close > equilibrium:
        events.append(("PREMIUM_ZONE", "SELL", equilibrium))

    return events


# ============================================================
# CONFIRMATION M5
# ============================================================

def detect_candle_confirmation(data, direction):

    if data is None or len(data) < 3:
        return False

    previous = data[-2]
    current = data[-1]

    po = float(previous["open"])
    pc = float(previous["close"])
    op = float(current["open"])
    cl = float(current["close"])
    hi = float(current["high"])
    lo = float(current["low"])

    body = abs(cl - op)
    candle_range = hi - lo
    if candle_range <= 0:
        return False

    lower_wick = min(op, cl) - lo
    upper_wick = hi - max(op, cl)

    bullish_engulfing = (pc < po and cl > op and op <= pc and cl >= po)
    bearish_engulfing = (pc > po and cl < op and op >= pc and cl <= po)
    bullish_pin = (cl > op and lower_wick > body * 2
                   and lower_wick > candle_range * 0.45)
    bearish_pin = (cl < op and upper_wick > body * 2
                   and upper_wick > candle_range * 0.45)

    if direction == "BUY":
        return bullish_engulfing or bullish_pin
    if direction == "SELL":
        return bearish_engulfing or bearish_pin
    return False


# ============================================================
# OBJET SIGNAL
# ============================================================

@dataclass
class TradeSetup:
    symbol: str
    direction: str
    entry: float
    stop_loss: float
    take_profit: float
    atr: float
    score: float
    reason: str
    smc_events: list = None


# ============================================================
# SL STRUCTUREL (v12)
# ============================================================

def compute_structural_sl_distance(m15_data, direction, atr, entry):

    highs = get_array(m15_data, "high")
    lows = get_array(m15_data, "low")

    lookback = min(SL_STRUCTURAL_LOOKBACK, len(highs))

    if direction == "BUY":
        structural = float(np.min(lows[-lookback:])) - atr * 0.2
        raw_distance = entry - structural
    else:
        structural = float(np.max(highs[-lookback:])) + atr * 0.2
        raw_distance = structural - entry

    min_distance = atr * SL_MIN_ATR_MULT
    max_distance = atr * SL_MAX_ATR_MULT

    return max(min_distance, min(max_distance, raw_distance))


# ============================================================
# CONSTRUCTION DU SIGNAL
# ============================================================

def build_signal(symbol, signal_state):

    trend = get_multi_timeframe_trend(symbol)
    if trend not in ("BUY", "SELL"):
        return None

    m15 = get_rates(symbol, mt5.TIMEFRAME_M15)
    m5 = get_rates(symbol, mt5.TIMEFRAME_M5)
    if m15 is None or m5 is None:
        return None

    atr = calculate_atr(m15)
    if atr is None:
        return None

    bar_time = int(m15[-1]["time"])

    patterns = detect_chart_patterns(m15, atr)
    smc_events = detect_smc(symbol, m15, atr, signal_state, bar_time)

    aligned_patterns = [p for p in patterns if p[1] == trend]
    aligned_smc = [e for e in smc_events if e[1] == trend]

    pattern_triggers = {
        "HEAD_AND_SHOULDERS", "INVERSE_HEAD_AND_SHOULDERS",
        "DOUBLE_TOP", "DOUBLE_BOTTOM",
        "ASCENDING_TRIANGLE", "DESCENDING_TRIANGLE",
        "SYMMETRICAL_TRIANGLE",
        "BULL_FLAG", "BEAR_FLAG", "BULL_PENNANT", "BEAR_PENNANT",
        "RISING_WEDGE", "FALLING_WEDGE", "CUP_AND_HANDLE"
    }
    smc_triggers = {
        "BOS_BULLISH", "BOS_BEARISH",
        "CHOCH_BULLISH", "CHOCH_BEARISH",
        "LIQUIDITY_SWEEP_HIGH", "LIQUIDITY_SWEEP_LOW"
    }

    active_patterns = [p for p in aligned_patterns if p[0] in pattern_triggers]
    active_smc = [e for e in aligned_smc if e[0] in smc_triggers]

    if not active_patterns and not active_smc:
        return None

    if not detect_candle_confirmation(m5, trend):
        return None

    closes = get_array(m15, "close")
    rsi = calculate_rsi(closes)
    if rsi is None:
        return None

    if trend == "BUY" and rsi >= float(STRATEGY.get("rsi_overbought", 78)):
        return None
    if trend == "SELL" and rsi <= float(STRATEGY.get("rsi_oversold", 22)):
        return None

    tick = mt5.symbol_info_tick(symbol)
    info = mt5.symbol_info(symbol)
    if tick is None or info is None:
        return None

    entry = float(tick.ask if trend == "BUY" else tick.bid)

    sl_distance = compute_structural_sl_distance(m15, trend, atr, entry)

    if trend == "BUY":
        stop_loss = entry - sl_distance
        take_profit = entry + sl_distance * REWARD_RISK
    else:
        stop_loss = entry + sl_distance
        take_profit = entry - sl_distance * REWARD_RISK

    raw_score = 1.5
    raw_score += 1.0
    raw_score += min(2.0, 0.8 * len(active_patterns))
    raw_score += min(2.0, 0.8 * len(active_smc))

    if any(e[0].startswith("BOS") or e[0].startswith("CHOCH")
           for e in aligned_smc):
        raw_score += 0.4
    if any("FVG" in e[0] or "ORDER_BLOCK" in e[0] for e in aligned_smc):
        raw_score += 0.3
    if any("PREMIUM" in e[0] or "DISCOUNT" in e[0] for e in aligned_smc):
        raw_score += 0.2

    score = round(raw_score, 2)

    if score < MINIMUM_SCORE:
        return None

    names = ([p[0] for p in active_patterns]
             + [e[0] for e in active_smc])
    reason = " + ".join(names[:8])

    return TradeSetup(
        symbol=symbol,
        direction=trend,
        entry=entry,
        stop_loss=stop_loss,
        take_profit=take_profit,
        atr=atr,
        score=score,
        reason=reason,
        smc_events=active_smc,
    )


# ============================================================
# TRADE JOURNAL
# ============================================================

class TradeJournal:

    FIELDS = [
        "timestamp", "event", "symbol", "direction",
        "entry", "sl", "tp", "volume", "score",
        "reason", "risk_money", "ticket", "pnl"
    ]

    def __init__(self, path):
        self.path = path
        if not os.path.exists(path):
            try:
                with open(path, "w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerow(self.FIELDS)
            except Exception as error:
                logger.warning("TradeJournal init : %s", error)

    def _write(self, row):
        try:
            with open(self.path, "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(row)
        except Exception as error:
            logger.warning("TradeJournal write : %s", error)

    def log_open(self, setup, volume, risk_money, ticket):
        self._write([
            datetime.now().isoformat(timespec="seconds"),
            "OPEN", setup.symbol, setup.direction,
            f"{setup.entry:.5f}", f"{setup.stop_loss:.5f}",
            f"{setup.take_profit:.5f}", f"{volume:.4f}",
            f"{setup.score:.2f}", setup.reason,
            f"{risk_money:.2f}", ticket, ""
        ])

    def log_close(self, deal):
        pnl = float(deal.profit) + float(deal.commission) + float(deal.swap)
        self._write([
            datetime.now().isoformat(timespec="seconds"),
            "CLOSE", deal.symbol, "",
            "", "", "", "", "", "",
            "", deal.position_id, f"{pnl:.2f}"
        ])

    def log_event(self, event, symbol, ticket="", pnl=""):
        self._write([
            datetime.now().isoformat(timespec="seconds"),
            event, symbol, "", "", "", "", "", "", "", "", ticket, pnl
        ])


# ============================================================
# RISK CONTROLLER (v12)
# ============================================================

class RiskController:

    def __init__(self, path, magic):
        self.path = path
        self.magic = magic
        self.state = load_json(path, {
            "peak_equity_day": {"date": None, "peak": 0.0},
            "consecutive_losses": 0,
            "blocked_until": 0.0,
            "block_reason": "",
            "history_cache": {"ts": 0.0, "daily_pnl": 0.0, "weekly_pnl": 0.0},
        })

    def save(self):
        save_json(self.path, self.state)

    def _get_daily_weekly_pnl(self):
        now = time.time()
        cache = self.state.get("history_cache", {})
        if now - float(cache.get("ts", 0)) < 30:
            return (float(cache.get("daily_pnl", 0.0)),
                    float(cache.get("weekly_pnl", 0.0)))

        current = datetime.now()
        day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = day_start - timedelta(days=day_start.weekday())

        daily_pnl = 0.0
        weekly_pnl = 0.0

        deals_day = mt5.history_deals_get(day_start, current)
        if deals_day:
            for d in deals_day:
                if d.magic != self.magic:
                    continue
                if d.entry not in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY):
                    continue
                daily_pnl += (float(d.profit) + float(d.commission)
                              + float(d.swap))

        deals_week = mt5.history_deals_get(week_start, current)
        if deals_week:
            for d in deals_week:
                if d.magic != self.magic:
                    continue
                if d.entry not in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY):
                    continue
                weekly_pnl += (float(d.profit) + float(d.commission)
                               + float(d.swap))

        self.state["history_cache"] = {
            "ts": now, "daily_pnl": daily_pnl, "weekly_pnl": weekly_pnl
        }
        self.save()
        return daily_pnl, weekly_pnl

    def _update_peak_equity(self, equity):
        today = datetime.now().strftime("%Y-%m-%d")
        peak_info = self.state.get(
            "peak_equity_day", {"date": None, "peak": 0.0}
        )
        if peak_info.get("date") != today:
            peak_info = {"date": today, "peak": float(equity)}
        else:
            peak_info["peak"] = max(float(peak_info["peak"]), float(equity))
        self.state["peak_equity_day"] = peak_info
        return peak_info["peak"]

    def _recalc_consecutive_losses(self):
        now = datetime.now()
        start = now - timedelta(days=7)
        deals = mt5.history_deals_get(start, now)
        if not deals:
            self.state["consecutive_losses"] = 0
            self.save()
            return 0

        closing = [
            d for d in deals
            if d.magic == self.magic
            and d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY)
        ]
        closing.sort(key=lambda x: x.time)

        streak = 0
        for d in reversed(closing):
            pnl = float(d.profit) + float(d.commission) + float(d.swap)
            if pnl < 0:
                streak += 1
            else:
                break

        self.state["consecutive_losses"] = streak
        self.save()
        return streak

    def check_block(self, account):
        if float(self.state.get("blocked_until", 0.0)) > time.time():
            return True, f"Cooldown: {self.state.get('block_reason', '')}"

        balance = float(account.balance)
        equity = float(account.equity)

        if DAILY_LOSS_LIMIT_PCT > 0 and balance > 0:
            daily_pnl, _ = self._get_daily_weekly_pnl()
            if daily_pnl < 0:
                loss_pct = abs(daily_pnl) / balance * 100.0
                if loss_pct >= DAILY_LOSS_LIMIT_PCT:
                    return True, (
                        f"Daily loss {loss_pct:.2f}% "
                        f">= {DAILY_LOSS_LIMIT_PCT:.2f}%"
                    )

        if WEEKLY_LOSS_LIMIT_PCT > 0 and balance > 0:
            _, weekly_pnl = self._get_daily_weekly_pnl()
            if weekly_pnl < 0:
                loss_pct = abs(weekly_pnl) / balance * 100.0
                if loss_pct >= WEEKLY_LOSS_LIMIT_PCT:
                    return True, (
                        f"Weekly loss {loss_pct:.2f}% "
                        f">= {WEEKLY_LOSS_LIMIT_PCT:.2f}%"
                    )

        if INTRADAY_DD_KILL_PCT > 0:
            peak = self._update_peak_equity(equity)
            if peak > 0:
                dd = (peak - equity) / peak * 100.0
                if dd >= INTRADAY_DD_KILL_PCT:
                    return True, (
                        f"Intraday DD {dd:.2f}% "
                        f">= {INTRADAY_DD_KILL_PCT:.2f}%"
                    )

        if MAX_CONSEC_LOSSES > 0:
            streak = self._recalc_consecutive_losses()
            if streak >= MAX_CONSEC_LOSSES:
                block_until = time.time() + CONSEC_LOSS_COOLDOWN_MIN * 60
                self.state["blocked_until"] = block_until
                self.state["block_reason"] = f"{streak} consecutive losses"
                self.state["consecutive_losses"] = 0
                self.save()
                return True, (
                    f"{streak} consecutive losses -> cooldown "
                    f"{CONSEC_LOSS_COOLDOWN_MIN:.0f}min"
                )

        return False, "OK"

    def get_effective_risk_percent(self, base_risk, atr, price):
        if not VOL_TARGETING_CFG.get("enabled", False):
            return base_risk
        if atr <= 0 or price <= 0:
            return base_risk

        current_vol = atr / price
        target_vol = float(VOL_TARGETING_CFG.get("target_relative_vol", 0.005))
        min_scalar = float(VOL_TARGETING_CFG.get("min_scalar", 0.5))
        max_scalar = float(VOL_TARGETING_CFG.get("max_scalar", 1.5))

        if current_vol <= 0 or target_vol <= 0:
            return base_risk

        scalar = target_vol / current_vol
        scalar = max(min_scalar, min(max_scalar, scalar))
        effective = base_risk * scalar

        logger.debug(
            "Vol targeting | cur=%.4f tgt=%.4f scalar=%.2f risk=%.2f%%",
            current_vol, target_vol, scalar, effective
        )
        return effective


# ============================================================
# RISK MANAGER
# ============================================================

class RiskManager:

    def __init__(self, risk_controller):
        self.rc = risk_controller

    def get_positions(self):
        positions = mt5.positions_get()
        if positions is None:
            return []
        return list(positions)

    def calculate_position_risk(self, position):
        if position.sl <= 0:
            return None

        order_type = (
            mt5.ORDER_TYPE_BUY
            if position.type == mt5.POSITION_TYPE_BUY
            else mt5.ORDER_TYPE_SELL
        )
        result = mt5.order_calc_profit(
            order_type, position.symbol, position.volume,
            position.price_open, position.sl
        )
        if result is None:
            return None
        return abs(float(result))

    def total_open_risk(self, equity):
        if equity <= 0:
            return None

        total = 0.0
        unknown = 0
        for position in self.get_positions():
            risk = self.calculate_position_risk(position)
            if risk is None:
                if position.sl <= 0:
                    unknown += 1
                    continue
                return None
            total += risk

        if unknown > 0:
            logger.warning(
                "%d position(s) sans SL : risque sous-estime", unknown
            )
        return total / equity * 100.0

    def calculate_volume(self, setup, account, info):
        if account is None or info is None:
            return 0.0

        risk_base = min(float(account.balance), float(account.equity))
        if risk_base <= 0:
            return 0.0

        effective_risk = self.rc.get_effective_risk_percent(
            RISK_PER_TRADE, setup.atr, setup.entry
        )
        risk_money = risk_base * effective_risk / 100.0

        order_type = (
            mt5.ORDER_TYPE_BUY
            if setup.direction == "BUY"
            else mt5.ORDER_TYPE_SELL
        )
        loss = mt5.order_calc_profit(
            order_type, setup.symbol, 1.0,
            setup.entry, setup.stop_loss
        )
        if loss is None or abs(float(loss)) <= 0:
            return 0.0

        raw_volume = risk_money / abs(float(loss))

        step = float(info.volume_step)
        minimum = float(info.volume_min)
        maximum = float(info.volume_max)
        if step <= 0:
            return 0.0

        volume = np.floor(raw_volume / step) * step
        volume = min(volume, maximum)
        if volume < minimum:
            return 0.0

        decimals = max(0, len(str(step).split(".")[-1].rstrip("0")))
        return round(float(volume), decimals)

    def can_open(self, symbol, account):

        blocked, reason = self.rc.check_block(account)
        if blocked:
            return False, reason

        positions = self.get_positions()
        if len(positions) >= MAX_POSITIONS:
            return False, "Nombre maximum de positions atteint"

        if any(p.symbol == symbol for p in positions):
            return False, "Une position existe deja sur ce symbole"

        total_risk = self.total_open_risk(float(account.equity))
        if total_risk is None:
            return False, "Risque global impossible a calculer"

        if total_risk + RISK_PER_TRADE > MAX_TOTAL_RISK:
            return False, "Limite du risque global atteinte"

        return True, "OK"


# ============================================================
# EXECUTION DES ORDRES
# [V12.3] : filling_candidates(symbol) interroge le broker
# ============================================================

def filling_candidates(symbol):
    """[V12.3] Retourne les modes de filling supportes par le symbole.

    MT5 expose un bitmask dans symbol_info.filling_mode :
    - SYMBOL_FILLING_FOK    = 1
    - SYMBOL_FILLING_IOC    = 2
    - SYMBOL_FILLING_RETURN = 4

    Sur Deriv synthetics, c'est souvent FOK seul qui est supporte.
    Tenter un mode non supporte retourne retcode=10030 et fait perdre
    un tour de boucle.
    """
    info = mt5.symbol_info(symbol)
    candidates = []

    if info is not None:
        fm = int(info.filling_mode)
        if fm & 1:
            candidates.append(mt5.ORDER_FILLING_FOK)
        if fm & 2:
            candidates.append(mt5.ORDER_FILLING_IOC)
        if fm & 4:
            candidates.append(mt5.ORDER_FILLING_RETURN)

    if not candidates:
        # Fallback : si le broker ne renvoie pas le bitmask, on tente FOK
        # puis IOC (les plus courants en market execution).
        logger.warning(
            "%s : filling_mode non lisible, fallback FOK/IOC", symbol
        )
        candidates = [mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_IOC]

    return candidates


def order_check_ok(check):
    return check is not None and getattr(check, "retcode", None) == 0


def _send_order_with_retries(symbol, request_builder):
    """[V12.3] : prend le symbole en parametre pour interroger le
    filling_mode du broker."""

    last_result = None
    fillings = filling_candidates(symbol)

    logger.debug(
        "%s : filling modes candidats = %s", symbol, fillings
    )

    for filling in fillings:
        for attempt in range(ORDER_RETRY_MAX):
            request = request_builder(filling)

            check = mt5.order_check(request)
            if not order_check_ok(check):
                logger.warning(
                    "Order check refuse | filling=%s retcode=%s comment=%s",
                    filling,
                    getattr(check, "retcode", None),
                    getattr(check, "comment", "")
                )
                break

            result = mt5.order_send(request)
            if result is None:
                logger.error("order_send None : %s", mt5.last_error())
                time.sleep(ORDER_RETRY_DELAY_S)
                continue

            if result.retcode in (
                mt5.TRADE_RETCODE_DONE,
                mt5.TRADE_RETCODE_DONE_PARTIAL
            ):
                return True, result

            if result.retcode == mt5.TRADE_RETCODE_REQUOTE:
                logger.warning("Requote -> retry %d", attempt + 1)
                last_result = result
                time.sleep(ORDER_RETRY_DELAY_S)
                continue

            if result.retcode == mt5.TRADE_RETCODE_INVALID_FILL:
                last_result = result
                break

            # [V12.3] Retcode 10027 = AutoTrading desactive cote client
            if result.retcode == mt5.TRADE_RETCODE_CLIENT_DISABLES_AT:
                logger.error(
                    "=" * 60
                )
                logger.error(
                    "AutoTrading est DESACTIVE dans MetaTrader 5 !"
                )
                logger.error(
                    "Aucun ordre ne sera envoye tant que ce n'est pas active."
                )
                logger.error(
                    "-> Clique sur 'AutoTrading' dans la barre MT5"
                )
                logger.error(
                    "-> Outils > Options > Expert Advisors : cocher"
                )
                logger.error(
                    "   'Autoriser le trading automatique'"
                )
                logger.error(
                    "=" * 60
                )
                last_result = result
                break

            last_result = result
            logger.warning(
                "Order refuse | retcode=%s comment=%s",
                result.retcode, result.comment
            )
            break

    return False, last_result


def execute_trade(setup, risk_manager, journal):

    info = mt5.symbol_info(setup.symbol)
    tick = mt5.symbol_info_tick(setup.symbol)
    account = mt5.account_info()

    if info is None or tick is None or account is None:
        return False

    allowed, reason = risk_manager.can_open(setup.symbol, account)
    if not allowed:
        logger.info("%s : entree refusee : %s", setup.symbol, reason)
        return False

    if not spread_is_valid(setup.symbol):
        return False

    is_buy = setup.direction == "BUY"
    order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL

    price = float(tick.ask if is_buy else tick.bid)
    sl_distance = abs(setup.entry - setup.stop_loss)
    if sl_distance <= 0:
        logger.warning("%s : distance SL invalide", setup.symbol)
        return False

    if is_buy:
        raw_sl = price - sl_distance
        raw_tp = price + sl_distance * REWARD_RISK
    else:
        raw_sl = price + sl_distance
        raw_tp = price - sl_distance * REWARD_RISK

    sl = round(raw_sl, info.digits)
    tp = round(raw_tp, info.digits)

    volume_setup = TradeSetup(
        symbol=setup.symbol, direction=setup.direction,
        entry=price, stop_loss=sl, take_profit=tp,
        atr=setup.atr, score=setup.score, reason=setup.reason,
    )
    volume = risk_manager.calculate_volume(volume_setup, account, info)
    if volume <= 0:
        logger.warning("%s : volume invalide apres ancrage", setup.symbol)
        return False

    minimum_distance = float(info.trade_stops_level) * float(info.point)
    if (abs(price - sl) < minimum_distance
            or abs(price - tp) < minimum_distance):
        logger.warning("%s : SL ou TP trop proche du prix", setup.symbol)
        return False

    order_risk = mt5.order_calc_profit(
        order_type, setup.symbol, volume, price, sl
    )
    risk_money = abs(float(order_risk)) if order_risk is not None else 0.0

    def _build(filling):
        return {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": setup.symbol,
            "volume": volume,
            "type": order_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": DEVIATION,
            "magic": MAGIC,
            "comment": "SyntheticEA_V12",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling,
        }

    success, result = _send_order_with_retries(setup.symbol, _build)

    if success and result is not None:
        logger.info(
            "Position ouverte | %s | %s | volume=%.4f | score=%.2f | "
            "entry=%.5f sl=%.5f tp=%.5f",
            setup.symbol, setup.direction, volume, setup.score,
            price, sl, tp
        )
        telegram_send(
            (
                f"OUVERTURE {setup.direction}\n"
                f"Symbole : {setup.symbol}\n"
                f"Volume : {volume}\n"
                f"Prix : {result.price}\n"
                f"SL : {sl}\n"
                f"TP : {tp}\n"
                f"Score : {setup.score:.2f}\n"
                f"Confluences : {setup.reason}"
            ),
            "open"
        )
        journal.log_open(volume_setup, volume, risk_money,
                         getattr(result, "order", ""))
        return True

    return False


# ============================================================
# GESTION DES POSITIONS
# ============================================================

class PositionManager:

    def __init__(self, path, journal, risk_controller):
        self.path = path
        self.journal = journal
        self.rc = risk_controller

        self.state = load_json(path, {"items": {}})
        if not isinstance(self.state, dict):
            self.state = {"items": {}}
        if not isinstance(self.state.get("items"), dict):
            self.state["items"] = {}
        self.save()

    def save(self):
        save_json(self.path, self.state)

    def get_key(self, position):
        return str(position.ticket)

    def get_item(self, position):
        key = self.get_key(position)
        if key not in self.state["items"]:
            initial_sl = float(position.sl) if position.sl > 0 else 0.0
            self.state["items"][key] = {
                "symbol": position.symbol,
                "initial_sl": initial_sl,
                "initial_risk": (
                    abs(float(position.price_open) - initial_sl)
                    if initial_sl > 0 else 0.0
                ),
                "partial_done": False,
            }
            self.save()
        return self.state["items"][key]

    def modify_sl(self, position, new_sl):

        info = mt5.symbol_info(position.symbol)
        tick = mt5.symbol_info_tick(position.symbol)
        if info is None or tick is None:
            return False

        new_sl = round(float(new_sl), info.digits)
        is_buy = position.type == mt5.POSITION_TYPE_BUY

        min_move = float(info.point) * MIN_SL_MOVE_POINTS
        if abs(new_sl - float(position.sl)) < min_move:
            return False

        if is_buy:
            if new_sl <= position.sl or new_sl >= tick.bid:
                return False
        else:
            if ((position.sl > 0 and new_sl >= position.sl)
                    or new_sl <= tick.ask):
                return False

        minimum_distance = float(info.trade_stops_level) * float(info.point)
        market_price = tick.bid if is_buy else tick.ask
        if abs(market_price - new_sl) < minimum_distance:
            return False

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": position.ticket,
            "symbol": position.symbol,
            "sl": new_sl,
            "tp": position.tp,
        }

        result = mt5.order_send(request)
        if result is not None and result.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info(
                "SL mis a jour | %s | ticket=%s | SL=%s",
                position.symbol, position.ticket, new_sl
            )
            telegram_send(
                (
                    f"STOP LOSS MIS A JOUR\n"
                    f"Symbole : {position.symbol}\n"
                    f"Nouveau SL : {new_sl}"
                ),
                "sl_update"
            )
            self.journal.log_event("SL_UPDATE", position.symbol,
                                   ticket=position.ticket)
            return True

        if result is not None:
            logger.warning("Modif SL refusee : %s", result.comment)
        return False

    def close_partial(self, position):

        info = mt5.symbol_info(position.symbol)
        tick = mt5.symbol_info_tick(position.symbol)
        if info is None or tick is None:
            return False

        percent = float(MANAGEMENT.get("partial_close_percent", 40))
        step = float(info.volume_step)
        minimum = float(info.volume_min)
        if step <= 0:
            return False

        close_volume = (
            np.floor((position.volume * percent / 100.0) / step) * step
        )
        remaining = position.volume - close_volume

        if close_volume < minimum or remaining < minimum:
            logger.info(
                "%s : volume insuffisant pour cloture partielle.",
                position.symbol
            )
            return False

        is_buy = position.type == mt5.POSITION_TYPE_BUY
        order_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
        price = float(tick.bid if is_buy else tick.ask)

        decimals = max(0, len(str(step).split(".")[-1].rstrip("0")))
        close_volume = round(float(close_volume), decimals)

        def _build(filling):
            return {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": position.ticket,
                "symbol": position.symbol,
                "volume": close_volume,
                "type": order_type,
                "price": price,
                "deviation": DEVIATION,
                "magic": MAGIC,
                "comment": "SyntheticEA_V12_Partial",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling,
            }

        success, result = _send_order_with_retries(
            position.symbol, _build
        )

        if success:
            logger.info(
                "Cloture partielle | %s | volume=%.4f",
                position.symbol, close_volume
            )
            telegram_send(
                (
                    f"CLOTURE PARTIELLE\n"
                    f"Symbole : {position.symbol}\n"
                    f"Volume ferme : {close_volume}"
                ),
                "partial_close"
            )
            self.journal.log_event("PARTIAL", position.symbol,
                                   ticket=position.ticket)
            return True

        return False

    def manage_position(self, position):

        item = self.get_item(position)
        initial_risk = float(item.get("initial_risk", 0))
        if initial_risk <= 0:
            return

        tick = mt5.symbol_info_tick(position.symbol)
        if tick is None:
            return

        is_buy = position.type == mt5.POSITION_TYPE_BUY
        current_price = float(tick.bid if is_buy else tick.ask)
        profit_distance = (
            current_price - position.price_open
            if is_buy
            else position.price_open - current_price
        )
        current_r = profit_distance / initial_risk

        partial_trigger = float(
            MANAGEMENT.get("partial_close_at_r", 1.0)
        )
        if (not item.get("partial_done", False)
                and current_r >= partial_trigger):
            if self.close_partial(position):
                item["partial_done"] = True
                self.save()

        refreshed = mt5.positions_get(ticket=position.ticket)
        if refreshed:
            position = refreshed[0]
            if not refreshed:
                return

        if MANAGEMENT.get("breakeven_enabled", True):
            trigger = float(MANAGEMENT.get("breakeven_at_r", 1.0))
            offset = float(MANAGEMENT.get("breakeven_offset_r", 0.05))

            if current_r >= trigger:
                if is_buy:
                    new_sl = position.price_open + initial_risk * offset
                else:
                    new_sl = position.price_open - initial_risk * offset
                self.modify_sl(position, new_sl)

        if MANAGEMENT.get("trailing_enabled", True):
            trailing_start = float(
                MANAGEMENT.get("trailing_start_r", 1.5)
            )
            if current_r >= trailing_start:
                m15 = get_rates(position.symbol, mt5.TIMEFRAME_M15, 120)
                if m15 is not None:
                    atr = calculate_atr(m15)
                    if atr is not None:
                        multiplier = float(
                            MANAGEMENT.get("trailing_atr_multiplier", 1.5)
                        )
                        distance = atr * multiplier
                        new_sl = (
                            current_price - distance if is_buy
                            else current_price + distance
                        )
                        self.modify_sl(position, new_sl)

    def manage(self):
        positions = mt5.positions_get()
        if positions is None:
            return

        active_keys = set()
        for position in positions:
            if position.magic != MAGIC:
                continue
            key = self.get_key(position)
            active_keys.add(key)
            try:
                self.manage_position(position)
            except Exception:
                logger.exception(
                    "Erreur gestion position %s", position.ticket
                )

        for key in list(self.state["items"].keys()):
            if key not in active_keys:
                del self.state["items"][key]

        self.save()


# ============================================================
# SURVEILLANCE DES TRANSACTIONS
# ============================================================

class DealMonitor:

    def __init__(self, magic, journal, risk_controller):
        self.magic = magic
        self.journal = journal
        self.rc = risk_controller
        self.last_check = datetime.now() - timedelta(seconds=30)
        self.seen_deals = set()

    def poll(self):
        now = datetime.now()
        deals = mt5.history_deals_get(
            self.last_check - timedelta(seconds=2), now
        )
        self.last_check = now
        if deals is None:
            return

        for deal in deals:
            if deal.ticket in self.seen_deals:
                continue
            self.seen_deals.add(deal.ticket)

            if deal.magic != self.magic:
                continue
            if deal.entry not in (
                mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY
            ):
                continue

            profit = (float(deal.profit)
                      + float(deal.commission)
                      + float(deal.swap))

            message = (
                f"POSITION FERMEE\n"
                f"Symbole : {deal.symbol}\n"
                f"Resultat : {profit:.2f}\n"
                f"Ticket : {deal.position_id}"
            )
            logger.info(message.replace("\n", " | "))
            telegram_send(message, "close")
            self.journal.log_close(deal)
            self.rc.state["history_cache"] = {"ts": 0.0,
                                              "daily_pnl": 0.0,
                                              "weekly_pnl": 0.0}
            self.rc.save()

        if len(self.seen_deals) > 5000:
            self.seen_deals = set(list(self.seen_deals)[-1000:])


# ============================================================
# FILTRE SPREAD
# ============================================================

def spread_is_valid(symbol):
    config = CONFIG["symbols"].get(symbol, {})
    maximum = float(config.get("max_spread_price", 0))
    if maximum <= 0:
        return True

    info = mt5.symbol_info(symbol)
    tick = mt5.symbol_info_tick(symbol)
    if info is None or tick is None:
        return False

    spread = float(tick.ask - tick.bid)
    if spread > maximum:
        logger.info("%s : spread trop eleve %.5f", symbol, spread)
        return False
    return True


# ============================================================
# HEARTBEAT DIAGNOSTIC
# ============================================================

def log_heartbeat(active_symbols):

    account = mt5.account_info()
    if account is None:
        logger.warning("HEARTBEAT | account_info=None (MT5 perdu ?)")
        return

    positions = mt5.positions_get() or []
    mt5_positions = [p for p in positions if p.magic == MAGIC]

    # [V12.3] Statut AutoTrading dans le heartbeat
    terminal = mt5.terminal_info()
    auto_status = (
        "ON" if terminal is not None and terminal.trade_allowed
        else "OFF"
    )

    logger.info("=" * 60)
    logger.info(
        "HEARTBEAT | equity=%.2f balance=%.2f | positions_total=%d (EA=%d) | AutoTrading=%s",
        account.equity, account.balance,
        len(positions), len(mt5_positions), auto_status
    )

    for symbol in active_symbols:
        try:
            trends = {}
            for tf_name in ("D1", "H4", "H1"):
                data = get_rates(symbol, TIMEFRAMES[tf_name])
                trends[tf_name] = (
                    get_trend(data) if data is not None else "NO_DATA"
                )

            m15 = get_rates(symbol, mt5.TIMEFRAME_M15)
            if m15 is None:
                logger.info("  %s | M15 NO_DATA", symbol)
                continue

            atr = calculate_atr(m15)
            rsi = calculate_rsi(get_array(m15, "close"))

            patterns = detect_chart_patterns(m15, atr) if atr else []

            temp_state = SignalState(None, dry_run=True)
            bar_time = int(m15[-1]["time"])
            smc = (
                detect_smc(symbol, m15, atr, temp_state, bar_time)
                if atr else []
            )

            tick = mt5.symbol_info_tick(symbol)
            spread = (tick.ask - tick.bid) if tick else 0.0
            price = (tick.bid if tick else 0.0)

            trend = get_multi_timeframe_trend(symbol)

            aligned_p, aligned_s = [], []
            if trend in ("BUY", "SELL"):
                aligned_p = [p for p in patterns if p[1] == trend]
                aligned_s = [s for s in smc if s[1] == trend]

            logger.info(
                "  %s | price=%.2f spread=%.2f",
                symbol, price, spread
            )
            logger.info(
                "    D1=%s H4=%s H1=%s | trend=%s",
                trends["D1"], trends["H4"], trends["H1"],
                trend if trend else "NO_DATA"
            )
            logger.info(
                "    ATR=%.2f RSI=%.1f | patterns=%d smc=%d",
                atr if atr else 0.0, rsi if rsi else 0.0,
                len(patterns), len(smc)
            )

            m5_status = "N/A"
            potential_score = 0.0
            if trend in ("BUY", "SELL"):
                m5 = get_rates(symbol, mt5.TIMEFRAME_M5)
                if m5 is not None:
                    m5_confirmed = detect_candle_confirmation(m5, trend)
                    m5_status = "OUI" if m5_confirmed else "NON"

                    pattern_triggers = {
                        "HEAD_AND_SHOULDERS", "INVERSE_HEAD_AND_SHOULDERS",
                        "DOUBLE_TOP", "DOUBLE_BOTTOM",
                        "ASCENDING_TRIANGLE", "DESCENDING_TRIANGLE",
                        "SYMMETRICAL_TRIANGLE",
                        "BULL_FLAG", "BEAR_FLAG", "BULL_PENNANT", "BEAR_PENNANT",
                        "RISING_WEDGE", "FALLING_WEDGE", "CUP_AND_HANDLE"
                    }
                    smc_triggers = {
                        "BOS_BULLISH", "BOS_BEARISH",
                        "CHOCH_BULLISH", "CHOCH_BEARISH",
                        "LIQUIDITY_SWEEP_HIGH", "LIQUIDITY_SWEEP_LOW"
                    }
                    active_p = [p for p in aligned_p if p[0] in pattern_triggers]
                    active_s = [s for s in aligned_s if s[0] in smc_triggers]

                    if active_p or active_s:
                        raw = 1.5
                        raw += 1.0 if m5_confirmed else 0.0
                        raw += min(2.0, 0.8 * len(active_p))
                        raw += min(2.0, 0.8 * len(active_s))
                        if any(e[0].startswith("BOS") or e[0].startswith("CHOCH")
                               for e in aligned_s):
                            raw += 0.4
                        if any("FVG" in e[0] or "ORDER_BLOCK" in e[0]
                               for e in aligned_s):
                            raw += 0.3
                        if any("PREMIUM" in e[0] or "DISCOUNT" in e[0]
                               for e in aligned_s):
                            raw += 0.2
                        potential_score = round(raw, 2)

                logger.info(
                    "    alignes -> patterns=%s smc=%s",
                    [p[0] for p in aligned_p][:4] if aligned_p else "[]",
                    [s[0] for s in aligned_s][:4] if aligned_s else "[]"
                )
                logger.info(
                    "    M5_confirmed=%s | score_potentiel=%.2f (seuil %.2f)",
                    m5_status, potential_score, MINIMUM_SCORE
                )
            else:
                logger.info(
                    "    alignes -> AUCUN (trend non aligne ou NO_DATA)"
                )

        except Exception:
            logger.exception("HEARTBEAT error %s", symbol)

    logger.info("=" * 60)


# ============================================================
# TRAITEMENT D'UN SYMBOLE
# ============================================================

last_signal_bars = {}
last_attempt_bar = {}
last_attempt_time = {}


def get_current_m15_bar_time(symbol):
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M15, 0, 1)
    if rates is None or len(rates) == 0:
        return None
    return int(rates[0]["time"])


def process_symbol(symbol, risk_manager, signal_state, journal):

    global _autotrading_warned

    # [V12.3] Skip rapide si AutoTrading off (log une seule fois)
    terminal = mt5.terminal_info()
    if terminal is None or not terminal.trade_allowed:
        if not _autotrading_warned:
            logger.error(
                "AutoTrading DESACTIVE dans MT5 -> analyse suspendue. "
                "Activez AutoTrading pour reprendre."
            )
            _autotrading_warned = True
        return
    else:
        if _autotrading_warned:
            logger.info(
                "AutoTrading REACTIVE -> analyse reprise."
            )
            _autotrading_warned = False

    if not spread_is_valid(symbol):
        return

    bar_time = get_current_m15_bar_time(symbol)
    if bar_time is None:
        return

    if last_signal_bars.get(symbol) == bar_time:
        return

    if last_attempt_bar.get(symbol) == bar_time:
        if time.monotonic() - last_attempt_time.get(symbol, 0) < 30:
            return

    setup = build_signal(symbol, signal_state)
    if setup is None:
        return

    last_attempt_bar[symbol] = bar_time
    last_attempt_time[symbol] = time.monotonic()

    logger.info(
        "SIGNAL V12 | %s | %s | score=%.2f | %s",
        setup.symbol, setup.direction, setup.score, setup.reason
    )

    success = execute_trade(setup, risk_manager, journal)
    if success:
        last_signal_bars[symbol] = bar_time

        if setup.smc_events:
            for ev in setup.smc_events:
                ev_type = ev[0]
                ev_dir = ev[1]
                ev_level = ev[2]

                if "BOS" in ev_type:
                    side = "high" if ev_dir == "BUY" else "low"
                    signal_state.mark_level_broken(symbol, side, ev_level)

                if "CHOCH" in ev_type:
                    signal_state.mark_choch(symbol, ev_dir, bar_time)

                if "SWEEP" in ev_type:
                    signal_state.mark_sweep(symbol, ev_dir, bar_time)

            signal_state.save()


# ============================================================
# RESUME JOURNALIER
# ============================================================

def send_daily_summary():

    now = datetime.now()
    start = datetime(now.year, now.month, now.day)
    deals = mt5.history_deals_get(start, now)
    if deals is None:
        return

    total_profit = 0.0
    total_trades = 0
    for deal in deals:
        if deal.magic != MAGIC:
            continue
        if deal.entry not in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY):
            continue
        total_profit += (float(deal.profit)
                         + float(deal.commission)
                         + float(deal.swap))
        total_trades += 1

    account = mt5.account_info()
    equity = account.equity if account is not None else 0

    message = (
        f"RESUME JOURNALIER\n"
        f"Date : {now:%d/%m/%Y}\n"
        f"Transactions fermees : {total_trades}\n"
        f"Resultat : {total_profit:.2f}\n"
        f"Equity : {equity:.2f}"
    )
    telegram_send(message, "daily_summary")


# ============================================================
# BOUCLE PRINCIPALE
# ============================================================

def run_ea():

    connect_mt5()

    active_symbols = []
    for symbol, symbol_config in CONFIG["symbols"].items():
        if not symbol_config.get("enabled", False):
            continue
        if ensure_symbol(symbol):
            active_symbols.append(symbol)

    if not active_symbols:
        raise RuntimeError("Aucun symbole actif dans config.json.")

    journal = TradeJournal(JOURNAL_PATH)
    risk_controller = RiskController(RISK_STATE_PATH, MAGIC)
    risk_manager = RiskManager(risk_controller)
    position_manager = PositionManager(STATE_PATH, journal, risk_controller)
    signal_state = SignalState(SIGNAL_STATE_PATH)
    deal_monitor = DealMonitor(MAGIC, journal, risk_controller)

    # [V12.3] Log les filling modes supportes par chaque symbole
    for symbol in active_symbols:
        modes = filling_candidates(symbol)
        logger.info("Filling supporte %s : %s", symbol, modes)

    logger.info("=" * 60)
    logger.info("VOLATILITY SYNTHETIC EA V12.3 DEMARRE")
    logger.info("Contexte : D1 / H4 / H1")
    logger.info("Figures chartistes + SMC : M15")
    logger.info("Confirmation : M5")
    logger.info("Symboles : %s", ", ".join(active_symbols))
    logger.info("Risque/trade : %.2f%%", RISK_PER_TRADE)
    logger.info("Risque global max : %.2f%%", MAX_TOTAL_RISK)
    logger.info("Positions max : %s", MAX_POSITIONS)
    logger.info("Score min : %.2f", MINIMUM_SCORE)
    logger.info("Daily loss limit : %.2f%%", DAILY_LOSS_LIMIT_PCT)
    logger.info("Weekly loss limit : %.2f%%", WEEKLY_LOSS_LIMIT_PCT)
    logger.info("Intraday DD kill : %.2f%%", INTRADAY_DD_KILL_PCT)
    logger.info("Max consec losses : %s", MAX_CONSEC_LOSSES)
    logger.info("Vol targeting : %s",
                VOL_TARGETING_CFG.get("enabled", False))
    logger.info("Heartbeat : %.0fs", HEARTBEAT_SECONDS)
    logger.info("Anti-collant : APRES TRADE (V12.2)")
    logger.info("Filling mode : interroge broker (V12.3)")
    logger.info("=" * 60)

    telegram_send(
        (
            "VOLATILITY SYNTHETIC EA V12.3 DEMARRE\n"
            f"Symboles : {', '.join(active_symbols)}\n"
            f"Risque/trade : {RISK_PER_TRADE}%\n"
            f"Risque global : {MAX_TOTAL_RISK}%"
        ),
        "lifecycle"
    )

    last_daily_summary = datetime.now().date()
    last_history_poll = 0.0
    last_heartbeat = 0.0
    history_interval = float(
        TELEGRAM.get("poll_history_seconds", 10)
    )

    try:
        while True:
            try:
                terminal = mt5.terminal_info()
                account = mt5.account_info()

                if terminal is None or account is None:
                    logger.error("Connexion MT5 perdue. Reconnexion...")
                    mt5.shutdown()
                    time.sleep(5)
                    connect_mt5()
                    invalidate_rate_cache()
                    for symbol in active_symbols:
                        ensure_symbol(symbol)
                    continue

                position_manager.manage()

                if (time.monotonic() - last_history_poll
                        >= history_interval):
                    deal_monitor.poll()
                    last_history_poll = time.monotonic()

                for symbol in active_symbols:
                    try:
                        process_symbol(symbol, risk_manager,
                                       signal_state, journal)
                    except Exception:
                        logger.exception(
                            "Erreur analyse symbole %s", symbol
                        )

                if (time.monotonic() - last_heartbeat
                        >= HEARTBEAT_SECONDS):
                    log_heartbeat(active_symbols)
                    last_heartbeat = time.monotonic()

                current_date = datetime.now().date()
                if current_date != last_daily_summary:
                    send_daily_summary()
                    last_daily_summary = current_date

                time.sleep(POLL_SECONDS)

            except KeyboardInterrupt:
                raise
            except Exception as error:
                logger.exception("Erreur boucle principale : %s", error)
                telegram_send(f"ERREUR EA : {error}", "errors")
                time.sleep(5)

    except KeyboardInterrupt:
        logger.info("Arret demande par l'utilisateur.")

    finally:
        logger.info("Arret de l'EA V12.3.")
        telegram_send("VOLATILITY SYNTHETIC EA V12.3 ARRETE", "lifecycle")
        mt5.shutdown()


# ============================================================
# POINT D'ENTREE
# ============================================================

if __name__ == "__main__":
    try:
        run_ea()
    except Exception as error:
        logger.critical("Demarrage impossible : %s", error)
        logger.critical(traceback.format_exc())
        telegram_send(f"ERREUR DEMARRAGE EA V12.3 : {error}", "errors")
        try:
            mt5.shutdown()
        except Exception:
            pass
        sys.exit(1)