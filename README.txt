VOLATILITY SYNTHETIC EA — V75 (1s) / V25 (1s)
================================================

INSTALLATION
1. Windows 10/11 + MetaTrader 5 Deriv installé et connecté.
2. Installer Python 3.10 ou 3.11 64-bit.
3. Vérifier les noms exacts des symboles dans Market Watch.
4. Adapter les clés "symbols" dans config.json aux noms exacts du broker.
5. Si MT5 est déjà connecté, laisser login=0 et terminal_path vide.
   Sinon renseigner login/server et garder le mot de passe uniquement en local.
6. Lancer run.bat.

PARAMÈTRES INITIAUX
- Une position maximum par indice (deux positions possibles en parallèle).
- Risque calculé à 1 % de l'equity par position.
- Risque ouvert total plafonné à 2 %.
- Pas de filtre Forex Factory ni de sessions horaires.
- Scan continu, signaux calculés sur bougies clôturées M1 et alignement M5/M15.
- Reconnaissance algorithmique : doubles sommets/creux, BOS/CHoCH structurel,
  HH/HL, LH/LL, triangles, drapeaux, FVG, breakout/retest, H&S, pin bars,
  engulfing. Certaines figures complexes sont des approximations quantitatives,
  pas une reconnaissance visuelle humaine.

IMPORTANT
- 24/7 signifie que le programme boucle sans filtre de session. Il ne peut pas
  fonctionner si le PC, MT5, Internet ou le serveur broker est arrêté/déconnecté.
- Le nom des symboles et les spécifications contractuelles varient selon le compte.
- Si MT5 renvoie un symbole inexistant, corriger config.json avec le nom affiché
  dans Market Watch.
- Le code doit être exécuté d'abord sur compte démo et validé avec Strategy Tester/
  forward test. Aucun rendement n'est garanti.
- Le risque effectif peut différer en cas de slippage, gaps, commissions ou exécution.
- Le calcul du volume utilise order_calc_profit du broker; si le broker ne fournit
  pas une estimation fiable, aucune entrée n'est envoyée.
- Ne pas partager config.json avec les identifiants de compte.
