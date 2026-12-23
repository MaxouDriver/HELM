# Helm

Helm est un arbitre énergétique pour Home Assistant. Il pilote une batterie
Zendure SolarFlow et le ballon d'eau chaude avec le contrat EDF Tempo. Il répartit aussi le surplus solaire et la puissance disponible
avec [Radiator Orchestrator](https://github.com/MaxouDriver/radiator-orchestrator).

La décision et ses raisons sont dans l'ADR-001.

## Principe

```
custom_components/helm/
├── engine/          cœur pur : aucune dépendance à Home Assistant, testé
│   ├── model.py     entrées, réglages, mémoire, décision
│   ├── tariff.py    fournisseur de prix abstrait + Tempo
│   ├── decide.py    surplus, batterie (R1-R10), limite de puissance
│   └── boiler.py    ballon : nuit, solaire, indicateurs
├── controller.py    lit les capteurs, appelle le moteur, applique les ordres
├── panel.py         panneau « Helm » de la barre latérale
├── websocket.py     données du panneau, envoyées après chaque calcul
├── frontend/        le panneau (JavaScript simple, sans compilation)
├── sensor.py        ce que Helm veut et pourquoi
└── switch.py        mode conseil
```

Le moteur reçoit un instantané : l'heure, les prix, le SOC, le compteur, le ballon et
les radiateurs. Il renvoie les ordres et la règle appliquée. Les règles
parlent en prix, pas en couleurs : par exemple, R1 charge si « prix de nuit ÷
rendement + usure + marge < prix maximal des heures pleines à venir ». Tempo
n'est qu'un fournisseur de prix parmi d'autres.

À chaque minute, et à chaque changement d'un capteur :

1. surplus solaire = soleil restant une fois servies les charges que Helm ne pilote pas ;
2. partage : chauffage, puis batterie, puis ballon ;
3. ordres : ballon, batterie ;
4. limite de puissance (5,2 kW le jour, 6 kW la nuit) : d'abord le ballon et la batterie ; les radiateurs reçoivent le reste.

## Règles

| Règle | Statut | Où |
|---|---|---|
| R1 charge réseau avant une heure pleine chère (couleur inconnue → supposée rouge en semaine d'hiver) | v1 | `decide_battery_offpeak` |
| R2 décharge en heure pleine chère, plage 5-100 % en option | v1 | `decide_battery_peak` |
| R3 pas de charge réseau ni de décharge la nuit sinon | v1 | `decide_battery_offpeak` |
| R4 cycle solaire quotidien en heures pleines | v1 | `decide_battery_peak` |
| R5 la veille d'un jour cher annoncé, garder le solaire | v1 | `decide_battery_peak` |
| R6 vider la nuit l'été pour faire de la place | v2 (prévision) | — |
| R7 alerte si la charge n'a pas démarré 15 min après l'heure prévue | v1 | `decide` |
| R8 grille de prix datée, alerte après six mois | v1 | `TempoTariff.warnings` |
| R9 charge tardive, finie vers 5 h | v1 | `charge_start` |
| R10 décharge efficace (> 400 W) et écrêtage des pointes | v1 | `decide_battery_peak`, `apply_power_limit` |
| R11 chauffage VMC dans l'arbitre | **abandonnée** : le chauffage VMC est piloté par Radiator Orchestrator | — |
| R12 repli si Helm se tait | v1, côté HA | [docs/repli.md](docs/repli.md) |
| Ballon sur surplus : seuil, 5 min stables, coupure après 2-3 min d'import, 10 min de repos | v1 | `decide_boiler` |
| Cible de charge variable selon la prévision solaire | v2 | — |

## Ce que Helm publie

| Entité | Contenu |
|---|---|
| `sensor.helm_battery_mode` | mode voulu ; attributs : règle, raison, plage SOC, début de charge |
| `sensor.helm_water_heater` | `on` / `off` / `unchanged`, avec la raison |
| `sensor.helm_solar_power_for_the_radiators` | surplus attribué aux radiateurs (pour Orchestrator) |
| `sensor.helm_radiators_power_budget` | budget de puissance des radiateurs (pour Orchestrator) |
| `sensor.helm_solar_surplus` | surplus et partage complet en attributs |
| `sensor.helm_alerts` | nombre d'alertes en cours et leur liste |
| `sensor.helm_last_decision` | horodatage, historique des 20 derniers changements, dernières écritures |
| `switch.helm_advisory_mode` | **mode conseil**, allumé par défaut |

Chaque changement de décision est aussi émis comme évènement `helm_decision`.
Le logbook et l'historique gardent ainsi la trace de chaque choix.

## Le panneau

Helm ajoute une page **Helm** à la barre latérale, sans rien à configurer :

- la décision en cours pour la batterie et le ballon, et sa raison ;
- les puissances actuelles, la limite de puissance et le partage du surplus solaire ;
- les courbes des dernières 24 heures, lues dans les statistiques de Home Assistant ;
- les prix à venir, les alertes, les dernières décisions et commandes ;
- le passage en mode conseil et le retour, avec confirmation.

Le panneau est en français si Home Assistant est en français, sinon en anglais.
Les 50 dernières décisions et commandes sont conservées au redémarrage.

## Installation et mise en route

1. Ajouter le dépôt dans HACS (intégration personnalisée), installer, redémarrer.
2. Ajouter l'intégration **Helm**. Les entités de l'ADR sont proposées par défaut.
3. Laisser le **mode conseil** allumé : Helm calcule et journalise sans rien commander.
   Les automatisations actuelles restent actives.
4. Pendant deux semaines, comparer `sensor.helm_battery_mode` au comportement actuel.
5. Côté Orchestrator, lire les deux capteurs publiés et activer
   `switch.radiator_orchestrator_solar_priority`.
6. Désactiver « Battery – Tempo red day plan » et les automatisations solaires du ballon,
   puis éteindre le mode conseil.
7. Installer l'automatisation de repli ([docs/repli.md](docs/repli.md)).

## Cohabitation avec Radiator Orchestrator

Tant qu'Orchestrator n'est pas adapté (étape 4 de l'ADR), les deux intégrations ne se lisent pas :

- Orchestrator garde sa propre limite (5,2 kW jour et nuit), sa coupure de surcharge et
  sa soustraction de la charge batterie. Les capteurs publiés par Helm pour les radiateurs
  sont seulement informatifs.
- Helm lit la puissance des radiateurs sur `sensor.radiators_power`, le même capteur
  qu'Orchestrator.
- Les deux lisent les mêmes capteurs Jour Tempo.
- En mode pilotage, régler la limite de nuit de Helm sur 5 200 W tant qu'Orchestrator
  coupe les radiateurs au-delà. Sinon, Helm laisse charger la batterie ou n'écrête qu'à
  partir de 6 kW, alors qu'Orchestrator coupe dès 5,2 kW.

## Tests

```bash
uv venv -p 3.13 .venv && uv pip install -p .venv pytest pytest-homeassistant-custom-component home-assistant-frontend
.venv/bin/pytest -q                                   # moteur : un scénario par règle
.venv/bin/pytest -q -c tests_ha/pytest.ini tests_ha   # intégration dans un Home Assistant de test
```

La CI GitHub lance les deux suites, hassfest et la validation HACS.

## Choix d'interprétation à valider

- **R10 « décharge au-delà de 400 W »** : hors heure pleine chère, la batterie passe en
  `smart_charge_only` quand la maison tirerait moins de 400 W en moyenne. Elle repasse en
  `smart_matching` au-dessus de 400 W, avec une hystérésis de 150 W. La moyenne porte sur
  environ 15 min, car les radiateurs s'allument et s'éteignent sans cesse. Le changement n'a lieu
  qu'après 5 min de suite de l'autre côté du seuil : chaque changement de mode est une
  écriture dans la Zendure. Les jours rouges, elle décharge toujours. Mettre le réglage à 0
  désactive ce seuil.
- **Coupure du compteur** : si la puissance réseau manque, Helm garde la dernière mesure
  pendant 2 min, sans alerte. Au-delà, il alerte et garde le dernier choix de R10.
- **R5** ne s'applique que si la couleur de demain est publiée. Une couleur seulement
  supposée rouge ne fait pas garder le solaire.
- **Chauffage VMC** : c'est un chauffage, il revient donc à Radiator Orchestrator
  (« Piloter le chauffage VMC »). Pour Helm, sa consommation est une charge qu'il ne
  pilote pas : quand il tourne sur le soleil, ce soleil n'est pas offert au ballon.
- **Ballon la nuit** : chauffe conservée de 22:15 à 04:30, comme aujourd'hui.
  La réduction de la chauffe de nuit est prévue en v2.
- **Puissance du ballon** : mesurée par le saut du compteur 20 s après la fermeture du
  contacteur. Sans saut, le ballon est considéré plein jusqu'au soir.
- **Surplus absorbable par les radiateurs** : Orchestrator ne le publie pas encore. Sans ce
  capteur, Helm n'attribue pas de soleil aux radiateurs.

## Licence

MIT, voir [LICENSE](LICENSE).
