# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Français | [Toutes les langues](README.md)

Un environnement de simulation physique open source accéléré par GPU, conçu pour l’animation de tissus de haute précision et la production en différé.

Le diagnostic de Maya 2022 et 2025 échantillonne l’animation, lance un processus autonome, vérifie les résultats et lit les caches dont les chemins sont relatifs au projet. Il applique un décalage de position connu pour valider la chaîne de traitement. Les deux configurations de compilation par défaut fonctionnent sans CUDA ni bibliothèque de physique.

## Installation sous Windows à partir du ZIP

Une seule installation du ZIP commun suffit pour Maya 2022 et 2025. Fermez Maya et déplacez les anciennes installations de PyrrhaPhysics hors des chemins de recherche des modules. Extrayez `PyrrhaPhysics.mod` et le dossier `PyrrhaPhysics` d’un seul ZIP directement dans `Documents\maya\modules`. Démarrez Maya et chargez `PyrrhaMaya` dans le gestionnaire de plug-ins. Utilisez Python 3 avec Maya 2022.

## Vérifier et affiner un plan

- Dans **Simulation**, vérifiez l’autocollision de chaque collisionneur et les écarts initiaux. [Simulez deux vêtements ensemble](../../Docs/Layers.md) avec des matériaux distincts et réglez le frottement de chaque vêtement contre le collisionneur. Utilisez **Coupe d’entrée et analyse des cibles…** pour examiner l’insertion, le retrait et l’espace disponible de chaque côté du bout du doigt. Un frottement nul conserve le contact normal.
- Dans **Contraintes**, utilisez **Tirer et relâcher…** pour vérifier la portée de la saisie, les poids, l’aire pondérée au repos et les clés d’intensité. Utilisez **Libérer la bande par segments…** pour définir les intervalles selon la longueur au repos. Dans **Tirer et relâcher…**, l’option [Jeu de saisie…](../../Docs/ShotReview.md#grip-clearance) compare les sommets peints au collisionneur enregistré. Avant de modifier les poids, prévisualisez une zone plus restreinte en filtrant par distance et par côté. Sur un nouveau Goal, l’option **Capturer la pose simulée…** copie une cible modifiable à partir d’un résultat physique monté en vue d’un nouveau calcul. Dans **Simulation**, l’option **Préréglage de bande** active la convergence stricte, MAS et la prédiction de vitesse pour tout le groupe de simulation. Conservez la version précédente et comparez la forme de l’extrémité libre après le relâchement.
- Dans **Transfert**, [vérifiez le maillage final](../../Docs/ShotReview.md) ou une sélection de sommets ou de faces. L’option **Diagnostiquer les points parasites de la vue…** affiche les distances de coupe de la caméra active. Créez un aperçu indépendant de la correction de pose ou comparez les UVs, les matériaux et les points verrouillés. Avant d’exporter une pose corrigée, vérifiez tout le maillage sur la plage concernée. Dans **Sortie**, utilisez **Relire la dernière séquence point par point…** pour relire les échantillons.
- Dans **Cache**, [repérez la première entrée modifiée et consultez la durée de la tâche](../../Docs/Timing.md). L’option **Aller au sous-pas avec le plus d’itérations** mène au sous-pas qui a demandé le plus d’itérations de Newton. Une simulation standard à partir du repos autorise 100 itérations par sous-pas. Dans **Simulation**, choisissez **320 itérations max.** pour augmenter la limite sans modifier la tolérance. L’option **Convergence stricte** autorise déjà 320 itérations. Toute modification de la simulation exige un nouveau calcul complet. Si vous avez uniquement modifié l’affichage, vérifiez à nouveau la surface affichée et actualisez les sorties qui en dépendent.
- Avant toute modification, utilisez les [outils de contrôle](../../Docs/Inspections.md). **Diagnostic de la prise…** affiche l’écart par point de la version montée. **Aperçu du raffinement local…** compare la répartition des sommets ajoutés. Utilisez **Aperçu des paires…** avant de coudre et **Voir les paires…** pour une couture enregistrée. **Ordre local des couches…** vérifie une zone selon la direction extérieure indiquée. Les aperçus préservent le maillage et les coutures. Le contrôle initial détermine toujours si le calcul peut être lancé.

## Compiler sous Windows x64

Utilisez CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) ou une version ultérieure et les outils Visual Studio de développement d’applications de bureau en C++. Exécutez ces commandes dans PowerShell depuis la racine du dépôt.

### 1. Processus autonome (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Module Maya

Utilisez Maya 2022 ou 2025 avec les en-têtes et les bibliothèques d’importation du SDK. Si Maya est installé ailleurs qu’à l’emplacement par défaut, définissez `MAYA_LOCATION_2022` ou `MAYA_LOCATION_2025` dans le terminal actuel.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Compilez le processus autonome une seule fois. Exécutez le bloc correspondant à chaque version de Maya utilisée et installez chaque fichier `.mll` dans son propre répertoire de module.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

Après avoir modifié les scripts Python, lancez `./Tools/Install-MayaScripts.ps1` pour mettre à jour les deux modules. Ajoutez `-MayaVersion 2025` pour ne mettre à jour que Maya 2025.

Le test de base de Maya utilise `mayapy` pour charger, décharger puis recharger le plug-in préparé. Il compare sa version à celle du processus autonome installé. Pour tester avec un projet Maya existant, passez `-DPYRRHA_TEST_PROJECT="<project root>"` lors de la configuration de `maya2022` ou `maya2025`. Le dossier doit contenir `workspace.mel`.

Pour tester le module en mode interactif, ajoutez `build/stage/2022` ou `build/stage/2025` à `MAYA_MODULE_PATH` avant de démarrer la session Maya. Exécutez le code suivant dans le Python Script Editor de Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Une fois `PyrrhaMaya` chargé dans l’interface de Maya, d’autres outils peuvent ouvrir Physics Manager ou le ramener au premier plan avec `maya.cmds.pyrrha_physics_tools()` en Python ou `pyrrha_physics_tools;` en MEL. La commande ne prend aucun argument.

Vous pouvez aussi utiliser `./Tools/Open-Maya2022.ps1 -Project "<project root>"` ou `./Tools/Open-Maya2025.ps1 -Project "<project root>"` pour ouvrir une session isolée de Maya avec le module préparé et le panneau Physics Manager. Ajoutez `-Scene "scenes/example.mb"` pour ouvrir une scène de confiance du projet. Utilisez `-Textured -Camera PortraitCam` pour retrouver une vue enregistrée si la scène contient le nœud de transformation de la caméra. Utilisez un [code de langue du panneau](../../Docs/Localization.md), par exemple `-Language zh-TW`, pour définir la langue de cette session. Utilisez `-Frame 60` pour examiner une image entière de la plage de lecture. Si la scène contient des lumières, ajoutez `-SceneLights` pour les utiliser dans la vue. Pour les tissus sombres, essayez `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` avec la configuration colorimétrique standard de Maya 2022. Ces options n’affectent que la vue. Utilisez `-Check` pour vérifier le chargement dans un processus de test distinct qui se ferme ensuite.

Le chargement du plug-in ajoute un bouton **Pyrrha** à l’étagère **Custom** de Maya. Cliquez sur l’emblème rouge pour ouvrir ou ramener au premier plan le même panneau que **Pyrrha > Physics Manager**. L’étagère active reste sélectionnée. Si vous avez supprimé l’étagère Custom, utilisez le menu.

#### Langue du panneau

Ouvrez **Pyrrha > Physics Manager**. Le sélecteur situé en haut du panneau propose [24 langues](../../Docs/Localization.md), dont le chinois simplifié et le chinois traditionnel. À la première ouverture, le panneau reprend la langue de l’interface de Maya si elle est disponible. À défaut, il s’affiche en anglais. Maya mémorise votre choix. Dans un panneau ancré étroit, les onglets sont abrégés ou remplacés par un sélecteur de page. Survolez un onglet pour lire son intitulé complet.

Ce réglage concerne les huit pages de Physics Manager. Les fenêtres d’ajustement d’une image, de prévisualisation de la séquence, de cartes de la séquence et de calques de plis changent de langue immédiatement. Votre sélection et les résultats en attente de confirmation sont conservés. Les menus de Maya, l’Attribute Editor, les outils indépendants et les messages bruts du processus de calcul peuvent utiliser une autre langue. Les noms de la scène, les commandes, les chemins des caches et les symboles des unités restent inchangés.

### 3. Processus natif facultatif

Consultez la [compilation CUDA de développement](../../Docs/CudaDevelopment.md) pour découvrir le solveur isolé en C++20, les tests CUDA et la procédure de préparation du module réservée aux développeurs.

L’[outil d'examen du mouvement](../../Docs/Motion.md) fonctionne uniquement sur CPU. Il mesure la stabilisation et les mouvements résiduels dans les caches publiés, y compris sur les sommets de sortie sélectionnés.

### 4. Textures de poses

Après avoir monté un résultat de simulation physique, sélectionnez **Pyrrha > Bake Pose Maps…**. La compilation du processus autonome installe [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Cet outil examine les poses simulées choisies et produit, pour le maillage basse résolution correspondant, des cartes de normales dans l’espace tangent, des masques de risque et des mesures d’écart entre les surfaces.

Pour ajuster un maillage récepteur direct sur une image précise, utilisez **Ajuster une image…** après l’inspection. Le [mode opératoire d’ajustement d’une pose statique](../../Docs/PoseFit.md) vérifie les cibles capturées, l’écart entre les surfaces du même maillage et l’erreur d’ajustement. Examinez les erreurs les plus importantes et confirmez l’installation pour créer un déformateur blendShape dans Maya. Cette opération est réversible. Le [processus autonome d'ajustement continu](../../Docs/FitClip.md) peut aussi publier et lire une plage d’images ajustées individuellement. Son mode facultatif de vérification du mouvement conserve les ajustements sur les images entières. Entre les poses échantillonnées, il vérifie les écarts par rapport aux cibles capturées et aux faces non adjacentes du tissu. Utilisez **Ajuster et prévisualiser la séquence…** pour [ajuster une plage d’images, rouvrir un extrait et le vérifier dans Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) sans remplacer l’animation du maillage récepteur. Choisissez **Cartes de la séquence…** pour [générer les cartes d’une séquence ajustée et la prévisualiser](../../Docs/ClipMaps.md#maya-window). Le matériau est relié à l’aperçu indépendant. Une seule annulation suffit pour retirer cette connexion.

Si vous disposez d’au moins deux cartes RGB16 terminées, utilisez **Pyrrha > Normal Atlas…**. [Choisissez la pose neutre](../../Docs/NormalAtlas.md#maya-window), examinez les calques et exportez une séquence vérifiée de cartes de normales et de risque fusionnées. Vous pouvez préparer l’atlas dans une scène vide du projet d’origine. Les textures exportées depuis Maya sont numérotées à partir de 0001. Le manifeste associe chaque image de la scène à son numéro de fichier. Consultez [la synchronisation d’un nœud de fichier](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Exécuter le diagnostic

Chargez le module local comme indiqué plus haut. Dans un projet dont l’axe Y pointe vers le haut, sélectionnez un seul maillage triangulé, modifiable et sans instance. Utilisez **Pyrrha > Create Cloth**. La forme d’entrée intermédiaire conserve l’animation d’origine. La forme résultante partage la même transformation. **Pyrrha > Physics Manager** affiche les relations entre les objets de la scène, la plage de simulation et la liste des caches. L’Attribute Editor et Physics Manager modifient le même nœud du solveur.

1. Ouvrez **Simulation**, définissez une plage d’images entières, bornes comprises, et vérifiez la scène.
2. Exécutez le diagnostic. Maya échantillonne les images par petites étapes et rétablit l’instant et la sélection d’origine. Le processus autonome ajoute 1 cm à la coordonnée Y globale pour chaque image écoulée depuis le début. Le maillage source reste intact.
3. Dans **Cache**, montez la version souhaitée. Alternez entre l’entrée et le cache ou annulez le montage. Déplacer le curseur temporel ne lance jamais le processus de calcul. Comparez les entrées pour recalculer l’empreinte des échantillons sans créer de tâche.

Pour deux vêtements sur un même solveur, [vérifiez leur écart initial et lancez une simulation conjointe](../../Docs/Layers.md#maya) depuis le mode CUDA de **Simulation**. Montez la paire résultante dans **Cache** pour examiner les deux côtés du contact le plus proche.

Pour examiner le tissu entre les images, activez **Enregistrer les sous-pas** avant une simulation CUDA avec au moins deux sous-pas par image. Vérifiez l’estimation de l’espace disque, puis montez le nouveau résultat **Lecture des sous-pas ×N**. La rubrique [Lecture et stockage](../../Docs/SubstepPlayback.md) traite des simulations individuelles et conjointes. L’enregistrement est désactivé par défaut.

Dans le [contrôle de la surface affichée](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), cliquez sur **Diviser selon le cache**. Laissez **Position dans l’intervalle** à 0% pour vérifier les instants enregistrés. Relancez le contrôle à 50% et 99% pour examiner le milieu et l’instant qui précède de peu l’échantillon suivant. Par défaut, le tissu conserve la pose précédente tandis que les objets animés peuvent continuer à bouger.

Si plusieurs maillages sont disponibles, choisissez-en un dans **Objet de la mesure**. Sélectionnez **Écart minimal** ou **Face de comparaison** et cliquez sur **Trouver le pic ou l’écart minimal**. Utilisez **Aller à l'échantillon et sélectionner** pour repérer la face correspondante. Vous pouvez changer de maillage sans répéter le contrôle.

Après avoir monté une version avec sous-pas, ouvrez **Cache** et essayez **Interpolation linéaire entre sous-pas**. Cette option interpole linéairement les positions enregistrées sans relancer la simulation. Pour une version conjointe, elle agit sur les deux vêtements à la fois. Vérifiez à nouveau les contacts, car une trajectoire rectiligne peut traverser un obstacle. Le montage d'une version désactive l'option. [Détails de lecture](../../Docs/SubstepPlayback.md#between-recorded-poses)

Utilisez **Cache → Comparer les versions du cache…** pour comparer deux résultats du même vêtement. Par défaut, la comparaison porte sur les images entières. Activez [Comparer les sous-pas enregistrés en commun](../../Docs/SubstepPlayback.md#compare-shared-substeps) pour comparer uniquement les instants enregistrés dans les deux versions. Par exemple, les enregistrements à 6 et 8 sous-pas par image ont en commun les images entières et les instants à mi-chemin entre elles. Le graphique permet de localiser le premier franchissement du seuil et le sommet présentant le plus grand écart sans modifier les caches montés.

Comparez d’abord tout le vêtement. Sélectionnez les sommets de saisie ou d’appui sur la sortie de simulation montée, cliquez sur **Utiliser les sommets sélectionnés** et relancez la comparaison pour voir les [pics locaux et franchissements de seuil](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). La sélection enregistrée est conservée lors d’un saut vers un pic. Cliquez sur **Utiliser les sommets sélectionnés** pour la remplacer ou sur **Revenir au maillage entier** pour l’effacer.

La scène enregistre un chemin relatif au projet sous `cache/pyrrha/<jobId>/`. Si vous déplacez le projet, conservez le dossier complet. Chaque tâche individuelle publie un fichier `result.json` à la fin. Pour les [résultats des simulations CUDA conjointes](../../Docs/Layers.md), gardez ensemble le dossier du groupe et ceux des deux vêtements. Le fichier commun `complete.json` publie les deux résultats. Les tentatives interrompues restent séparées. L’attribut `pyrCache.outStatus` indique `cache`, `input` ou le motif du retour à l’entrée. Une modification de l’identifiant ou de l’ordre des triangles empêche le montage. Consultez les [paramètres et compatibilité des simulations physiques](../../Docs/PhysicalJobs.md) pour connaître les paramètres de chaque version et les contrôles de lecture. Si un fichier manque ou qu’une image est invalide, la lecture revient à l’entrée animée.

**Version de développement.** Les identifiants de type de nœud sont provisoires. Travaillez uniquement sur des scènes de test que vous pouvez supprimer. Faites attribuer des identifiants Maya avant de distribuer un module ou des ressources persistantes. Utilisez un chemin de projet que Maya peut ouvrir directement. Sur certaines configurations de Windows, Maya 2022 et le système d’exploitation (OS) utilisent des pages de codes différentes.

## Simuler un vêtement

Préparez le [processus de calcul CUDA facultatif](../../Docs/CudaDevelopment.md). Après avoir utilisé **Créer un tissu**, ouvrez Physics Manager et vérifiez que le test CUDA détecte un périphérique. Les huit pages sont **Réglages**, **Matériaux**, **Contraintes**, **Simulation**, **Cache**, **Transfert**, **Sortie** et **Débogage**.

1. Définissez la plage et allez à sa première image. Revenez à l’animation d’entrée. La forme du tissu sur cette image définit la surface initiale. La vitesse initiale est nulle. Utilisez des triangles non dégénérés dont les sommets sont ordonnés dans le même sens.
2. Dans **Réglages**, cliquez sur **Lier l’image de repos**. La sélection est ignorée et les sommets fixes sont conservés si la topologie n’a pas changé. Dans **Contraintes**, sélectionnez des sommets du vêtement et cliquez sur **Fixer la sélection** pour conserver leurs coordonnées globales de l’image de repos. Si des cibles animées ou d’autres contraintes soutiennent le tissu, vous pouvez vous passer de sommets fixes.
3. Chaque vêtement reçoit un nouveau matériau physique. Dans **Matériaux**, vous pouvez affecter un nœud existant de la scène et examiner les vêtements concernés avant de modifier ce nœud dans l’Attribute Editor. L’option **Rendre ce matériau unique** copie les valeurs et ne relie que ce vêtement à la copie. Une seule annulation suffit pour revenir en arrière. L’option **Enregistrer sous…** conserve une copie non affectée. Les préréglages fournissent des valeurs de départ sans étalonnage expérimental. Réglez l’épaisseur totale du vêtement en mm. La masse surfacique en g/m², le paramètre d’étirement en Pa, le cisaillement et la rigidité en flexion en N·m sont des propriétés du matériau. Le solveur utilise la moitié de l’épaisseur totale pour les contacts.

   Pour conserver un pli, sélectionnez le matériau dans la liste. Essayez **Vitesse d’écoulement** à 6/s, **Courbure seuil** à 30/m et **Écart angulaire max.** à 85°. Formez le pli avec un Goal et animez son intensité pour la ramener à zéro. Un taux de 0 maintient l’élasticité du tissu. Si **Durée d’écoulement** vaut 0, les angles naturels peuvent évoluer pendant toute la durée du plan. Indiquez une durée en s pour conserver ces angles après la mise en forme initiale. La fonction [Plasticité en flexion](../../Docs/PhysicalJobs.md#bending-plasticity) nécessite la version du solveur CUDA avec le correctif.
4. Vous pouvez sélectionner un autre maillage triangulé animé et utiliser **Créer un collisionneur**. L’écart initial doit être supérieur à la somme des deux rayons de contact. À chaque sous-pas, le processus de calcul déplace une surface de contact souple vers la cible. Le programme vérifie le suivi et mesure les distances au maillage visible pour chaque échantillon. Ces vérifications ponctuelles ne garantissent pas le maintien de l’écart entre les échantillons. Dans **Réglages**, choisissez un collisionneur et réglez son rayon en mm ou son coefficient de frottement (0.35 par défaut, zéro pour supprimer le frottement). Décochez **Activer la couture** pour exclure le modèle de la capture sans le supprimer. L’option **Sélectionner le maillage** sélectionne son maillage d’entrée. En règle générale, laissez **Autocollision** activée. Si le maillage de la main animée est dense et que vous avez vérifié l’écart entre les doigts sur l’ensemble du plan, vous pouvez désactiver l’autocollision de ce seul collisionneur. Le contact avec le tissu, l’autocollision du tissu et le contact avec les autres collisionneurs restent indépendants. Vérifiez le mouvement des doigts sur tout le plan avant et après la simulation.
5. Choisissez **Simuler le tissu · CUDA** dans **Simulation**, vérifiez la scène, lancez la simulation, puis montez le résultat souhaité dans **Cache**. Après une modification de la flexion, de l’épaisseur ou des paramètres communs, relancez la simulation pour voir l’effet sur le mouvement. Les versions antérieures restent disponibles sans nouveau calcul. Un changement d’image ne modifie jamais la version enregistrée.

Dans **Simulation**, le champ **Gravité Y** règle l’accélération verticale commune en m/s² (valeur par défaut -9.81, zéro pour désactiver la gravité). Décochez **Autocollision** uniquement si le vêtement peut se traverser lui-même. Les contacts externes restent actifs. Ces réglages et ceux des collisionneurs restent fixes pendant la simulation. Le sélecteur **Préconditionneur** utilise par défaut la méthode diagonale. Sur les grands maillages, MAS peut réduire le temps de calcul, mais demande davantage de préparation et peut modifier les plis. La liste de l’onglet **Cache** indique la méthode utilisée pour chaque résultat. La vue superposée de **Cache** affiche le rayon et le frottement enregistrés, même si les réglages actuels changent. Les versions antérieures restent lisibles. Le contrôle des entrées signale les anciens réglages du solveur comme obsolètes, car les nouvelles captures utilisent aussi une tolérance plus stricte pour la résolution du système linéaire. Consultez les [tâches de simulation physique](../../Docs/PhysicalJobs.md).

Par défaut, **Simulation → Prédiction de vitesse** est réglé sur **Auto · Grands maillages**. La prédiction s’active à partir de 32768 sommets de tissu. Pour une paire, les sommets des deux vêtements sont additionnés. Les collisionneurs sont exclus du décompte. Utilisez **Toujours activée** ou **Toujours désactivée** pour modifier ce réglage pour tout le groupe. L’option **Toujours désactivée** rétablit la méthode de calcul initiale. La prédiction nécessite la [version corrigée du solveur CUDA](../../Docs/CudaDevelopment.md#velocity-prediction) et peut réduire le nombre d’itérations à nombre de sous-pas et tolérances identiques. Les plis peuvent se déplacer. Comparez les versions dans **Cache** avant de faire votre choix.

Un même solveur gère la plage, le nombre de sous-pas et les collisionneurs communs. Sélectionnez un vêtement dans la scène ou dans Physics Manager pour le simuler et examiner le résultat. Par défaut, chaque vêtement est simulé séparément. Utilisez **Simuler la paire…** pour simuler deux vêtements ensemble. Les matériaux physiques n'ont aucun effet sur les shaders de rendu.

## Démarrer sous l’effet de la gravité

Après avoir utilisé **Lier l’image de repos**, choisissez **Simulation → Initialisation** pour le vêtement actif. Le mode **Standard** conserve le démarrage habituel sans contrainte interne, avec des sommets fixes, des cibles souples ou des coutures. Si le vêtement repose sur le corps, lancez deux simulations CUDA indépendantes en conservant la forme initiale, le matériau, le mouvement et la gravité.

1. Activez le collisionneur. Pour le mode **Contact seul**, libérez les sommets fixes, retirez toutes les cibles souples et désactivez les coutures. Vous obtenez une simulation de référence avec contact, sans contrainte interne initiale.
2. Sélectionnez **Sans affaissement**. Utilisez **Vérifier l’appui initial…** pour examiner les écarts et sélectionner les sommets candidats. Si l’autocollision est activée, utilisez **Sélectionner les deux faces les plus proches du vêtement** pour inspecter les couches proches. Écartez les paires dont la marge est nulle ou négative. Relancez la simulation. Le processus de calcul détermine une seule fois les contraintes internes avant d’avancer. Les positions initiales et la masse sont conservées. Les sommets libres peuvent encore glisser, se soulever et tomber quand l’appui se déplace.
3. Montez chaque version dans **Cache**. Consultez **Voir les mesures de la simulation** et utilisez **Sélectionner le composant** sur une ligne indiquant un pic. Après une modification des entrées, exécutez **Vérifier les entrées** et relancez la simulation pour actualiser l’état du matériau.

Chaque partie distincte a besoin d’un appui. Aux points où le corps soutient le vêtement, la distance initiale doit dépasser la somme des rayons d’une marge positive strictement inférieure à 0.5 mm. L’ajustement repose sur des réactions normales de compression, sans dépendre du frottement. Le mode **Sans affaissement** accepte également les sommets fixés explicitement. Utilisez **Standard** pour une simulation conjointe. Consultez la section [configuration, diagnostic et limites](../../Docs/SagFree.md).

Les nouvelles simulations en mode **Sans affaissement** intègrent implicitement, pendant le mouvement, les termes positifs de la contrainte initiale liés au carré des longueurs d’arêtes. Les anciens caches **Sans affaissement v1** restent lisibles. Relancez la simulation pour utiliser la nouvelle intégration.

## Gérer les sommets fixes

La section **Sommets fixes**, en haut de **Contraintes**, indique le nombre de sommets fixes du vêtement actuel. Cliquez sur **Sélectionner les sommets fixes** pour les voir dans Maya. Ajustez la sélection et cliquez sur **Remplacer par la sélection** pour remplacer tout l’ensemble. L’option **Libérer les sommets** libère tous les sommets fixes. Les deux opérations sont réversibles et préservent l’image de repos, les poids de suivi et les nœuds de contrainte. Si la topologie change, videz l’ancien ensemble, liez la nouvelle pose de repos et sélectionnez à nouveau les sommets. Relancez la simulation pour voir les modifications dans le cache.

En Python dans Maya, utilisez `cmds.pyrBindRest(cloth=cloth, restOnly=True)` pour lier uniquement l’image de repos, `cmds.pyrSetFixedVertices(cloth=cloth)` pour remplacer l’ensemble par la sélection et `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` pour le vider. Par souci de compatibilité, l’appel d’origine `pyrBindRest` lie encore la pose de repos et fixe la sélection en une seule opération. L’option `noFixed=True` libère tous les sommets fixes lors de la liaison.

## Animer les contraintes

Utilisez la page **Contraintes** ou **Pyrrha > Create Constraint**. Sélectionnez des sommets sur le vêtement, puis choisissez un type.

- L’intensité initiale de **Pin · Ancrage souple** est de 1. Les points restent proches de leurs coordonnées globales au moment de la création. Les sommets fixés dans **Contraintes** sont prioritaires.
- L’intensité initiale de **Attach · Attache** est de 1 et celle de **Grab · Saisie** est de 0. Dans les deux cas, sélectionnez un Locator, une transformation ou une articulation sans instance, puis cliquez sur **Utiliser la sélection**. La liaison utilise la transformation de la cible sur l’image de création, même si vous la choisissez à un autre instant. Chaque sommet conserve son décalage. Si un cache précédent valide est affiché, la pose visible fournit les positions de liaison. Pour Grab, **Multiplicateur de raideur de la saisie** multiplie la raideur de cette seule saisie par un facteur de 1 à 4. Une valeur plus élevée peut accentuer l’allongement et le rebond. Choisissez un [mode de relâchement](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) dans **Tirer et relâcher…**. Les courbes quadratique et cubique réduisent l’intensité plus tôt. Avec **Décroissance symétrique (courbe en S)**, l’intensité varie lentement aux extrémités et plus vite au milieu. Examinez le rebond au relâchement. Des clés ultérieures peuvent tirer à nouveau sur le tissu. Pour un relâchement définitif, sélectionnez **Maintenir l’intensité à zéro après le relâchement jusqu’à F…**. La modification s’étend jusqu’à la fin de la simulation. Vérifiez la plage avant de réactiver le remplacement. L’annulation rétablit les clés précédentes. Relancez la simulation pour voir le nouveau mouvement.
- La contrainte **Goal** suit les sommets de même indice d’un maillage triangulé animé indépendant. Sélectionnez les sommets du tissu, créez le Goal, sélectionnez le maillage et cliquez sur **Utiliser la sélection**. Conservez les mêmes indices de sommets et le même ordre des triangles sur les deux maillages. Chaque sous-pas utilise directement les coordonnées globales de la cible, sans décalage de liaison. Utilisez un Goal par forme, avec ses propres poids peints et ses clés d’intensité. Les effets des cibles souples qui se chevauchent s’additionnent. Les lignes vertes indiquent les sommets de la cible.
- La contrainte **Surface · Attache** suit un maillage triangulé animé indépendant, même de topologie différente. Créez-la sur les sommets sélectionnés du vêtement, puis choisissez le maillage avec **Utiliser la sélection**. L’écart initial est conservé. Ajustez **Décalage normal** en mm si nécessaire. Lorsque **Rayon de glissement** vaut 0, la cible reste au point de liaison. Une valeur positive autorise un déplacement tangentiel local en mm. Les anneaux verts indiquent où la force de rappel entre en jeu. Utilisez de petits rayons sur les surfaces courbes et ajoutez un collisionneur distinct pour le contact. [Attache à la surface et glissement](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- L’intensité initiale de **Hold · Support unilatéral** est de 0. Choisissez un contrôleur rigide dont l’axe +Y local pointe vers le côté libre. Les hauteurs enregistrées à la liaison suivent sa translation et sa rotation. Le tissu reste libre de glisser latéralement ou de se soulever. Utilisez **Tirer et relâcher…** pour augmenter progressivement l’intensité pendant la pose et la maintenir jusqu’à la dernière image. Inspectez la silhouette et utilisez une géométrie de collision séparée pour le contact. [Maintenir un ourlet en mouvement](../../Docs/ShotReview.md#hold-a-moving-hem)
- Avec **Suivi de l’animation**, la zone sélectionnée suit le maillage d’entrée animé. Remplissez les poids de la sélection ou du vêtement entier et réglez l’intensité.

Utilisez **Suspendre la force** avec Pin, Attach, Grab, Goal, Surface ou Hold pour enregistrer chaque pas avec une intensité nulle. La courbe d’animation, les poids, le mouvement de la cible et les contacts sont conservés. Le champ grisé indique la valeur enregistrée. Décochez la case pour la rétablir. Pour chaque comparaison, vérifiez à nouveau les entrées et relancez la simulation. Le réglage enregistré dans `pyrConstraint.muteStrength` est réversible et s’applique à tout l’enregistrement. Pour relâcher sur une image précise, utilisez la courbe d’intensité.

Utilisez **K** pour poser une clé d’intensité. Si l’intensité est déjà animée, sa modification dans Physics Manager crée une clé sur l’image courante. Ajustez la courbe dans le Graph Editor de Maya. Une intensité nulle libère la cible et conserve la vitesse simulée. Les poids statiques et les intensités échantillonnées appartiennent à l’intervalle [0, 1]. Leur produit multiplie l’énergie de la contrainte souple de position. Si plusieurs cibles agissent sur un même point, leurs effets s’additionnent. Vérifiez les erreurs de suivi individuelles dans `drives.csv`. Le solveur échantillonne à chaque sous-pas. Après un changement de l’ordre des triangles, recréez la liaison et définissez de nouveaux poids. La peinture des poids et la modification des courbes ne lancent aucune simulation.

### Coudre des pièces et relâcher une couture

Ouvrez **Contraintes → Stitch · Couture** ou **Pyrrha > Create Constraint > Stitch…**. Sélectionnez une chaîne ouverte d’arêtes et cliquez sur **Enregistrer le côté A**. Sélectionnez la seconde chaîne et cliquez sur **Coudre à B**. Pour un point d’attache unique, choisissez un sommet de chaque côté. Par défaut, les deux côtés doivent avoir le même nombre de points. Si leurs nombres diffèrent, activez **Apparier par longueur d’arc** avant de créer la couture. Les deux côtés ne doivent partager aucun sommet. Vérifiez les lignes bleues dans **Débogage** et utilisez **Inverser le côté B** si elles se croisent.

Les fils exercent uniquement une traction. La valeur de **Longueur libre** s’exprime en mm et tient compte de l’épaisseur du tissu si l’autocollision est activée. Le délai **Retard** se mesure depuis le début de la simulation. Le paramètre **Serrage** règle le serrage et **Fermeture éclair** le répartit le long de la couture. Une valeur négative de **Fermeture éclair** inverse l’ordre. Une valeur positive de **Maintien** indique le nombre d’images à attendre après la fermeture pour relâcher la couture. Avec zéro, la couture reste fermée. Le maillage conserve sa topologie d’origine. Relancez la simulation après toute modification. Pour coudre deux vêtements ensemble, utilisez **Simuler la paire…**. Choisissez la même plasticité en flexion, activez l’autocollision sur les deux vêtements et sélectionnez l’initialisation **Standard**. Consultez les [réglages et commande de couture](../../Docs/PhysicalJobs.md#stitching).

### Afficher les contraintes pendant la lecture

Dans **Débogage**, activez **Voir les contraintes dans la vue** pour le vêtement courant. Utilisez une vue Viewport 2.0 standard. Vous pouvez changer d’onglet, modifier la sélection ou lire l’animation sans activer d’outil de peinture.

- Les sommets fixes apparaissent en rouge et sont prioritaires sur les contraintes souples.
- Le jaune marque le sommet Pin actuel. Lorsqu'il s'éloigne de sa position de liaison dans l'espace monde, une croix orange marque ce point fixe et une ligne jaune en pointillés le relie au sommet.
- Pour Hold, les lignes vertes indiquent la hauteur manquante selon l’axe +Y local.
- Grab et Attach apparaissent en vert. Les segments verts continus relient les sommets affichés à leurs cibles actuelles, décalages de liaison compris. Une ligne en pointillés relie le centre pondéré de ces cibles à l’origine du contrôleur. Aucune ligne n’est tracée si les extrémités coïncident.
- Chaque sommet de poids positif a un marqueur. Sa luminosité reflète le produit du poids par l’intensité courante. Un marqueur vide et peu lumineux indique une intensité nulle. Les groupes denses utilisent de petits points et des losanges vides. Utilisez **Peindre les poids** pour examiner un seul canal ou la carte de suivi de l’entrée.

La superposition utilise les réglages actuels du maillage de simulation affiché. Après avoir modifié les contraintes, relancez la simulation et montez un nouveau cache pour actualiser le mouvement. La superposition ignore les vues utilisant déjà une autre substitution de rendu. Elle se ferme avec Physics Manager et se réinitialise à l’ouverture ou à la création d’une scène.

### Vérifier ou mettre à jour une liaison

Dans **Contraintes**, choisissez une contrainte Pin, Attach, Grab ou Hold. Utilisez **Aller à l’image de liaison** pour revenir à son image de création. Sélectionnez l’animation d’entrée ou montez un cache approprié, puis cliquez sur **Vérifier la liaison**. Vérifiez la source, l’image échantillonnée et les sous-pas. À l’instant précis d’un échantillon, sa pose s’affiche. Entre deux échantillons, la lecture conserve par défaut la pose du sous-pas précédent ou, pour un cache ordinaire, celle de l’image entière précédente. Si l’interpolation est active, vérifiez les deux instants sources et le facteur d’interpolation avant d’utiliser la pose affichée. Un cache d’une simulation précédente peut être utile s’il contient la pose recherchée.

Le tableau indique les distances en mm entre les positions globales enregistrées et le tissu affiché, ainsi que le sommet présentant le plus grand écart. Le calcul du RMS utilise les poids peints, sauf sur la ligne du vêtement entier. Les deux dernières lignes comparent la pose affichée aux cibles actuelles et proposées avant application de l’intensité. Si vous modifiez le contrôleur sur l’image de liaison, un décalage peut subsister après la mise à jour des points. Ne sélectionnez à nouveau la cible que si vous souhaitez aussi remplacer sa matrice inverse.

L’option **Actualiser les positions de liaison** remplace toutes les positions de cette contrainte, y compris celles des points de poids nul que vous pourrez peindre plus tard. L’instant de liaison, la cible, les poids, les clés d’intensité et le cache monté sont conservés. Les commandes Annuler et Rétablir de Maya permettent de passer d’un jeu de positions à l’autre. Cette modification peut changer les plis et les contacts. Simulez une version distincte pour comparer le mouvement.

Dans un script, lisez le JSON renvoyé par `cmds.pyrRebindConstraint(constraint=node)`. Après examen de la mesure, passez la valeur de `token` comme argument `confirm` à la même commande sur la même image. La commande revérifie les données avant de les modifier. Si l’aperçu est périmé, relancez le contrôle.

## Examiner un résultat ou un échec

Le sélecteur de qualité ne modifie que le nombre de sous-pas par image. Les valeurs personnalisées sont conservées. Vous pouvez aussi modifier cet attribut dans l’Attribute Editor. En cas d’échec de la simulation, Physics Manager reconnaît les erreurs connues et permet d’accéder à l’instant et à l’objet signalés tant que leurs identifiants d’origine restent valides dans la scène. Le cache précédent reste monté.

Dans **Cache**, sélectionnez une version de simulation physique et cliquez sur **Voir les mesures de la simulation** pour consulter les tableaux facultatifs de contact et de pilotage. Vous y trouverez les erreurs maximales de suivi, les marges minimales après déduction des rayons de contact, la couverture et les instants de relâchement. Comparez l’aire pondérée au repos et l’erreur RMS pondérée par l’aire sur des maillages de densités différentes. Sélectionnez l’erreur maximale ou son poids peint et utilisez **Sélectionner le composant** pour repérer le sommet. Les anciens tableaux peuvent omettre les [colonnes d’aire et de poids](../../Docs/PhysicalJobs.md#drive-coverage). Pour Hold, les mesures de [déplacement tangentiel et décollement](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) indiquent le mouvement permis par rapport à la cible mobile. Chaque pic positif peut être localisé séparément. Les anciens tableaux peuvent omettre ces mesures. Utilisez **Mesurer la plage choisie** pour isoler le maintien ou le relâchement. Si un canal passe par des intensités partielles puis par la pleine intensité, un maximum à pleine intensité est indiqué séparément. Pour une simulation conjointe, ouvrez **Écart entre vêtements… → Mesures de pilotage par vêtement…** pour repérer le sommet d’origine sur l’un ou l’autre vêtement. Il s’agit d’échantillons discrets du solveur. Un saut entre deux images ne crée aucune image supplémentaire dans le cache. Les fichiers CSV sont des journaux de diagnostic indépendants du contrôle du cache de positions. Les nouvelles simulations physiques avec collisionneurs incluent un [enregistrement des contacts](../../Docs/ContactRecording.md) qui contient les cibles et les positions observées sur les images entières.

Utilisez **Afficher les collisionneurs** dans **Cache** pour examiner la version **montée** dans Viewport 2.0. Le libellé du bouton identifie l’enregistrement. Choisissez un collisionneur et une image entière. Le magenta représente l’animation échantillonnée pendant la tâche et le cyan, la surface simulée. Les traits jaunes indiquent l’écart entre la cible et la position simulée. Vous pouvez les agrandir sans modifier l’échelle réelle des surfaces ni le maximum indiqué en mm. En affichage double, chaque arête se partage entre les deux surfaces. Utilisez **Maximum seul** pour isoler le plus grand vecteur. Appuyez sur **Q** pour quitter. Des données de contact manquantes ou corrompues n'invalident pas le résultat du vêtement.

## Peindre une carte de poids

Utilisez **Pyrrha > Paint Weights** pour choisir **Suivi de l’animation** ou une contrainte du vêtement actif. Chaque entrée indique le nom du nœud et celui de la cible associée, le cas échéant. Vous pouvez aussi utiliser **Peindre les poids** dans la page **Contraintes**. L’outil affiche temporairement les poids en niveaux de gris sur la sortie de simulation dans Viewport 2.0. Les jeux de couleurs, les matériaux et l’historique de construction du maillage restent intacts.

- Le cercle extérieur indique le rayon en cm. Le cercle intérieur délimite la zone de pleine opacité. L’atténuation suit les arêtes du maillage à partir du triangle touché. Utilisez **Sommets sélectionnés uniquement** pour limiter les modifications aux sommets du vêtement sélectionnés avant d’activer l’outil.
- Choisissez le remplacement, l’ajout (avec des valeurs positives ou négatives) ou le lissage. Chaque trait utilise la couverture maximale atteinte sur chaque sommet. Déplacer lentement le pinceau ne cumule pas les applications au même endroit.
- Faites glisser pour prévisualiser et relâchez pour valider un trait réversible en une seule opération. **Esc** annule le trait en cours. **Q** quitte l’outil et rétablit la sélection. Changez de canal dans Physics Manager. Après les modifications, revérifiez le cache existant. Le démarrage d’une capture ferme également l’outil.
- La sélection se limite à la sortie de simulation. Isolez l’objet pour éviter que d’autres éléments de la scène ne gênent la sélection.

## Transférer la simulation sur un maillage d’affichage

Sélectionnez un maillage polygonal indépendant et liez-le au tissu avec `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Le résultat conserve l’ordre des sommets, les UVs, les groupes d’ombrage et l’animation de la cible. La correspondance par sommet est fixée au début de la simulation. Vérifiez toujours l’écart sur le maillage final. Consultez [Transfert sur un maillage d’affichage indépendant dans Maya](../../Docs/MayaWrap.md) pour connaître les commandes, les limites et la procédure de validation.

## Exporter des séquences de déformation

Utilisez **Pyrrha > Export Deformation…** ou la page **Sortie** de Physics Manager. Exportez le tissu dont le cache est monté ou la géométrie d’affichage. L’export conserve les indices des polygones et des UV, la triangulation de chaque échantillon, les transformations et, si demandé, l’entrée de liaison. Consultez le [guide des séquences](../../Docs/Sequence.md) pour les commandes Maya, les règles de contrôle, le format binaire et le lecteur autonome en Python. Le [guide Alembic](../../Docs/Alembic.md) décrit la conversion et la relecture indépendante avec l’interpréteur Python fourni avec Maya 2022 ou 2025. Avec `Tools/Preview-Alembic.ps1 -MayaVersion 2022` ou `Tools/Preview-Alembic.ps1 -MayaVersion 2025`, examinez une livraison vérifiée ou comparez-en deux côte à côte sans charger le module Pyrrha dans Maya.

## Plan de validation avec soulèvement de l’ourlet

Une fois le processus de calcul natif installé, exécutez `Tests/Maya/hem_demo.py` avec mayapy de Maya 2022 ou 2025. Faites pointer `MAYA_MODULE_PATH` vers le dossier d’installation provisoire et `PYRRHA_TEST_PROJECT` vers un projet de test jetable. Le script génère un maillot avec skinning, un torse et un proxy animé de la paume de la main. Par défaut, chaque exécution crée quatre scènes binaires dans `scenes/HemLift_<id>` et un dossier correspondant dans `data` avec la liste des tâches et les mesures. Le test standard utilise 30 fps, six sous-pas par image et un facteur d’intensité de 4000 pour le pilotage du corps. Ces réglages sont propres à cette scène.

À l’image 87, comparez la scène de soulèvement de l’ourlet avec celle où la main le relâche plus tard. Seule la zone couverte par le pinceau change dans la troisième variante. Le script vérifie les cibles communes à chaque sous-pas, le mouvement après le relâchement, le suivi des contacts, les sommes de contrôle par image et la lecture après réouverture des scènes. Exécutez `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` ou `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` pour obtenir les captures de la vue. Sur la démo à quatre scènes, relancez la même commande avec `-Suite ContactView` pour tester l’affichage, l’isolation des erreurs et le nettoyage.

Pour simuler un maillage plus dense, ajoutez `--segments 4 --pair` à la commande mayapy. Chaque arête du maillage au repos est divisée en quatre segments (12462 sommets avec le profil par défaut). Le script exécute les variantes libre et avec soulèvement de l’ourlet. Utilisez `--method mas` pour activer MAS sur toutes les variantes d’une nouvelle démo. Les sommets d’origine gardent leurs identifiants. Pour que les entrées restent comparables, le script conserve la filiation des triangles, interpole les poids de skinning et du col et garde une indexation distincte pour les UVs. Le pinceau est évalué sur chaque nouvelle surface une fois le tissu stabilisé. Vérifiez la zone couverte avant de comparer les mouvements. Si nvidia-smi est disponible, les rapports de durée incluent des relevés de mémoire **sur l’ensemble du périphérique**.

Exécutez `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` dans une installation distincte de Python avec [NumPy](https://numpy.org/). Cette analyse facultative compare les simulations indépendantes. Elle mesure aussi le mouvement à l’intérieur d’un triangle du maillage grossier à partir de la seule simulation du maillage fin. Ce projet ne distribue pas NumPy et ne le charge pas dans Maya.

## Vérifications complémentaires

- Les tests du contrat du processus de calcul utilisent un interpréteur Python 3.7+ distinct avec la bibliothèque standard. La compilation avec `-DBUILD_TESTING=OFF` se passe de cet interpréteur.
- L’exécutable facultatif `ClearanceProbe <job directory> <new.csv> [stride]` mesure les distances de contact sur les images entières enregistrées qui contiennent les données des deux surfaces. Il vérifie séparément chaque paire d’identifiants de triangles renvoyée.
- Les tests Maya créent des sous-projets temporaires. Les suites CTest couvrent le graphe de scène, l’échantillonnage, la gestion des erreurs, l’exécution asynchrone et l’accès aléatoire.
- Pour tester l’interface graphique, ouvrez une nouvelle session PowerShell et exécutez `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` ou `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Le test ouvre et ferme sa propre session Maya. Recommencez avec `-Scale 1.5` pour examiner l’affichage à une autre échelle. Avec `-Suite Languages`, vérifiez toutes les langues du panneau, les dispositions étroites et les préférences enregistrées. Utilisez `-Physics -Suite Environment` pour tester la gravité, les réglages de contact et la comparaison avec les paramètres enregistrés. Ajoutez `-Physics` à la suite complète pour inclure CUDA et la lecture des contacts. Ajoutez `-Suite Paint` pour tester les interactions réelles dans Viewport 2.0, les éléments en surimpression et les grands maillages. Les journaux et les captures restent dans le projet de test.
- Faites pointer `MAYA_MODULE_PATH` vers le module prêt à installer et exécutez `Tests/Maya/benchmark.py` avec mayapy de Maya 2022 ou 2025. Vous pouvez préciser le nom d’un nouveau fichier JSON pour le rapport. Le test mesure la durée du diagnostic sur 100000 points, entrées et sorties (I/O) de l’hôte comprises.

## Organisation des sources

- `Source/CPP/PyrrhaCore` contient le code C++ commun aux deux compilations et indépendant de l’application hôte.
- `Source/CPP/PyrrhaWorker` contient l’exécutable autonome compilé sans Maya.
- `Source/CPP/PyrrhaBake` assure l’inspection sur CPU, produit les images PNG en espace linéaire et effectue les vérifications par lots.
- `Source/CPP/PyrrhaUipc` est l’adaptateur facultatif en C++20 pour la simulation native sur CUDA.
- `Source/CPP/PyrrhaMaya` est l’adaptateur du Maya SDK. Il se compile sans les bibliothèques du solveur.
- `Source/Python/pyrrha_physics` et `Source/MEL` contiennent les scripts et les modèles Maya.
- `Packaging`, `cmake` et `Tests` regroupent les fichiers de création du paquet, les règles de compilation et les tests.

## Code tiers

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) est fourni dans un seul fichier d’en-tête. La licence [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) est installée dans le dossier des licences du module.

Le sous-module Git [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) est fixé à une révision précise pour le processus de calcul CUDA facultatif. Exécutez la commande suivante pour récupérer cette révision.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Le module prêt à installer n’inclut pas libuipc. Les documents [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE) et [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) du projet d’origine et les conditions propres à chaque fichier continuent de s’appliquer à ce code. Cela inclut la licence MPL-2.0 pour le solveur de valeurs propres dérivé d’Eigen. Le Maya SDK est une dépendance externe.
