# Mise à jour automatique de Nexus View

À partir de la version 0.6.0, chaque lancement du dossier Nexus View vérifie la dernière Release de `IN-OMEGA/RemoteDesktop`. Si une version signée plus récente est disponible, elle est installée dans `%LOCALAPPDATA%\NexusView\versions`, puis ouverte avec les mêmes arguments. L’installation se fait dans un dossier temporaire et devient visible uniquement après vérification. Hors ligne ou si le téléchargement échoue, Nexus View ouvre la dernière version disponible sur le PC.

Les copies distribuées avant la version 0.6.0 doivent recevoir une première installation équipée de l’updater. Le fichier `NexusView-Standalone.exe` peut être copié seul. Avec le ZIP, extraire le dossier complet et conserver `_internal` à côté de `NexusView.exe`. Ensuite le raccourci peut continuer de pointer vers cet EXE. Les réglages Windows chiffrés restent dans le profil utilisateur. Une installation dans un dossier qui contient un fichier `.env` continue de l’utiliser lors du passage à une nouvelle version.

## Publier une nouvelle version

À partir de la version 0.6.4, le paquet ZIP demande les droits administrateur. Pour migrer une ancienne copie lancée sans ces droits, quittez Nexus View depuis la zone de notification, puis relancez cette ancienne copie une fois avec **Exécuter en tant qu’administrateur**. La vérification et l’installation se font au démarrage.

1. Augmenter la version dans `host/version.py` et dans les quatre champs correspondants de `assets/version_info.txt` (version Windows à quatre nombres).
2. Reconstruire le paquet avec `scripts/build.ps1 -Package`.
3. Depuis la machine qui possède la clé de signature, exécuter `python scripts/prepare_nexus_release.py --package dist/NexusView`.
4. Créer une Release brouillon avec le tag affiché par le script, par exemple `nexus-v0.6.0`. Y joindre le ZIP et `nexus-update.json` depuis `runtime/nexus-update-assets`, puis publier la Release comme **Latest**. Les deux fichiers doivent provenir de la même préparation.

Pour produire un EXE autonome destiné aux premières installations, exécuter `scripts/build.ps1 -Standalone`. Le canal de mise à jour continue de distribuer le ZIP signé.

La clé privée est dans `runtime/nexus-update-signing.bin`, protégée par le compte Windows qui l’a créée. Conserver ce fichier et le compte Windows associé. Une nouvelle clé ne permettra pas de mettre à jour les copies qui possèdent déjà la clé publique actuelle. [Documentation GitHub sur le lien vers la dernière Release](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases)
