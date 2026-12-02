# Changelog

Toutes les modifications notables de ce projet sont documentées ici.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/)
et le projet respecte [SemVer](https://semver.org/lang/fr/).

## [2.1.0] - 2026-12-02

### Ajouté

- **Score sensible à la durée d'utilisation** : systemd indique à l'arrêt
  `Consumed ... over ... wall clock time`. Cette durée est convertie en
  secondes, plafonnée, compressée par un logarithme puis centrée sur la
  moyenne personnelle. Le score reste exprimé en « sessions équivalentes ».
- **Trois réglages** : `duration_weight` (0 = ignorer la durée),
  `duration_reference_minutes`, `max_session_minutes`.
- **Colonne `duration_seconds`** dans la base, avec migration non destructive.
- **Affichage** de la durée moyenne par application dans `--status` et
  `--explain`.
- Documentation : formule, compromis, limites (temps d'ouverture ≠ temps
  d'interaction) et sources (KDE KActivities, Firefox Frecency, dwell time).

### Modifié

- `config.json` passe en version 3 ; les réglages personnalisés existants sont
  conservés.

## [2.0.0] - 2026-12-02

### Corrigé

- **Faux lancements** : chaque ligne de log d'une unité `app-*.scope` était
  comptée comme un lancement. VLC pouvait totaliser 3 265 « lancements » pour
  2 ouvertures réelles. La collecte compte désormais **une unité systemd =
  un lancement**.
- **Doublons de lancement** : les scopes multiples créés au démarrage d'une
  application sont regroupés en une seule session (écart < 20 min).
- **Applications occasionnelles** : ajout de seuils d'entrée (sessions, jours
  distincts, récence, score) et de seuils de maintien plus souples
  (hystérésis).
- **Base de données** : purge automatique à 90 jours et compactage. La base
  de démonstration est passée de 424 Mo à moins d'1 Mo.
- **Résolution des fichiers `.desktop`** : les handlers `NoDisplay`
  (ex. `positron-url-handler.desktop`) ne volent plus les lancements de
  l'application principale.
- **Synchronisation du journal** : l'état d'avancement progresse même quand
  aucun lancement n'est reconnu.
- **Compteur de lancements** : seules les nouvelles unités réellement insérées
  sont annoncées, les doublons ne sont plus comptés.
- **Installation** : le timer est activé après le premier import, pour éviter
  deux synchronisations concurrentes sur la même base.

### Ajouté

- Package Python `dynamic_dock` avec CLI `dynamic-dock`.
- **Paramètres ajustables sans éditer le JSON** : `--set`, `--get`,
  `--add-fixed`, `--remove-fixed`, `--add-exclude`, `--remove-exclude`,
  `--reset`, avec validation des types, bornes et cohérences.
- **Nouveaux réglages** : `extra_desktop_dirs`, `ignore_unit_patterns`,
  `background_tokens`, `kde_task_manager_plugins`.
- **Documentation complète des facteurs** : fenêtre d'analyse, demi-vie,
  écart de session, plafond quotidien, seuils, rétention, filtres de bruit.
- Installateur `install.sh` et désinstallateur `uninstall.sh`.
- Unités systemd utilisateur `dynamic-dock.service` et `dynamic-dock.timer`.
- Tests unitaires (`pytest`) et CI GitHub Actions.
- Documentation des règles de sélection et de la configuration.
- Section « Données et vie privée » : aucune télémétrie, base locale, dépôt
  sans donnée d'usage ni identifiant personnel.
