# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Hausa | [Dukkan harsuna](README.md)

PyrrhaPhysics manhaja ce mai buɗaɗɗiyar lambar tushe don kwaikwayon dokokin kimiyyar lissafi. Tana amfani da GPU don hanzarta lissafin motsin zane dalla-dalla a ayyukan shirya fina-finai da ba sa buƙatar sakamako nan take.

A Maya 2022 da 2025, gwajin bayanai yana ɗaukar samfurorin motsi, ya gudanar da shiri mai zaman kansa, ya tantance sakamako sannan ya sake kunna ma'ajiya. Hanyoyin fayiloli suna farawa daga babban fayil ɗin aiki. Injin gwaji yana matsar da maki da adadin da aka sani don tabbatar da sakamakon. Duk hanyoyin gini biyu na asali suna aiki ba tare da CUDA ko ɗakin karatu na kimiyyar lissafi ba.

## Shigarwa daga ZIP a Windows

Ana shigar da ZIP ɗin da ya haɗa Maya 2022 da 2025 sau ɗaya kawai. Rufe Maya ka matsar da tsofaffin kwafin PyrrhaPhysics daga manyan fayilolin da Maya ke bincika don nemo manhajojin ƙari. Ciro `PyrrhaPhysics.mod` da babban fayil ɗin `PyrrhaPhysics` daga ZIP guda ɗaya kai tsaye zuwa `Documents\maya\modules`. Buɗe Maya ka loda `PyrrhaMaya` daga Plug-in Manager. Yi amfani da Python 3 a Maya 2022.

## Duba sashe na fim ka inganta shi

- A **Kwaikwayo**, duba ko kowane abin karo yana taɓa kansa ka auna tazara a firam na farko. [Yi kwaikwayon tufafi biyu tare](../../Docs/Layers.md) da kayan zane dabam da gogayya dabam tsakanin kowace tufa da abin karo. Yi amfani da **Layin awo a ƙofa da duba Goal…** don duba shigar yatsa, fitarsa da sararin da ya rage a ɓangarorin biyu na kan yatsan. Idan gogayya ta zama sifili, ana ci gaba da karo a alkiblar normal.
- A **Ƙuntatawa**, yi amfani da **Ja ka saki…** don duba nisan da riƙo zai kai, nauyi, faɗin hutu bisa nauyi da maɓallan ƙarfi. Don raba tsiri bisa tsawonsa na hutu, yi amfani da **Saki tsiri kashi-kashi…**. A ƙarƙashin **Ja ka saki…**, [Rarar nisan riƙo…](../../Docs/ShotReview.md#grip-clearance) yana kwatanta maki da aka shafa wa nauyi da abin karo da aka yi rikodi. Kafin ka canja nauyi, duba samfotin ƙaramin yankin riƙo bisa nisa da ɓangaren tufa. A sabon Goal, **Ɗauki siffar kwaikwayo…** yana kwafi siffa daga sakamakon kwaikwayon da aka haɗa. Za ka iya gyara kwafin ka yi amfani da shi a matsayin manufa a sabon kwaikwayo. **Saitin dogon tsiri** a **Kwaikwayo** yana tsaurara iyakar kuskure, yana kuma kunna MAS da hasashen gudu ga dukan rukunin masu lissafi. Ajiye tsohuwar siga ka kwatanta siffar ƙarshen da ba a ɗaure ba bayan sakewa.
- A **Wrap · Haɗawa**, [bincika ragar ƙarshe](../../Docs/ShotReview.md) ko ka duba maki ko fuskokin da ka zaɓa. **Duba ɗigogin tagar kallo…** yana nuna iyakokin yanke na kyamarar da ake amfani da ita. Ƙirƙiri samfotin gyaran matsayi dabam ko ka kwatanta UVs, kayan zane da maki da aka kulle. Kafin fitar da matsayin da aka gyara, bincika ragar gaba ɗaya a duk lokacin da abin ya shafa. A **Sakamako**, yi amfani da **Sake karanta jeri maki-maki…** don sake karanta samfuran.
- A **Ma'ajiya**, [gano shigarwa ta farko da ta canja ka duba tsawon lokacin da kowane ɓangaren aiki ya ɗauka](../../Docs/Timing.md). **Je ƙaramin mataki mafi yawan maimaitawa** zai kai ka ƙaramin mataki da aka fi maimaita lissafin Newton a cikinsa. Idan aka fara kwaikwayo daga hutu ta hanyar da aka saba, ana iya maimaitawa sau 100 a kowane ƙaramin mataki. A **Kwaikwayo**, zaɓi **Maimaitawa har sau 320** don ƙara iyakar ba tare da canja iyakar kuskure ba. **Tsaurara iyakar kuskure** ya riga ya ba da damar sau 320. Idan ka canja bayanan kwaikwayo, sake yin cikakken kwaikwayo. Idan abin da ake nunawa kawai ka gyara, sake duba shi ka sabunta duk sakamakon da ya dogara da shi.
- Kafin gyara, yi amfani da [kayan dubawa](../../Docs/Inspections.md). **Binciken riƙo…** yana nuna kuskuren kowane maki a sigar da aka haɗa. **Duba ƙarin maki a wani yanki…** yana kwatanta wuraren sabbin maki. Yi amfani da **Duba haɗi…** kafin ɗinki da **Ga haɗi…** don ɗinkin da aka adana. **Jerin yadudduka na yanki…** yana duba wani yanki bisa alkiblar waje da ka zaɓa. Dubawa tana barin raga da ɗinki yadda suke. Binciken farko ne har yanzu ke tantance ko za a iya aika aikin.

## Gina manhajar a Windows x64

Yi amfani da CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) ko sabuwar siga da kayan aikin Visual Studio na C++ na kwamfutar tebur. Daga babban kundin ma'ajiyar lamba, gudanar da waɗannan umarni a PowerShell.

### 1. Shirin da ke aiki shi kaɗai (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Ƙarin shirin Maya

Yi amfani da Maya 2022 ko 2025 tare da fayilolin kan SDK da ɗakunan karatu na shigar da ayyuka. Idan ba a girka Maya a wurin da aka saba ba, saita `MAYA_LOCATION_2022` ko `MAYA_LOCATION_2025` a tagar umarnin da kake amfani da ita.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Gina shirin sarrafa aikin sau ɗaya. Gudanar da rukunin umarnin da ya dace da kowace sigar Maya da kake amfani da ita. Sanya kowane fayil na `.mll` a cikin babban fayil na ɓangaren da ya dace.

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

Bayan gyara rubutun Python, gudanar da `./Tools/Install-MayaScripts.ps1` don sabunta ɓangarorin biyu. Ƙara `-MayaVersion 2025` don sabunta Maya 2025 kaɗai.

Gwajin farko na Maya yana amfani da `mayapy` don loda kayan ƙarin da aka shirya, cire su sannan ya sake loda su. Yana kwatanta sigarsu da ta shirin sarrafa aikin da aka shigar. Don gwadawa da aikin Maya da ake da shi, ba da `-DPYRRHA_TEST_PROJECT="<project root>"` lokacin saita `maya2022` ko `maya2025`. Dole a sami `workspace.mel` a babban fayil ɗin.

Don gwada wannan ɓangaren manhajar, ƙara `build/stage/2022` ko `build/stage/2025` a cikin `MAYA_MODULE_PATH` domin zaman nan kafin ka kunna Maya. Gudanar da umarnin da ke ƙasa a Python Script Editor na Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Bayan an loda `PyrrhaMaya` a cikin Maya, sauran kayan aiki za su iya buɗe Physics Manager ko su kawo shi gaba ta hanyar amfani da `maya.cmds.pyrrha_physics_tools()` a Python ko `pyrrha_physics_tools;` a MEL. Umarnin ba ya karɓar wata ƙarin ƙima.

Za ka iya kuma amfani da `./Tools/Open-Maya2022.ps1 -Project "<project root>"` ko `./Tools/Open-Maya2025.ps1 -Project "<project root>"`. Yana buɗe zaman Maya mai zaman kansa tare da ɓangaren da aka shirya da manaja. Ƙara `-Scene "scenes/example.mb"` don buɗe wani fage da ka yarda da shi a cikin wannan aikin. Yi amfani da `-Textured -Camera PortraitCam` don dawo da kallon da aka ajiye idan akwai nodin sauyin kyamarar a fagen. Yi amfani da [lambar harshen allon sarrafawa](../../Docs/Localization.md), misali `-Language zh-TW`, don zaɓar harshen wannan zaman. Yi amfani da `-Frame 60` don duba cikakken firam a zangon sake kunnawa. Idan akwai fitilu a fagen, ƙara `-SceneLights` don amfani da su a tagar kallo. Ga zane mai duhun launi, gwada `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` a tsarin launi da aka saba amfani da shi na Maya 2022. Waɗannan zaɓuɓɓuka suna shafar tagar kallo kawai. Yi amfani da `-Check` don tantance lodawa a wani tsarin gwaji dabam, sa'an nan ka fita.

Loda ƙarin manhajar yana sa maɓallin **Pyrrha** a kan shiryayyen **Custom** na Maya. Danna jan tambarin don buɗe allon da **Pyrrha > Physics Manager** yake buɗewa ko kawo shi gaba. Shiryayyen da aka zaɓa zai ci gaba da kasancewa a zaɓe. Idan ka cire na Custom, yi amfani da menu.

#### Harshen allon sarrafawa

Buɗe **Pyrrha > Physics Manager**. Jerin harsuna a sama yana da [zaɓuɓɓuka 24](../../Docs/Localization.md), ciki har da Sinanci mai sauƙi da na gargajiya. Da farko allon yana amfani da harshen da Maya ke amfani da shi. Idan babu wannan harshen, zai koma Turanci. Maya zai tuna zaɓinka. Idan wurin allon ya yi ƙunci, za ka ga gajerun sunayen shafuka ko jerin zaɓin shafi. Sanya kibiyar linzamin kwamfuta a kan gajeren sunan don ganin cikakken sunan.

Wannan zaɓin ya shafi shafuka takwas na manajan. Harshen tagogin daidaita firam ɗaya, samfotin jeri, taswirorin jeri da yaduddukan ninninke yana canjawa nan take. Abin da ka zaɓa da sakamakon da ke jiran amincewarka suna nan yadda suke. Menu na Maya, Attribute Editor, sauran kayan aiki da saƙonnin da shirin lissafi ya fitar kai tsaye na iya kasancewa a wani harshe. Sunayen fage, umarni, hanyoyin fayilolin ma'ajiya da alamomin ma'auni ba sa canjawa.

### 3. Ƙarin shirin lissafi na zaɓi

Dubi [Gina CUDA don masu haɓaka manhaja](../../Docs/CudaDevelopment.md) don mai lissafi na C++20 mai zaman kansa, gwaje-gwajen CUDA da hanyar shirya fayiloli ga masu haɓaka manhaja kawai.

Da CPU kawai, [kayan duba motsi](../../Docs/Motion.md) yana auna yadda zane ke lafa da motsinsa a ƙarshen sakamakon da aka wallafa a ma'ajiya. Ana kuma iya duba maki da aka zaɓa a ragar sakamako.

### 4. Taswirorin saman tufa a matsayi daban-daban

Bayan ka haɗa sakamakon kwaikwayo na zahiri, zaɓi **Pyrrha > Bake Pose Maps…**. Gina shirin sarrafa aiki mai zaman kansa yana shigar da [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Yana duba matsayin da ka zaɓa, ya samar da taswirorin normal a tsarin tangent da abin nuna wuraren haɗari, ya kuma auna bambancin saman ga raga mai sauƙi da ta dace.

Don gyara ragar da ke karɓar siffa kai tsaye a firam ɗaya, yi amfani da **Daidaita firam ɗaya…** bayan dubawa. A [hanyar daidaita matsayi guda](../../Docs/PoseFit.md), ana duba manufofin da aka yi rikodi, tazara tsakanin sassan ragar da kuskuren daidaitawa. Duba mafi manyan kurakurai sannan ka tabbatar da shigar da blend shape na Maya. Za ka iya soke shi da Undo. [shirin daidaita matsayi a jere](../../Docs/FitClip.md) yana iya wallafa firam ɗin da aka daidaita ɗaya bayan ɗaya ya kuma sake kunna su. Idan ka zaɓi binciken motsi, siffar kowane cikakken firam tana nan. A tsakanin samfuran matsayi ana duba tazara daga manufofin da aka ɗauka da fuskokin zanen da ba sa maƙwabtaka. Yi amfani da **Daidaita jeri da samfoti…** don [daidaita zangon firam, sake buɗe sashen motsi ka duba shi a Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) ba tare da sauya motsin ragar da ke karɓa ba. Zaɓi **Taswirorin jeri…** don [samar da taswirorin jerin da aka daidaita ka duba samfotinsu](../../Docs/ClipMaps.md#maya-window). Ana haɗa kayan zane da samfoti mai zaman kansa. Za ka iya soke haɗin a mataki ɗaya.

Idan kana da taswirorin RGB16 guda biyu ko fiye da aka gama, yi amfani da **Pyrrha > Normal Atlas…**. [Zaɓi matsayi na tsaka-tsaki](../../Docs/NormalAtlas.md#maya-window), ka duba yadudduka sannan ka fitar da ingantaccen jerin taswirorin normal da na haɗari da aka haɗa. Ana iya haɗa atlas a fage fanko na aikin asali. Maya yana fara lambar fayilolin taswirori da aka fitar daga 0001. Kundin bayani yana haɗa kowane firam na fage da lambar fayil ɗinsa. Dubi [daidaita lokacin nodin fayil](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Gudanar da gwajin bayanai

Loda ɓangaren manhajar kamar yadda aka nuna a sama. A aikin da Y ya nufi sama, zaɓi raga ta alwatika guda ɗaya da za a iya gyarawa wadda ba a yi wa instance ba. Yi amfani da **Pyrrha > Create Cloth**. Motsin asali yana nan a siffar shigarwa ta tsakiya. Siffar sakamako tana amfani da nodin sauyi ɗaya da ita. **Pyrrha > Physics Manager** yana nuna alaƙar abubuwan fage, zangon kwaikwayo da jerin ma'ajiya. Attribute Editor da manaja duka suna gyara nodi ɗaya na mai lissafi.

1. Buɗe **Kwaikwayo**, saita zango da lambobin firam cikakku har da na farko da na ƙarshe, sannan ka duba fagen.
2. Gudanar da gwajin bayanai. Maya yana ɗaukar samfurorin firam kaɗan-kaɗan sannan ya dawo da lokacin farko da zaɓin da aka yi. Ga kowane firam da ya wuce tun farko, shirin aiki mai zaman kansa yana ƙara 1 cm a kan Y na duniya. Ba ya sauya ragar asali.
3. A **Ma'ajiya**, ka haɗa sigar da kake so da kanka. Sauya tsakanin shigarwa da ma'ajiya ko ka janye haɗin. Matsar da madannin lokaci ba ya tayar da shirin sarrafawa. Kwatanta abubuwan shigarwa don sake ɗaukar samfura da lissafin hash ba tare da ƙirƙirar sabon aiki ba.

Idan tufafi biyu suna amfani da mai lissafi guda, [duba tazarar farko tsakaninsu ka gudanar da kwaikwayonsu tare](../../Docs/Layers.md#maya) daga yanayin CUDA na **Kwaikwayo**. Haɗa sakamakon biyun a **Ma'ajiya** don duba ɓangarorin da suka fi kusantar juna.

Don duba zane a tsakanin firam, kunna **Rikodin ƙananan matakai** kafin kwaikwayon CUDA mai ƙananan matakai biyu ko fiye a kowane firam. Duba kiyasin sararin ajiya sannan ka haɗa sabon sakamakon **Sake kunna ƙananan matakai ×N**. [Sake kunnawa da adanawa](../../Docs/SubstepPlayback.md) ya ƙunshi aikin tufa guda da na tufafi biyu. A farko wannan zaɓi a kashe yake.

A [binciken ragar nuni](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), danna **Daidaita da ma'ajiya**. Bar **Matsayi a cikin tazara** a 0% don duba ainihin lokutan da aka yi rikodi. Maimaita a 50% da 99% don duba tsakiya da kuma jim kaɗan kafin rikodi na gaba. A al'ada zanen yana riƙe matsayinsa na baya yayin da abubuwan da aka sa wa motsi za su iya ci gaba da motsawa.

Idan akwai raguna da yawa don kwatantawa, zaɓi guda ɗaya a **Tazara don**. Zaɓi **Tazara mafi ƙanƙanta** ko **Fuskar kwatantawa** ka danna **Nemo ƙololuwa ko tazara mafi ƙanƙanta**. Yi amfani da **Je samfurin ka zaɓa** don gano fuskar da ta dace. Sauya raga yana amfani da sakamakon gwajin da aka riga aka yi.

A **Ma'ajiya**, gwada **Haɗa matakai ta layi** ga sigar da aka haɗa mai ƙananan matakai. Ana ƙiyasta matsayi a kan madaidaicin layi tsakanin wuraren da aka adana ba tare da sabon kwaikwayo ba. Ga sigar haɗin gwiwa tufafin biyu suna canjawa tare. Sake duba taɓawa. Madaidaicin layi zai iya ratsa abin da ya tare hanya. Ana kashe wannan zaɓi duk sa'ad da aka haɗa siga. [bayani kan sake kunnawa](../../Docs/SubstepPlayback.md#between-recorded-poses)

Yi amfani da **Ma'ajiya → Kwatanta ma'ajiya…** don kwatanta sakamako biyu na zane guda. A al'ada ana karanta cikakkun firam ne kawai. Kunna [Kwatanta ƙananan matakai na bai ɗaya](../../Docs/SubstepPlayback.md#compare-shared-substeps) don amfani da ainihin samfuran da aka adana a lokaci guda a duka sigogin. Misali, rikodi da ke da ƙananan matakai 6 da 8 sun yi tarayya a cikakkun firam da rabin firam. Jadawalin yana iya nuna lokacin da aka fara zarce iyaka da makin da ya fi samun bambanci ba tare da sauya haɗin ma'ajiya ba.

Fara da kwatanta dukan tufar. Zaɓi maki na riƙo ko tallafi a ragar sakamakon da aka haɗa, danna **Yi amfani da maki da aka zaɓa** ka sake kwatantawa don ganin [ƙololuwar yankin da lokutan wuce iyaka](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Tsallakawa zuwa ƙololuwa ba ya canja rukunin. Danna **Yi amfani da maki da aka zaɓa** kuma don musanya shi ko **Yi amfani da raga gaba ɗaya** don share shi.

Fagen yana adana hanya bisa babban kundin aikin a ƙarƙashin `cache/pyrrha/<jobId>/`. Idan ka matsar da aikin, ɗauki kundin gaba ɗaya. Kowane aiki mai zaman kansa yana wallafa `result.json` a ƙarshe. Ga [sakamakon kwaikwayon haɗin gwiwa na CUDA](../../Docs/Layers.md), ajiye kundin rukuni da kundin kowace tufa tare. `complete.json` na bai ɗaya yana wallafa sakamakon biyu. Ƙoƙarin da aka katse yana nan dabam. `pyrCache.outStatus` yana bayyana `cache` ko `input` ko dalilin komawa shigarwa. Ba za a iya haɗa sakamako ba idan shaida ko tsarin alwatika ya canja. Dubi [saitunan ayyukan kimiyyar lissafi da dacewarsu](../../Docs/PhysicalJobs.md) don ma'aunan kowace siga da gwajin sake kunnawa. Idan fayil ya ɓace ko firam bai inganta ba, ana nuna motsin shigarwa.

**Sigar ci gaba da haɓakawa.** Lambobin gano nau'in node na ɗan lokaci ne. Yi amfani da fage na gwaji da za ka iya gogewa kawai. Kafin ka rarraba ƙarin manhajar ko kayan da za a riƙa amfani da su, samu lambobin da aka keɓe maka a Maya. Zaɓi hanyar aikin da Maya zai iya buɗewa kai tsaye. A wasu saitunan Windows, Maya 2022 da OS suna amfani da tsarin lambobin haruffa dabam-dabam.

## Kwaikwayon motsin zane

Shirya [shirin lissafi na CUDA na zaɓi](../../Docs/CudaDevelopment.md). Bayan **Ƙirƙiri zane**, buɗe manaja ka tabbatar cewa gwajin CUDA ya nuna na'ura. Shafuka takwas su ne **Saitawa**, **Kayan zane**, **Ƙuntatawa**, **Kwaikwayo**, **Ma'ajiya**, **Wrap · Haɗawa**, **Sakamako** da **Binciken kuskure**.

1. Saita zangon ka je firam ɗin farko. Sauya sake kunnawa zuwa shigarwa. Siffar a wannan firam ita ce saman farko. Gudun farko sifili ne. Yi amfani da alwatika masu faɗi fiye da sifili, daidai wajen jerin zagayen makinsu.
2. Danna **Ɗaure firam na hutu** a **Saitawa**. Ba a la'akari da zaɓin yanzu kuma ana riƙe maki da aka kafa idan tsarin raga bai canja ba. A **Ƙuntatawa**, zaɓi wasu maki a zanen ka danna **Kafa maki da aka zaɓa** don kafa su a wurarensu na duniya na firam na hutu. Idan manufofi masu motsi ko wasu ƙuntatawa suna tallafa wa zanen, ba sai ka kafa maki ba.
3. Kowace tufa tana farawa da sababbin kayan zane na zahiri. A **Kayan zane**, za ka iya zaɓar nodin da ke cikin fage ka duba tufafin da canji zai shafa kafin ka gyara shi a Attribute Editor. **Yi kwafi ga wannan kaɗai** yana kwafe ma'aunan ya sake haɗa wannan tufa kawai a mataki guda da za ka iya janyewa. **Ajiye da suna…** yana ajiye kwafi da ba a yi amfani da shi ba. Saitunan da aka tanada mafarin gwaji ne kawai, ba a daidaita su da ainihin aunawa ba. Saita cikakken kauri a kan zanen a mm. Nauyi bisa faɗi (g/m²), ma'aunin miƙewa (Pa), ma'aunin zamewar sassa da taurin lanƙwasawa (N·m) siffofin kayan zane ne. Mai lissafi yana amfani da rabin kaurin zane wajen lissafin taɓawa.

   Don riƙe ninki, zaɓi kayan daga jerin. Gwada 6/s ga **Saurin sauyin lanƙwasa**, 30/m ga **Iyakacin lanƙwasa** da 85° ga **Iyakacin sauyin kusurwa**. Ninka zanen da Goal, sa'an nan ka sa maɓallan motsi don rage ƙarfinsa zuwa sifili. Idan saurin ya zama 0, zane yana iya komawa yadda yake. Idan **Tsawon lokacin sauyin lanƙwasa** ya zama 0, kusurwoyin asali na iya sauyawa a duk lokacin ɗaukar hoton. Saka tsawon lokaci a s don adana kusurwoyin bayan zagayen farko na ba da siffa. [Lanƙwasawa mai ɗorewa](../../Docs/PhysicalJobs.md#bending-plasticity) yana buƙatar sigar CUDA da aka yi wa gyara.
4. Idan kana so, zaɓi wata ragar alwatika mai motsi ka yi amfani da **Ƙirƙiri abin karo**. Tazarar farko dole ta fi jimillar radius na taɓawa na ɓangarorin biyu. A kowane ƙaramin mataki, shirin yana matsar da saman taɓawa mai sassauci zuwa manufa. Yana duba bin manufa da nisan zuwa ragar da ake gani a kowane samfur. Gwaji a lokuta dabam-dabam ba ya tabbatar da sararin da ke tsakanin lokutan. A **Saitawa**, zaɓi abin karo ka gyara radius ɗinsa a mm ko ma'aunin gogayya. Ma'aunin da aka saba shi ne 0.35. Sifili yana cire gogayya. Kashe **Kunna ɗinki** don ware samfurin daga rikodi ba tare da goge shi ba. **Zaɓi raga** yana zaɓar shigarwarsa. A al'ada bar **Karo da kansa** a kunne. Idan ragar hannun da ke motsi tana da ƙananan alwatika da yawa, ka duba tazarar yatsu a duk tsawon motsin. Idan tazarar ta isa, za ka iya kashe wannan zaɓi ga abin karon hannun kawai. Taɓawar zane, taɓawarsa da kansa da taɓawar sauran abubuwan karo suna da nasu saituna dabam. Duba motsin yatsu tun daga farkon shirin har ƙarshe kafin da bayan kwaikwayo.
5. Zaɓi **Kwaikwayon zane · CUDA** a **Kwaikwayo**, bincika, gudanar da lissafi ka haɗa sakamakon da kake so a **Ma'ajiya** da kanka. Idan ka sauya taurin lanƙwasawa, kauri ko ma'aunan bai ɗaya, sake lissafi don ganin sabon motsi. Tsoffin sigogi suna nan ba tare da sake lissafa su ba. Sauya firam ba ya sabunta sigar da aka adana.

A shafin **Kwaikwayo**, **Jan ƙasa Y** yana saita hanzarin jan ƙasa a tsaye ga dukkan tufafi a m/s². Ƙimar asali ita ce -9.81. Saita sifili don kashe jan ƙasa. Kashe **Karon zane da kansa** kawai idan ka amince zane ya ratsa kansa. Taɓawa da sauran abubuwa za ta ci gaba da aiki. Waɗannan saituna da na abubuwan karo ba sa canjawa a lokacin kwaikwayo. Zaɓin farko na **Mai shirya tsarin lissafi** shi ne na diagonal. Zaɓen MAS na iya rage lokacin lissafin manyan raguna. Shirin farko zai ɗauki ƙarin lokaci kuma ninninke na iya bambanta. Jerin **Ma'ajiya** yana nuna hanyar da aka rubuta ga kowane sakamako. Bayanin da ke bisa hoto na **Ma'ajiya** yana nuna radius da gogayyar da aka adana ko da an canja saitunan yanzu. Tsoffin sigogi har yanzu suna aiki. Gwajin shigarwa yana nuna saitunan lissafi na baya sun tsufa domin sabbin rikodi ma suna amfani da ƙaramar iyakar kuskure a lissafin layi. Dubi [ayyukan kwaikwayon zahiri](../../Docs/PhysicalJobs.md).

Zaɓin farko na **Kwaikwayo → Hasashen gudu** shi ne **Atomatik · Babba**. Ana yin hasashe idan akwai aƙalla maki 32768 na zane a kwaikwayon. Ga tufafi biyu ana haɗa adadin makinsu. Ba a ƙirga maki na abubuwan karo ba. Yi amfani da **A kunne koyaushe** ko **A kashe koyaushe** don canja saitin dukan rukunin. **A kashe koyaushe** yana dawo da hanyar lissafi ta asali. Hasashe yana buƙatar [sigar CUDA da aka yi wa gyara](../../Docs/CudaDevelopment.md#velocity-prediction) kuma yana iya rage maimaitawa ba tare da sauya ƙananan matakai da iyakokin kuskure ba. Ninke-ninke na iya motsawa. Kwatanta sigogi a **Ma'ajiya** kafin ka zaɓi sakamakon da kake so.

Mai lissafi guda yana kula da zango, adadin ƙananan matakai da abubuwan karo na bai ɗaya. Zaɓi tufa a fage ko daga jerin manaja don aika aikinta ka bincike ta. A al'ada ana lissafa kowace tufa dabam. Yi amfani da **Kwaikwayi biyun…** ga tufafi biyu. Kayan zane na lissafin zahiri ba su shafi yadda ake ba da haske da launi a hoton ƙarshe ba.

## Farawa da ƙarfin jan ƙasa

Bayan **Ɗaure firam na hutu**, zaɓi **Kwaikwayo → Farawa** a tufar da ake aiki da ita. **Na yau da kullum** yana barin farawa ta yau da kullum ba tare da danniyar farko ba. Kana iya amfani da maki da aka kafa, manufofi masu sassauci ko ɗinki. Idan jiki yana tallafa wa tufa, gwada kwaikwayon CUDA guda biyu dabam da siffar farko, kayan zane, motsi da jan ƙasa iri ɗaya.

1. Kunna abin karo. Ga **Taɓawa kawai**, saki maki da aka kafa, cire duk manufofi masu sassauci sannan ka kashe ɗinki. Wannan shi ne tushen kwatantawa da taɓawa ba tare da danniyar farko ba.
2. Zaɓi **Ba tare da sagowa ba**. Yi amfani da **Duba tallafin farko…** don auna tazara da zaɓar maki masu yiwuwar taɓawa. Idan ka kunna karon zane da kansa, yi amfani da **Zaɓi fuskoki biyu mafi kusa a tufa ɗaya** don bincika yadudduka masu kusanci. Raba fuskoki biyu duk inda rarar nisa ta zama sifili ko ƙasa da haka. Sake yin kwaikwayo. Shirin yana lissafa danniyar cikin zane sau ɗaya kafin ya fara motsawa. Wuraren farko da nauyin zane ba sa canjawa. Maki da aka bari a sake suna iya zamewa, ɗagawa da faɗuwa idan tallafi ya tafi.
3. Haɗa kowace siga a **Ma'ajiya**. Duba **Duba ma'aunan kwaikwayo** ka yi amfani da **Zaɓi ɓangaren raga** a layin da yake nuna ƙololuwa. Bayan sauya abubuwan shigarwa, gudanar da **Duba bayanan shiga** ka sake yin lissafi don sabunta yanayin kayan zane.

Kowane sashe da ya rabu yana buƙatar abin da zai tallafe shi. A inda jiki ke tallafar zane, nisan farko dole ya fi jimillar radius na ɓangarorin biyu, amma dole bambancin ya yi ƙasa da 0.5 mm. Daidaitawar tana dogara ga ƙarfin turawa kai tsaye daga saman, ba ta dogara ga gogayya ba. A **Ba tare da sagowa ba** za ka iya kuma kafa maki da kanka. Don kwaikwayon haɗin gwiwa yi amfani da **Na yau da kullum**. Dubi [saitawa da gano matsala da iyakoki](../../Docs/SagFree.md).

A sabon kwaikwayon **Ba tare da sagowa ba**, ana haɗa ɓangarori masu ƙima sama da sifili na danniyar farko da suka dogara da murabba'in tsawon gefe a lissafin motsi ta hanyar implicit. Ana iya ci gaba da kunna tsoffin ma'ajiyar **Ba tare da sagowa ba v1**. Sake yin kwaikwayo don amfani da sabuwar hanyar.

## Sarrafa maki da aka kafa

A saman **Ƙuntatawa**, ɓangaren **Maki da aka kafa** yana nuna adadin maki da aka kafa a wannan zane. Danna **Zaɓi maki da aka kafa** don duba rukunin a Maya. Sauya zaɓinka ka danna **Sauya da zaɓi** don maye gurbin rukunin gaba ɗaya. **Saki maki** yana sake duk maki da aka kafa. Za ka iya soke gyare-gyaren biyu. Firam na hutu, nauyin bi da nodin ƙuntatawa za su kasance kamar da. Idan tsarin raga ya canja, saki tsohon rukunin maki, ɗaure sabon matsayin hutu sannan ka sake zaɓar maki. Sake yin kwaikwayo don ganin gyara a ma'ajiya.

A Python na Maya, yi amfani da `cmds.pyrBindRest(cloth=cloth, restOnly=True)` don ɗaure firam na hutu kawai, `cmds.pyrSetFixedVertices(cloth=cloth)` don maye gurbin rukunin da zaɓinka da `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` don share shi. Don ci gaba da aiki da tsoffin rubutun umarni, `pyrBindRest` na asali yana ɗaure matsayin hutawa kuma ya tsayar da zaɓaɓɓun maki a lokaci ɗaya. Zaɓinsa na `noFixed=True` har yanzu yana cire tsayar da duk maki yayin ɗaurewa.

## Sanya ƙuntatawa su canja da lokaci

Yi amfani da shafin **Ƙuntatawa** ko **Pyrrha > Create Constraint**. Zaɓi maki a kan zanen sannan ka zaɓi nau'i.

- **Pin · Kafa da laushi** yana farawa da ƙarfi 1 ya riƙe maki kusa da wurarensu na duniya a lokacin ƙirƙirarsa. Ana ba maki da aka kafa a **Ƙuntatawa** fifiko.
- **Attach · Manne** yana farawa da ƙarfi 1, **Grab · Riƙe** kuma da 0. A kowane hali, zaɓi Locator, nodin sauyi ko gaɓa da ba a yi wa instance ba sannan ka danna **Yi amfani da zaɓi**. Ana amfani da sauyin manufa a firam na ƙirƙira ko da ka zaɓe ta a wani lokaci. Kowane maki yana riƙe tazararsa da alkiblarsa. Idan an nuna ingantaccen sakamako na baya, matsayin da ake gani ne yake samar da wuraren ɗaurewa. Ga Grab, **Ninkin taurin riƙo** yana ninka taurin wannan jan kaɗai daga 1 zuwa 4. Ƙara shi na iya sa zane ya fi miƙewa da komawa da ƙarfi. A **Ja ka saki…**, zaɓi [yadda ake sakewa](../../Docs/PhysicalJobs.md#grab-stiffness-and-release). A lanƙwan rage ƙarfi na daraja ta biyu da ta uku, ƙarfi yana raguwa da wuri. A **Raguwa mai daidaito (lanƙwan S)**, ƙarfi yana canjawa a hankali a farkon lokaci da ƙarshensa, ya fi sauri a tsakiya. Duba yadda zane ya koma bayan an sake shi. Maɓallan da ke gaba na iya sake ja. Don sakin ƙarshe zaɓi **Bar ƙarfi a sifili bayan sakewa har F…**. Canjin zai kai har ƙarshen kwaikwayon. Duba zangon kafin ka sake ba da damar maye gurbi. Janye gyara yana dawo da tsoffin maɓallai. Sake lissafi don ganin sabon motsi.
- **Goal** yana bin wata ragar alwatika mai motsi ta lambobin shaidar maki da suka dace. Zaɓi maki na zane, ƙirƙiri Goal, zaɓi ragarsa sannan ka danna **Yi amfani da zaɓi**. Lambar kowane maki da tsarin jerin alwatika dole su yi daidai. Ana amfani da wuraren duniya na manufa kai tsaye a kowane ƙaramin mataki ba tare da ƙarin tazarar ɗaurewa ba. Yi amfani da Goal guda ga kowace siffa tare da nata nauyin da aka shafa da maɓallan ƙarfi. Idan manufofin sassauci sun haɗu ana tara tasirinsu. Layukan kore suna nuna maki na manufa.
- **Surface · Haɗa** yana bin wata ragar alwatika mai motsi ko da tsarin haɗuwarsu ya bambanta. Ƙirƙire shi a zaɓaɓɓun maki na zane, sai ka zaɓi ragar ta **Yi amfani da zaɓi**. Ana riƙe tazarar asali. Idan ya cancanta gyara **Matsawa bisa layin da ya miƙe daga saman** a mm. Idan **Radius na zamewa** shi ne 0, manufar ita ce makin da aka ɗaure. Idan ƙima ta fi sifili, maki na iya zamewa a kan saman a yankin da aka ayyana a mm. Zobban kore suna nuna inda ƙarfin mayarwa mai sassauci zai fara aiki. Yi amfani da ƙaramin radius a saman mai lanƙwasa ka ƙara abin karo dabam don taɓawa. [Haɗuwa da saman abu da zamewa](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Tallafi daga gefe ɗaya** yana farawa da ƙarfi 0. Zaɓi mai sarrafawa mai tauri da +Y ɗinsa ke nuna ɓangaren da zane zai iya tashi daga saman. Tsayin kowane makin da aka ɗaure yana bin motsi da juyawar mai sarrafawa. Zanen na iya zamewa a gefe ko ya tashi daga saman. Yi amfani da **Ja ka saki…** don ƙara ƙarfi a hankali har zuwa matsayin da ake so ka riƙe shi har firam na ƙarshe. Duba iyakar siffar tufar ka ƙara ragar karo dabam don taɓawa. [Tallafa wa bakin tufa mai motsi](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Bi shigarwa** yana tafiyar da zaɓaɓɓen yanki bisa motsin ragar shigarwa. Cika yankin ko dukan tufar da nauyi ka saita ƙarfi.

Yi amfani da **Dakatar da ƙarfi** a Pin, Attach, Grab, Goal, Surface ko Hold don rikodin kowane mataki da ƙarfi sifili. Lanƙwan motsi, nauyi, motsin manufa da taɓawa suna nan. Filin da ya dusashe yana nuna ƙimar da aka adana. Cire alamar don dawo da ita. Sake duba bayanan shiga ka gudanar da sabon kwaikwayo ga kowace kwatantawa. Ana ajiye saitin a matsayin `pyrConstraint.muteStrength`. Za ka iya soke shi da Undo kuma yana shafar dukan rikodi. Don sakewa a firam ɗaya yi amfani da lanƙwan ƙarfi.

Yi amfani da **K** don sa maɓallin ƙarfi. Idan ƙarfi ya riga yana canjawa da lokaci, gyara ƙimarsa a manaja yana sa maɓalli a firam na yanzu. Yi amfani da Graph Editor na Maya don daidaita layin. Ƙarfi sifili yana sakin manufa yana barin gudun da aka lissafa. Nauyi na dindindin da ƙarfin kowane samfur suna cikin [0, 1]. Ana ninka su da juna don daidaita kuzarin ƙuntata matsayi mai sassauci. Idan manufofi da yawa suna shafar maki ɗaya, ana tara tasirinsu. Duba kuskuren bin kowace manufa a `drives.csv`. Mai lissafi yana ɗaukar samfur a kowane ƙaramin mataki. Idan ka canja jerin alwatika, sake ɗaurewa ka saita nauyi daga farko. Yin amfani da burushi ko gyara lanƙwan ƙarfi ba ya fara kwaikwayo.

### Ɗinka sassan zane ka saki ɗinkin

Buɗe **Ƙuntatawa → Stitch · Ɗinki** ko **Pyrrha > Create Constraint > Stitch…**. Zaɓi jerin gefuna masu haɗuwa marar rufewa ka danna **Ajiye gefe A**. Zaɓi jeri na biyu ka danna **Ɗinka da B**. Don ɗinki guda yi amfani da maki ɗaya a kowane gefe. A al'ada dole adadin maki ya yi daidai. Idan ya bambanta, kunna **Daidaita bisa tsawon baka** kafin ƙirƙirar ɗinki. Kada gefuna biyu su yi tarayya a maki guda. Duba layukan shuɗi a **Binciken kuskure** ka yi amfani da **Juya gefe B** idan suna ƙetare juna.

Zare yana jan kaya ne kawai. Ana auna **Tsawo ba tare da ja ba** a mm kuma ana la'akari da kaurin zane idan an kunna taɓawar zane da kansa. Ana fara ƙirga **Jinkiri** daga farkon kwaikwayo. **Matsa ɗinki** yana daidaita matsewa, **Zik** kuma yana baza ta a tsawon ɗinki. Idan ƙimar **Zik** ta gaza sifili, tsarin zai juya. Sanya **Riƙe** sama da sifili don buɗe ɗinki bayan adadin firam ɗin da ka sa tun bayan rufewa. Sifili yana barin ɗinki a rufe. Tsarin haɗuwar ragar asali yana nan. Sake lissafi bayan gyara. Don ɗinka tufafi biyu tare, yi amfani da **Kwaikwayi biyun…**. Daidaita saitunan lanƙwasawa mai ɗorewa, kunna karon kowace tufa da kanta, ka fara da **Na yau da kullum**. Dubi [saitunan ɗinki da umarninsa](../../Docs/PhysicalJobs.md#stitching).

### Nuna ƙuntatawa yayin sake kunnawa

A **Binciken kuskure**, kunna **Nuna ƙuntatawa a tagar kallo** ga tufar da ake aiki da ita. Yi amfani da tagar Viewport 2.0 ta al'ada. Za ka iya canja shafi, canja zaɓi ko kunna motsi ba tare da buɗe kayan aikin shafawa ba.

- Ja yana nuna maki da aka kafa. Suna da fifiko a kan ƙuntatawa masu sassauci.
- Rawaya yana nuna makin Pin na yanzu. Idan ya motsa daga wurin ɗaurewa na duniya, alamar giciye mai ruwan lemu tana nuna tsohon wuri, layin rawaya mai tsattsagawa yana haɗa shi da makin.
- Ga Hold, layukan kore suna nuna ƙarancin tsayi a alkiblar +Y ta mai sarrafawa.
- Kore yana nuna Grab da Attach. Layukan kore marasa yankewa suna haɗa maki da ake gani da manufofinsu na yanzu har da tazarar ɗauri. Layi mai yankewa yana fita daga cibiyar manufofi da aka lissafa bisa nauyi zuwa asalin mai sarrafawa. Idan ƙare-ƙaren biyu suna wuri guda ba a nuna layi.
- Idan nauyin maki ya fi sifili, alama tana bayyana. Haskenta yana bin sakamakon ninka nauyin da ƙarfin yanzu. Alama marar haske da ke da rami a tsakiya tana nuna ƙarfi sifili. A wuri mai cunkoso ana amfani da ƙananan ɗigo da alamomin lu'u-lu'u marasa ciki. Yi amfani da **Shafa nauyi** don duba tasha ɗaya ko taswirar bin shigarwa.

Bayanin da ke saman hoto yana karanta saitunan yanzu na ragar kwaikwayon da ake nunawa. Bayan gyara ƙuntatawa, sake yin kwaikwayo ka haɗa sabuwar ma'ajiya don sabunta motsi. Ana tsallake tagogin da suke amfani da wani render override. Yana rufewa tare da manaja kuma yana komawa yadda yake da farko idan ka buɗe ko ka ƙirƙiri fage.

### Duba ɗauri ko sabunta shi

Zaɓi Pin, Attach, Grab ko Hold a **Ƙuntatawa**. Yi amfani da **Je firam ɗin ɗauri** don zuwa firam ɗin ɗaurewa na asali. Zaɓi motsin shigarwa ko ka haɗa sakamakon da ya dace, sannan ka danna **Duba ɗauri**. Duba tushe, firam ɗin samfur da ƙananan matakai. Idan lokacin ya yi daidai da lokacin da aka ɗauki samfuri, za ka ga matsayin zanen a lokacin. Tsakanin samfura biyu, a al'ada ana nuna matsayin ƙaramin mataki na baya, ko kuma firam ɗin da ya gabata idan ma'ajiya ce ta yau da kullum. Idan gaurayawa tana kunne, duba lokutan asali guda biyu da gwargwadon haɗinsu kafin amfani da matsayin da ake gani. Sakamakon wani lissafi na baya na iya amfani idan wannan takamaiman matsayin kake nema.

Jadawalin yana nuna tazara a mm daga wuraren duniya da aka adana zuwa zanen da ake gani, ciki har da makin da ya fi canjawa. RMS yana amfani da nauyin da aka shafa sai a layin dukan zanen. Layuka biyu na ƙarshe suna kwatanta matsayin da ake gani da manufofin yanzu da waɗanda ake shawarta kafin saka ƙarfi. Sauya abin sarrafawa a lokacin ɗaurewa na iya barin bambanci ko da an sabunta maki. Sake zaɓar manufa idan kana so ka maye gurbin matriks ɗin kishiyarsa ma.

**Tabbatar da sabunta maki** yana maye gurbin duk wuraren maki na wannan ƙuntatawa, har da maki masu nauyin sifili da za ka iya shafawa daga baya. Lokacin ɗauri na farko, manufa, nauyi, maɓallan ƙarfi da ma'ajiyar da aka haɗa duk suna nan. Undo da Redo a Maya suna dawo da rukunin wuraren biyu. Wannan gyara zai iya sauya ninke-ninke da yadda ake taɓawa. Lissafa wata siga dabam don kwatanta motsi.

A rubutun umarni, karanta JSON da `cmds.pyrRebindConstraint(constraint=node)` ya bayar. Bayan ka duba ma'auni, ba da `token` ɗinsa a matsayin ƙimar `confirm` ga umarni ɗaya a firam ɗin nan. Zai sake duba bayanai kafin gyara. Idan samfoti ya tsufa sai an sake duba shi.

## Duba sakamako ko dalilin gazawa

Zaɓin inganci yana canja adadin ƙananan matakai a kowane firam kawai. Ana riƙe ƙimomin da ka saita. Za ka iya gyara wannan siffar a Attribute Editor ma. Idan kwaikwayo ya gaza, manaja yana bayyana nau'in matsalar da aka sani. Idan shaidar asalin abubuwan fage tana nan, za ka iya zuwa lokacin da abin da rahoto ya nuna. Sakamakon da aka haɗa a baya yana nan.

Zaɓi sigar kwaikwayon zahiri a **Ma'ajiya** ka danna **Duba ma'aunan kwaikwayo** don karanta jadawalin taɓawa da na sarrafa motsi idan suna nan. Ana nuna kurakuran bi mafi girma, mafi ƙarancin rarar nisa bayan cire radius na taɓawa, faɗin yankin da abin ya shafa da lokutan sakewa. Kwatanta faɗin hutu bisa nauyi da RMS bisa faɗin fili a raguna masu adadin maki dabam-dabam. Zaɓi kuskure mafi girma ko nauyin da aka shafa a wurinsa, ka yi amfani da **Zaɓi ɓangaren raga** don gano makin. Tsoffin jadawali na iya rasa [ginshiƙan faɗin fili da nauyi](../../Docs/PhysicalJobs.md#drive-coverage). Ga Hold, [nisan zamewa a saman da nisan ɗagawa daga saman](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) suna nuna motsin da aka yarda da shi dangane da manufa mai motsi. Za ka iya gano kowane matsayi mafi girma da ya fi sifili dabam. Wataƙila waɗannan ma'aunai ba sa cikin tsoffin jadawali. Yi amfani da **Auna zangon da aka zaɓa** don ware lokacin riƙewa ko sakewa. Idan tasha ta yi aiki da ɗan ƙarfi da cikakken ƙarfi, ana nuna mafi girman kuskuren lokacin cikakken ƙarfi dabam. Ga sigar haɗaka, buɗe **Tazara tsakanin tufafi… → Tashoshi bisa tufa…** don samun makin asali na kowace tufa. Waɗannan samfura ne na lokuta dabam a lissafi. Zuwa lokacin da ke tsakanin firam ba ya ƙirƙirar sabon firam a ma'ajiya. Ɗauki fayilolin CSV a matsayin bayanan bincike da suke dabam da tantance ma'ajiyar wurare. A sabbin ayyukan kwaikwayo masu abubuwan karo akwai [rikodin taɓawa](../../Docs/ContactRecording.md) mai manufofi da wuraren da aka gani a cikakkun firam.

A **Ma'ajiya**, yi amfani da **Duba abin karo** don duba sigar **da aka haɗa** a Viewport 2.0. Sunan sigar da ke maballi yana nuna rikodin. Zaɓi abin karo da cikakken firam. Launin magenta yana nuna motsin da aka ɗauka yayin aikin. Launin cyan yana nuna saman da aka lissafa. Layukan rawaya suna nuna bambancin manufa da wurin da aka lissafa. Za ka iya ƙara tsawon layukan don gani. Saman biyu da mafi girman ƙimar da aka bayar a mm suna riƙe ainihin ma'auninsu. A yanayin nuna biyu, ana raba kowane gefe tsakanin saman biyu. Yi amfani da **Mafi girma kawai** don ware vekta mafi girma. Danna **Q** don fita. Rashin bayanan taɓawa ko lalacewarsu ba ya ɓata sakamakon zane.

## Shafa taswirar nauyi

Yi amfani da **Pyrrha > Paint Weights** don zaɓar **Bi shigarwa** ko wata ƙuntatawa ta tufar da ake aiki da ita. A kowane zaɓi akwai sunan nodi da manufar da aka haɗa idan akwai. Za ka iya kuma amfani da **Shafa nauyi** a shafin **Ƙuntatawa**. Kayan aikin yana nuna nauyi na ɗan lokaci da inuwar toka a kan ragar sakamakon kwaikwayo a Viewport 2.0. Ba ya sauya rukunin launuka na raga, kayan zane ko tarihin ƙirƙira.

- Zoben waje yana nuna radius a cm. Tasirin burushi cikakke ne a cikin zoben ciki. Tasirin yana raguwa yana bin gefunan raga daga alwatikan da aka taɓa. Yi amfani da **Maki da aka zaɓa kawai** don takaita gyara ga maki da aka zaɓa a tufar kafin buɗe kayan aikin.
- Zaɓi maye gurbi, ƙara ƙima sama ko ƙasa da sifili, ko santsantawa. A kowane shafe ana amfani da mafi girman tasirin da ya kai kowane maki. Jan burushi a hankali ba ya maimaita shafawa a wuri ɗaya.
- Ja don ganin samfoti sannan ka saki don adana shafar burushi guda ɗaya da za ka iya sokewa. **Esc** yana soke shafar da ba a gama ba. **Q** yana rufe kayan aikin ya dawo da zaɓin farko. Sauya tasha a manaja. Bayan gyara sake duba ma'ajiyar da ke akwai. Fara ɗaukar bayanai yana kuma rufe kayan aikin.
- A kan ragar sakamakon kwaikwayo kawai ake iya zaɓi. Ware abin da ake so don sauran siffofin fage kada su tare shi.

## Haɗa ragar nuni da Wrap

Zaɓi ragar polygons mai zaman kanta ka ɗaure ta da zane ta `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Ana amfani da jerin maki, UVs, rukunin kayan zane da motsin ragar manufa a sakamako. Ana ƙayyade wurin da kowane maki ya dace da shi a farkon kwaikwayo. Koyaushe ka duba tazara a ragar ƙarshe. Dubi [Ɗaure ragar nuni mai zaman kanta a Maya](../../Docs/MayaWrap.md) don umarni, iyakoki da hanyoyin tabbatarwa.

## Fitar da jerin sauyin siffa

Yi amfani da **Pyrrha > Export Deformation…** ko shafin **Sakamako** a Physics Manager. Fitar da siffar zane ko ta nuni da aka haɗa tare da lambobin fuskoki da UV marasa canjawa, rabon alwatika a kowane samfur, sauye-sauyen matsayi da shigarwar ɗaurewa idan ana so. Dubi [jagorar jerin bayanai](../../Docs/Sequence.md) don umarnin Maya, ƙa'idojin bincike, tsarin bayanan binary da mai karantawa na Python mai zaman kansa. [jagorar Alembic](../../Docs/Alembic.md) ya ƙunshi yadda ake sauyawa da karantawa dabam da mai fassara Python da ya zo da Maya 2022 ko 2025. Yi amfani da `Tools/Preview-Alembic.ps1 -MayaVersion 2022` ko `Tools/Preview-Alembic.ps1 -MayaVersion 2025` don duba ingantaccen sakamako guda ko kwatanta guda biyu gefe da gefe ba tare da loda ɓangaren Pyrrha na Maya ba.

## Gwajin ɗaga bakin tufa

Bayan ka girka shirin sarrafawa na asali, saita `MAYA_MODULE_PATH` zuwa kundin da aka shirya da `PYRRHA_TEST_PROJECT` zuwa aikin wucin gadi. Gudanar da `Tests/Maya/hem_demo.py` ta mayapy na Maya 2022 ko 2025. Yana ƙirƙirar riga mai haɗin ƙasusuwa, gangar jiki da siffar wakilin tafin hannu mai motsi ta hanyar lamba. A al'ada kowane gwaji yana ƙirƙirar fage huɗu na binary a ƙarƙashin `scenes/HemLift_<id>` da kundin da ya dace a `data` mai jerin ayyuka da ma'aunai. Gwajin yau da kullum yana amfani da 30 fps, ƙananan matakai shida a kowane firam da rabon ƙarfin tafiyar da jiki na 4000. Waɗannan saitunan na wannan fage ne.

A firam 87, kwatanta fagen ɗagawa da fagen jinkirta sakewa. A siga ta uku, yankin da burushi ya rufe ne kawai aka canja. Rubutun umarni yana duba manufofin bai ɗaya a dukkan ƙananan matakai, motsin bayan sakewa, bin taɓawa, lambobin tabbatar da firam da sake kunnawa bayan sake buɗe fage. Gudanar da `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` ko `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` don hotunan tagar kallo da suka dace. Yi amfani da umarnin nan tare da `-Suite ContactView` a misalin fage huɗu don gwajin nuni, ware matsala da tsaftacewa bayan aiki.

Don samun raga mai maki da yawa, ƙara `--segments 4 --pair` a umarnin mayapy. Yana raba kowane gefe na siffar hutawa zuwa kashi huɗu. Da saitunan farko ana samun maki 12462. Ana gwada sigar da aka bari a sake da sigar ɗagawa. Yi amfani da `--method mas` don zaɓar MAS ga duk sigogin sabon misali. Makin tufar asali suna riƙe lambobinsu. Sanin asalin alwatika, ƙiyasin nauyin skinning da na wuyan riga tsakanin maki da lambobi masu zaman kansu na UVs suna ba da damar kwatanta shigarwa. Ana auna tasirin burushi a kan kowane sabon saman bayan zane ya lafa. Bincika faɗin wurin da abin ya shafa kafin kwatanta motsi. Idan akwai nvidia-smi, rahoton lokaci yana ƙunshe da samfuran amfani da ƙwaƙwalwa **a dukkan na'urar**.

Gudanar da `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` a wata manhajar Python dabam da aka girka tare da [NumPy](https://numpy.org/). Binciken zaɓi yana kwatanta kwaikwayon da aka gudanar dabam kuma yana auna motsi a cikin alwatika na raga mai ƙarancin maki ta amfani da sakamakon raga mai yawan maki kawai. Wannan aikin ba ya rarraba NumPy kuma ba ya loda shi a Maya.

## Ƙarin gwaje-gwaje

- Gwaje-gwajen ƙa'idojin hulɗar shirin sarrafawa suna amfani da mai fassara Python 3.7+ dabam da ɗakin karatunsa na yau da kullum. Ba a buƙatarsa wajen ginawa da `-DBUILD_TESTING=OFF`.
- Shirin zaɓi `ClearanceProbe <job directory> <new.csv> [stride]` yana auna nisan taɓawa a cikakkun firam da aka adana idan akwai bayanan saman biyu. Ana duba lambobin alwatika bibbiyu da aka dawo da su, kowane rukuni dabam.
- Gwaje-gwajen Maya suna ƙirƙirar ƙananan ayyukan wucin gadi. CTest yana gwada alaƙar nodi a fage, ɗaukar samfurori, kula da gazawa, gudanar da aiki ba tare da jira ba da karanta kowane firam kai tsaye.
- Don gwajin GUI na zaɓi, fara sabon tsarin PowerShell ka gudanar da `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` ko `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Yana buɗewa da rufe zaman Maya nasa. Maimaita da `-Scale 1.5` don duba nuni da aka ƙara girma. Yi amfani da `-Suite Languages` don gwada duk harsunan taga, ƙunƙuntattun tsare-tsare da zaɓuɓɓukan da aka adana. Yi amfani da `-Physics -Suite Environment` don gwada jan ƙasa, saitunan taɓawa da kwatantawa da saitunan da aka rubuta. Ƙara `-Physics` a cikakken gwaji don haɗa CUDA da sake kunna taɓawa. Ƙara `-Suite Paint` don gwada shigarwa ta ainihi a Viewport 2.0, bayanin bisa hoto da manyan raguna. Bayanan gwaji da hotuna suna nan a aikin gwaji.
- Gudanar da `Tests/Maya/benchmark.py` ta mayapy na Maya 2022 ko 2025 tare da ɓangaren da aka shirya a `MAYA_MODULE_PATH`. Za ka iya ba da sunan sabon fayil na JSON don rahoto a matsayin ƙarin bayani. Ana auna lokacin gwajin maki 100000 har da I/O na manhajar da ke ɗaukar shirin.

## Tsarin fayilolin lambar manhaja

- `Source/CPP/PyrrhaCore` yana ƙunshe da lambar C++ da sigogin biyu suke amfani da ita wadda ba ta dogara da wata manhaja mai ɗaukar ta ba.
- `Source/CPP/PyrrhaWorker` shiri ne mai zaman kansa da ake ginawa ba tare da Maya ba.
- `Source/CPP/PyrrhaBake` yana kula da bincike ta CPU, fitar da PNG mai launi na layi da tabbatar da fayiloli a rukuni.
- `Source/CPP/PyrrhaUipc` mahaɗi ne na zaɓi na C++20 don kwaikwayon CUDA na asali.
- `Source/CPP/PyrrhaMaya` mahaɗin Maya SDK ne da ake ginawa ba tare da ɗakunan karatu na shirin lissafi ba.
- `Source/Python/pyrrha_physics` da `Source/MEL` suna ƙunshe da rubutun umarni da samfuran Maya.
- `Packaging`, `cmake` da `Tests` na haɗa ɓangaren manhaja, ƙa'idojin ginawa da bincike ne.

## Lambar manhaja daga wasu masu haɓakawa

An haɗa [JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) a matsayin fayil ɗin kai guda. Ana girka [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) nasa a kundin lasisin ɓangaren manhajar.

An ƙayyade sigar [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) a matsayin ƙaramin ɓangaren Git ga shirin CUDA na zaɓi. Yi amfani da umarnin nan don samun wannan sigar lamba.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Ba a haɗa libuipc da ɓangaren da aka shirya ba. [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE) da [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) na asali da sharuɗɗan kowane fayil suna nan a kan lambar. Wannan ya haɗa da MPL-2.0 ga shirin lissafin ƙimar eigen da aka samo daga Eigen. Ana buƙatar Maya SDK dabam.
