# Nexus View

Nexus View partage un PC Windows vers un navigateur. Le PC exécute `NexusView.exe` ; le navigateur reçoit son écran et transmet clavier, souris et presse-papiers texte.

## Mode jeu — 0.5.0

Le profil par défaut **Jeu — 1080p60 — faible latence** utilise NVENC P3 avec quantification adaptative et un plafond de 20 Mb/s. Il essaie WebRTC direct en priorité. La découverte ICE n’est plus abandonnée si une adresse publique ou un relais utilisable a déjà été trouvé, même si toutes les interfaces n’ont pas fini leur recherche.

Quand la vidéo passe par HTTPS, Chrome et les Chromebook compatibles peuvent maintenant décoder chaque image H.264 avec WebCodecs, sans attendre des fragments MP4. Une seule image décodée attend l’affichage ; une file de décodage excessive déclenche une reprise sur image clé. Le son utilise Opus avec une file de lecture bornée. L’accélération de décodage est demandée lorsque le navigateur annonce sa prise en charge ; cette indication ne prouve pas le matériel réellement utilisé. Si le décodage jeu échoue, l’app reprend avec le lecteur compatible. Safari/iPhone conserve son chemin compatible.

Dans le navigateur, **Ctrl + .** affiche ou masque la barre d’outils de session.

Pour la caméra d’un jeu, passer en plein écran puis cliquer l’icône **Souris jeu** (cible). Les déplacements deviennent relatifs, sans butée sur les bords de l’écran. Maintenir Échap deux secondes pour libérer les commandes. Ce mode utilise SendInput Windows ; les jeux qui refusent les entrées injectées peuvent rester incompatibles.

Mesure locale sur une fenêtre de test Windows, même PC et même profil : délai médian d’une commande jusqu’au pixel reçu **187,6 ms en lecture MP4 → 55,0 ms en lecture par images** (8 mesures par chemin). Cela inclut le transport local, la capture, l’encodage et le décodage, mais pas le scan-out d’un écran physique. Ce n’est ni une mesure dans GTA, ni une garantie sur un Chromebook ou un réseau distant. Résultats dans `test-results/game-latency.json`. Les tests couvrent aussi Opus, les captures et enregistrements avec son, la reprise compatible et la souris relative.

Steam Remote Play utilise notamment [UDP et l’encodage matériel](https://help.steampowered.com/en/faqs/view/0689-74B8-92AC-10F2). [Moonlight explique pourquoi les files de lecture ajoutent de la latence](https://github.com/moonlight-stream/moonlight-docs/wiki/Frequently-Asked-Questions). L’adaptation navigateur s’appuie sur [WebCodecs](https://developer.chrome.com/docs/web-platform/best-practices/webcodecs). Le repli Cloudflare reste en TCP : sans WebRTC direct ou relais TURN adapté, les pertes et la gigue réseau peuvent encore empêcher une expérience de jeu satisfaisante. Il n’est pas démontré que Nexus dépasse Steam/Moonlight.

## Démarrer

1. Extraire toute l’archive dans un dossier, puis lancer `NexusView.exe` et valider la demande administrateur de Windows. Conserver le dossier `_internal` à côté de l’exe.
2. Dans **Connexion**, copier le lien Internet Cloudflare. Dans **Appareils**, retrouver ou modifier l’utilisateur et le mot de passe du site.
3. Sur l’appareil qui contrôle, ouvrir le lien et se connecter. Le bureau s’ouvre automatiquement si le partage est autorisé.
4. Autoriser le presse-papiers dans le navigateur pour synchroniser le texte. Sur Safari, utiliser l’icône presse-papiers si un geste explicite est nécessaire.

L’élévation permet de contrôler les fenêtres administrateur du bureau ouvert. Les invites UAC sur le bureau sécurisé doivent être validées sur le PC hôte.

Fermer la fenêtre de l’exe le masque dans la zone de notification. **Quitter Nexus View** arrête le serveur. L’onglet **Appareils** affiche les visiteurs présents et permet de révoquer une session mémorisée ou toutes les sessions. Les cookies restent valides sur la même adresse après fermeture du navigateur. Un nouveau lien Cloudflare utilise un autre domaine et demande une nouvelle connexion. Les identifiants restent enregistrés.

Les destinataires des liens sont enregistrés dans l’exe, sous **Connexion**. `.env` fournit uniquement le compte SMTP expéditeur ; aucun secret n’est inclus dans ce README ou l’exécutable distribué.

## Choisir la performance

- Pour privilégier la réactivité sur Chromebook : commencer avec **720p30**, encodage **Performance**, sans audio si inutile. Augmenter ensuite la résolution en observant les FPS reçus et le retard vidéo.
- **Performance / Équilibré / Premium** sélectionnent réellement NVENC P1 / P3 / P4 sur WebRTC et sur le tunnel HTTPS. Premium privilégie la qualité ; il ne signifie pas « latence minimale ».
- iPhone/Safari utilise le chemin compatible H.264 Baseline, au maximum 720p30 et 6 Mb/s via HTTPS.
- Le tunnel HTTPS de bureau reste plafonné à 1080p60 et 20 Mb/s. Choisir 4K120 dans le menu n’annule pas ces limites. La 4K et les cadences supérieures concernent le chemin WebRTC et nécessitent un affichage source et un appareil client capables de les traiter.
- Pour Internet, WebRTC direct est essayé d’abord. STUN ne garantit pas le passage de tous les réseaux. Pour disposer d’un relais WebRTC, configurer un serveur TURN accessible dans `NEXUS_ICE_SERVERS` ; aucun relais TURN n’est fourni avec le projet. Sans connexion directe possible, l’app utilise le tunnel HTTPS/TCP, dont la latence dépend du réseau.

## Audit de performance — 0.4.4

| Frein vérifié | Correction |
| --- | --- |
| Le tunnel forçait P4 et la quantification adaptative, même en mode Performance | Options NVENC communes aux deux transports : le mode choisi est respecté |
| Regroupement MP4 de 100 ms sur PC | Essai à 33,333 ms en 0.4.4 ; remplacé en 0.5.0 par le chemin jeu sans MP4. Le lecteur compatible revient à 100 ms |
| Statistiques Windows collectées dans la boucle réseau | Collecte hors de la boucle réseau ; accès aux historiques de métriques protégé par verrou |
| Plusieurs exe ouverts simultanément | Mutex Windows avec un nom indépendant de la version et du dossier, acquis avant l’initialisation GPU/serveur |

Mesure synthétique NVENC 1280×720, 60 FPS, 60 images : premier fragment disponible après **100 → 33,3 ms de vidéo encodée**. Temps moyen d’encodage du cas Performance : **3,37 → 2,48 ms/image** lors de cet essai court. Les 60 images sont décodées avant et après ; le cas Premium reste à environ 3,2 ms/image. Ce test isole encodage et fragmentation : il ne mesure ni le réseau, ni l’affichage distant, ni une latence écran-à-écran. Résultats : `test-results/mux-before.json` et `mux-after.json`.

Le test réseau local conserve vidéo, audio, reprise HTTPS, authentification et remplacement de session. Le test de réactivité vérifie qu’une collecte de statistiques de 400 ms ne bloque pas une autre requête. Voir `tests/mux_latency_probe.py`, `tests/status_responsiveness_probe.py`, `tests/single_instance_probe.py` et `tests/tunnel_integration.py`.

## Limites réelles

- La capture Optimus effectue encore un passage GPU → RAM → GPU NVIDIA. Ce chemin n’est pas zéro copie GPU.
- L’aller-retour du canal de commande ne mesure pas le délai entre une frappe et son résultat visible.
- Une résolution ou cadence sélectionnée est une cible, pas une garantie. La charge du PC, le décodage client et le réseau peuvent limiter le résultat.
- Le bureau sécurisé UAC peut interrompre capture et commandes. Le contournement du bureau sécurisé n’est pas implémenté ; accepter une demande administrateur n’est pas une optimisation vidéo.
- Captures et enregistrements sont téléchargés sur l’appareil du navigateur, pas enregistrés sur le PC contrôlé. OCR des captures et nettoyage d’autres projets ne font pas partie de cet audit de performance.

## Références techniques

- FFmpeg : [fragmentation MP4 et `frag_duration`](https://ffmpeg.org/ffmpeg-formats.html).
- NVIDIA : [compromis performance/qualité des presets NVENC](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html).

## Développement

Python : `.venv/Scripts/python.exe`. Construction : `powershell -ExecutionPolicy Bypass -File scripts/build.ps1 -Package`. Le script exige MSVC si les sources C++ sont plus récentes que la DLL native disponible. Les essais de connexion utilisent des serveurs isolés ; ils ne déclenchent pas l’ouverture de Chrome ou le changement d’échelle du PC utilisateur.

## Mise à jour automatique

À partir de la version 0.6.0, relancer Nexus View vérifie et installe la dernière Release signée. Pour migrer une installation antérieure, utiliser l’EXE autonome ou extraire le ZIP complet. [Installation et publication des mises à jour](docs/nexus-auto-update.md)

## Notes utilisateur conservées


Continue la connexion meme avec demande d acces admin
curseur et keyboard qui repondent plus rapide
retire les autre project qui n'a rien a voir dans les folders
empeche plusieur exe meme de version different d ouvrir en meme temps 
(sur iphone quand on fait des photos sa recherche directe les txt qui apparaisse et c possible de les copie) essaie de le faire vec screenshot  quand on fait le screenshot sa affiche un bouton pour l enregistre et un autre pour copier les texte
