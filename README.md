# Dynamic Dock

Un dock qui s'adapte à ce que tu utilises **vraiment**.

Dynamic Dock observe les applications lancées via systemd, calcule un score
d'usage pondéré dans le temps, puis met à jour les favoris de **GNOME Shell**
ou les lanceurs du **dock KDE Plasma**. Les applications lancées une ou deux
fois ne prennent pas la place des outils du quotidien.

- Zéro dépendance Python, une seule base SQLite.
- Installation utilisateur, sans root.
- Mise à jour horaire via un timer systemd.
- Tous les facteurs de sélection sont ajustables (`--set` ou fichier JSON).
- Règles explicables (`--explain`) et validées (une valeur absurde est refusée).
- Compatible GNOME et KDE Plasma (X11 et Wayland).

## Sommaire

- [Comment ça marche](#comment-ça-marche)
- [Installation](#installation)
- [Ajuster les paramètres](#ajuster-les-paramètres)
- [Tous les paramètres](#tous-les-paramètres)
- [Comprendre chaque facteur](#comprendre-chaque-facteur)
- [Recettes](#recettes)
- [Ligne de commande](#ligne-de-commande)
- [Données et vie privée](#données-et-vie-privée)
- [Désinstallation](#désinstallation)
- [Dépannage](#dépannage)
- [Développement](#développement)
- [Licence](#licence)

## Comment ça marche

### 1. Un lancement = une unité systemd

La plupart des scripts « dock intelligent » comptent les lignes de log. C'est
un piège : VLC peut écrire des milliers de lignes pour une seule ouverture.
Dynamic Dock ne compte que les **unités systemd éphémères** créées au démarrage
d'une application :

| Type | Exemple |
|---|---|
| Application classique | `app-gnome-firefox-12345.scope` |
| Snap | `snap.firefox.firefox-<uuid>.scope` |
| Flatpak | `app-flatpak-com.foo.Bar-12345.scope` |
| Service à instance | `libreoffice26.8-writer@<uuid>.service` |

Chaque unité est résolue vers un fichier `.desktop`. Les handlers
`NoDisplay=true` (par exemple `positron-url-handler.desktop`) ne volent plus
les lancements de l'application principale.

### 2. Regroupement en sessions

Plusieurs unités peuvent être créées pour un même lancement (démarrage de
l'application, ouverture d'un fichier, etc.). Les événements séparés de moins
de **20 minutes** sont fusionnés en une seule session.

### 3. Score pondéré : fréquence, récence et durée

Chaque session pèse :

```text
poids = multiplicateur_durée × exp(-ln(2) × âge / demi-vie)
```

- **Récence** : demi-vie de **7 jours**. Une session d'aujourd'hui vaut deux fois
  plus qu'une session d'il y a une semaine.
- **Durée** : systemd écrit à l'arrêt d'une application
  `Consumed ... over 4h 6min 8.344s wall clock time`. Cette durée est ramenée
  entre 0 et 1 par une échelle logarithmique, plafonnée à **8 h par session**,
  puis centrée sur la moyenne de tes propres sessions. Une session très longue
  ne peut donc pas écraser le classement, et une session sans durée connue
  reste neutre.
- **Fréquence** : le nombre de sessions reste le socle du score.

Deux garde-fous :

- **Plafond de 3 sessions par jour** : une journée intensive ne suffit pas à
  installer une application pour trois semaines.
- **Fenêtre glissante de 21 jours** pour le classement, purge à 90 jours.

Le score reste exprimé en « sessions équivalentes » : les seuils ci-dessous
gardent donc la même signification, même quand la durée est activée.

### 4. Seuils d'entrée et de maintien

Une application **entre** dans le dock si, sur 21 jours :

| Critère | Valeur |
|---|---|
| Sessions distinctes | ≥ 5 |
| Jours différents | ≥ 3 |
| Dernière utilisation | < 10 jours |
| Score | ≥ 1.2 |

Une application **déjà présente** y reste avec des seuils plus souples
(hystérésis), pour éviter les allers-retours :

| Critère | Valeur |
|---|---|
| Sessions distinctes | ≥ 3 |
| Jours différents | ≥ 2 |
| Dernière utilisation | < 21 jours |
| Score | ≥ 0.5 |

Les applications de `fixed_apps` sont toujours présentes, dans l'ordre indiqué.
Celles de `exclude_apps` ne sont jamais ajoutées automatiquement.

## Prérequis

- Linux avec GNOME Shell ou KDE Plasma.
- Python **3.10+** (aucun paquet externe).
- `journalctl` (systemd) pour la collecte.
- `gsettings` pour GNOME, `qdbus`/`gdbus` pour KDE.
- `systemctl --user` pour le timer (optionnel).

## Installation

```bash
git clone https://github.com/elidpremier/dynamic-dock.git
cd dynamic-dock
./install.sh
```

L'installateur :

1. copie le paquet dans `~/.local/share/dynamic-dock` ;
2. crée la commande `~/.local/bin/dynamic-dock` ;
3. installe `~/.config/dynamic-dock/config.json` s'il n'existe pas ;
4. active le timer `dynamic-dock.timer` (mise à jour horaire) ;
5. importe une première fois le journal.

Options :

```bash
./install.sh --no-sync      # ne pas importer le journal maintenant
./install.sh --no-systemd   # ne pas activer le timer
./install.sh --force        # écraser la configuration existante
PREFIX=/opt/dd ./install.sh # préfixe personnalisé
```

Vérifie ensuite que `~/.local/bin` est dans ton `PATH`, puis :

```bash
dynamic-dock --status
```

> **Premier import** : il parcourt 60 jours de journal et peut prendre une
> minute. Les exécutions suivantes sont incrémentales (moins d'une seconde).

## Ajuster les paramètres

Deux méthodes équivalentes : la commande `--set` (recommandée) ou l'édition
directe de `~/.config/dynamic-dock/config.json`.

### Avec `--set`

```bash
# Fenêtre d'analyse : 21 -> 30 jours
dynamic-dock --set lookback_days=30

# Décroissance plus lente : demi-vie de 14 jours
dynamic-dock --set time_decay_half_life_days=14

# Durée d'utilisation : influence plus forte, plafond à 4 h
dynamic-dock --set duration_weight=1.0
dynamic-dock --set max_session_minutes=240

# Être plus exigeant à l'entrée
dynamic-dock --set min_sessions_to_add=8
dynamic-dock --set min_distinct_days_to_add=4

# Mettre GNOME et KDE à jour
dynamic-dock --set target_desktop=both

# Liste complète (JSON ou virgules)
dynamic-dock --set fixed_apps='["firefox_firefox.desktop","org.kde.kate.desktop"]'
dynamic-dock --set exclude_apps=org.videolan.VLC.desktop,com.microsoft.Edge.desktop
```

Chaque `--set` est **validé** : type, bornes et cohérence entre paramètres.
Une valeur refusée n'écrit rien, la configuration précédente reste intacte.

```bash
dynamic-dock --get lookback_days     # affiche une valeur
dynamic-dock --config                # affiche toute la configuration
dynamic-dock --reset                 # revient aux valeurs par défaut
```

### Applications fixes et exclues

```bash
dynamic-dock --add-fixed org.jamovi.jamovi.desktop
dynamic-dock --remove-fixed org.jamovi.jamovi.desktop

dynamic-dock --add-exclude com.microsoft.Edge.desktop
dynamic-dock --remove-exclude com.microsoft.Edge.desktop
```

Les entrées doivent être des noms de fichiers `.desktop`.

### Combiner avec un diagnostic

`--set` s'applique immédiatement. Pour voir l'effet dans la foulée :

```bash
dynamic-dock --set lookback_days=30 --status
```

Sans `--status`, la commande enregistre et s'arrête ; le timer appliquera le
nouveau dock à la prochaine exécution (ou lance `dynamic-dock` à la main).

### Avec le fichier JSON

```bash
$EDITOR ~/.config/dynamic-dock/config.json
dynamic-dock --status
```

Le fichier est relu à chaque exécution. Les clés manquantes sont ajoutées
automatiquement avec leur valeur par défaut.

## Tous les paramètres

Modèle complet : [`config.example.json`](config.example.json).

### Applications et taille du dock

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `max_dock_items` | entier | `25` | Taille maximale du dock (fixes + dynamiques). |
| `fixed_apps` | liste | voir modèle | Toujours présentes, dans cet ordre, en tête du dock. |
| `exclude_apps` | liste | voir modèle | Jamais ajoutées automatiquement. |

### Fenêtre et décroissance

| Clé | Type | Défaut | Bornes | Effet |
|---|---|---:|---|---|
| `lookback_days` | entier | `21` | 1–3650 | **Fenêtre d'analyse** : profondeur de l'historique pris en compte. |
| `time_decay_half_life_days` | nombre | `7` | 0.1–3650 | Temps au bout duquel une session compte moitié moins. |
| `session_gap_minutes` | entier | `20` | 1–1440 | Écart minimal entre deux sessions distinctes. |
| `max_sessions_per_day` | entier | `3` | 1–100 | Sessions comptées au maximum pour un même jour. |

### Durée d'utilisation

| Clé | Type | Défaut | Bornes | Effet |
|---|---|---:|---|---|
| `duration_weight` | nombre | `0.5` | 0–5 | Influence de la durée sur le score. `0` = ignorer la durée. |
| `duration_reference_minutes` | nombre | `10` | 1–1440 | « Session normale » servant d'échelle logarithmique. |
| `max_session_minutes` | nombre | `480` | 1–1440 | Plafond de durée retenu par session (8 h). Doit être ≥ la référence. |

### Seuils pour entrer dans le dock

| Clé | Type | Défaut | Bornes | Effet |
|---|---|---:|---|---|
| `min_sessions_to_add` | entier | `5` | 0–10000 | Sessions minimales sur la fenêtre. |
| `min_distinct_days_to_add` | entier | `3` | 0–3650 | Jours différents minimaux. |
| `min_last_used_days_to_add` | nombre | `10` | 0–3650 | Inactivité maximale (jours). |
| `min_score_to_add` | nombre | `1.2` | 0–1000000 | Score minimal. |

### Seuils pour rester dans le dock

| Clé | Type | Défaut | Bornes | Effet |
|---|---|---:|---|---|
| `min_sessions_to_keep` | entier | `3` | 0–10000 | Sessions minimales une fois dans le dock. |
| `min_distinct_days_to_keep` | entier | `2` | 0–3650 | Jours différents minimaux une fois dans le dock. |
| `min_last_used_days_to_keep` | nombre | `21` | 0–3650 | Inactivité maximale une fois dans le dock. |
| `min_score_to_keep` | nombre | `0.5` | 0–1000000 | Score minimal une fois dans le dock. |

### Données

| Clé | Type | Défaut | Bornes | Effet |
|---|---|---:|---|---|
| `retention_days` | entier | `90` | 1–3650 | Purge des événements plus anciens. Doit être ≥ `lookback_days`. |
| `rebuild_days` | entier | `60` | 1–3650 | Profondeur du réimport avec `--rebuild`. Doit être ≤ `retention_days`. |

### Intégration et filtres

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `target_desktop` | texte | `auto` | `auto`, `kde`, `gnome` ou `both`. |
| `sync_gnome_on_kde` | booléen | `false` | Met aussi GNOME à jour depuis une session KDE. |
| `extra_desktop_dirs` | liste | `[]` | Dossiers `.desktop` supplémentaires (ex. application installée dans `/opt`). |
| `ignore_unit_patterns` | liste | `[]` | Regex d'unités systemd à ignorer, en plus des filtres internes. |
| `background_tokens` | liste | liste fournie | Sous-chaînes d'unités considérées comme du bruit système. |
| `kde_task_manager_plugins` | liste | `icontasks`, `taskmanager` | Types d'applets KDE dont les lanceurs sont synchronisés. |

### Interne

| Clé | Type | Défaut | Effet |
|---|---|---|---|
| `config_version` | entier | `3` | Version du schéma. **Ne pas modifier.** |

## Comprendre chaque facteur

### Fenêtre d'analyse (`lookback_days`)

C'est la période sur laquelle les sessions sont comptées.

- **Courte (14–21 j)** : le dock suit les habitudes récentes, mais une
  application utilisée ponctuellement peut sortir plus vite.
- **Longue (30–60 j)** : plus stable, mais plus lente à réagir à un changement
  d'habitude.

Augmenter `lookback_days` au-delà de l'historique déjà importé nécessite un
`--rebuild` pour aller chercher les anciens événements dans le journal.
Diminuer la valeur s'applique immédiatement.

### Demi-vie (`time_decay_half_life_days`)

Contrôle le poids du passé.

- **5 j** : très réactif, le dock change vite.
- **7 j** : équilibré (défaut).
- **14–30 j** : privilégie la régularité sur le long terme.

### Durée d'utilisation (`duration_weight`, `duration_reference_minutes`, `max_session_minutes`)

La durée vient du journal systemd, à l'arrêt de l'unité :

```text
app-gnome-firefox-1234.scope: Consumed 12min CPU time
  over 1h 24min 8.344s wall clock time, 900M memory peak.
```

Elle est convertie en secondes, puis ramenée dans `[0, 1]` :

```text
r = ln(1 + min(durée, plafond) / référence) / ln(1 + plafond / référence)
multiplicateur = 1 + poids × (r - r_moyen)
```

`r_moyen` est la moyenne pondérée par la récence de **tes** sessions : le
multiplicateur moyen vaut donc 1, et les seuils en « sessions » restent
valables. Concrètement, une application devient plus lourde qu'une autre si
elle est utilisée plus longtemps, sans qu'une session de 12 h écrase tout.

- `duration_weight=0` : durée ignorée, score = sessions × récence (ancien
  comportement).
- `0.3` : influence discrète.
- `0.5` : défaut.
- `1.0` : les longues sessions pèsent nettement plus.
- `> 1.5` : à réserver aux usages où le temps passé est le critère principal.

`duration_reference_minutes` fixe le point de bascule de l'échelle : une
session de cette durée a un `r` intermédiaire. `max_session_minutes` protège
contre une application laissée ouverte toute la nuit.

```bash
dynamic-dock --set duration_weight=0            # ignorer la durée
dynamic-dock --set duration_weight=0.3          # influence discrète
dynamic-dock --set duration_weight=1.0          # privilégier les longues sessions
dynamic-dock --set max_session_minutes=240      # plafond à 4 h
dynamic-dock --set duration_reference_minutes=30
```

**Limites assumées** : la durée systemd mesure le temps d'**ouverture**, pas
le temps d'interaction. Un navigateur ouvert en arrière-plan compte comme
utilisé. C'est pourquoi la durée est plafonnée, compressée par un logarithme
et centrée, au lieu d'être ajoutée brute. Les sessions dont l'arrêt n'a pas
été journalisé restent neutres (multiplicateur 1). Pour appliquer la durée à
l'historique déjà présent, lance `dynamic-dock --rebuild`.

Cette approche s'inspire de deux implémentations éprouvées :

- **KDE KActivities** (`kactivitymanagerd`), qui alimente les « applications
  fréquentes » de Plasma : `score += minutes × exp(-âges_jours / 32)`, avec un
  événement d'accès compté comme une minute.
- **Firefox Frecency**, qui combine fréquence, récence (demi-vie 30 j) et
  durée de consultation pour promouvoir une visite « intéressante ».

L'ajout du plafond et de la normalisation logarithmique vient de la
littérature sur le *dwell time* : une durée brute favorise les pages ou
fenêtres laissées ouvertes, il faut la saturer avant de l'utiliser.

Références :

- [KDE KActivities – `ResourceScoreCache.cpp`](https://github.com/KDE/kactivitymanagerd/blob/master/src/service/plugins/sqlite/ResourceScoreCache.cpp)
- [Firefox – classement Frecency](https://firefox-source-docs.mozilla.org/browser/urlbar/ranking.html)
- [Xie et al., *Reweighting Clicks with Dwell Time in Recommendation*](https://arxiv.org/abs/2209.09000)

### Écart de session (`session_gap_minutes`)

Deux événements séparés par moins de cette durée sont un seul lancement.

- **10 min** : compte davantage d'ouvertures distinctes.
- **20 min** : bon compromis.
- **60 min** : fusionne les relances rapprochées, utile si tu ouvres et fermes
  souvent la même application.

### Plafond quotidien (`max_sessions_per_day`)

Limite l'influence d'une journée intensive.

- **1–2** : très strict, une journée ne peut pas faire entrer une application.
- **3** : défaut.
- **5+** : une grosse journée pèse davantage.

### Seuils d'entrée et de maintien

Les seuils d'entrée sont volontairement plus stricts que ceux de maintien :
c'est l'hystérésis. Une application doit faire ses preuves pour entrer, puis
reste tant qu'elle n'est pas vraiment abandonnée.

Pour un dock **plus sélectif** :

```bash
dynamic-dock --set min_sessions_to_add=8 \
             --set min_distinct_days_to_add=4 \
             --set min_score_to_add=2.0
```

Pour un dock **plus permissif** :

```bash
dynamic-dock --set min_sessions_to_add=4 \
             --set min_distinct_days_to_add=2 \
             --set min_score_to_add=1.0
```

Les seuils de maintien doivent rester plus souples que ceux d'entrée, sinon
une application peut entrer puis sortir immédiatement.

### Rétention et réimport (`retention_days`, `rebuild_days`)

- `retention_days` supprime les événements trop anciens à chaque exécution.
- `rebuild_days` définit la profondeur du `--rebuild`.
- Contraintes : `retention_days >= lookback_days` et
  `rebuild_days <= retention_days`.

Exemple pour analyser 60 jours :

```bash
dynamic-dock --set retention_days=120 \
             --set rebuild_days=90 \
             --set lookback_days=60 \
             --rebuild
```

### Filtres de bruit (`background_tokens`, `ignore_unit_patterns`)

Le dock ignore déjà les démons système connus. Pour ajouter un filtre :

```bash
# Ignorer toute unité dont le nom commence par app-mon-service-
dynamic-dock --set ignore_unit_patterns='["^app-mon-service-"]'

# Ajouter un jeton (sous-chaîne, insensible à la casse)
dynamic-dock --set background_tokens='["mon-daemon","telemetry"]'
```

`ignore_unit_patterns` accepte des expressions régulières. Une regex invalide
est ignorée sans faire échouer la collecte.

### Dossiers `.desktop` supplémentaires (`extra_desktop_dirs`)

Si une application installe son fichier `.desktop` hors des chemins XDG :

```bash
dynamic-dock --set extra_desktop_dirs='["/opt/mon-app/share/applications"]'
```

Les emplacements standards restent scannés.

### Ce qui reste interne (et pourquoi)

Quelques constantes ne sont pas exposées dans la configuration, car les
modifier casserait la collecte ou l'intégration au bureau :

- les formats d'unités systemd reconnus (`app-*.scope`, `snap.*.scope`,
  services à instance) ;
- le recouvrement de 60 secondes lors de la synchronisation du journal
  (anti-doublon) ;
- le schéma GNOME (`org.gnome.shell`, clé `favorite-apps`) ;
- le fichier KDE `plasma-org.kde.plasma.desktop-appletsrc` ;
- la structure de la formule (somme pondérée de sessions). Ses leviers sont
  réglables : demi-vie, poids de la durée, référence et plafond.

Tout ce qui influence la **sélection** (fenêtre, décroissance, sessions,
seuils, taille, filtres, applications) est ajustable ci-dessus.

## Recettes

**Dock plus stable, moins de changements**

```bash
dynamic-dock --set lookback_days=30 \
             --set time_decay_half_life_days=14 \
             --set min_sessions_to_add=6
```

**Dock plus réactif**

```bash
dynamic-dock --set lookback_days=14 \
             --set time_decay_half_life_days=5 \
             --set min_sessions_to_add=4
```

**Ne jamais voir une application**

```bash
dynamic-dock --add-exclude com.microsoft.Edge.desktop
```

**Toujours garder une application, même occasionnelle**

```bash
dynamic-dock --add-fixed org.jamovi.jamovi.desktop
```

**Repartir d'une base propre**

```bash
dynamic-dock --rebuild --vacuum
```

## Ligne de commande

```text
dynamic-dock [options]

  --status              État, classement et dock proposé
  --explain             Classement complet avec la raison de chaque choix
  --dry-run             Calcule sans appliquer
  --config              Affiche la configuration active
  --get KEY             Affiche un paramètre
  --set KEY=VALUE       Modifie un paramètre (répétable)
  --add-fixed APP       Ajoute une application fixe (répétable)
  --remove-fixed APP    Retire une application fixe
  --add-exclude APP     Ajoute une application exclue
  --remove-exclude APP  Retire une application exclue
  --reset               Réinitialise la configuration
  --rebuild             Purge la base et réimporte rebuild_days de journal
  --vacuum              Compacte la base après l'opération
  --force               Réapplique même si le dock semble identique
  --desktop {auto,kde,gnome,both,all}
  --version
```

Exemples :

```bash
dynamic-dock --explain                  # pourquoi telle app est retenue ou non
dynamic-dock --dry-run                  # voir le dock proposé sans y toucher
dynamic-dock --set lookback_days=30 --status
dynamic-dock --rebuild --vacuum         # repartir d'une base propre
dynamic-dock --desktop both             # mettre GNOME et KDE à jour
```

## Données et vie privée

- **Aucune télémétrie, aucune requête réseau.** Tout est local.
- La base reste dans `~/.local/share/dynamic-dock/dock_stats.db`.
- La configuration reste dans `~/.config/dynamic-dock/config.json`.
- La base stocke le nom du fichier `.desktop`, l'horodatage et, quand systemd
  le fournit, la **durée d'ouverture en secondes**. Rien d'autre.
- Le dépôt ne contient **aucune donnée d'usage**, aucun chemin personnel,
  aucun secret et aucune adresse e-mail personnelle.
- `.gitignore` exclut les bases, caches et fichiers temporaires.

La base et la configuration contiennent les **noms des applications que tu
utilises**. Si tu ouvres un ticket ou partages un diagnostic, ne colle pas
brutalement `config.json`, `dock_stats.db` ou une sortie `--explain` :
anonymise les noms d'applications ou décris seulement le comportement.

## Désinstallation

```bash
./uninstall.sh           # retire l'application et le timer
./uninstall.sh --purge   # supprime aussi la configuration et la base
```

Le dock courant n'est pas modifié : tu peux réorganiser tes favoris à la main.

## Dépannage

**Le dock ne change pas**

```bash
systemctl --user status dynamic-dock.timer
journalctl --user -u dynamic-dock.service -n 50
dynamic-dock --explain
```

Vérifie que l'application est bien résolue vers un fichier `.desktop` existant.
Les handlers `NoDisplay` et les unités d'arrière-plan sont ignorés.

**« Session détectée : UNKNOWN »**

La détection utilise d'abord D-Bus (`org.kde.plasmashell`, `org.gnome.Shell`),
puis `XDG_CURRENT_DESKTOP`, puis les processus. Force l'environnement :

```bash
dynamic-dock --desktop gnome
```

**Le premier import est lent**

C'est normal : 60 jours de journal. Utilise `--no-sync` à l'installation si tu
préfères laisser le timer s'en charger.

**J'ai augmenté `lookback_days` mais rien ne change**

Les événements plus anciens ne sont pas encore en base. Lance :

```bash
dynamic-dock --rebuild
```

**La base grossit**

```bash
dynamic-dock --vacuum
```

La purge à 90 jours est automatique à chaque exécution.

**KDE : le dock n'est pas modifié**

Le script tente d'abord `plasmashell.evaluateScript` via `qdbus`/`gdbus`,
puis retombe sur `kreadconfig`/`kwriteconfig`. Vérifie que Plasma tourne dans
la même session et que `qdbus6` (ou `qdbus`) est installé.

## Développement

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check src tests
```

Structure :

```text
src/dynamic_dock/
  cli.py       interface et orchestration
  config.py    chargement, validation et migration de la configuration
  db.py        schéma SQLite et rétention
  desktop.py   index .desktop et résolution des unités
  detect.py    détection GNOME / KDE
  journal.py   import incrémental de journalctl
  scoring.py   sessions, score, seuils
  gnome.py     favoris GNOME
  kde.py       lanceurs Plasma
tests/         tests unitaires (pytest)
systemd/       unités utilisateur
```

Les tests couvrent la résolution des unités (y compris le piège des handlers
`NoDisplay`), le regroupement en sessions, le plafond quotidien, la
décroissance, l'hystérésis, la validation des paramètres et la migration de
l'ancien schéma de base.

## Licence

[MIT](LICENSE)
