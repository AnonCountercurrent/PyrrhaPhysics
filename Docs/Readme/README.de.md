# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Deutsch | [Alle Sprachen](README.md)

PyrrhaPhysics ist ein quelloffenes Framework für GPU-beschleunigte Physiksimulationen. Es unterstützt detailgetreue Stoffanimationen und die Offline-Berechnung für die Produktion.

Die Diagnose in Maya 2022 und 2025 erfasst die Animation, führt einen eigenständigen Worker aus, prüft die Ergebnisse und spielt Caches über projektbezogene Pfade ab. Für diese Prüfung verschiebt der Diagnosemodus die Positionen um einen bekannten Wert. Beide Standardkonfigurationen kommen ohne CUDA und ohne Physikbibliothek aus.

## Installation unter Windows aus einer ZIP-Datei

Die gemeinsame ZIP-Datei muss für Maya 2022 und 2025 nur einmal installiert werden. Schließen Sie Maya und verschieben Sie frühere Installationen von PyrrhaPhysics aus den Modulsuchpfaden. Entpacken Sie `PyrrhaPhysics.mod` und den Ordner `PyrrhaPhysics` aus einer einzigen ZIP-Datei direkt in `Documents\maya\modules`. Starten Sie Maya und laden Sie `PyrrhaMaya` im Plug-in-Manager. Verwenden Sie in Maya 2022 Python 3.

## Eine Einstellung prüfen und nachbearbeiten

- Prüfen Sie unter **Simulation** den Selbstkontakt jedes Kolliders und die Abstände zu Beginn. Bei der [gemeinsamen Simulation zweier Kleidungsstücke](../../Docs/Layers.md) können Sie Material und Reibung am Kollider für jedes Teil getrennt einstellen. Mit **Eingangsquerschnitt und Ziele…** prüfen Sie, wie die Fingerspitze ein- und austritt und wie viel Platz auf beiden Seiten bleibt. Auch bei einem Reibwert von null bleibt der Kontakt in Normalenrichtung bestehen.
- Öffnen Sie unter **Constraints** das Werkzeug **Ziehen und loslassen…**, um Reichweite, Griffgewichte, gewichtete Fläche in Ruhelage und Keyframes der Stärke zu prüfen. Mit **Band schrittweise lösen…** legen Sie Abschnitte anhand der Bogenlänge in Ruhelage fest. Unter **Ziehen und loslassen…** vergleicht [Griffabstand…](../../Docs/ShotReview.md#grip-clearance) die mit Gewichten bemalten Punkte mit dem aufgezeichneten Kollider. Grenzen Sie die Griffpunkte in der Vorschau nach Abstand und Stoffseite ein, bevor Sie die Gewichte ändern. Für einen neuen Goal-Kanal erstellt **Simulierte Pose übernehmen…** aus dem eingebundenen Simulationsergebnis ein bearbeitbares Ziel für die nächste Simulation. Die Option **Bandvorgabe** unter **Simulation** aktiviert strenge Konvergenz, MAS und Geschwindigkeitsvorhersage für die gesamte Simulationsgruppe. Behalten Sie die bisherige Version und vergleichen Sie die Form des freien Endes nach dem Loslassen.
- Unter **Übertragung** können Sie [das endgültige Netz prüfen](../../Docs/ShotReview.md) oder nur ausgewählte Scheitelpunkte oder Flächen untersuchen. **Bildfehler im Viewport prüfen…** zeigt die Clipping-Abstände der aktiven Kamera an. Erstellen Sie eine separate Vorschau der Posenkorrektur oder vergleichen Sie UVs, Materialien und Punkte mit Gewicht null. Prüfen Sie vor dem Export der Posenkorrektur das gesamte Netz über den betroffenen Framebereich. Mit **Letzte Sequenz punktweise prüfen…** unter **Ausgabe** lesen Sie die ausgegebenen Daten zur Kontrolle zurück.
- Unter **Cache** können Sie [die erste Abweichung der Eingabedaten finden und die Auftragszeiten prüfen](../../Docs/Timing.md). Mit **Zum Teilschritt mit den meisten Iterationen** springen Sie zum Teilschritt mit den meisten Newton-Iterationen. Beim Standardstart aus der Ruhelage sind 100 Iterationen je Teilschritt zulässig. Aktivieren Sie unter **Simulation** die Option **Max. 320 Iterationen**, um die Grenze bei unveränderter Toleranz anzuheben. Mit **Strenge Konvergenz** sind bereits 320 Iterationen zulässig. Geänderte Simulationseingaben erfordern eine vollständige Neuberechnung. Haben Sie nur die Darstellung geändert, prüfen Sie das Anzeigenetz erneut und aktualisieren Sie die daraus erzeugten Dateien.
- Prüfen Sie die Einstellung vor dem Bearbeiten mit den [Prüfwerkzeugen](../../Docs/Inspections.md). **Griffdiagnose…** zeigt die Abweichung jedes Punkts in der eingebundenen Version. **Lokale Verfeinerung ansehen…** vergleicht die Verteilung neuer Punkte. Verwenden Sie **Paare vorschauen…** vor dem Nähen und **Paare ansehen…** für gespeicherte Nähte. **Lokale Schichtfolge…** prüft einen Bereich in der angegebenen Richtung nach außen. Die Vorschau lässt Netz und Nähte unverändert. Die Startprüfung entscheidet weiterhin über die Freigabe.

## Unter Windows x64 kompilieren

Verwenden Sie CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) oder neuer und die Visual Studio-Tools für die Desktopentwicklung mit C++. Führen Sie die folgenden Befehle in PowerShell im Stammverzeichnis des Repositorys aus.

### 1. Eigenständiger Worker (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya-Modul

Für Maya 2022 oder 2025 benötigen Sie die Headerdateien und Importbibliotheken des SDK. Falls Maya außerhalb des Standardverzeichnisses installiert ist, setzen Sie `MAYA_LOCATION_2022` oder `MAYA_LOCATION_2025` in der aktuellen Shell.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Erstellen Sie den Worker einmal. Führen Sie für jede verwendete Maya-Version den passenden Befehlsblock aus. Installieren Sie jede `.mll`-Datei in einem eigenen Modulverzeichnis.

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

Nach Änderungen an Python aktualisiert `./Tools/Install-MayaScripts.ps1` beide bereitgestellten Module. Mit `-MayaVersion 2025` aktualisieren Sie nur Maya 2025.

Der Maya-Smoke-Test lädt das bereitgestellte Plug-in über `mayapy`, entlädt und lädt es erneut. Dabei wird seine Version mit der des installierten Workers verglichen. Für den Test mit einem vorhandenen Maya-Projekt übergeben Sie beim Konfigurieren von `maya2022` oder `maya2025` die Option `-DPYRRHA_TEST_PROJECT="<project root>"`. Das Verzeichnis muss `workspace.mel` enthalten.

Um das Modul interaktiv zu testen, fügen Sie vor dem Start für die aktuelle Maya-Sitzung `build/stage/2022` oder `build/stage/2025` zu `MAYA_MODULE_PATH` hinzu. Führen Sie anschließend den folgenden Code im Python Script Editor von Maya aus.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Wenn `PyrrhaMaya` in einer interaktiven Maya-Sitzung geladen ist, können andere Werkzeuge den Physics Manager mit `maya.cmds.pyrrha_physics_tools()` in Python oder `pyrrha_physics_tools;` in MEL öffnen oder in den Vordergrund bringen. Der Befehl erwartet keine Argumente.

Alternativ öffnet `./Tools/Open-Maya2022.ps1 -Project "<project root>"` oder `./Tools/Open-Maya2025.ps1 -Project "<project root>"` eine isolierte Maya-Sitzung mit dem bereitgestellten Modul und dem Physics Manager. Mit `-Scene "scenes/example.mb"` öffnen Sie eine vertrauenswürdige Szene aus diesem Projekt. Enthält sie den entsprechenden Kameraknoten, rufen Sie die gespeicherte Ansicht mit `-Textured -Camera PortraitCam` auf. Legen Sie die Sprache der Sitzung über den [Sprachcode des Bedienfelds](../../Docs/Localization.md) fest, etwa mit `-Language zh-TW`. Mit `-Frame 60` springen Sie zu einem ganzzahligen Frame im Wiedergabebereich. Mit `-SceneLights` verwenden Sie die vorhandenen Szenenlichter im Viewport. Bei dunklen Stoffen empfiehlt sich `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` in der Standardfarbkonfiguration von Maya 2022. Diese Optionen ändern nur den Viewport. Mit `-Check` wird das Laden in einem separaten Testprozess geprüft, der anschließend endet.

Das Plug-in legt in Maya auf der Werkzeugleiste **Custom** die Schaltfläche **Pyrrha** an. Ein Klick auf das rote Symbol öffnet dasselbe Bedienfeld wie **Pyrrha > Physics Manager** oder holt es in den Vordergrund. Die aktive Werkzeugleiste bleibt ausgewählt. Falls Sie die Leiste Custom entfernt haben, verwenden Sie das Menü.

#### Sprache des Bedienfelds

Öffnen Sie **Pyrrha > Physics Manager**. Die Sprachauswahl oben im Bedienfeld bietet [24 Sprachen](../../Docs/Localization.md), darunter vereinfachtes und traditionelles Chinesisch. Beim ersten Öffnen übernimmt das Bedienfeld die Sprache der Maya-Oberfläche. Ist diese nicht verfügbar, verwendet es Englisch. Maya speichert Ihre Wahl. In schmalen angedockten Bedienfeldern erscheinen kürzere Registertitel oder eine Seitenauswahl. Wenn Sie den Mauszeiger über einen gekürzten Titel bewegen, sehen Sie den vollständigen Namen.

Die Einstellung gilt für alle acht Seiten des Physics Manager. Die Fenster für die Anpassung eines Einzelbilds, die Clip-Vorschau, Clip-Texturen und Faltenebenen wechseln sofort die Sprache. Ihre Auswahl und alle noch zu bestätigenden Ergebnisse bleiben erhalten. Menüs in Maya, der Attribute Editor, separate Werkzeuge und Originalmeldungen des Workers können eine andere Sprache verwenden. Namen in der Szene, Befehle, Cache-Pfade und Einheitenzeichen bleiben unverändert.

### 3. Optionaler nativer Worker

Die Anleitung [Entwicklerversion mit CUDA](../../Docs/CudaDevelopment.md) beschreibt den separaten C++20-Solver, die CUDA-Tests und die Bereitstellung für die Entwicklung.

Das [Werkzeug zur Bewegungsanalyse](../../Docs/Motion.md) nutzt ausschließlich die CPU und misst das Abklingen der Bewegung sowie späte Bewegungen in veröffentlichten Caches. Dabei können auch ausgewählte Scheitelpunkte des Ausgabenetzes analysiert werden.

### 4. Posentexturen

Binden Sie ein Ergebnis der Physiksimulation ein und wählen Sie **Pyrrha > Bake Pose Maps…**. Beim Erstellen des eigenständigen Workers wird [PyrrhaBakeWorker](../../Docs/PoseBaking.md) installiert. Das Werkzeug prüft ausgewählte simulierte Posen, backt Normalmaps im Tangentenraum und Risikomasken für das passende Low-Poly-Netz und misst die Oberflächenabweichung.

Zum Anpassen eines direkt angesteuerten Zielnetzes in einem bestimmten Frame wählen Sie nach der Prüfung **Einzelnen Frame anpassen…**. Die [Anpassung einer statischen Pose](../../Docs/PoseFit.md) prüft die erfassten Ziele, den Abstand zwischen Flächen desselben Netzes und den Anpassungsfehler. Sehen Sie sich die größten Abweichungen an. Bestätigen Sie dann das Einrichten eines Maya-Blendshapes, das Sie wieder rückgängig machen können. Der [Worker für die fortlaufende Anpassung](../../Docs/FitClip.md) kann auch eine Folge einzeln angepasster Frames bereitstellen und wiedergeben. Die optionale Bewegungsprüfung erhält die Anpassungen an ganzen Frames. Zwischen den erfassten Posen prüft sie den Abstand zu aufgezeichneten Zielen und zu nicht benachbarten Stoffflächen. Mit **Clip anpassen und ansehen…** können Sie [einen Framebereich anpassen, einen Clip erneut öffnen und in Maya prüfen](../../Docs/FitClip.md#motion-preview-in-the-manager). Die Animation des Zielnetzes bleibt dabei erhalten. Mit **Clip-Texturen…** können Sie [eine angepasste Sequenz backen und in der Vorschau prüfen](../../Docs/ClipMaps.md#maya-window). Das Material wird der separaten Vorschau zugewiesen. Die Zuweisung lässt sich in einem Schritt rückgängig machen.

Für mindestens zwei fertige RGB16-Maps wählen Sie **Pyrrha > Normal Atlas…**. [Wählen Sie die neutrale Pose](../../Docs/NormalAtlas.md#maya-window), prüfen Sie die Ebenen und exportieren Sie eine geprüfte Sequenz gemischter Normalmaps und Risikomasken. Sie können den Atlas auch in einer leeren Szene des ursprünglichen Projekts erstellen. Maya nummeriert die exportierten Texturen ab 0001. Das Manifest ordnet jedem Szenenframe die passende Dateinummer zu. Weitere Hinweise finden Sie unter [Zeitsteuerung für einen Dateiknoten](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Diagnose ausführen

Laden Sie das lokale Modul wie oben beschrieben. Wählen Sie in einem Projekt mit Y als Hochachse ein einzelnes bearbeitbares Dreiecksnetz ohne Instanzen aus und rufen Sie **Pyrrha > Create Cloth** auf. Die ursprüngliche Animation bleibt am als Zwischenform verwendeten Eingabenetz erhalten. Die Ergebnisform nutzt denselben Transformationsknoten. **Pyrrha > Physics Manager** zeigt die Verknüpfungen in der Szene, den Simulationsbereich und die Cache-Liste. Im Attribute Editor und im Physics Manager bearbeiten Sie denselben Solver-Knoten.

1. Öffnen Sie **Simulation**, legen Sie einen Bereich mit ganzzahligen Start- und Endframes fest und prüfen Sie die Szene. Beide Grenzen sind eingeschlossen.
2. Starten Sie die Diagnose. Maya liest die Frames in kurzen Schritten ein und stellt danach die ursprüngliche Zeit und Auswahl wieder her. Der separate Worker erhöht die Y-Weltkoordinate um 1 cm je Frame seit Beginn. Das Quellnetz bleibt unverändert.
3. Binden Sie unter **Cache** die gewünschte Version ein. Sie können zwischen Eingabe und Cache wechseln oder das Einbinden rückgängig machen. Das Verschieben des Zeitreglers startet den Worker nicht. Mit dem Eingabevergleich berechnen Sie den Hash neu, ohne einen Auftrag anzulegen.

Für zwei Kleidungsstücke am selben Solver können Sie unter **Simulation** im CUDA-Modus [den Anfangsabstand prüfen und eine gemeinsame Simulation starten](../../Docs/Layers.md#maya). Binden Sie das Ergebnispaar unter **Cache** ein, um die engste Kontaktstelle von beiden Seiten zu prüfen.

Zum Prüfen der Stoffbewegung zwischen Frames stellen Sie mindestens zwei Teilschritte pro Frame ein und aktivieren vor der CUDA-Simulation **Teilschritte speichern**. Prüfen Sie den geschätzten Speicherbedarf und binden Sie anschließend das neue Ergebnis **Teilschrittwiedergabe ×N** ein. Unter [Wiedergabe und Speicherung](../../Docs/SubstepPlayback.md) finden Sie Hinweise zu Einzel- und Paarsimulationen. Die Aufzeichnung ist standardmäßig deaktiviert.

Klicken Sie bei der [Prüfung des Anzeigenetzes](../../Docs/ShotReview.md#inspect-the-last-visible-mesh) auf **Nach Cache unterteilen**. Lassen Sie **Position im Intervall** auf 0%, um die aufgezeichneten Zeitpunkte zu prüfen. Wiederholen Sie die Prüfung bei 50% und bei 99% für die Mitte jedes Intervalls und den Zeitpunkt kurz vor dem nächsten Sample. Standardmäßig behält der Stoff die vorige Pose bei, während sich animierte Objekte weiterbewegen können.

Bei mehreren Vergleichsnetzen wählen Sie unter **Abstandsobjekt** ein einzelnes Netz aus. Wählen Sie **Kleinster Abstand** oder **Vergleichsfläche** und klicken Sie auf **Spitze oder kleinsten Abstand finden**. Mit **Zur Messung springen und auswählen** finden Sie die zugehörige Fläche. Beim Wechsel des Netzes bleiben die Messdaten erhalten.

Probieren Sie unter **Cache** für eine eingebundene Version mit Teilschritten die Option **Linear interpolieren** aus. Die aufgezeichneten Positionen werden ohne Neuberechnung linear interpoliert. Bei einer gemeinsamen Version wechseln beide Kleidungsstücke gleichzeitig den Modus. Prüfen Sie die Kontakte erneut, denn eine gerade Verbindung kann durch ein Hindernis führen. Beim Einbinden einer Version wird die Option deaktiviert. [Wiedergabe-Details](../../Docs/SubstepPlayback.md#between-recorded-poses)

Mit **Cache → Caches vergleichen…** vergleichen Sie zwei Ergebnisse für denselben Stoff. Standardmäßig werden nur ganze Frames gelesen. Aktivieren Sie [Gemeinsame Teilschritte vergleichen](../../Docs/SubstepPlayback.md#compare-shared-substeps), um auch die in beiden Versionen aufgezeichneten Zwischenwerte auszuwerten. Bei 6 und 8 Teilschritten pro Frame stimmen die Zeitpunkte an ganzen und halben Frames überein. Im Diagramm lassen sich die erste Überschreitung des Schwellenwerts und der Scheitelpunkt mit der größten Abweichung finden, ohne die eingebundenen Caches zu ändern.

Vergleichen Sie zuerst das ganze Kleidungsstück. Wählen Sie am eingebundenen Simulationsergebnis die Griff- oder Stützpunkte aus, klicken Sie auf **Ausgewählte Punkte verwenden** und wiederholen Sie den Vergleich, um [lokale Maxima und Schwellenüberschreitungen](../../Docs/SubstepPlayback.md#compare-a-vertex-selection) zu sehen. Beim Sprung zum Maximum bleibt der Bereich gespeichert. Mit **Ausgewählte Punkte verwenden** ersetzen Sie ihn, mit **Gesamtes Netz** heben Sie die Einschränkung auf.

Die Szene speichert einen projektbezogenen Pfad unter `cache/pyrrha/<jobId>/`. Nehmen Sie beim Verschieben des Projekts das gesamte Verzeichnis mit. Einzelaufträge erzeugen abschließend die Datei `result.json`. Bei [gemeinsam berechneten CUDA-Ergebnissen](../../Docs/Layers.md) müssen das Gruppenverzeichnis und die beiden Verzeichnisse der Kleidungsstücke zusammenbleiben. Die gemeinsame Datei `complete.json` gibt beide Ergebnisse frei. Abgebrochene Versuche bleiben getrennt. `pyrCache.outStatus` meldet `cache`, `input` oder den Grund für den Rückgriff auf die Eingabe. Bei geänderter Objektkennung oder Dreiecksreihenfolge kann der Cache nicht eingebunden werden. Unter [Einstellungen und Kompatibilität von Physiksimulationen](../../Docs/PhysicalJobs.md) finden Sie die je Version gespeicherten Parameter und die Wiedergabeprüfungen. Bei fehlenden Dateien oder ungültigen Frames wird die Eingabeanimation angezeigt.

**Entwicklerversion.** Die Kennungen der Knotentypen sind vorläufig. Verwenden Sie nur Testszenen, die Sie anschließend verwerfen können. Lassen Sie sich vor der Weitergabe eines Plug-ins oder dauerhaft verwendeter Objekte eigene Maya-Kennungen zuweisen. Wählen Sie einen Projektpfad, den Maya direkt öffnen kann. Auf manchen Windows-Systemen verwenden Maya 2022 und das Betriebssystem (OS) unterschiedliche Codepages.

## Ein Kleidungsstück simulieren

Stellen Sie den [optionalen CUDA-Worker](../../Docs/CudaDevelopment.md) im Installationsverzeichnis bereit. Öffnen Sie nach **Stoff erstellen** den Manager und prüfen Sie, ob der CUDA-Test ein Gerät erkennt. Das Bedienfeld umfasst die acht Seiten **Einrichtung**, **Materialien**, **Constraints**, **Simulation**, **Cache**, **Übertragung**, **Ausgabe** und **Debugging**.

1. Legen Sie den Bereich fest und gehen Sie zum Startframe. Schalten Sie die Wiedergabe auf die Eingabe um. Die Form in diesem Frame bestimmt die Anfangsfläche. Die Anfangsgeschwindigkeit ist null. Verwenden Sie nicht entartete Dreiecke mit einheitlicher Umlaufrichtung der Eckpunkte.
2. Klicken Sie unter **Einrichtung** auf **Ruheframe binden**. Die Auswahl wird ignoriert. Bei unveränderter Topologie bleiben fixierte Punkte erhalten. Wählen Sie unter **Constraints** einige Scheitelpunkte des Stoffs aus und klicken Sie auf **Auswahl fixieren**, um sie an ihren Weltkoordinaten im Ruheframe zu fixieren. Wenn animierte Ziele oder andere Constraints den Stoff halten, können Sie auf das Fixieren von Punkten verzichten.
3. Jedes Kleidungsstück erhält zunächst ein neues physikalisches Material. Unter **Materialien** können Sie einen vorhandenen Materialknoten zuweisen. Prüfen Sie vor dem Bearbeiten im Attribute Editor, welche Kleidungsstücke davon betroffen sind. Mit **Eigenes Material für dieses Teil** kopieren Sie die Werte und verbinden nur dieses Kleidungsstück mit der Kopie. Der Vorgang lässt sich in einem Schritt rückgängig machen. **Speichern unter…** speichert eine ungenutzte Kopie. Die Vorgaben sind Ausgangswerte ohne Kalibrierung anhand von Messungen. Stellen Sie die gesamte Stoffdicke in mm am Kleidungsstück ein. Flächendichte in g/m², Dehnparameter in Pa, Scherparameter und Biegesteifigkeit in N·m sind Materialeigenschaften. Für den Kontakt verwendet der Solver die halbe Stoffdicke.

   Um eine Falte zu erhalten, wählen Sie das Material in der Liste aus. Probieren Sie für **Fließrate** den Wert 6/s, für **Fließgrenzkrümmung** den Wert 30/m und für **Max. Winkeländerung** den Wert 85°. Formen Sie die Falte mit einem Goal und reduzieren Sie dessen Stärke mit Keyframes auf null. Eine Rate von 0 hält den Stoff elastisch. Bei **Fließdauer** gleich 0 können sich die natürlichen Winkel während der gesamten Einstellung ändern. Geben Sie eine Dauer in s an, um die Winkel nach der ersten Formgebung beizubehalten. Für [Biegeplastizität](../../Docs/PhysicalJobs.md#bending-plasticity) benötigen Sie die angepasste CUDA-Version.
4. Sie können ein separates animiertes Dreiecksnetz auswählen und **Kollider erstellen** aufrufen. Der Anfangsabstand muss größer als die Summe beider Kontaktradien sein. Der Worker führt die nachgiebige Kontaktfläche in jedem Teilschritt zum Ziel. Er prüft, wie genau die Fläche dem Ziel folgt, und misst zu den Abtastzeitpunkten den Abstand zum sichtbaren Netz. Diese Einzelmessungen garantieren keinen ausreichenden Abstand zwischen den Messzeitpunkten. Wählen Sie unter **Einrichtung** einen Kollider, um den Radius in mm oder seinen Reibungskoeffizienten einzustellen. Der Standardwert ist 0.35, null bedeutet reibungsfreien Kontakt. Deaktivieren Sie **Aktiv**, um das Modell von der Erfassung auszunehmen, ohne es zu löschen. **Netz auswählen** wählt das Eingabenetz aus. Lassen Sie **Selbstkontakt** im Normalfall aktiviert. Prüfen Sie bei einem fein unterteilten Netz der animierten Hand den Abstand zwischen den Fingern über die gesamte Einstellung. Reicht der Abstand aus, können Sie die Option nur für den Handkollider deaktivieren. Kontakt mit dem Stoff, Selbstkontakt des Stoffs und Kontakte mit anderen Kollidern bleiben davon unabhängig. Prüfen Sie die Fingerbewegung vor und nach der Simulation über die gesamte Einstellung hinweg.
5. Wählen Sie unter **Simulation** die Option **Stoffsimulation · CUDA**, prüfen Sie die Szene und starten Sie die Simulation. Binden Sie das gewünschte Ergebnis unter **Cache** ein. Änderungen an Biegesteifigkeit, Dicke oder gemeinsamen Parametern werden erst nach einer neuen Simulation sichtbar. Ältere Versionen bleiben ohne Neuberechnung verfügbar. Ein Framewechsel lässt die gespeicherte Version unverändert.

Unter **Simulation** legt **Schwerkraft Y** die gemeinsame vertikale Beschleunigung in m/s² fest. Der Standardwert ist -9.81. Mit null entfällt die Schwerkraft. Deaktivieren Sie **Selbstkollision** nur, wenn sich das Kleidungsstück selbst durchdringen darf. Externe Kontakte bleiben aktiv. Diese Einstellungen und die Einstellungen der Kollider bleiben während der Simulation konstant. Für **Vorkonditionierer** ist das diagonale Verfahren voreingestellt. Mit MAS lässt sich die Rechenzeit bei größeren Netzen verkürzen. Die Vorbereitung kostet mehr Zeit und die Falten können anders ausfallen. In der Liste unter **Cache** sehen Sie die für jedes Ergebnis gespeicherte Methode. Die Einblendung **Cache** zeigt Radius und Reibung aus der Aufzeichnung, auch wenn sich die aktuellen Einstellungen ändern. Ältere Versionen lassen sich weiterhin abspielen. Die Eingabeprüfung kennzeichnet frühere Solver-Einstellungen als veraltet, da neue Aufzeichnungen eine kleinere Toleranz für die Lösung des linearen Systems verwenden. Siehe [Physiksimulationen](../../Docs/PhysicalJobs.md).

Die Voreinstellung für **Simulation → Geschwindigkeitsvorhersage** ist **Auto · Große Netze**. Die Vorhersage greift ab 32768 Scheitelpunkten im Stoffnetz. Bei einer gemeinsamen Simulation zählen beide Kleidungsstücke zusammen. Kollider werden nicht mitgezählt. Mit **Immer an** oder **Immer aus** ändern Sie die Einstellung für die gesamte Solver-Gruppe. Mit **Immer aus** arbeitet der Solver wie zuvor. Für die Vorhersage benötigen Sie die [angepasste CUDA-Version](../../Docs/CudaDevelopment.md#velocity-prediction). Bei gleicher Zahl von Teilschritten und unveränderten Toleranzen können weniger Iterationen genügen. Einzelne Falten können sich verlagern. Vergleichen Sie die Versionen unter **Cache**, bevor Sie sich für eine entscheiden.

Ein Solver verwaltet den gemeinsamen Frame-Bereich, die Zahl der Teilschritte und die Kollider. Wählen Sie ein Kleidungsstück in der Szene oder über die Auswahlliste im Manager aus, um gezielt dessen Simulation zu starten und zu prüfen. Standardmäßig werden die Kleidungsstücke einzeln simuliert. Für zwei Kleidungsstücke verwenden Sie **Paar simulieren…**. Die physikalischen Materialien wirken sich auf Render-Shader nicht aus.

## Mit Schwerkraft starten

Rufen Sie **Ruheframe binden** auf und wählen Sie für das aktive Kleidungsstück **Simulation → Initialisierung**. Mit **Standard** starten Sie wie gewohnt spannungsfrei mit fixierten Punkten, weichen Zielen oder Nähten. Wenn das Kleidungsstück auf einem Körper aufliegt, führen Sie zwei getrennte CUDA-Simulationen mit derselben Ausgangsform, demselben Material, derselben Bewegung und derselben Schwerkraft durch.

1. Aktivieren Sie den Kollider. Für **Nur Kontakt** entfernen Sie alle Fixierungen und weichen Ziele und deaktivieren die Nähte. So erhalten Sie einen spannungsfreien Vergleichslauf mit Kontakt.
2. Wählen Sie **Ohne Durchhang**. Prüfen Sie mit **Abstützung am Start prüfen…** die Abstände und wählen Sie geeignete Scheitelpunkte aus. Bei aktivem Selbstkontakt können Sie mit **Nächste Flächen am selben Stoff auswählen** benachbarte Lagen prüfen. Trennen Sie alle Paare, deren Abstand den Mindestwert nicht überschreitet. Starten Sie die Simulation erneut. Der Worker berechnet die innere Spannung einmal vor dem ersten Zeitschritt. Anfangspositionen und Masse bleiben unverändert. Freie Punkte können weiterhin gleiten, abheben oder fallen, wenn sich die Stütze entfernt.
3. Binden Sie jede Version unter **Cache** ein. Prüfen Sie **Simulationswerte anzeigen** und wählen Sie in einer Zeile mit einem Spitzenwert die Option **Netzkomponente auswählen**. Führen Sie nach einer Änderung der Eingaben **Eingaben prüfen** aus und starten Sie die Simulation erneut, um den Materialzustand zu aktualisieren.

Jedes separate Teil braucht eine Stütze. Soll der Körper das Kleidungsstück tragen, muss der Anfangsabstand an den geeigneten Kontaktstellen die Summe der Radien um weniger als 0.5 mm überschreiten. Die Anpassung berücksichtigt nur Druckkräfte in Normalenrichtung und setzt keine Reibung voraus. Auch im Modus **Ohne Durchhang** können Sie Scheitelpunkte explizit fixieren. Für eine gemeinsame Simulation wählen Sie **Standard**. Siehe [Einrichtung, Diagnose und Grenzen](../../Docs/SagFree.md).

Neue Simulationen mit **Ohne Durchhang** integrieren während der Bewegung die positiven Terme der Anfangsspannung mit quadrierten Kantenlängen implizit. Ältere Caches aus **Ohne Durchhang v1** bleiben abspielbar. Für das neue Integrationsverfahren müssen Sie die Simulation erneut ausführen.

## Fixierte Scheitelpunkte verwalten

Der Abschnitt **Fixierte Scheitelpunkte** oben auf der Seite **Constraints** zeigt die Anzahl der fixierten Punkte des aktuellen Stoffs. Klicken Sie auf **Fixierte Punkte wählen**, um die Punkte in Maya zu prüfen. Passen Sie die Auswahl an und ersetzen Sie mit **Durch Auswahl ersetzen** die bisherige Gruppe vollständig. Mit **Fixierung lösen** heben Sie alle Fixierungen auf. Beide Änderungen lassen sich rückgängig machen. Ruheframe, Gewichte zum Folgen der Eingabe und Constraint-Knoten bleiben erhalten. Bei geänderter Topologie entfernen Sie die bisherigen Fixierungen, binden die neue Ruhepose und wählen die Punkte erneut aus. Starten Sie eine neue Simulation, um die Änderungen im Cache zu sehen.

In Maya binden Sie mit dem Python-Aufruf `cmds.pyrBindRest(cloth=cloth, restOnly=True)` nur den Ruheframe. Mit `cmds.pyrSetFixedVertices(cloth=cloth)` übernehmen Sie die Auswahl als neue Gruppe fixierter Punkte. Mit `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` heben Sie alle Fixierungen auf. Zur Kompatibilität bindet der bisherige Aufruf `pyrBindRest` weiterhin die Ruhepose und fixiert gleichzeitig die Auswahl. Die Option `noFixed=True` hebt beim Binden wie bisher alle Fixierungen auf.

## Constraints animieren

Öffnen Sie die Seite **Constraints** oder wählen Sie **Pyrrha > Create Constraint**. Wählen Sie Punkte am Stoff aus und legen Sie dann den Typ fest.

- **Pin · Elastisch fixieren** beginnt mit Stärke 1 und hält die Punkte in der Nähe ihrer Weltpositionen zum Zeitpunkt der Erstellung. Unter **Constraints** fixierte Punkte haben Vorrang.
- **Attach · Anheften** beginnt mit Stärke 1, **Grab · Greifen** mit Stärke 0. Wählen Sie einen Locator, Transformationsknoten oder Joint ohne Instanzen und klicken Sie auf **Auswahl verwenden**. Auch wenn Sie das Ziel zu einem anderen Zeitpunkt auswählen, gilt seine Transformation im Erstellungsframe. Jeder Punkt behält seinen eigenen Versatz. Ist ein gültiger früherer Cache sichtbar, liefert die angezeigte Pose die Bindungspositionen. Bei Grab skaliert **Faktor der Griffsteifigkeit** ausschließlich die Steifigkeit dieses Griffs mit einem Faktor von 1 bis 4. Höhere Werte können die Dehnung und das Zurückfedern verstärken. Wählen Sie unter **Ziehen und loslassen…** einen [Loslassmodus](../../Docs/PhysicalJobs.md#grab-stiffness-and-release). Bei quadratischem und kubischem Abklingen lässt die Zugwirkung früher nach. Mit **Symmetrisch abklingen (S-Kurve)** ändert sich die Stärke an den Enden langsam und in der Mitte am schnellsten. Prüfen Sie das Zurückfedern nach dem Loslassen. Spätere Keyframes können die Zugkraft erneut erhöhen. Für endgültiges Loslassen wählen Sie **Nach dem Loslassen bis F… auf null halten**. Dadurch reicht der Schreibbereich bis zum Simulationsende. Prüfen Sie das Intervall, bevor Sie das Ersetzen erneut aktivieren. Mit „Rückgängig“ stellen Sie die vorherigen Keyframes wieder her. Die neue Bewegung wird nach einer erneuten Simulation sichtbar.
- **Goal** folgt den Punkten mit denselben Nummern auf einem unabhängigen animierten Dreiecksnetz. Wählen Sie Punkte am Stoff aus, erstellen Sie Goal, wählen Sie das Netz und klicken Sie auf **Auswahl verwenden**. Punktnummern und Reihenfolge der Dreiecke müssen übereinstimmen. Jeder Teilschritt verwendet die Weltkoordinaten des Ziels direkt, ohne Bindungsversatz. Verwenden Sie pro Form einen Goal-Kanal mit eigenen aufgemalten Gewichten und Keyframes für die Stärke. Die Einflüsse überlappender weicher Ziele addieren sich. Grüne Linien zeigen zu den Zielpunkten.
- **Surface · An Oberfläche heften** folgt einem unabhängigen animierten Dreiecksnetz, auch bei anderer Topologie. Erstellen Sie den Constraint an den gewählten Stoffpunkten und wählen Sie dann das Netz mit **Auswahl verwenden** aus. Der ursprüngliche Abstand bleibt erhalten. Passen Sie bei Bedarf **Normalenversatz** in mm an. Bei **Gleitradius** gleich 0 ist der gebundene Punkt das Ziel. Ein positiver Wert gibt den zulässigen tangentialen Weg in mm an. Die grünen Ringe zeigen, ab wo die weiche Rückstellkraft wirkt. Verwenden Sie auf gekrümmten Flächen kleine Radien und fügen Sie für den Kontakt einen separaten Kollider hinzu. [Oberflächenanbindung und Gleiten](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Einseitige Stütze** beginnt mit Stärke 0. Wählen Sie einen starren Controller, dessen lokale +Y-Achse zur freien Seite zeigt. Beim Verschieben und Drehen des Controllers bewegt sich die gespeicherte Höhe jedes Punkts mit. Seitliches Gleiten und Abheben sind frei. Steigern Sie die Stärke mit **Ziehen und loslassen…** bis zur gewünschten Pose und halten Sie sie bis zum letzten Frame. Prüfen Sie die Silhouette und verwenden Sie für den Kontakt separate Kollisionsgeometrie. [Bewegten Saum abstützen](../../Docs/ShotReview.md#hold-a-moving-hem)
- Mit **Animation folgen** folgt der gewählte Bereich dem animierten Eingabenetz. Weisen Sie der Auswahl oder dem ganzen Kleidungsstück Gewichte zu und stellen Sie die Stärke ein.

Aktivieren Sie **Kraft aussetzen** für Pin, Attach, Grab, Goal, Surface oder Hold, um bei jedem Schritt Stärke null aufzuzeichnen. Animationskurve, Gewichte, Zielbewegung und Kontakte bleiben erhalten. Im abgeblendeten Feld steht der gespeicherte Wert. Deaktivieren Sie die Option, um ihn wieder zu verwenden. Prüfen Sie die Eingabe erneut und starten Sie für jeden Vergleich eine neue Simulation. Der Schalter wird als `pyrConstraint.muteStrength` gespeichert. Die Änderung lässt sich rückgängig machen und gilt für die gesamte Aufzeichnung. Für das Loslassen an einem bestimmten Frame verwenden Sie die Kurve.

Setzen Sie mit **K** einen Keyframe für die Stärke. Ist die Stärke bereits animiert, setzt eine Wertänderung im Manager einen Keyframe im aktuellen Frame. Bearbeiten Sie die Kurve im Graph Editor von Maya. Bei Stärke null wird das Ziel freigegeben. Die simulierte Geschwindigkeit bleibt erhalten. Statische Gewichte und abgetastete Stärken liegen im Intervall [0, 1]. Ihr Produkt skaliert die Energie des weichen Positionsconstraints. Wirken mehrere Ziele auf einen Punkt, addieren sich ihre Beiträge. Prüfen Sie die einzelnen Folgefehler in `drives.csv`. Der Solver tastet bei jedem Teilschritt ab. Änderungen der Dreiecksreihenfolge erfordern eine Neubindung und neue Gewichte. Weder Pinsel noch Kurvenbearbeitungen starten eine Simulation.

### Schnittteile vernähen und eine Naht lösen

Öffnen Sie **Constraints → Stitch · Naht** oder **Pyrrha > Create Constraint > Stitch…**. Wählen Sie eine offene Kantenkette aus und klicken Sie auf **Seite A speichern**. Wählen Sie die zweite Kette aus und klicken Sie auf **An B nähen**. Für eine punktuelle Verbindung reicht ein Scheitelpunkt je Seite. Standardmäßig müssen beide Seiten gleich viele Punkte haben. Aktivieren Sie bei unterschiedlicher Punktzahl vor dem Erstellen der Naht die Option **Nach Bogenlänge zuordnen**. Die Seiten dürfen keine Punkte gemeinsam haben. Prüfen Sie die blauen Linien unter **Debugging**. Wenn sie sich kreuzen, verwenden Sie **B umkehren**.

Fäden können nur Zugkräfte übertragen. Der Wert für **Ungespannte Länge** wird in mm angegeben und berücksichtigt bei aktiviertem Selbstkontakt die Stoffdicke. Die Zeit für **Verzögerung** zählt ab Simulationsbeginn. Mit **Zuziehen** steuern Sie das Festziehen und mit **Reißverschluss** den Verlauf entlang der Naht. Ein negativer Wert für **Reißverschluss** kehrt die Reihenfolge um. Ein positiver Wert für **Halten** gibt an, wie viele Frames nach dem Schließen die Naht gelöst wird. Bei null bleibt sie geschlossen. Die Topologie des Netzes bleibt erhalten. Simulieren Sie nach Änderungen erneut. Für eine Naht zwischen zwei Kleidungsstücken verwenden Sie **Paar simulieren…**. Die Biegeplastizität muss übereinstimmen. Aktivieren Sie den Selbstkontakt für beide Kleidungsstücke und wählen Sie die Startmethode **Standard**. Siehe [Nahteinstellungen und Befehl](../../Docs/PhysicalJobs.md#stitching).

### Constraints bei der Wiedergabe anzeigen

Aktivieren Sie unter **Debugging** die Option **Constraints im Ansichtsfenster** für das aktuelle Kleidungsstück. Verwenden Sie ein Standardfenster mit Viewport 2.0. Sie können die Seite wechseln, die Auswahl ändern oder die Animation abspielen, ohne ein Malwerkzeug zu aktivieren.

- Fixierte Punkte sind rot markiert. Sie haben Vorrang vor weichen Constraints.
- Gelb markiert die aktuelle Position des Pin-Punkts. Entfernt er sich von seiner Bindungsposition in Weltkoordinaten, zeigt ein orangefarbenes Kreuz diese Position an. Eine gelbe gestrichelte Linie verbindet sie mit dem Punkt.
- Bei Hold zeigen grüne Linien das Höhendefizit entlang der lokalen +Y-Achse.
- Grab und Attach sind grün markiert. Durchgezogene grüne Linien verbinden die sichtbaren Punkte mit ihren aktuellen Zielen einschließlich des Bindungsversatzes. Eine gestrichelte Linie führt vom gewichteten Mittelpunkt dieser Ziele zum Ursprung des Controllers. Bei deckungsgleichen Endpunkten entfällt die Linie.
- Punkte mit positivem Gewicht erhalten eine Markierung. Ihre Helligkeit entspricht dem Produkt aus Gewicht und aktueller Stärke. Eine blasse, ungefüllte Markierung steht für Stärke null. Dichte Gruppen erscheinen als kleine Punkte und ungefüllte Rauten. Prüfen Sie mit **Gewichte malen** einen einzelnen Kanal oder die Gewichtskarte zum Folgen der Eingabe.

Die Einblendung zeigt die aktuellen Einstellungen auf dem sichtbaren Simulationsnetz. Wenn Sie Constraints bearbeiten, starten Sie eine neue Simulation und binden den neuen Cache ein, um die geänderte Bewegung zu sehen. Fenster mit einem anderen Render-Override werden ausgelassen. Die Einblendung wird mit dem Manager geschlossen und beim Öffnen oder Erstellen einer Szene zurückgesetzt.

### Eine Bindung prüfen oder aktualisieren

Wählen Sie unter **Constraints** einen Kanal vom Typ Pin, Attach, Grab oder Hold. Springen Sie mit **Zum Bindungsframe** zum ursprünglichen Bindungsframe. Wählen Sie die Eingabeanimation oder binden Sie einen geeigneten Cache ein. Klicken Sie dann auf **Bindung prüfen** und prüfen Sie Quelle, Abtastframe und Teilschritte. Genau zum Abtastzeitpunkt sehen Sie die dort aufgezeichnete Pose. Zwischen zwei Abtastzeitpunkten bleibt standardmäßig die Pose des vorherigen Teilschritts erhalten. Bei gewöhnlichen Caches ist es die Pose des vorherigen ganzen Frames. Wenn die Interpolation aktiviert ist, prüfen Sie beide Quellzeitpunkte und den Mischanteil, bevor Sie die angezeigte Pose übernehmen. Benötigen Sie eine bestimmte Pose, können Sie auch den Cache einer früheren Simulation verwenden.

Die Tabelle zeigt die Abstände zwischen den gespeicherten Weltkoordinaten und den sichtbaren Stoffpunkten in mm und nennt den Punkt mit der größten Abweichung. Außer in der Zeile für den gesamten Stoff berücksichtigt der RMS-Wert die aufgemalten Gewichte. Die letzten beiden Zeilen vergleichen die angezeigte Pose mit den aktuellen und vorgeschlagenen Zielen, bevor die Stärke angewendet wird. Änderungen am Controller zum Bindungszeitpunkt können auch nach dem Aktualisieren der Punkte einen Versatz hinterlassen. Wählen Sie das Ziel nur dann erneut aus, wenn Sie auch seine inverse Matrix ersetzen möchten.

**Bindungspositionen aktualisieren** ersetzt alle Positionen dieses Constraints, auch die Punkte mit Gewicht null, die Sie später bemalen können. Bindungszeitpunkt, Ziel, Gewichte, Keyframes der Stärke und eingebundener Cache bleiben erhalten. In Maya können Sie durch Rückgängigmachen und Wiederholen zwischen den beiden Positionssätzen wechseln. Die Änderung kann Falten und Kontakte beeinflussen. Simulieren Sie zum Vergleich eine separate Version.

Lesen Sie im Skript die JSON-Daten aus, die `cmds.pyrRebindConstraint(constraint=node)` zurückgibt. Prüfen Sie das Messergebnis und übergeben Sie anschließend den Wert von `token` als Argument `confirm` im selben Frame an denselben Befehl. Er prüft die Daten vor dem Bearbeiten erneut. Eine veraltete Vorschau müssen Sie nochmals prüfen.

## Ergebnisse prüfen und Fehler untersuchen

Die Qualitätsauswahl ändert nur die Zahl der Teilschritte pro Frame. Eigene Werte bleiben erhalten. Dasselbe Attribut lässt sich auch im Attribute Editor bearbeiten. Nach einem fehlgeschlagenen Simulationslauf erkennt der Manager bekannte Fehlertypen. Solange die ursprünglichen Objektkennungen der Szene gültig sind, können Sie zum gemeldeten Zeitpunkt und Objekt springen. Der vorherige Cache bleibt eingebunden.

Wählen Sie unter **Cache** eine Version der Physiksimulation und klicken Sie auf **Simulationswerte anzeigen**, um die optionalen Kontakt- und Treibertabellen zu lesen. Die Ansicht zeigt maximale Folgefehler, Mindestabstände nach Abzug der Kontaktradien, Abdeckung und Loslasszeitpunkte. Vergleichen Sie bei unterschiedlichen Netzdichten die gewichtete Fläche in Ruhelage und den flächengewichteten RMS-Wert. Wählen Sie den höchsten Fehler oder sein aufgemaltes Gewicht aus und suchen Sie den Punkt mit **Netzkomponente auswählen**. In älteren Tabellen können die [Spalten für Fläche und Gewicht](../../Docs/PhysicalJobs.md#drive-coverage) fehlen. Bei Hold zeigen [Tangentialverschiebung und Abheben](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) die zulässige Bewegung relativ zum bewegten Ziel. Jeden positiven Spitzenwert können Sie separat ansteuern. In älteren Tabellen fehlen diese Messungen möglicherweise. Mit **Auswahl auswerten** untersuchen Sie gezielt das Halten oder Loslassen. Bei Kanälen mit teilweiser und voller Stärke wird zusätzlich das Maximum bei voller Stärke ausgewiesen. Bei einer gemeinsamen Simulation finden Sie unter **Paarabstand… → Treiberwerte je Teil…** die ursprünglichen Punkte beider Kleidungsstücke. Die Werte stammen aus einzelnen Messungen des Solvers. Ein Sprung zwischen zwei Frames erzeugt keinen neuen Frame im Cache. Die CSV-Dateien sind Diagnoseprotokolle und unabhängig von der Prüfung des Positionscaches. Neue Physiksimulationen mit Kollidern enthalten eine [Kontaktaufzeichnung](../../Docs/ContactRecording.md) mit Zielpositionen und tatsächlichen Positionen an ganzen Frames.

Mit **Kollider anzeigen** in **Cache** können Sie die **eingebundene** Version in Viewport 2.0 prüfen. Die Versionsangabe auf der Schaltfläche kennzeichnet die Aufzeichnung. Wählen Sie einen Kollider und einen ganzzahligen Frame. Magenta zeigt die während der Berechnung abgetastete Animation, Cyan die simulierte Oberfläche. Gelbe Linien zeigen die Abweichung der berechneten Position vom Ziel. Sie können die Linien zur besseren Sichtbarkeit vergrößern. Beide Flächen und der angezeigte Maximalwert in mm behalten ihren tatsächlichen Maßstab. Im Doppelmodus wird jede Kante zwischen den beiden Flächen aufgeteilt. Mit **Nur Maximum** blenden Sie nur den längsten Vektor ein. Drücken Sie zum Beenden **Q**. Das Stoffergebnis bleibt auch bei fehlenden oder beschädigten Kontaktdaten gültig.

## Gewichtskarte malen

Wählen Sie unter **Pyrrha > Paint Weights** die Option **Animation folgen** oder einen bestimmten Constraint des aktiven Kleidungsstücks. Jeder Eintrag zeigt den Knotennamen und gegebenenfalls das verknüpfte Ziel. Alternativ verwenden Sie **Gewichte malen** auf der Seite **Constraints**. Das Werkzeug blendet die Gewichte in Viewport 2.0 vorübergehend als Graustufen auf dem Simulationsergebnis ein. Farbsätze, Material und Konstruktionshistorie des Netzes bleiben unverändert.

- Der äußere Ring gibt den Radius in cm an. Innerhalb des inneren Rings gilt volle Deckkraft. Der Einfluss nimmt vom getroffenen Dreieck aus entlang der Netzkanten ab. Mit **Nur gewählte Scheitelpunkte** beschränken Sie den Pinsel auf die Punkte, die Sie vor dem Werkzeugstart an diesem Kleidungsstück ausgewählt haben.
- Wählen Sie Ersetzen, Addieren mit positiven oder negativen Werten oder Glätten. Bei einem Pinselstrich zählt für jeden Punkt die größte Abdeckung. Auch bei langsamer Bewegung wird derselbe Farbauftrag nicht mehrfach angewendet.
- Ziehen Sie für die Vorschau und lassen Sie die Maustaste los, um den Strich zu übernehmen. Jeder Strich lässt sich einzeln rückgängig machen. **Esc** verwirft den laufenden Strich. **Q** beendet das Werkzeug und stellt die Auswahl wieder her. Wechseln Sie die Kanäle im Manager und prüfen Sie den vorhandenen Cache nach Änderungen erneut. Beim Start einer Aufzeichnung wird das Werkzeug ebenfalls beendet.
- Sie können nur das Simulationsergebnis auswählen. Isolieren Sie das Objekt, damit andere Geometrie in der Szene es nicht verdeckt.

## Bewegung auf ein Anzeigenetz übertragen

Wählen Sie ein unabhängiges Polygonnetz aus und binden Sie es mit `cmds.pyrBindWrap(cloth="Jersey_Cloth")` an den Stoff. Das Ergebnis übernimmt Punktreihenfolge, UVs, Materialgruppen und Animation des Zielnetzes. Die Zuordnung jedes Punkts wird beim Simulationsstart festgelegt. Prüfen Sie immer den Abstand am endgültigen Netz. Befehle, Grenzen und Prüfungen finden Sie unter [Übertragung auf ein separates Anzeigenetz in Maya](../../Docs/MayaWrap.md).

## Verformungssequenzen exportieren

Verwenden Sie **Pyrrha > Export Deformation…** oder die Seite **Ausgabe** im Physics Manager. Exportieren Sie das eingebundene Stoff- oder Anzeigenetz mit stabilen Polygon- und UV-Indizes, der Triangulierung je Sample, den Transformationen und auf Wunsch der Eingabe zum Bindungszeitpunkt. Der [Leitfaden für Sequenzen](../../Docs/Sequence.md) beschreibt die Maya-Befehle, Prüfregeln, das Binärformat und das eigenständige Python-Leseprogramm. Der [Alembic-Leitfaden](../../Docs/Alembic.md) erläutert die Konvertierung und das unabhängige Zurücklesen mit dem Python-Interpreter aus Maya 2022 oder 2025. Mit `Tools/Preview-Alembic.ps1 -MayaVersion 2022` oder `Tools/Preview-Alembic.ps1 -MayaVersion 2025` können Sie eine geprüfte Ausgabe ansehen oder zwei Ausgaben nebeneinander vergleichen, ohne das Maya-Modul von Pyrrha zu laden.

## Abnahmetest zum Anheben des Saums

Installieren Sie den nativen Worker, setzen Sie `MAYA_MODULE_PATH` auf das Bereitstellungsverzeichnis und `PYRRHA_TEST_PROJECT` auf ein entbehrliches Testprojekt. Führen Sie `Tests/Maya/hem_demo.py` mit mayapy aus Maya 2022 oder 2025 aus. Das Skript erzeugt ein Trikot mit Skinning, einen Oberkörper und einen animierten Proxy der Handfläche. Standardmäßig erzeugt jeder Lauf vier binäre Szenen unter `scenes/HemLift_<id>` und ein zugehöriges Verzeichnis in `data` mit Auftragsliste und Messwerten. Der Standardtest verwendet 30 fps, sechs Teilschritte pro Frame und ein Stärkeverhältnis von 4000 für die Körpersteuerung. Dies sind szenenspezifische Einstellungen.

Vergleichen Sie bei Frame 87 die Szene mit angehobenem Saum und die mit verzögertem Loslassen. Die dritte Variante ändert nur den vom Pinsel erfassten Bereich. Das Skript prüft die gemeinsamen Ziele in allen Teilschritten, die Bewegung nach dem Loslassen, die Kontaktverfolgung, die Prüfsummen der Frames und die Wiedergabe nach erneutem Öffnen der Szenen. Mit `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` oder `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` erhalten Sie die zugehörigen Viewport-Bilder. Führen Sie für die Demo mit vier Szenen denselben Befehl mit `-Suite ContactView` aus, um Anzeige, Fehlereingrenzung und Bereinigung zu testen.

Für eine höhere Netzdichte ergänzen Sie den mayapy-Aufruf um `--segments 4 --pair`. Jede Kante der Ruheform wird in vier Abschnitte geteilt. Im Standardprofil entstehen 12462 Scheitelpunkte. Berechnet werden die freie Variante und die mit angehobenem Saum. Mit `--method mas` aktivieren Sie MAS für alle Varianten einer neuen Demo. Die ursprünglichen Punkte des Kleidungsstücks behalten ihre Nummern. Die Zuordnung zu den ursprünglichen Dreiecken, interpolierte Skinning- und Kragengewichte sowie separat indizierte UVs halten die Eingaben vergleichbar. Nach dem Einschwingen wird der Pinsel auf jeder neuen Oberfläche ausgewertet. Prüfen Sie die abgedeckte Fläche, bevor Sie Bewegungen vergleichen. Wenn nvidia-smi verfügbar ist, enthalten die Zeitberichte Stichproben zur Speichernutzung **auf dem gesamten Gerät**.

Führen Sie `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` mit einer separaten Python-Installation mit [NumPy](https://numpy.org/) aus. Die optionale Analyse vergleicht die unabhängigen Simulationen. Zusätzlich misst sie die Bewegung innerhalb eines Dreiecks des groben Netzes ausschließlich anhand der Simulation mit dem feineren Netz. NumPy wird von diesem Projekt nicht verteilt oder in Maya geladen.

## Weitere Prüfungen

- Die Tests der Worker-Schnittstelle verwenden einen separaten Interpreter für Python 3.7+ mit der Standardbibliothek. Bei einem Build mit `-DBUILD_TESTING=OFF` ist er nicht erforderlich.
- Das optionale Programm `ClearanceProbe <job directory> <new.csv> [stride]` misst die Kontaktabstände in gespeicherten ganzen Frames, für die beide Oberflächen vorliegen. Jedes zurückgegebene Paar von Dreiecksnummern wird einzeln geprüft.
- Die Maya-Tests legen temporäre Unterprojekte an. Die CTest-Tests prüfen Szenengraph, Abtastung, Fehlerbehandlung, asynchrone Ausführung und wahlfreien Zugriff.
- Öffnen Sie für den optionalen Oberflächentest einen neuen PowerShell-Prozess und führen Sie `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` oder `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1` aus. Der Test startet und schließt eine eigene Maya-Sitzung. Wiederholen Sie ihn mit `-Scale 1.5` für eine skalierte Anzeige. Mit `-Suite Languages` prüfen Sie alle Bedienfeldsprachen, schmale Ansichten und gespeicherte Einstellungen. Mit `-Physics -Suite Environment` prüfen Sie Schwerkraft, Kontakteinstellungen und den Vergleich mit aufgezeichneten Werten. Ergänzen Sie den vollständigen Testlauf um `-Physics`, um CUDA und die Kontaktwiedergabe einzubeziehen. Mit `-Suite Paint` testen Sie echte Eingaben in Viewport 2.0, Einblendungen und große Netze. Protokolle und Aufnahmen verbleiben im Testprojekt.
- Fügen Sie das bereitgestellte Modul zu `MAYA_MODULE_PATH` hinzu und führen Sie `Tests/Maya/benchmark.py` mit mayapy aus Maya 2022 oder 2025 aus. Als optionales Argument können Sie eine neue JSON-Datei für den Bericht angeben. Der Test misst den Diagnoseablauf mit 100000 Punkten einschließlich Host-I/O.

## Aufbau des Quellcodes

- `Source/CPP/PyrrhaCore` enthält den von der Hostanwendung unabhängigen C++-Code beider Builds.
- `Source/CPP/PyrrhaWorker` umfasst die eigenständige Anwendung, die ohne Maya kompiliert wird.
- `Source/CPP/PyrrhaBake` übernimmt die Prüfung auf der CPU, die Ausgabe linearer PNG-Dateien und die Stapelprüfung.
- `Source/CPP/PyrrhaUipc` enthält den optionalen C++20-Adapter für die native CUDA-Simulation.
- `Source/CPP/PyrrhaMaya` enthält den ohne Solver-Bibliotheken kompilierten Adapter für das Maya SDK.
- `Source/Python/pyrrha_physics` und `Source/MEL` enthalten die Skripte und Vorlagen für Maya.
- `Packaging`, `cmake` und `Tests` sind für Modulpakete, Build-Regeln und Tests vorgesehen.

## Quellcode von Drittanbietern

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) ist als einzelne Headerdatei enthalten. Der Lizenztext ([MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT)) wird im Lizenzverzeichnis des Moduls installiert.

Für den optionalen CUDA-Worker ist [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) als Git-Submodul auf eine feste Version gesetzt. Mit folgendem Befehl laden Sie den zugehörigen Quellcode.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Das bereitgestellte Modul enthält libuipc nicht. Für den Quellcode gelten weiterhin [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), die Hinweise in [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) und die jeweiligen Dateilizenzen. Dazu gehört MPL-2.0 für den aus Eigen abgeleiteten Eigenwertlöser. Das Maya SDK ist eine externe Abhängigkeit.
