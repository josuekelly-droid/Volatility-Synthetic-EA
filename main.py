
# ============================================================
# VOLATILITY SYNTHETIC EA V11
# MetaTrader 5 - Deriv Synthetic Indices
#
# CONTEXTE : D1 / H4 / H1
# SETUP    : M15 (Chart Patterns + Smart Money Concepts)
# CONFIRM. : M5
#
# CHART PATTERNS :
# - Head and Shoulders
# - Inverse Head and Shoulders
# - Double Top / Double Bottom
# - Ascending / Descending / Symmetrical Triangles
# - Bull Flag / Bear Flag
# - Bull Pennant / Bear Pennant
# - Rising Wedge / Falling Wedge
# - Cup and Handle
#
# SMC :
# - BOS / CHoCH
# - Bullish / Bearish Order Blocks
# - Fair Value Gaps
# - Liquidity Sweeps
# - Equal Highs / Equal Lows
# - Premium / Discount
# - Liquidity Pools
#
# GESTION :
# - Risque par trade configurable
# - Risque global maximum
# - Une position par symbole, y compris manuelle
# - Clôture partielle
# - Break-even
# - Trailing stop ATR
# - Telegram
# - Sauvegarde des positions
#
# TESTER EXCLUSIVEMENT EN DEMO AVANT TOUT USAGE REEL.
# ============================================================

import os
import sys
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
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(BASE_DIR, "ea_state_v11.json")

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
LOG_DIR = os.path.join(
    BASE_DIR,
    LOG_CONFIG.get("directory", "logs")
)
os.makedirs(LOG_DIR, exist_ok=True)

LOG_FILE = os.path.join(
    LOG_DIR,
    f"ea_v11_{datetime.now():%Y%m%d}.log"
)

logging.basicConfig(
    level=getattr(
        logging,
        LOG_CONFIG.get("level", "INFO").upper(),
        logging.INFO
    ),
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger("VOLATILITY_EA_V11")

MT5_CONFIG = CONFIG["mt5"]
STRATEGY = CONFIG["strategy"]
RISK_CONFIG = CONFIG["risk"]
EXECUTION = CONFIG["execution"]
MANAGEMENT = CONFIG["management"]
TELEGRAM = CONFIG["telegram"]

MAGIC = int(EXECUTION.get("magic", 752501))
POLL_SECONDS = float(EXECUTION.get("poll_seconds", 1.0))

BARS = max(250, int(STRATEGY.get("bars", 500)))

ATR_PERIOD = int(STRATEGY.get("atr_period", 14))
EMA_FAST = int(STRATEGY.get("ema_fast", 20))
EMA_SLOW = int(STRATEGY.get("ema_slow", 50))
RSI_PERIOD = int(STRATEGY.get("rsi_period", 14))

MINIMUM_SCORE = float(
    STRATEGY.get("minimum_score", 4.0)
)

REWARD_RISK = float(
    STRATEGY.get("reward_risk", 2.0)
)

RISK_PER_TRADE = float(
    RISK_CONFIG.get("risk_per_trade_percent", 1.0)
)

MAX_POSITIONS = int(
    RISK_CONFIG.get("max_total_positions", 2)
)

MAX_TOTAL_RISK = float(
    RISK_CONFIG.get("max_total_open_risk_percent", 2.0)
)

DEVIATION = int(
    EXECUTION.get("deviation_points", 100)
)

# Paramètres optionnels : aucune modification obligatoire
# du config.json actuel.
PATTERN_CONFIG = STRATEGY.get("patterns", {})
SMC_CONFIG = STRATEGY.get("smc", {})

TIMEFRAMES = {
    "D1": mt5.TIMEFRAME_D1,
    "H4": mt5.TIMEFRAME_H4,
    "H1": mt5.TIMEFRAME_H1,
    "M15": mt5.TIMEFRAME_M15,
    "M5": mt5.TIMEFRAME_M5
}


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
        "daily_summary": "notify_daily_summary"
    }

    option = options.get(
        notification_type,
        "notify_errors"
    )

    if not TELEGRAM.get(option, True):
        return

    try:
        url = (
            f"https://api.telegram.org/bot{token}/sendMessage"
        )

        payload = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": message
        }).encode("utf-8")

        request = urllib.request.Request(
            url,
            data=payload,
            method="POST"
        )

        with urllib.request.urlopen(
            request,
            timeout=float(
                TELEGRAM.get("request_timeout_seconds", 10)
            )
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
        timeout=int(
            MT5_CONFIG.get("timeout_ms", 60000)
        )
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
            raise ValueError(
                "Login, password et server sont nécessaires."
            )

        connected = mt5.login(
            int(login),
            password=password,
            server=server,
            timeout=int(
                MT5_CONFIG.get("timeout_ms", 60000)
            )
        )

        if not connected:
            error = mt5.last_error()
            mt5.shutdown()
            raise RuntimeError(
                f"Connexion MT5 impossible : {error}"
            )

    account = mt5.account_info()

    if account is None:
        mt5.shutdown()
        raise RuntimeError(
            "Impossible de récupérer les informations du compte."
        )

    logger.info(
        "Connexion MT5 réussie | serveur=%s | equity=%.2f",
        account.server,
        account.equity
    )

    server_name = str(account.server).lower()

    is_demo = (
        "demo" in server_name
        or "practice" in server_name
    )

    if not is_demo and not EXECUTION.get(
        "allow_live_trading", False
    ):
        mt5.shutdown()
        raise RuntimeError(
            "Compte non identifié DEMO. Trading bloqué."
        )

    return account


def ensure_symbol(symbol):

    info = mt5.symbol_info(symbol)

    if info is None:
        logger.error("Symbole indisponible : %s", symbol)
        return False

    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            logger.error(
                "Impossible d'activer le symbole : %s",
                symbol
            )
            return False

    logger.info("Symbole activé : %s", symbol)
    return True


# ============================================================
# DONNEES DE MARCHE
# ============================================================

def get_rates(symbol, timeframe, count=BARS):

    rates = mt5.copy_rates_from_pos(
        symbol,
        timeframe,
        0,
        count
    )

    if rates is None:
        return None

    if len(rates) < max(EMA_SLOW + 10, ATR_PERIOD + 10):
        return None

    # On retire la bougie en cours de formation.
    return rates[:-1]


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
        result[i] = (
            alpha * values[i]
            + (1.0 - alpha) * result[i - 1]
        )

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
        value = (
            value * (period - 1) + tr[i]
        ) / period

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

        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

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

        data = get_rates(
            symbol,
            TIMEFRAMES[tf]
        )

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

        high_window = highs[i-left:i+right+1]
        low_window = lows[i-left:i+right+1]

        if (
            highs[i] == np.max(high_window)
            and np.count_nonzero(high_window == highs[i]) == 1
        ):
            pivot_highs.append((i, float(highs[i])))

        if (
            lows[i] == np.min(low_window)
            and np.count_nonzero(low_window == lows[i]) == 1
        ):
            pivot_lows.append((i, float(lows[i])))

    return pivot_highs, pivot_lows


def near_level(a, b, tolerance):
    return abs(a - b) <= tolerance


def slope_between(p1, p2):
    return (
        (p2[1] - p1[1])
        / max(1, p2[0] - p1[0])
    )


# ============================================================
# CHART PATTERNS
# ============================================================

def detect_chart_patterns(data, atr):

    highs = get_array(data, "high")
    lows = get_array(data, "low")
    closes = get_array(data, "close")

    pivot_highs, pivot_lows = find_pivots(
        highs,
        lows,
        left=int(PATTERN_CONFIG.get("pivot_left", 3)),
        right=int(PATTERN_CONFIG.get("pivot_right", 3))
    )

    patterns = []

    if len(pivot_highs) < 2 or len(pivot_lows) < 2:
        return patterns

    tolerance = atr * float(
        PATTERN_CONFIG.get("level_tolerance_atr", 0.45)
    )

    buffer = atr * float(
        PATTERN_CONFIG.get("breakout_buffer_atr", 0.08)
    )

    H = pivot_highs[-8:]
    L = pivot_lows[-8:]

    last_index = len(closes) - 1
    last_close = float(closes[-1])

    # --------------------------------------------------------
    # HEAD AND SHOULDERS
    # --------------------------------------------------------

    if len(H) >= 3:

        left_shoulder, head, right_shoulder = H[-3:]

        valid = (
            left_shoulder[0] < head[0] < right_shoulder[0]
            and head[1] > left_shoulder[1]
            and head[1] > right_shoulder[1]
            and near_level(
                left_shoulder[1],
                right_shoulder[1],
                tolerance
            )
        )

        if valid:

            neckline_points = [
                p for p in L
                if left_shoulder[0] < p[0] < right_shoulder[0]
            ]

            if len(neckline_points) >= 2:

                neckline = (
                    neckline_points[0][1]
                    + neckline_points[-1][1]
                ) / 2

                if last_close < neckline - buffer:
                    patterns.append((
                        "HEAD_AND_SHOULDERS",
                        "SELL",
                        neckline
                    ))

    # --------------------------------------------------------
    # INVERSE HEAD AND SHOULDERS
    # --------------------------------------------------------

    if len(L) >= 3:

        left_shoulder, head, right_shoulder = L[-3:]

        valid = (
            left_shoulder[0] < head[0] < right_shoulder[0]
            and head[1] < left_shoulder[1]
            and head[1] < right_shoulder[1]
            and near_level(
                left_shoulder[1],
                right_shoulder[1],
                tolerance
            )
        )

        if valid:

            neckline_points = [
                p for p in H
                if left_shoulder[0] < p[0] < right_shoulder[0]
            ]

            if len(neckline_points) >= 2:

                neckline = (
                    neckline_points[0][1]
                    + neckline_points[-1][1]
                ) / 2

                if last_close > neckline + buffer:
                    patterns.append((
                        "INVERSE_HEAD_AND_SHOULDERS",
                        "BUY",
                        neckline
                    ))

    # --------------------------------------------------------
    # DOUBLE TOP
    # --------------------------------------------------------

    if len(H) >= 2:

        first, second = H[-2:]

        middle = [
            p for p in L
            if first[0] < p[0] < second[0]
        ]

        if (
            second[0] - first[0] >= 6
            and near_level(first[1], second[1], tolerance)
            and middle
        ):

            neckline = min(p[1] for p in middle)

            if last_close < neckline - buffer:
                patterns.append((
                    "DOUBLE_TOP",
                    "SELL",
                    neckline
                ))

    # --------------------------------------------------------
    # DOUBLE BOTTOM
    # --------------------------------------------------------

    if len(L) >= 2:

        first, second = L[-2:]

        middle = [
            p for p in H
            if first[0] < p[0] < second[0]
        ]

        if (
            second[0] - first[0] >= 6
            and near_level(first[1], second[1], tolerance)
            and middle
        ):

            neckline = max(p[1] for p in middle)

            if last_close > neckline + buffer:
                patterns.append((
                    "DOUBLE_BOTTOM",
                    "BUY",
                    neckline
                ))

    # --------------------------------------------------------
    # TRIANGLES / WEDGES
    # --------------------------------------------------------

    if len(H) >= 3 and len(L) >= 3:

        upper = H[-3:]
        lower = L[-3:]

        slope_high = slope_between(upper[0], upper[-1])
        slope_low = slope_between(lower[0], lower[-1])

        upper_now = (
            upper[-1][1]
            + slope_high * (last_index - upper[-1][0])
        )

        lower_now = (
            lower[-1][1]
            + slope_low * (last_index - lower[-1][0])
        )

        initial_width = upper[0][1] - lower[0][1]
        current_width = upper_now - lower_now

        converging = (
            current_width > 0
            and initial_width > 0
            and current_width < initial_width * 0.85
        )

        if converging:

            # Triangle ascendant
            if (
                abs(slope_high) < atr * 0.025
                and slope_low > atr * 0.015
                and last_close > upper_now + buffer
            ):
                patterns.append((
                    "ASCENDING_TRIANGLE",
                    "BUY",
                    upper_now
                ))

            # Triangle descendant
            elif (
                abs(slope_low) < atr * 0.025
                and slope_high < -atr * 0.015
                and last_close < lower_now - buffer
            ):
                patterns.append((
                    "DESCENDING_TRIANGLE",
                    "SELL",
                    lower_now
                ))

            # Triangle symétrique
            elif slope_high < 0 and slope_low > 0:

                if last_close > upper_now + buffer:
                    patterns.append((
                        "SYMMETRICAL_TRIANGLE",
                        "BUY",
                        upper_now
                    ))

                elif last_close < lower_now - buffer:
                    patterns.append((
                        "SYMMETRICAL_TRIANGLE",
                        "SELL",
                        lower_now
                    ))

            # Rising wedge
            elif (
                slope_high > 0
                and slope_low > 0
                and slope_high < slope_low
                and last_close < lower_now - buffer
            ):
                patterns.append((
                    "RISING_WEDGE",
                    "SELL",
                    lower_now
                ))

            # Falling wedge
            elif (
                slope_high < 0
                and slope_low < 0
                and slope_low < slope_high
                and last_close > upper_now + buffer
            ):
                patterns.append((
                    "FALLING_WEDGE",
                    "BUY",
                    upper_now
                ))

    # --------------------------------------------------------
    # FLAGS / PENNANTS
    # --------------------------------------------------------

    if len(closes) >= 60:

        impulse_start = float(closes[-40])
        impulse_end = float(closes[-18])
        impulse = impulse_end - impulse_start

        recent_highs = highs[-18:]
        recent_lows = lows[-18:]

        consolidation_range = (
            np.max(recent_highs)
            - np.min(recent_lows)
        )

        compact = consolidation_range <= atr * 5.0

        if abs(impulse) >= atr * 4.0 and compact:

            mid_prices = (
                recent_highs + recent_lows
            ) / 2

            x = np.arange(len(mid_prices))

            consolidation_slope = np.polyfit(
                x,
                mid_prices,
                1
            )[0]

            ranges = recent_highs - recent_lows

            contraction = (
                np.mean(ranges[-6:])
                < np.mean(ranges[:6]) * 0.80
            )

            if impulse > 0:

                if (
                    consolidation_slope < 0
                    and last_close > highs[-2] + buffer
                ):
                    patterns.append((
                        "BULL_FLAG",
                        "BUY",
                        float(highs[-2])
                    ))

                if (
                    contraction
                    and last_close > highs[-2] + buffer
                ):
                    patterns.append((
                        "BULL_PENNANT",
                        "BUY",
                        float(highs[-2])
                    ))

            else:

                if (
                    consolidation_slope > 0
                    and last_close < lows[-2] - buffer
                ):
                    patterns.append((
                        "BEAR_FLAG",
                        "SELL",
                        float(lows[-2])
                    ))

                if (
                    contraction
                    and last_close < lows[-2] - buffer
                ):
                    patterns.append((
                        "BEAR_PENNANT",
                        "SELL",
                        float(lows[-2])
                    ))

    # --------------------------------------------------------
    # CUP AND HANDLE
    # --------------------------------------------------------

    if len(closes) >= 60:

        segment_highs = highs[-60:]
        segment_lows = lows[-60:]

        left_rim = float(np.max(segment_highs[:15]))
        right_rim = float(np.max(segment_highs[40:52]))

        cup_low = float(np.min(segment_lows[15:42]))
        handle_low = float(np.min(segment_lows[48:]))

        rim_tolerance = atr * float(
            PATTERN_CONFIG.get("cup_rim_tolerance_atr", 0.8)
        )

        cup_depth = min(left_rim, right_rim) - cup_low
        handle_depth = right_rim - handle_low

        if (
            near_level(left_rim, right_rim, rim_tolerance)
            and cup_depth >= atr * 2.0
            and 0 < handle_depth < cup_depth * 0.5
            and last_close > right_rim + buffer
        ):
            patterns.append((
                "CUP_AND_HANDLE",
                "BUY",
                right_rim
            ))

    return patterns


# ============================================================
# SMART MONEY CONCEPTS
# ============================================================

def detect_smc(data, atr):

    highs = get_array(data, "high")
    lows = get_array(data, "low")
    closes = get_array(data, "close")
    opens = get_array(data, "open")

    pivot_highs, pivot_lows = find_pivots(
        highs,
        lows,
        left=3,
        right=3
    )

    events = []

    if len(pivot_highs) < 2 or len(pivot_lows) < 2:
        return events

    last_close = float(closes[-1])

    buffer = atr * float(
        SMC_CONFIG.get("break_buffer_atr", 0.05)
    )

    tolerance = atr * float(
        SMC_CONFIG.get("equal_level_tolerance_atr", 0.15)
    )

    last_high = pivot_highs[-1][1]
    previous_high = pivot_highs[-2][1]

    last_low = pivot_lows[-1][1]
    previous_low = pivot_lows[-2][1]

    # --------------------------------------------------------
    # STRUCTURE DIRECTION
    # --------------------------------------------------------

    if (
        last_high > previous_high
        and last_low > previous_low
    ):
        previous_bias = "BUY"

    elif (
        last_high < previous_high
        and last_low < previous_low
    ):
        previous_bias = "SELL"

    else:
        previous_bias = "NEUTRAL"

    # --------------------------------------------------------
    # BOS / CHoCH
    # --------------------------------------------------------

    if last_close > last_high + buffer:

        events.append((
            "BOS_BULLISH",
            "BUY",
            last_high
        ))

        if previous_bias == "SELL":
            events.append((
                "CHOCH_BULLISH",
                "BUY",
                last_high
            ))

    if last_close < last_low - buffer:

        events.append((
            "BOS_BEARISH",
            "SELL",
            last_low
        ))

        if previous_bias == "BUY":
            events.append((
                "CHOCH_BEARISH",
                "SELL",
                last_low
            ))

    # --------------------------------------------------------
    # EQUAL HIGHS / EQUAL LOWS
    # --------------------------------------------------------

    if near_level(
        pivot_highs[-1][1],
        pivot_highs[-2][1],
        tolerance
    ):

        level = (
            pivot_highs[-1][1]
            + pivot_highs[-2][1]
        ) / 2

        events.append((
            "EQUAL_HIGHS",
            "SELL",
            level
        ))

        if (
            highs[-1] > level + buffer
            and last_close < level
        ):
            events.append((
                "LIQUIDITY_SWEEP_HIGH",
                "SELL",
                level
            ))

    if near_level(
        pivot_lows[-1][1],
        pivot_lows[-2][1],
        tolerance
    ):

        level = (
            pivot_lows[-1][1]
            + pivot_lows[-2][1]
        ) / 2

        events.append((
            "EQUAL_LOWS",
            "BUY",
            level
        ))

        if (
            lows[-1] < level - buffer
            and last_close > level
        ):
            events.append((
                "LIQUIDITY_SWEEP_LOW",
                "BUY",
                level
            ))

    # --------------------------------------------------------
    # LIQUIDITY SWEEPS DES SWINGS
    # --------------------------------------------------------

    if (
        highs[-1] > last_high + buffer
        and last_close < last_high
    ):
        events.append((
            "LIQUIDITY_SWEEP_HIGH",
            "SELL",
            last_high
        ))

    if (
        lows[-1] < last_low - buffer
        and last_close > last_low
    ):
        events.append((
            "LIQUIDITY_SWEEP_LOW",
            "BUY",
            last_low
        ))

    # --------------------------------------------------------
    # FAIR VALUE GAPS
    # --------------------------------------------------------

    if len(closes) >= 3:

        # FVG haussier
        if lows[-1] > highs[-3]:

            events.append((
                "FVG_BULLISH",
                "BUY",
                (lows[-1] + highs[-3]) / 2
            ))

        # FVG baissier
        if highs[-1] < lows[-3]:

            events.append((
                "FVG_BEARISH",
                "SELL",
                (highs[-1] + lows[-3]) / 2
            ))

    # --------------------------------------------------------
    # ORDER BLOCKS
    # --------------------------------------------------------

    lookback = int(
        SMC_CONFIG.get("order_block_lookback", 12)
    )

    # Dernière bougie baissière avant déplacement haussier.
    if last_close > last_high + buffer:

        for i in range(
            len(closes) - 2,
            max(-1, len(closes) - lookback - 2),
            -1
        ):

            if closes[i] < opens[i]:

                events.append((
                    "ORDER_BLOCK_BULLISH",
                    "BUY",
                    float(lows[i])
                ))
                break

    # Dernière bougie haussière avant déplacement baissier.
    if last_close < last_low - buffer:

        for i in range(
            len(closes) - 2,
            max(-1, len(closes) - lookback - 2),
            -1
        ):

            if closes[i] > opens[i]:

                events.append((
                    "ORDER_BLOCK_BEARISH",
                    "SELL",
                    float(highs[i])
                ))
                break

    # --------------------------------------------------------
    # PREMIUM / DISCOUNT
    # --------------------------------------------------------

    range_size = min(50, len(closes))

    dealing_high = float(np.max(highs[-range_size:]))
    dealing_low = float(np.min(lows[-range_size:]))

    equilibrium = (
        dealing_high + dealing_low
    ) / 2

    if last_close < equilibrium:

        events.append((
            "DISCOUNT_ZONE",
            "BUY",
            equilibrium
        ))

    elif last_close > equilibrium:

        events.append((
            "PREMIUM_ZONE",
            "SELL",
            equilibrium
        ))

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

    bullish_engulfing = (
        pc < po
        and cl > op
        and op <= pc
        and cl >= po
    )

    bearish_engulfing = (
        pc > po
        and cl < op
        and op >= pc
        and cl <= po
    )

    bullish_pin = (
        cl > op
        and lower_wick > body * 2
        and lower_wick > candle_range * 0.45
    )

    bearish_pin = (
        cl < op
        and upper_wick > body * 2
        and upper_wick > candle_range * 0.45
    )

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


# ============================================================
# CONSTRUCTION DU SIGNAL
# ============================================================

def build_signal(symbol):

    trend = get_multi_timeframe_trend(symbol)

    if trend not in ("BUY", "SELL"):
        return None

    m15 = get_rates(
        symbol,
        mt5.TIMEFRAME_M15
    )

    m5 = get_rates(
        symbol,
        mt5.TIMEFRAME_M5
    )

    if m15 is None or m5 is None:
        return None

    atr = calculate_atr(m15)

    if atr is None:
        return None

    patterns = detect_chart_patterns(m15, atr)
    smc_events = detect_smc(m15, atr)

    aligned_patterns = [
        p for p in patterns
        if p[1] == trend
    ]

    aligned_smc = [
        e for e in smc_events
        if e[1] == trend
    ]

    # Une zone seule ne déclenche jamais une entrée.
    pattern_triggers = {
        "HEAD_AND_SHOULDERS",
        "INVERSE_HEAD_AND_SHOULDERS",
        "DOUBLE_TOP",
        "DOUBLE_BOTTOM",
        "ASCENDING_TRIANGLE",
        "DESCENDING_TRIANGLE",
        "SYMMETRICAL_TRIANGLE",
        "BULL_FLAG",
        "BEAR_FLAG",
        "BULL_PENNANT",
        "BEAR_PENNANT",
        "RISING_WEDGE",
        "FALLING_WEDGE",
        "CUP_AND_HANDLE"
    }

    smc_triggers = {
        "BOS_BULLISH",
        "BOS_BEARISH",
        "CHOCH_BULLISH",
        "CHOCH_BEARISH",
        "LIQUIDITY_SWEEP_HIGH",
        "LIQUIDITY_SWEEP_LOW"
    }

    active_patterns = [
        p for p in aligned_patterns
        if p[0] in pattern_triggers
    ]

    active_smc = [
        e for e in aligned_smc
        if e[0] in smc_triggers
    ]

    if not active_patterns and not active_smc:
        return None

    # Confirmation obligatoire sur M5.
    if not detect_candle_confirmation(m5, trend):
        return None

    closes = get_array(m15, "close")
    rsi = calculate_rsi(closes)

    if rsi is None:
        return None

    if (
        trend == "BUY"
        and rsi >= float(STRATEGY.get("rsi_overbought", 78))
    ):
        return None

    if (
        trend == "SELL"
        and rsi <= float(STRATEGY.get("rsi_oversold", 22))
    ):
        return None

    tick = mt5.symbol_info_tick(symbol)
    info = mt5.symbol_info(symbol)

    if tick is None or info is None:
        return None

    entry = float(
        tick.ask if trend == "BUY" else tick.bid
    )

    recent_low = float(
        np.min(get_array(m15, "low")[-12:])
    )

    recent_high = float(
        np.max(get_array(m15, "high")[-12:])
    )

    sl_multiplier = float(
        STRATEGY.get("sl_atr_multiplier", 2.0)
    )

    max_sl_atr = float(
        STRATEGY.get("max_sl_atr", 4.0)
    )

    if trend == "BUY":

        structural_sl = recent_low - atr * 0.15
        stop_loss = min(
            structural_sl,
            entry - atr * sl_multiplier
        )

        if entry - stop_loss > atr * max_sl_atr:
            stop_loss = entry - atr * sl_multiplier

        take_profit = (
            entry + (entry - stop_loss) * REWARD_RISK
        )

    else:

        structural_sl = recent_high + atr * 0.15
        stop_loss = max(
            structural_sl,
            entry + atr * sl_multiplier
        )

        if stop_loss - entry > atr * max_sl_atr:
            stop_loss = entry + atr * sl_multiplier

        take_profit = (
            entry - (stop_loss - entry) * REWARD_RISK
        )

    # Score de confluence. Ce score n'est PAS une probabilité.
    score = 1.5  # Alignement D1/H4/H1
    score += 1.0  # Confirmation M5

    score += min(
        2.0,
        0.8 * len(active_patterns)
    )

    score += min(
        2.0,
        0.8 * len(active_smc)
    )

    if any(
        e[0].startswith("BOS")
        or e[0].startswith("CHOCH")
        for e in aligned_smc
    ):
        score += 0.4

    if any(
        "FVG" in e[0]
        or "ORDER_BLOCK" in e[0]
        for e in aligned_smc
    ):
        score += 0.3

    if any(
        "PREMIUM" in e[0]
        or "DISCOUNT" in e[0]
        for e in aligned_smc
    ):
        score += 0.2

    if score < MINIMUM_SCORE:
        return None

    names = (
        [p[0] for p in active_patterns]
        + [e[0] for e in active_smc]
    )

    reason = " + ".join(names[:8])

    return TradeSetup(
        symbol=symbol,
        direction=trend,
        entry=entry,
        stop_loss=stop_loss,
        take_profit=take_profit,
        atr=atr,
        score=score,
        reason=reason
    )


# ============================================================
# GESTION DU RISQUE
# ============================================================

class RiskManager:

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
            order_type,
            position.symbol,
            position.volume,
            position.price_open,
            position.sl
        )

        if result is None:
            return None

        return abs(float(result))

    def total_open_risk(self):

        account = mt5.account_info()

        if account is None or account.equity <= 0:
            return None

        total = 0.0

        for position in self.get_positions():

            risk = self.calculate_position_risk(position)

            if risk is None:
                return None

            total += risk

        return total / account.equity * 100.0

    def calculate_volume(self, setup):

        account = mt5.account_info()
        info = mt5.symbol_info(setup.symbol)

        if account is None or info is None:
            return 0.0

        risk_money = (
            account.equity * RISK_PER_TRADE / 100.0
        )

        order_type = (
            mt5.ORDER_TYPE_BUY
            if setup.direction == "BUY"
            else mt5.ORDER_TYPE_SELL
        )

        loss = mt5.order_calc_profit(
            order_type,
            setup.symbol,
            1.0,
            setup.entry,
            setup.stop_loss
        )

        if loss is None or abs(float(loss)) <= 0:
            return 0.0

        raw_volume = risk_money / abs(float(loss))

        step = float(info.volume_step)
        minimum = float(info.volume_min)
        maximum = float(info.volume_max)

        if step <= 0:
            return 0.0

        # Arrondi vers le bas.
        volume = np.floor(raw_volume / step) * step
        volume = min(volume, maximum)

        if volume < minimum:
            return 0.0

        decimals = max(
            0,
            len(str(step).split(".")[-1].rstrip("0"))
        )

        return round(float(volume), decimals)

    def can_open(self, symbol):

        positions = self.get_positions()

        if len(positions) >= MAX_POSITIONS:
            return False, "Nombre maximum de positions atteint"

        # Règle conservée : les positions manuelles comptent aussi.
        if any(p.symbol == symbol for p in positions):
            return False, "Une position existe déjà sur ce symbole"

        total_risk = self.total_open_risk()

        if total_risk is None:
            return False, "Risque global impossible à calculer"

        if total_risk + RISK_PER_TRADE > MAX_TOTAL_RISK:
            return False, "Limite du risque global atteinte"

        return True, "OK"


# ============================================================
# EXECUTION DES ORDRES
# ============================================================

def filling_candidates():

    return [
        mt5.ORDER_FILLING_IOC,
        mt5.ORDER_FILLING_FOK,
        mt5.ORDER_FILLING_RETURN
    ]


def order_check_ok(check):

    return (
        check is not None
        and getattr(check, "retcode", None) == 0
    )


def execute_trade(setup, risk_manager):

    allowed, reason = risk_manager.can_open(
        setup.symbol
    )

    if not allowed:
        logger.info(
            "%s : entrée refusée : %s",
            setup.symbol,
            reason
        )
        return False

    volume = risk_manager.calculate_volume(setup)

    if volume <= 0:
        logger.warning(
            "%s : volume invalide.",
            setup.symbol
        )
        return False

    info = mt5.symbol_info(setup.symbol)
    tick = mt5.symbol_info_tick(setup.symbol)

    if info is None or tick is None:
        return False

    is_buy = setup.direction == "BUY"

    order_type = (
        mt5.ORDER_TYPE_BUY
        if is_buy
        else mt5.ORDER_TYPE_SELL
    )

    price = float(
        tick.ask if is_buy else tick.bid
    )

    sl = round(setup.stop_loss, info.digits)
    tp = round(setup.take_profit, info.digits)

    minimum_distance = (
        float(info.trade_stops_level)
        * float(info.point)
    )

    if (
        abs(price - sl) < minimum_distance
        or abs(price - tp) < minimum_distance
    ):
        logger.warning(
            "%s : SL ou TP trop proche du prix.",
            setup.symbol
        )
        return False

    base_request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": setup.symbol,
        "volume": volume,
        "type": order_type,
        "price": price,
        "sl": sl,
        "tp": tp,
        "deviation": DEVIATION,
        "magic": MAGIC,
        "comment": "SyntheticEA_V11",
        "type_time": mt5.ORDER_TIME_GTC
    }

    for filling in filling_candidates():

        request = dict(base_request)
        request["type_filling"] = filling

        check = mt5.order_check(request)

        if not order_check_ok(check):

            logger.warning(
                "Contrôle ordre refusé : retcode=%s comment=%s",
                getattr(check, "retcode", None),
                getattr(check, "comment", "")
            )
            continue

        result = mt5.order_send(request)

        if result is None:
            logger.error(
                "order_send sans résultat : %s",
                mt5.last_error()
            )
            continue

        if result.retcode in (
            mt5.TRADE_RETCODE_DONE,
            mt5.TRADE_RETCODE_DONE_PARTIAL
        ):

            logger.info(
                "Position ouverte | %s | %s | volume=%.4f | score=%.2f",
                setup.symbol,
                setup.direction,
                volume,
                setup.score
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

            return True

        logger.warning(
            "Ordre refusé : retcode=%s comment=%s",
            result.retcode,
            result.comment
        )

        if result.retcode != mt5.TRADE_RETCODE_INVALID_FILL:
            break

    return False


# ============================================================
# GESTION DES POSITIONS
# ============================================================

class PositionManager:

    def __init__(self):

        self.state = load_json(
            STATE_PATH,
            {"items": {}}
        )

        if not isinstance(self.state, dict):
            self.state = {"items": {}}

        if not isinstance(self.state.get("items"), dict):
            self.state["items"] = {}

        self.save()

    def save(self):
        save_json(STATE_PATH, self.state)

    def get_key(self, position):
        return str(
            getattr(position, "identifier", position.ticket)
        )

    def get_item(self, position):

        key = self.get_key(position)

        if key not in self.state["items"]:

            initial_sl = (
                float(position.sl)
                if position.sl > 0
                else 0.0
            )

            self.state["items"][key] = {
                "symbol": position.symbol,
                "initial_sl": initial_sl,
                "initial_risk": (
                    abs(float(position.price_open) - initial_sl)
                    if initial_sl > 0
                    else 0.0
                ),
                "partial_done": False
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

        if is_buy:

            if new_sl <= position.sl or new_sl >= tick.bid:
                return False

        else:

            if (
                (position.sl > 0 and new_sl >= position.sl)
                or new_sl <= tick.ask
            ):
                return False

        minimum_distance = (
            float(info.trade_stops_level)
            * float(info.point)
        )

        market_price = (
            tick.bid if is_buy else tick.ask
        )

        if abs(market_price - new_sl) < minimum_distance:
            return False

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": position.ticket,
            "symbol": position.symbol,
            "sl": new_sl,
            "tp": position.tp
        }

        result = mt5.order_send(request)

        if (
            result is not None
            and result.retcode == mt5.TRADE_RETCODE_DONE
        ):

            logger.info(
                "SL mis à jour | %s | ticket=%s | SL=%s",
                position.symbol,
                position.ticket,
                new_sl
            )

            telegram_send(
                (
                    f"STOP LOSS MIS À JOUR\n"
                    f"Symbole : {position.symbol}\n"
                    f"Nouveau SL : {new_sl}"
                ),
                "sl_update"
            )

            return True

        if result is not None:
            logger.warning(
                "Modification SL refusée : %s",
                result.comment
            )

        return False

    def close_partial(self, position):

        info = mt5.symbol_info(position.symbol)
        tick = mt5.symbol_info_tick(position.symbol)

        if info is None or tick is None:
            return False

        percent = float(
            MANAGEMENT.get("partial_close_percent", 40)
        )

        step = float(info.volume_step)
        minimum = float(info.volume_min)

        if step <= 0:
            return False

        close_volume = (
            np.floor(
                (position.volume * percent / 100.0) / step
            ) * step
        )

        remaining = position.volume - close_volume

        if (
            close_volume < minimum
            or remaining < minimum
        ):
            logger.info(
                "%s : volume insuffisant pour clôture partielle.",
                position.symbol
            )
            return False

        is_buy = position.type == mt5.POSITION_TYPE_BUY

        order_type = (
            mt5.ORDER_TYPE_SELL
            if is_buy
            else mt5.ORDER_TYPE_BUY
        )

        price = float(
            tick.bid if is_buy else tick.ask
        )

        decimals = max(
            0,
            len(str(step).split(".")[-1].rstrip("0"))
        )

        close_volume = round(
            float(close_volume),
            decimals
        )

        for filling in filling_candidates():

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": position.ticket,
                "symbol": position.symbol,
                "volume": close_volume,
                "type": order_type,
                "price": price,
                "deviation": DEVIATION,
                "magic": MAGIC,
                "comment": "SyntheticEA_V11_Partial",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling
            }

            check = mt5.order_check(request)

            if not order_check_ok(check):
                continue

            result = mt5.order_send(request)

            if result is None:
                continue

            if result.retcode in (
                mt5.TRADE_RETCODE_DONE,
                mt5.TRADE_RETCODE_DONE_PARTIAL
            ):

                logger.info(
                    "Clôture partielle | %s | volume=%.4f",
                    position.symbol,
                    close_volume
                )

                telegram_send(
                    (
                        f"CLÔTURE PARTIELLE\n"
                        f"Symbole : {position.symbol}\n"
                        f"Volume fermé : {close_volume}"
                    ),
                    "partial_close"
                )

                return True

            if result.retcode != mt5.TRADE_RETCODE_INVALID_FILL:
                break

        return False

    def manage_position(self, position):

        item = self.get_item(position)

        initial_risk = float(
            item.get("initial_risk", 0)
        )

        if initial_risk <= 0:
            return

        tick = mt5.symbol_info_tick(position.symbol)

        if tick is None:
            return

        is_buy = position.type == mt5.POSITION_TYPE_BUY

        current_price = float(
            tick.bid if is_buy else tick.ask
        )

        profit_distance = (
            current_price - position.price_open
            if is_buy
            else position.price_open - current_price
        )

        current_r = profit_distance / initial_risk

        # CLOTURE PARTIELLE
        partial_trigger = float(
            MANAGEMENT.get("partial_close_at_r", 1.0)
        )

        if (
            not item.get("partial_done", False)
            and current_r >= partial_trigger
        ):

            if self.close_partial(position):
                item["partial_done"] = True
                self.save()

        # Récupération de la position actualisée.
        refreshed = mt5.positions_get(
            ticket=position.ticket
        )

        if refreshed:
            position = refreshed[0]

        # BREAK EVEN
        if MANAGEMENT.get("breakeven_enabled", True):

            trigger = float(
                MANAGEMENT.get("breakeven_at_r", 1.0)
            )

            offset = float(
                MANAGEMENT.get("breakeven_offset_r", 0.05)
            )

            if current_r >= trigger:

                if is_buy:
                    new_sl = (
                        position.price_open
                        + initial_risk * offset
                    )
                else:
                    new_sl = (
                        position.price_open
                        - initial_risk * offset
                    )

                self.modify_sl(position, new_sl)

        # TRAILING STOP ATR
        if MANAGEMENT.get("trailing_enabled", True):

            trailing_start = float(
                MANAGEMENT.get("trailing_start_r", 1.5)
            )

            if current_r >= trailing_start:

                m15 = get_rates(
                    position.symbol,
                    mt5.TIMEFRAME_M15,
                    120
                )

                if m15 is not None:

                    atr = calculate_atr(m15)

                    if atr is not None:

                        multiplier = float(
                            MANAGEMENT.get(
                                "trailing_atr_multiplier",
                                1.5
                            )
                        )

                        distance = atr * multiplier

                        new_sl = (
                            current_price - distance
                            if is_buy
                            else current_price + distance
                        )

                        self.modify_sl(position, new_sl)

    def manage(self):

        positions = mt5.positions_get()

        if positions is None:
            return

        active_keys = set()

        for position in positions:

            # Ne modifie que les positions ouvertes par cet EA.
            if position.magic != MAGIC:
                continue

            key = self.get_key(position)
            active_keys.add(key)

            try:
                self.manage_position(position)

            except Exception:
                logger.exception(
                    "Erreur gestion position %s",
                    position.ticket
                )

        for key in list(self.state["items"].keys()):

            if key not in active_keys:
                del self.state["items"][key]

        self.save()


# ============================================================
# SURVEILLANCE DES TRANSACTIONS
# ============================================================

class DealMonitor:

    def __init__(self):

        self.last_check = datetime.now() - timedelta(seconds=30)
        self.seen_deals = set()

    def poll(self):

        now = datetime.now()

        deals = mt5.history_deals_get(
            self.last_check - timedelta(seconds=2),
            now
        )

        self.last_check = now

        if deals is None:
            return

        for deal in deals:

            if deal.ticket in self.seen_deals:
                continue

            self.seen_deals.add(deal.ticket)

            if deal.magic != MAGIC:
                continue

            if deal.entry not in (
                mt5.DEAL_ENTRY_OUT,
                mt5.DEAL_ENTRY_OUT_BY
            ):
                continue

            profit = (
                float(deal.profit)
                + float(deal.commission)
                + float(deal.swap)
            )

            message = (
                f"POSITION FERMÉE\n"
                f"Symbole : {deal.symbol}\n"
                f"Résultat : {profit:.2f}\n"
                f"Ticket : {deal.position_id}"
            )

            logger.info(message.replace("\n", " | "))

            telegram_send(message, "close")

        if len(self.seen_deals) > 5000:
            self.seen_deals = set(
                list(self.seen_deals)[-1000:]
            )


# ============================================================
# FILTRE SPREAD
# ============================================================

def spread_is_valid(symbol):

    config = CONFIG["symbols"].get(symbol, {})

    maximum = float(
        config.get("max_spread_price", 0)
    )

    if maximum <= 0:
        return True

    info = mt5.symbol_info(symbol)
    tick = mt5.symbol_info_tick(symbol)

    if info is None or tick is None:
        return False

    spread = float(tick.ask - tick.bid)

    if spread > maximum:

        logger.info(
            "%s : spread trop élevé %.5f",
            symbol,
            spread
        )

        return False

    return True


# ============================================================
# ANTI-DOUBLON M15
# ============================================================

last_signal_bars = {}


def get_current_m15_bar_time(symbol):

    rates = mt5.copy_rates_from_pos(
        symbol,
        mt5.TIMEFRAME_M15,
        0,
        1
    )

    if rates is None or len(rates) == 0:
        return None

    return int(rates[0]["time"])


def process_symbol(symbol, risk_manager):

    if not spread_is_valid(symbol):
        return

    bar_time = get_current_m15_bar_time(symbol)

    if bar_time is None:
        return

    if last_signal_bars.get(symbol) == bar_time:
        return

    setup = build_signal(symbol)

    if setup is None:
        return

    last_signal_bars[symbol] = bar_time

    logger.info(
        "SIGNAL V11 | %s | %s | score=%.2f | %s",
        setup.symbol,
        setup.direction,
        setup.score,
        setup.reason
    )

    execute_trade(setup, risk_manager)


# ============================================================
# RESUME JOURNALIER
# ============================================================

def send_daily_summary():

    now = datetime.now()

    start = datetime(
        now.year,
        now.month,
        now.day
    )

    deals = mt5.history_deals_get(start, now)

    if deals is None:
        return

    total_profit = 0.0
    total_trades = 0

    for deal in deals:

        if deal.magic != MAGIC:
            continue

        if deal.entry not in (
            mt5.DEAL_ENTRY_OUT,
            mt5.DEAL_ENTRY_OUT_BY
        ):
            continue

        total_profit += (
            float(deal.profit)
            + float(deal.commission)
            + float(deal.swap)
        )

        total_trades += 1

    account = mt5.account_info()

    equity = (
        account.equity
        if account is not None
        else 0
    )

    message = (
        f"RÉSUMÉ JOURNALIER\n"
        f"Date : {now:%d/%m/%Y}\n"
        f"Transactions fermées : {total_trades}\n"
        f"Résultat : {total_profit:.2f}\n"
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
        raise RuntimeError(
            "Aucun symbole actif dans config.json."
        )

    risk_manager = RiskManager()
    position_manager = PositionManager()
    deal_monitor = DealMonitor()

    logger.info("=" * 60)
    logger.info("VOLATILITY SYNTHETIC EA V11 DÉMARRÉ")
    logger.info("Contexte : D1 / H4 / H1")
    logger.info("Figures chartistes + SMC : M15")
    logger.info("Confirmation : M5")
    logger.info("Symboles : %s", ", ".join(active_symbols))
    logger.info("Risque par trade : %.2f%%", RISK_PER_TRADE)
    logger.info("Risque global maximum : %.2f%%", MAX_TOTAL_RISK)
    logger.info("Positions maximum : %s", MAX_POSITIONS)
    logger.info("Score minimum : %.2f", MINIMUM_SCORE)
    logger.info("=" * 60)

    telegram_send(
        (
            "VOLATILITY SYNTHETIC EA V11 DÉMARRÉ\n"
            f"Symboles : {', '.join(active_symbols)}\n"
            f"Risque par trade : {RISK_PER_TRADE}%\n"
            f"Risque global : {MAX_TOTAL_RISK}%"
        ),
        "open"
    )

    last_daily_summary = datetime.now().date()
    last_history_poll = 0.0

    history_interval = float(
        TELEGRAM.get("poll_history_seconds", 10)
    )

    try:

        while True:

            try:

                terminal = mt5.terminal_info()
                account = mt5.account_info()

                if terminal is None or account is None:

                    logger.error(
                        "Connexion MT5 perdue. Reconnexion..."
                    )

                    mt5.shutdown()
                    time.sleep(5)

                    connect_mt5()

                    for symbol in active_symbols:
                        ensure_symbol(symbol)

                    continue

                # Gestion des positions EA.
                position_manager.manage()

                # Surveillance des clôtures.
                if (
                    time.monotonic() - last_history_poll
                    >= history_interval
                ):

                    deal_monitor.poll()
                    last_history_poll = time.monotonic()

                # Analyse des symboles.
                for symbol in active_symbols:

                    try:
                        process_symbol(
                            symbol,
                            risk_manager
                        )

                    except Exception:
                        logger.exception(
                            "Erreur analyse symbole %s",
                            symbol
                        )

                # Résumé journalier.
                current_date = datetime.now().date()

                if current_date != last_daily_summary:

                    send_daily_summary()
                    last_daily_summary = current_date

                time.sleep(POLL_SECONDS)

            except KeyboardInterrupt:
                raise

            except Exception as error:

                logger.exception(
                    "Erreur boucle principale : %s",
                    error
                )

                telegram_send(
                    f"ERREUR EA : {error}",
                    "errors"
                )

                time.sleep(5)

    except KeyboardInterrupt:

        logger.info("Arrêt demandé par l'utilisateur.")

    finally:

        logger.info("Arrêt de l'EA V11.")

        telegram_send(
            "VOLATILITY SYNTHETIC EA V11 ARRÊTÉ",
            "errors"
        )

        mt5.shutdown()


# ============================================================
# POINT D'ENTRÉE
# ============================================================

if __name__ == "__main__":

    try:
        run_ea()

    except Exception as error:

        logger.critical(
            "Démarrage impossible : %s",
            error
        )

        logger.critical(
            traceback.format_exc()
        )

        telegram_send(
            f"ERREUR DÉMARRAGE EA V11 : {error}",
            "errors"
        )

        try:
            mt5.shutdown()
        except Exception:
            pass

        sys.exit(1)
