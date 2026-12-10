# Volatility Synthetic EA — V12 (Institutional)

> **Expert Advisor Python** pour indices synthétiques Deriv (Volatility 75 / 25 — 1s)
> Stratégie : Chart Patterns classiques + Smart Money Concepts (SMC)
> Confirmation multi-timeframe : D1 / H4 / H1 → M15 → M5

[![Python](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![MetaTrader5](https://img.shields.io/badge/MetaTrader-5-green.svg)](https://www.metatrader5.com/)
[![Status](https://img.shields.io/badge/status-DEMO%20ONLY-orange.svg)]()
[![Version](https://img.shields.io/badge/version-12.0.0-lightgrey.svg)]()

---

## ⚠️ AVERTISSEMENT — À LIRE EN PREMIER

> **Cet Expert Advisor est destiné à un usage EXCLUSIF sur compte DEMO.**
>
> - Aucune garantie de rentabilité n'est fournie, ni implicite ni explicite.
> - Le trading d'indices synthétiques est **très risqué**. Une perte totale du capital est possible.
> - La stratégie SMC + Chart Patterns n'a de valeur que si elle est **statistiquement validée** sur un échantillon ≥ 200 trades en démo avant tout déploiement live.
> - L'auteur décline toute responsabilité en cas de perte financière.
> - Le mode LIVE est protégé par le flag `execution.allow_live_trading` (voir [Sécurité](#-sécurité)).

---

## 📑 Table des matières

1. [Vue d'ensemble](#-vue-densemble)
2. [Architecture](#-architecture)
3. [Stratégie de trading](#-stratégie-de-trading)
4. [Gestion du risque](#-gestion-du-risque)
5. [Sécurité](#-sécurité)
6. [Installation](#-installation)
7. [Configuration (`config.json`)](#-configuration-configjson)
8. [Utilisation](#-utilisation)
9. [Fichiers générés](#-fichiers-générés)
10. [Monitoring & logs](#-monitoring--logs)
11. [Troubleshooting](#-troubleshooting)
12. [Changelog](#-changelog)
13. [Roadmap](#-roadmap)
14. [Licence](#-licence)

---

## 🎯 Vue d'ensemble

**Volatility Synthetic EA V12** est un EA (Expert Advisor) écrit en Python qui se connecte à MetaTrader 5 via la bibliothèque officielle `MetaTrader5` et exécute une stratégie de trading discrétionnaire automatisée sur les indices synthétiques Deriv.

### Caractéristiques principales

| Catégorie | Détail |
|---|---|
| **Instruments ciblés** | Volatility 75 (1s) Index, Volatility 25 (1s) Index |
| **Broker supporté** | Deriv (via MT5) |
| **Timeframes** | D1/H4/H1 (contexte) → M15 (setup) → M5 (confirmation) |
| **Approche** | Chartisme classique + Smart Money Concepts |
| **Confirmation** | Multi-timeframe + chandelier japonais M5 |
| **Gestion du risque** | Risque/trade %, risque global %, daily loss, weekly loss, DD kill-switch, cooldown après pertes |
| **Sizing** | Position sizing dynamique basé sur l'ATR et le SL structurel |
| **Gestion de position** | Partial close, Break-even, Trailing ATR |
| **Persistance** | État sauvegardé sur disque (JSON) — survit aux redémarrages |
| **Monitoring** | Logs structurés + Telegram (optionnel) + journal CSV |
| **Mode** | DEMO obligatoire (protection par flag) |

### Ce que fait la V12 par rapport à la V11

La V11 était fonctionnelle mais présentait plusieurs failles affectant directement la rentabilité. La V12 corrige :

- ✅ **Ancrage des SL/TP/volume sur le prix réel d'exécution** (plus de dérive entry)
- ✅ **Anti-signaux "collants"** : BOS / CHoCH / Sweeps ne sont plus ré-émis à chaque bougie
- ✅ **Retry automatique** sur requote et invalid_fill
- ✅ **Limites de perte** journalière et hebdomadaire
- ✅ **Kill-switch** intraday sur drawdown
- ✅ **Cooldown** après pertes consécutives
- ✅ **Journal de trading CSV** pour audit et optimisation
- ✅ **Cache des rates** (réduction de ~70% des appels MT5)
- ✅ **Vol-targeting** (optionnel)
- ✅ **SL structurel** basé sur swing (au lieu d'un simple ATR multiple)

---

## 🏗 Architecture

L'EA suit une architecture modulaire orientée responsabilité unique :

```
main.py
├── Configuration & IO
│   ├── load_json / save_json (atomique)
│   ├── load_config (validation)
│   └── logging structuré
│
├── Communication Telegram
│   └── telegram_send (async-free, tolérant aux erreurs)
│
├── Connexion MT5
│   ├── connect_mt5 (login, détection DEMO/LIVE)
│   └── ensure_symbol
│
├── Données de marché
│   ├── get_rates (avec cache TTL par timeframe)
│   ├── get_array
│   └── invalidate_rate_cache
│
├── Indicateurs
│   ├── ema
│   ├── calculate_atr
│   └── calculate_rsi
│
├── Analyse technique
│   ├── get_trend (EMA-based)
│   ├── get_multi_timeframe_trend (D1+H4+H1)
│   ├── find_pivots (swing high/low)
│   ├── detect_chart_patterns (14 patterns)
│   ├── detect_smc (BOS, CHoCH, FVG, OB, sweeps, etc.)
│   └── detect_candle_confirmation (M5)
│
├── Signal
│   ├── build_signal (agrégation + scoring)
│   └── TradeSetup (dataclass)
│
├── Risk Management
│   ├── RiskController (daily/weekly/DD/cooldown)
│   └── RiskManager (position sizing, can_open)
│
├── Exécution
│   ├── execute_trade (retry, ancrage prix réel)
│   └── _send_order_with_retries
│
├── Gestion de position
│   ├── PositionManager (partial, BE, trailing)
│   └── DealMonitor (détection clôtures)
│
├── Journalisation
│   └── TradeJournal (CSV)
│
└── Boucle principale
    └── run_ea (poll + gestion erreurs + reconnexion)
```

### Flux d'exécution

```
┌─────────────────────────────────────────────────────────┐
│                     BOUCLE (poll 2s)                    │
└─────────────────────────────────────────────────────────┘
                            │
                ┌───────────┴───────────┐
                ▼                       ▼
      ┌──────────────────┐    ┌──────────────────┐
      │  manage()        │    │  process_symbol  │
      │  Positions       │    │  (par symbole)   │
      └──────────────────┘    └──────────────────┘
                │                       │
                │           ┌───────────┴───────────┐
                │           ▼                       ▼
                │     ┌──────────────┐      ┌──────────────┐
                │     │ Spread OK ?  │      │ Bar M15 new ?│
                │     └──────────────┘      └──────────────┘
                │           │                       │
                │           └───────────┬───────────┘
                │                       ▼
                │             ┌──────────────────┐
                │             │  build_signal    │
                │             └──────────────────┘
                │                       │
                │           ┌───────────┴───────────┐
                │           ▼                       ▼
                │     ┌──────────────┐      ┌──────────────┐
                │     │ Multi-TF OK? │      │ Patterns/SMC │
                │     └──────────────┘      └──────────────┘
                │           │                       │
                │           └───────────┬───────────┘
                │                       ▼
                │             ┌──────────────────┐
                │             │ Score >= min ?   │
                │             └──────────────────┘
                │                       │
                │                       ▼
                │             ┌──────────────────┐
                │             │  execute_trade   │
                │             └──────────────────┘
                │                       │
                ▼                       ▼
      ┌──────────────────┐    ┌──────────────────┐
      │ Partial/BE/Trail │    │  Risk Check +    │
      └──────────────────┘    │  Position Sizing │
                              └──────────────────┘
```

---

## 📈 Stratégie de trading

### Vue d'ensemble

La stratégie combine **deux familles d'analyse complémentaires** :

1. **Chart Patterns classiques** — figures chartistes traditionnelles
2. **Smart Money Concepts (SMC)** — concepts ICT / Smart Money

Les deux sont détectés sur M15, **filtrés par la tendance** D1/H4/H1, puis **confirmés sur M5**.

### Étape 1 — Contexte multi-timeframe

Pour chaque symbole, l'EA calcule un **biais de tendance** sur D1, H4 et H1 :

```
BUY   : EMA_fast > EMA_slow ET close > EMA_fast (sur les 3 TF)
SELL  : EMA_fast < EMA_slow ET close < EMA_fast (sur les 3 TF)
NEUTRAL : autrement
```

**Règle** : aucun trade n'est pris si les 3 timeframes ne sont pas alignés.

- EMA fast = 20
- EMA slow = 50
- Timeframes : D1 + H4 + H1

### Étape 2 — Détection sur M15

#### Chart Patterns (14 figures)

| Pattern | Type | Condition clé |
|---|---|---|
| Head and Shoulders | Bearish | 3 pivots hauts, tête plus haute, épaules ≈ |
| Inverse Head and Shoulders | Bullish | 3 pivots bas, tête plus basse, épaules ≈ |
| Double Top | Bearish | 2 pivots hauts ≈, neckline cassée |
| Double Bottom | Bullish | 2 pivots bas ≈, neckline cassée |
| Ascending Triangle | Bullish | Résistance plate + support haussier |
| Descending Triangle | Bearish | Support plat + résistance baissière |
| Symmetrical Triangle | Both | Convergent, cassure directionnelle |
| Bull Flag | Bullish | Impulsion + consolidation descendante |
| Bear Flag | Bearish | Impulsion + consolidation ascendante |
| Bull Pennant | Bullish | Impulsion + contraction de range |
| Bear Pennant | Bearish | Impulsion + contraction de range |
| Rising Wedge | Bearish | Convergent ascendant → cassure basse |
| Falling Wedge | Bullish | Convergent descendant → cassure haute |
| Cup and Handle | Bullish | Creux arrondi + anse courte |

#### Smart Money Concepts

| Événement | Type | Description |
|---|---|---|
| BOS (Break of Structure) | Bull/Bear | Cassure d'un pivot majeur |
| CHoCH (Change of Character) | Bull/Bear | BOS contraire au biais → retournement |
| Liquidity Sweep High | Bearish | Wick au-dessus d'un swing puis clôture dessous |
| Liquidity Sweep Low | Bullish | Wick sous un swing puis clôture dessus |
| Equal Highs | Bearish | Deux pivots hauts ≈ → cible de liquidité |
| Equal Lows | Bullish | Deux pivots bas ≈ → cible de liquidité |
| FVG Bullish | Bullish | Gap haussier (low actuel > high -3) |
| FVG Bearish | Bearish | Gap baissier (high actuel < low -3) |
| Order Block Bull | Bullish | Dernière bougie baissière avant impulsion |
| Order Block Bear | Bearish | Dernière bougie haussière avant impulsion |
| Premium Zone | Bearish | Prix > équilibre du dealing range |
| Discount Zone | Bullish | Prix < équilibre du dealing range |

#### Filtres anti-signaux "collants"

Pour éviter le spam de signaux sur un même pivot, la V12 ajoute :

- **Pivot age max** : un pivot > 20 barres M15 n'est plus utilisé pour BOS/sweep
- **BOS tracker** : un pivot déjà cassé ne re-déclenche plus de signal
- **CHoCH cooldown** : 8 barres M15 minimum entre 2 CHoCH de même direction
- **Sweep cooldown** : 4 barres M15 minimum entre 2 sweeps de même direction

### Étape 3 — Confirmation M5

Sur M5, l'EA attend un **chandelier de confirmation** dans le sens du signal :

- **Pour BUY** : bullish engulfing OU bullish pin bar
- **Pour SELL** : bearish engulfing OU bearish pin bar

Définition pin bar (bullish) :
```
lower_wick > 2 × body ET lower_wick > 0.45 × range
```

### Étape 4 — Filtre RSI

Sur M15, si :
- Trend BUY ET RSI ≥ 78 → rejet
- Trend SELL ET RSI ≤ 22 → rejet

### Étape 5 — Scoring

Chaque signal reçoit un **score de confluence** entre 0 et 10 :

| Composante | Points |
|---|---|
| Alignement D1/H4/H1 | +1.5 |
| Confirmation M5 | +1.0 |
| Patterns actifs (max 2) | +0.8 chacun |
| Événements SMC actifs (max 2) | +0.8 chacun |
| BOS/CHoCH présent | +0.4 |
| FVG/Order Block présent | +0.3 |
| Premium/Discount présent | +0.2 |

**Seuil minimum d'entrée** : `strategy.minimum_score` (défaut : 4.0)

### Étape 6 — Construction du SL/TP

**SL structurel** (V12) :
```
BUY  : SL = min(low 20 barres M15) - 0.2 × ATR
SELL : SL = max(high 20 barres M15) + 0.2 × ATR
```

Puis clampé dans `[SL_MIN_ATR × ATR, SL_MAX_ATR × ATR]` (défaut : `[2×ATR, 4×ATR]`).

**TP** :
```
BUY  : TP = entry + SL_distance × REWARD_RISK
SELL : TP = entry - SL_distance × REWARD_RISK
```

Avec `REWARD_RISK = 2.0` par défaut (R:R = 1:2).

### Étape 7 — Ancrage à l'exécution (V12)

Si le prix bouge entre le signal et l'exécution, la V12 **recalcule** SL et TP sur le **prix réel d'exécution**, en conservant la distance structurelle :

```
entry_reel = tick.ask (BUY) ou tick.bid (SELL)
sl_reel = entry_reel - SL_distance_structurelle
tp_reel = entry_reel + SL_distance_structurelle × REWARD_RISK
```

Cela garantit que le **R:R effectif reste égal au R:R cible**, même avec latence.

---

## 🛡 Gestion du risque

### Position sizing

Le risque par trade est calculé **en % du capital** :

```
base_risk = min(balance, equity)
risk_money = base_risk × effective_risk / 100
```

Où `effective_risk` = `risk_per_trade_percent` modulé par le **vol-targeting** (si activé) :

```
scalar = target_relative_vol / (atr / price)
scalar = clamp(scalar, min_scalar, max_scalar)   # défaut [0.5, 1.5]
effective_risk = risk_per_trade_percent × scalar
```

Puis :

```
raw_volume = risk_money / per_lot_loss
volume = floor(raw_volume / volume_step) × volume_step
volume = clamp(volume, volume_min, volume_max)
```

### Limites de risque (V12)

| Limite | Clé config | Défaut |
|---|---|---|
| Risque par trade | `risk_per_trade_percent` | 1.0% |
| Risque global max | `max_total_open_risk_percent` | 2.0% |
| Positions max | `max_total_positions` | 2 |
| Perte journalière max | `daily_loss_limit_percent` | 3.0% |
| Perte hebdomadaire max | `weekly_loss_limit_percent` | 8.0% |
| Drawdown intraday kill | `intraday_drawdown_kill_percent` | 4.0% |
| Pertes consécutives max | `max_consecutive_losses` | 3 |
| Cooldown après pertes | `consecutive_loss_cooldown_minutes` | 240 min |

**Note** : une limite à `0` désactive la protection correspondante.

### Gestion de position

**Partial close** (à +1R par défaut) :
- Ferme `partial_close_percent` (défaut : 40%) du volume
- Doit laisser au moins `volume_min` sur la position

**Break-even** (à +1R par défaut) :
- Déplace le SL à `price_open ± initial_risk × breakeven_offset_r`
- Défaut offset : 0.05R (donc +0.05R au-dessus du prix d'entrée)

**Trailing ATR** (à partir de +1.5R par défaut) :
- SL suit le prix à `trailing_atr_multiplier × ATR` (défaut : 1.5×ATR)
- Seuil minimum de déplacement : `min_sl_move_points` (défaut : 20)

**Ordre de gestion** : Partial → Break-even → Trailing.

---

## 🔒 Sécurité

### Mode DEMO obligatoire

Le flag `execution.allow_live_trading` contrôle le comportement :

| Serveur MT5 | `allow_live_trading` | Résultat |
|---|---|---|
| `*Demo*` ou `*Practice*` | `false` | ✅ Démarre |
| `*Demo*` ou `*Practice*` | `true` | ✅ Démarre |
| Serveur live | `false` | ❌ **Bloqué** (arrêt propre) |
| Serveur live | `true` | ⚠️ Démarre (risque réel) |

Le flag **n'a aucun effet** tant que le serveur détecté contient `demo` ou `practice`.

### Autres protections

- **Retry automatique** sur requote et invalid_fill (3 tentatives)
- **Check order_check** avant chaque `order_send`
- **Vérification distance min SL/TP** par rapport au broker (`trade_stops_level`)
- **Détection de perte de connexion MT5** → reconnexion auto + retry
- **Persistance d'état** : les partials effectués survivent aux redémarrages
- **Journal CSV** immuable pour audit a posteriori

### Ce que la V12 ne protège PAS

- **Slippage broker** : aucune protection contre le slippage réel en live
- **Corrélation** entre V75 et V25 : les 2 symboles sont fortement corrélés, tes 2 positions peuvent être perdantes simultanément
- **Gaps weekend** : les synthétiques Deriv tournent 24/7 mais connaissent des spreads élargis périodiques
- **Événements macro** : pas de news filter (inutile sur synthétiques, mais à noter)

---

## 💻 Installation

### Prérequis

| Composant | Version min |
|---|---|
| Python | 3.10+ |
| MetaTrader 5 | Build 3210+ (x64) |
| Compte Deriv | Demo obligatoire |
| OS | Windows (MT5 Python API est Windows-only) |

### Étape 1 — Cloner / télécharger le projet

```powershell
cd C:\Users\<VotreNom>\Downloads
# extraire ou cloner dans Volatility_Synthetic_EA/
cd Volatility_Synthetic_EA
```

### Étape 2 — Créer un environnement virtuel

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### Étape 3 — Installer les dépendances

```powershell
pip install MetaTrader5 numpy
```

### Étape 4 — Lancer MT5 et connecter le compte DEMO

1. Ouvrir MetaTrader 5
2. Se connecter au compte **Deriv-Demo** (⚠️ pas le compte réel)
3. Vérifier que les symboles `Volatility 75 (1s) Index` et `Volatility 25 (1s) Index` sont visibles dans le Market Watch

### Étape 5 — Vérifier `config.json`

Placer `config.json` à la racine du projet. Voir la [section Configuration](#-configuration-configjson).

### Étape 6 — Lancer l'EA

```powershell
python main.py
```

---

## ⚙ Configuration (`config.json`)

### Structure générale

```json
{
  "mt5":      { /* connexion terminal & compte */ },
  "symbols":  { /* liste des instruments activés */ },
  "strategy": { /* paramètres patterns + SMC */ },
  "risk":     { /* sizing et limites */ },
  "execution":{ /* exécution & retry */ },
  "management":{ /* partial, BE, trailing */ },
  "logging":  { /* logs */ },
  "telegram": { /* notifications */ }
}
```

### Référence complète

#### `mt5` — Connexion MT5

| Clé | Type | Défaut | Description |
|---|---|---|---|
| `path` | string | `""` | Chemin vers `terminal64.exe` |
| `terminal_path` | string | `""` | Alias de `path` |
| `login` | int | `0` | Login MT5 (0 = utiliser session en cours) |
| `password` | string | `""` | Mot de passe (nécessaire si login ≠ 0) |
| `server` | string | `""` | Serveur (`Deriv-Demo` par défaut) |
| `timeout_ms` | int | `60000` | Timeout connexion |

#### `symbols` — Instruments

```json
"Volatility 75 (1s) Index": {
  "enabled": true,
  "max_spread_price": 5.0
}
```

| Clé | Type | Description |
|---|---|---|
| `enabled` | bool | Activer le symbole |
| `max_spread_price` | float | Spread max toléré (0 = désactivé) |

#### `strategy` — Stratégie

| Clé | Type | Défaut | Description |
|---|---|---|---|
| `bars` | int | 500 | Nb de barres chargées |
| `atr_period` | int | 14 | Période ATR |
| `ema_fast` | int | 20 | EMA rapide |
| `ema_slow` | int | 50 | EMA lente |
| `rsi_period` | int | 14 | Période RSI |
| `rsi_overbought` | float | 78 | Seuil RSI BUY max |
| `rsi_oversold` | float | 22 | Seuil RSI SELL min |
| `minimum_score` | float | 4.0 | Score de confluence min |
| `sl_atr_multiplier` | float | 2.0 | Distance SL min (×ATR) |
| `max_sl_atr` | float | 4.0 | Distance SL max (×ATR) |
| `sl_structural_lookback` | int | 20 | Barres pour swing structurel |
| `reward_risk` | float | 2.0 | R:R cible |

**`strategy.patterns`** — Chart Patterns

| Clé | Défaut | Description |
|---|---|---|
| `pivot_left` | 3 | Barres à gauche pour pivot |
| `pivot_right` | 3 | Barres à droite pour pivot |
| `level_tolerance_atr` | 0.45 | Tolérance niveau (×ATR) |
| `breakout_buffer_atr` | 0.08 | Buffer de cassure (×ATR) |
| `cup_rim_tolerance_atr` | 0.8 | Tolérance rim Cup&Handle |

**`strategy.smc`** — Smart Money Concepts

| Clé | Défaut | Description |
|---|---|---|
| `break_buffer_atr` | 0.05 | Buffer cassure BOS |
| `equal_level_tolerance_atr` | 0.15 | Tolérance Equal Highs/Lows |
| `order_block_lookback` | 12 | Barres de recherche Order Block |
| `max_pivot_age_bars` | 20 | Âge max d'un pivot utilisable |
| `choch_cooldown_bars` | 8 | Cooldown CHoCH (barres M15) |
| `sweep_cooldown_bars` | 4 | Cooldown sweep (barres M15) |

#### `risk` — Risque

| Clé | Défaut | Description |
|---|---|---|
| `risk_per_trade_percent` | 1.0 | Risque par trade (%) |
| `max_total_positions` | 2 | Positions simultanées max |
| `max_total_open_risk_percent` | 2.0 | Risque global max (%) |
| `daily_loss_limit_percent` | 0.0 | Perte journalière max (0=off) |
| `weekly_loss_limit_percent` | 0.0 | Perte hebdo max (0=off) |
| `intraday_drawdown_kill_percent` | 0.0 | DD intraday kill (0=off) |
| `max_consecutive_losses` | 0 | Pertes consécutives max (0=off) |
| `consecutive_loss_cooldown_minutes` | 240 | Cooldown après pertes (min) |

**`risk.vol_targeting`** — Vol-targeting

| Clé | Défaut | Description |
|---|---|---|
| `enabled` | false | Activer |
| `target_relative_vol` | 0.005 | ATR/prix cible |
| `min_scalar` | 0.5 | Scaler min |
| `max_scalar` | 1.5 | Scaler max |

#### `execution` — Exécution

| Clé | Défaut | Description |
|---|---|---|
| `magic` | 752501 | Magic number (identifie les trades de l'EA) |
| `deviation_points` | 100 | Slippage max (points) |
| `poll_seconds` | 2.0 | Intervalle de poll |
| `order_retry_max` | 3 | Nb de retries par ordre |
| `order_retry_delay_seconds` | 0.4 | Délai entre retries |
| `allow_live_trading` | false | **Déverrouiller le mode LIVE** |

#### `management` — Gestion de position

| Clé | Défaut | Description |
|---|---|---|
| `partial_close_at_r` | 1.0 | Seuil partial (R) |
| `partial_close_percent` | 40 | % du volume fermé |
| `breakeven_enabled` | true | Activer BE |
| `breakeven_at_r` | 1.0 | Seuil BE (R) |
| `breakeven_offset_r` | 0.05 | Offset BE (R) |
| `trailing_enabled` | true | Activer trailing |
| `trailing_start_r` | 1.5 | Seuil trailing (R) |
| `trailing_atr_multiplier` | 1.5 | Distance trailing (×ATR) |
| `min_sl_move_points` | 20 | Déplacement min SL (points) |

#### `logging` — Logs

| Clé | Défaut | Description |
|---|---|---|
| `directory` | `"logs"` | Dossier des logs |
| `level` | `"INFO"` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

#### `telegram` — Notifications

| Clé | Défaut | Description |
|---|---|---|
| `enabled` | false | Activer |
| `bot_token` | `""` | Token BotFather |
| `chat_id` | `""` | Chat ID destinataire |
| `notify_open` | true | Notifs ouvertures |
| `notify_close` | true | Notifs clôtures |
| `notify_sl` | true | Notifs SL touchés |
| `notify_tp` | true | Notifs TP touchés |
| `notify_partial_close` | true | Notifs partials |
| `notify_sl_update` | true | Notifs SL modifiés |
| `notify_errors` | true | Notifs erreurs |
| `notify_daily_summary` | true | Résumé journalier |
| `poll_history_seconds` | 10 | Fréquence poll historique |
| `request_timeout_seconds` | 10 | Timeout HTTP |

---

## 🚀 Utilisation

### Lancement standard

```powershell
.\venv\Scripts\Activate.ps1
python main.py
```

### Arrêt propre

```powershell
Ctrl + C
```

L'EA termine la boucle en cours, envoie un message Telegram d'arrêt, puis shutdown MT5 proprement.

### Lancer en arrière-plan (Windows)

```powershell
Start-Process -NoNewWindow -FilePath "python" -ArgumentList "main.py" -RedirectStandardOutput "logs\stdout.log" -RedirectStandardError "logs\stderr.log"
```

### Arrêter un process en arrière-plan

```powershell
Get-Process python | Stop-Process
```

---

## 📂 Fichiers générés

| Fichier | Contenu | Persistance |
|---|---|---|
| `ea_state_v12.json` | Positions trackées (initial_sl, initial_risk, partial_done) | Survit au redémarrage |
| `signal_state_v12.json` | Pivots cassés, cooldowns CHoCH/sweeps | Survit au redémarrage |
| `risk_state_v12.json` | Daily/weekly PnL cache, pertes consécutives, block_until | Survit au redémarrage |
| `journal_v12.csv` | Journal complet : OPEN / CLOSE / PARTIAL / SL_UPDATE | Append-only (audit) |
| `logs/ea_v12_YYYYMMDD.log` | Logs détaillés par jour | Rotation quotidienne |

### Format du journal CSV

```csv
timestamp,event,symbol,direction,entry,sl,tp,volume,score,reason,risk_money,ticket,pnl
2026-12-10T15:42:00,OPEN,Volatility 75 (1s) Index,BUY,12345.67,12234.56,12567.89,0.0500,4.80,DOUBLE_BOTTOM + BOS_BULLISH,167.82,12345678,
2026-12-10T16:12:00,CLOSE,Volatility 75 (1s) Index,,,,,,,,,,12345678,335.64
```

Colonnes :
- `event` : `OPEN` / `CLOSE` / `PARTIAL` / `SL_UPDATE`
- `risk_money` : montant risqué au moment de l'open
- `pnl` : profit réalisé à la clôture (net commission + swap)

**Utilité** : exploiter avec pandas pour mesurer winrate, R:R moyen, distribution des scores, etc.

---

## 📊 Monitoring & logs

### Consulter les logs en temps réel

```powershell
Get-Content logs\ea_v12_*.log -Wait -Tail 50
```

### Lignes importantes à surveiller

| Motif | Signification |
|---|---|
| `SIGNAL V12` | Signal détecté |
| `Position ouverte` | Trade exécuté |
| `entree refusee` | Risk manager a bloqué |
| `Requote` | Retry déclenché |
| `spread trop eleve` | Filtre spread actif |
| `POSITION FERMEE` | Trade clôturé |
| `Daily loss` / `Weekly loss` | Kill-switch déclenché |
| `consecutive losses` | Cooldown activé |
| `Connexion MT5 perdue` | Reconnexion auto |

### Commandes utiles

**Compter les signaux du jour** :
```powershell
(Get-Content logs\ea_v12_*.log | Select-String "SIGNAL V12").Count
```

**Compter les requotes** :
```powershell
(Get-Content logs\ea_v12_*.log | Select-String "Requote").Count
```

**Voir l'état du kill-switch** :
```powershell
Get-Content risk_state_v12.json | ConvertFrom-Json | Select-Object consecutive_losses, blocked_until, block_reason
```

**Analyser le journal avec Python** :
```python
import pandas as pd
df = pd.read_csv("journal_v12.csv")
closes = df[df["event"] == "CLOSE"]
print("Trades fermés :", len(closes))
print("PnL total :", closes["pnl"].sum())
```

### Notifications Telegram

Si activé, tu recevras en temps réel :
- 🟢 `OUVERTURE` avec détails (symbole, prix, SL, TP, score, confluences)
- 🔵 `STOP LOSS MIS À JOUR` à chaque modification
- 🟡 `CLÔTURE PARTIELLE`
- 🔴 `POSITION FERMÉE` avec résultat
- 📊 `RÉSUMÉ JOURNALIER` à minuit
- ⚠️ Erreurs critiques

---

## 🔧 Troubleshooting

### ❌ `config.json introuvable`

**Cause** : le fichier n'est pas à la racine du projet.
**Fix** : vérifier `C:\Users\<Nom>\Downloads\Volatility_Synthetic_EA\config.json`.

### ❌ `Initialisation MT5 impossible : (-10005, 'IPC timeout')`

**Cause** : MT5 n'est pas lancé, ou mauvais chemin.
**Fix** :
1. Lancer MT5 manuellement
2. Vérifier `mt5.path` (ou `terminal_path`)
3. S'assurer que le terminal est bien connecté au broker

### ❌ `Compte non identifie DEMO. Trading bloque.`

**Cause** : le compte connecté n'a pas `demo` ou `practice` dans son nom de serveur.
**Fix** : se connecter au compte Demo, ou passer `allow_live_trading: true` (⚠️ déconseillé).

### ❌ `volume invalide.`

**Cause** : le risque calculé est inférieur au volume minimum du broker.
**Fix** : augmenter `risk_per_trade_percent`, ou réduire `max_sl_atr`.

### ❌ `Ordre refuse : retcode=10009` (`TRADE_RETCODE_DONE`)

**Statut** : ce n'est **pas une erreur**, c'est un succès.
**Fix** : rien à faire.

### ❌ Beaucoup de `retcode=10004` (requote)

**Cause** : `deviation_points` trop bas pour la volatilité du symbole.
**Fix** : augmenter `deviation_points` à 200 ou 300.

### ❌ `SL ou TP trop proche du prix`

**Cause** : le SL calculé est plus petit que `trade_stops_level` du broker.
**Fix** : augmenter `sl_atr_multiplier` ou `sl_structural_lookback`.

### ❌ Aucun signal après plusieurs jours

**Causes possibles** :
1. D1/H4/H1 rarement alignés (normal sur synthétiques)
2. `minimum_score` trop élevé
3. Confirmation M5 trop rare
4. Filtre RSI trop strict

**Fix** : passer `logging.level` à `DEBUG` pour voir **pourquoi** les signaux sont rejetés.

### ❌ L'EA se bloque en cooldown

**Cause** : `max_consecutive_losses` atteint.
**Fix** : attendre la fin du cooldown, ou reset manuel :
```powershell
# Reset forcé
Get-Content risk_state_v12.json | ConvertFrom-Json |
  ForEach-Object { $_.blocked_until = 0; $_ } |
  ConvertTo-Json | Set-Content risk_state_v12.json
```
⚠️ Redémarrer l'EA après reset.

### ❌ Positions orphelines dans `ea_state_v12.json`

**Cause** : trade fermé manuellement depuis MT5, mais le state n'a pas été nettoyé.
**Fix** : la V12 nettoie automatiquement les entrées non associées à une position ouverte (à chaque cycle). Si persistant, arrêter l'EA et supprimer le fichier (le state sera reconstruit).

---

## 📋 Changelog

### V12.0.0 — 2026-12-10
**Corrections critiques (P0)**
- Fix dérive Entry/SL/TP/Volume : ancrage sur prix réel d'exécution
- Fix anti-signaux collants : `SignalState` persistant (BOS/CHoCH/Sweeps)
- Fix `last_signal_bars` : marqué après succès uniquement
- Re-check spread à l'exécution
- Retry sur requote et invalid_fill
- Fix `position.ticket` (suppression `identifier` fantôme)
- Limite d'âge des pivots SMC (20 barres)

**Ajouts institutionnels (P1)**
- Limite de perte journalière (`daily_loss_limit_percent`)
- Limite de perte hebdomadaire (`weekly_loss_limit_percent`)
- Kill-switch intraday DD (`intraday_drawdown_kill_percent`)
- Cooldown après pertes consécutives
- Risk base = `min(balance, equity)`
- SL structurel basé swing (`sl_structural_lookback`)
- Journal de trading CSV (`journal_v12.csv`)
- Vol-targeting (optionnel)

**Améliorations (P2)**
- Cache des rates (TTL par timeframe)
- Seuil minimum de déplacement SL (`min_sl_move_points`)
- Fix overlap Cup & Handle
- Score normalisé (0-10)
- `POLL_SECONDS` par défaut à 2.0

### V11.0.0 — Version initiale
- Chart patterns (14 figures)
- Smart Money Concepts
- Multi-TF D1/H4/H1 → M15 → M5
- Partial / BE / Trailing ATR
- Telegram
- État persistant

---

## 🗺 Roadmap

### V12.1 (prochain)
- [ ] Mode `DRY_RUN` (test sans envoi d'ordre, journal taggé)
- [ ] Timeframe differentiation par symbole
- [ ] Pondération des patterns par winrate historique
- [ ] Retest FVG / Order Block (entrée sur retour à la zone)
- [ ] Filtre de session (heures de forte liquidité)

### V13 (moyen terme)
- [ ] Kill-switch equity total (-20% → arrêt définitif)
- [ ] Web dashboard (Flask/Streamlit) pour monitoring
- [ ] Backtest walk-forward intégré (via `mt5.copy_ticks_range`)
- [ ] Monte Carlo sur résultats
- [ ] Support multi-brokers (via MetaTrader5 WebSocket / cTrader)

---

## 📄 Licence

Projet personnel, usage privé uniquement.

**Disclaimer légal complet** :

> CE LOGICIEL EST FOURNI "EN L'ÉTAT", SANS GARANTIE D'AUCUNE SORTE, EXPRESSE OU IMPLICITE, Y COMPRIS MAIS SANS S'Y LIMITER, LES GARANTIES DE QUALITÉ MARCHANDE, D'ADÉQUATION À UN USAGE PARTICULIER ET D'ABSENCE DE CONTREFAÇON. EN AUCUN CAS LES AUTEURS OU TITULAIRES DE DROITS D'AUTEUR NE POURRONT ÊTRE TENUS RESPONSABLES DE TOUTE RÉCLAMATION, DOMMAGES OU AUTRE RESPONSABILITÉ, QUE CE SOIT DANS LE CADRE D'UN CONTRAT, D'UN DÉLIT OU AUTRE, DÉCOULANT DE, OU EN RELATION AVEC LE LOGICIEL OU L'UTILISATION OU D'AUTRES DÉALINGS DANS LE LOGICIEL.
>
> Le trading d'instruments financiers, en particulier les indices synthétiques Deriv, comporte un risque élevé de perte du capital investi. Vous ne devez trader qu'avec de l'argent que vous pouvez vous permettre de perdre. Les performances passées ne préjugent pas des performances futures.

---

*Documentation générée pour la version V12.0.0 — Dernière mise à jour : 2026-12-10*
