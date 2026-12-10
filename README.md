# Volatility Synthetic EA V11

**Expert Advisor Python pour MetaTrader 5 — Indices synthétiques Deriv**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![MetaTrader 5](https://img.shields.io/badge/Platform-MetaTrader%205-00A86B)
![Version](https://img.shields.io/badge/Version-11.0-orange)
![Status](https://img.shields.io/badge/Status-Experimental-yellow)
![License](https://img.shields.io/badge/License-Proprietary-lightgrey)

---

## 1. Présentation du projet

**Volatility Synthetic EA V11** est un Expert Advisor développé en Python, conçu pour analyser et trader automatiquement les indices synthétiques disponibles sur la plateforme Deriv via MetaTrader 5.

Le système combine l'analyse multi-timeframe, les figures chartistes classiques, les concepts Smart Money Concepts (SMC), la confirmation des entrées et une gestion automatisée du risque.

L'objectif est de construire un système de trading structuré, capable d'identifier des configurations techniques sur plusieurs unités de temps, de filtrer les signaux et de gérer les positions selon des règles de risque prédéfinies.

Le projet est développé de manière évolutive, avec une architecture destinée à accueillir de futures améliorations stratégiques et techniques.

## 2. Marchés pris en charge

Le système est actuellement configuré pour les instruments suivants :

| Instrument | Description |
|---|---|
| Volatility 75 (1s) Index | Indice synthétique à volatilité élevée |
| Volatility 25 (1s) Index | Indice synthétique à volatilité modérée |

Les symboles doivent être disponibles dans le terminal MetaTrader 5 connecté au compte Deriv.

## 3. Architecture stratégique

Le robot utilise une architecture multi-timeframe organisée autour de quatre niveaux d'analyse.

| Unité de temps | Fonction |
|---|---|
| D1 | Contexte général du marché |
| H4 | Direction structurelle |
| H1 | Alignement de tendance |
| M15 | Figures chartistes et analyse SMC |
| M5 | Confirmation des entrées |

### 3.1 Analyse de tendance — D1 / H4 / H1

Les unités de temps supérieures servent à déterminer le contexte directionnel.

L'analyse repose notamment sur :

- EMA 20.
- EMA 50.
- Alignement directionnel des différentes unités de temps.
- Identification des conditions favorables aux configurations acheteuses ou vendeuses.

L'objectif est d'éviter de prendre des positions sans cohérence avec le contexte général.

### 3.2 Analyse chartiste — M15

Le timeframe M15 est utilisé pour rechercher les principales configurations graphiques.

**Figures de retournement :**
- Head and Shoulders.
- Inverse Head and Shoulders.
- Double Top.
- Double Bottom.

**Figures de continuation :**
- Bull Flags.
- Bear Flags.
- Pennants.

**Figures de compression et de consolidation :**
- Ascending Triangle.
- Descending Triangle.
- Symmetrical Triangle.

**Figures de structure :**
- Rising Wedge.
- Falling Wedge.
- Cup and Handle.

Les détections sont basées sur des règles algorithmiques et des approximations géométriques. Elles ne constituent pas une interprétation visuelle humaine parfaite.

### 3.3 Smart Money Concepts — M15

Le module SMC analyse plusieurs éléments de structure et de liquidité :

| Concept | Fonction |
|---|---|
| BOS | Break of Structure |
| CHoCH | Change of Character |
| Order Blocks | Zones potentielles d'intervention |
| Fair Value Gaps | Déséquilibres de prix |
| Liquidity Sweeps | Détection des prises de liquidité |
| Equal Highs | Identification des sommets similaires |
| Equal Lows | Identification des creux similaires |
| Premium / Discount | Positionnement du prix dans une zone de référence |
| Liquidity Zones | Identification des zones potentielles de concentration des stops |

Ces informations servent à évaluer la qualité d'une configuration et à rechercher des confluences techniques.

### 3.4 Confirmation — M5

Avant une éventuelle entrée en position, le système recherche une confirmation sur M5.

Les éléments techniques utilisés comprennent notamment :

- Chandeliers Engulfing.
- Pin Bars.
- Direction du signal.
- Cohérence avec la configuration identifiée sur M15.

L'objectif est de réduire les entrées prématurées.

## 4. Gestion du risque

La gestion du risque constitue un élément central de l'architecture.

Paramètres de référence :

| Paramètre | Valeur |
|---|---:|
| Risque par trade | 1 % |
| Risque global maximum | 2 % |
| Nombre maximum de positions | 2 |
| Score minimum | 4 |
| Positions par symbole | 1 |

### 4.1 Calcul du volume

Le volume est déterminé en fonction du risque autorisé, de l'équité du compte et de la distance du Stop Loss.

Le système doit également respecter les contraintes de volume et de précision imposées par le symbole négocié.

### 4.2 Protection des positions

Le robot intègre plusieurs mécanismes de gestion :

- Stop Loss.
- Take Profit.
- Fermeture partielle.
- Break-even.
- Trailing Stop basé sur l'ATR.

### 4.3 Contrôle des positions

Le système applique les restrictions suivantes :

- Maximum deux positions ouvertes simultanément.
- Une seule position par symbole.
- Prise en compte des positions manuelles dans les contrôles de risque.
- Limitation du risque global à 2 %.

Les positions manuelles sont prises en compte dans les contrôles de risque, mais leur gestion automatique dépend de leur identification par le système.

## 5. Gestion des ordres

Le module d'exécution utilise l'API Python de MetaTrader 5.

Il prévoit notamment :

- Vérification de la disponibilité des symboles.
- Contrôle du spread.
- Vérification préalable des ordres avec `order_check`.
- Prise en compte des modes d'exécution disponibles.
- Gestion des réponses du serveur de trading.
- Reconnexion au terminal en cas de déconnexion.

Le système utilise également un mécanisme visant à éviter de traiter plusieurs fois un même signal sur une bougie M15.

## 6. Notifications Telegram

Le robot peut envoyer des notifications via Telegram.

Les notifications permettent notamment de suivre les événements du système et les opérations de trading.

La configuration Telegram utilise :

- Un Bot Token.
- Un Chat ID.

Ces informations doivent rester privées et ne doivent jamais être publiées sur GitHub.

## 7. Persistance des données

Le système utilise des fichiers JSON locaux pour conserver certaines informations entre les redémarrages.

Les fichiers d'état permettent notamment de préserver les données nécessaires à la continuité du fonctionnement du robot.

Les fichiers de configuration privés, les états de trading et les logs sont exclus du dépôt GitHub.

## 8. Technologies utilisées

| Technologie | Utilisation |
|---|---|
| Python | Langage principal |
| MetaTrader 5 | Connexion et exécution des ordres |
| NumPy | Calculs numériques et analyse |
| JSON | Configuration et persistance |
| Telegram Bot API | Notifications |
| Git | Gestion des versions |
| GitHub | Hébergement du code source |

## 9. Installation

### Prérequis

Avant l'installation, vérifier la disponibilité des éléments suivants :

- Windows 10 ou Windows 11.
- Python 3.10 ou version ultérieure.
- MetaTrader 5 installé.
- Un compte Deriv compatible avec les indices synthétiques.
- Git installé.
- Une connexion Internet.

### Étape 1 — Cloner le dépôt

```bash
git clone https://github.com/josuekelly-droid/Volatility-Synthetic-EA.git
```

### Étape 2 — Accéder au projet

```bash
cd Volatility-Synthetic-EA
```

### Étape 3 — Créer un environnement virtuel

```bash
python -m venv venv
```

### Étape 4 — Activer l'environnement virtuel

Sous Windows PowerShell :

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\venv\Scripts\Activate.ps1
```

### Étape 5 — Installer les dépendances

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Étape 6 — Configurer le robot

Créer un fichier local `config.json` à partir de `config.example.json`.

Renseigner les paramètres nécessaires :

- Identifiants MetaTrader 5, si une connexion explicite est nécessaire.
- Serveur Deriv.
- Chemin du terminal MT5, si nécessaire.
- Symboles à surveiller.
- Paramètres stratégiques.
- Paramètres de risque.
- Paramètres d'exécution.
- Paramètres de gestion des positions.
- Paramètres Telegram.

**Important :** le fichier `config.json` est privé et ne doit jamais être envoyé sur GitHub.

Les sections de configuration doivent être renseignées conformément aux paramètres attendus par `main.py`.

### Étape 7 — Lancer le robot

```bash
python main.py
```

Le terminal doit afficher les informations de connexion, les symboles activés, les paramètres de risque et les événements d'analyse.

## 10. Structure du projet

```text
Volatility-Synthetic-EA/
│
├── main.py
│   └── Programme principal de l'Expert Advisor
│
├── config.example.json
│   └── Modèle de configuration publique
│
├── config.json
│   └── Configuration privée locale (non publiée)
│
├── requirements.txt
│   └── Dépendances Python
│
├── README.md
│   └── Documentation du projet
│
├── README.txt
│   └── Ancienne documentation
│
├── run.bat
│   └── Script de lancement Windows
│
├── logs/
│   └── Journaux d'exécution locaux
│
├── ea_state.json
│   └── État local du robot
│
├── ea_state_v11.json
│   └── État local de V11
│
└── .gitignore
    └── Fichiers exclus de Git
```

Les fichiers privés et les répertoires générés localement ne sont pas destinés à être versionnés.

## 11. Sécurité

Quelques règles essentielles doivent être respectées :

- Ne jamais publier les identifiants du compte Deriv.
- Ne jamais publier les mots de passe MT5.
- Ne jamais publier les tokens Telegram.
- Ne pas intégrer de secrets directement dans le code.
- Conserver les configurations privées hors du dépôt.
- Utiliser un dépôt GitHub privé pendant le développement.
- Ne jamais tester une nouvelle version directement sur un compte réel sans validation préalable.

## 12. Tests et validation

Le projet est expérimental.

Avant toute utilisation en conditions réelles, les éléments suivants doivent être validés :

1. Fiabilité de la détection des figures chartistes.
2. Exactitude de l'identification des structures SMC.
3. Absence de biais d'anticipation dans les signaux.
4. Cohérence des confirmations M5.
5. Calcul correct des volumes.
6. Respect du risque global.
7. Fiabilité des clôtures partielles.
8. Fonctionnement du Break-even.
9. Fonctionnement du Trailing Stop.
10. Comportement après redémarrage et déconnexion MT5.

Les tests doivent comprendre du backtesting lorsque les données appropriées sont disponibles, des tests hors échantillon et une période prolongée sur compte démo.

## 13. Limites du système

Les figures chartistes et les concepts SMC sont détectés par des algorithmes reposant sur des règles et des tolérances numériques.

Ils peuvent produire :

- Des faux signaux.
- Des configurations incomplètes.
- Des détections tardives.
- Des divergences par rapport à l'analyse graphique manuelle.

Le score de confluence est un indicateur heuristique. Il ne représente pas une probabilité statistique de réussite.

Aucune performance financière n'est garantie.

## 14. Roadmap

Les évolutions envisagées pour les prochaines versions comprennent :

- [ ] Amélioration de la détection des figures chartistes.
- [ ] Optimisation des algorithmes SMC.
- [ ] Amélioration du système de scoring.
- [ ] Développement d'un module de backtesting.
- [ ] Analyse des performances par symbole.
- [ ] Tableau de bord de suivi des opérations.
- [ ] Optimisation des paramètres stratégiques.
- [ ] Amélioration de la gestion des positions après redémarrage.
- [ ] Rapports statistiques et journalisation avancée.
- [ ] Tests de robustesse sur différentes périodes de marché.

## 15. Version actuelle

**Volatility Synthetic EA V11**

Cette version constitue une étape de développement de l'architecture multi-timeframe et de l'intégration des concepts chartistes et SMC.

Le développement reste actif. Les fonctionnalités et les paramètres pourront évoluer au fil des validations et des améliorations.

## 16. Licence et propriété du projet

Volatility Synthetic EA est un projet développé à des fins de recherche, d'expérimentation et de développement logiciel.

Tous droits réservés.

Toute redistribution, commercialisation ou utilisation commerciale du code nécessite l'autorisation préalable du propriétaire du projet.

## 17. Avertissement sur les risques

Le trading d'indices synthétiques comporte des risques financiers importants.

Ce logiciel est fourni à titre expérimental et éducatif. Il ne constitue ni un conseil financier ni une garantie de rentabilité.

L'utilisateur reste entièrement responsable de ses décisions de trading, de la configuration du robot et des risques associés à son utilisation.

**Il est fortement recommandé de commencer exclusivement sur un compte démo et de valider rigoureusement chaque version avant toute utilisation sur un compte réel.**

---

**Project:** Volatility Synthetic EA  
**Version:** V11  
**Platform:** MetaTrader 5  
**Language:** Python  
**Repository:** https://github.com/josuekelly-droid/Volatility-Synthetic-EA
