# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Kiswahili | [Lugha zote](README.md)

PyrrhaPhysics ni mfumo huria wa uigaji wa fizikia unaotumia GPU kuharakisha ukokotoaji wa mwendo wa vitambaa kwa usahihi wa hali ya juu katika utayarishaji wa filamu nje ya muda halisi.

Uchunguzi wa Maya 2022 na 2025 huchukua sampuli za uhuishaji, huendesha mchakato unaojitegemea, hukagua matokeo na kucheza akiba kwa kutumia njia zinazohusiana na folda ya mradi. Ili kuthibitisha matokeo, huongeza uhamisho unaojulikana kwenye nafasi za vipeo. Miundo yote miwili ya kawaida hufanya kazi bila CUDA au maktaba ya fizikia.

## Kusakinisha kutoka ZIP kwenye Windows

Sakinisha ZIP ya pamoja mara moja tu kwa Maya 2022 na 2025. Funga Maya na uhamishe nakala za zamani za PyrrhaPhysics nje ya folda ambamo Maya hutafuta moduli. Toa `PyrrhaPhysics.mod` na folda ya `PyrrhaPhysics` kutoka ZIP moja moja kwa moja hadi `Documents\maya\modules`. Fungua Maya na upakie `PyrrhaMaya` katika kidhibiti cha programu-jalizi. Tumia Python 3 katika Maya 2022.

## Kagua na uboreshe sehemu ya filamu

- Katika **Uigaji**, kagua kama kila kizuizi kinajigusa na upime mapengo ya mwanzo. [Iga mavazi mawili pamoja](../../Docs/Layers.md) kwa nyenzo tofauti na msuguano tofauti kati ya kila vazi na kizuizi. Tumia **Mkato wa ingilio na uchanganuzi wa Goal…** kukagua kuingiza na kutoa kidole na nafasi inayobaki kila upande wa ncha yake. Msuguano ukiwa sifuri, mgusano katika mwelekeo wa normal bado unatumika.
- Katika **Vifungo**, tumia **Vuta na uachie…** kukagua umbali unaofikiwa na mshiko, uzito, eneo tulivu kwa uzito na fremu muhimu za nguvu. Tumia **Achilia utepe kwa sehemu…** kugawa utepe kwa urefu wake ukiwa tulivu. Chini ya **Vuta na uachie…**, [Nafasi halisi ya mshiko…](../../Docs/ShotReview.md#grip-clearance) hulinganisha vipeo vilivyopakwa uzito na kizuizi kilichorekodiwa. Kabla ya kubadili uzito, hakiki sehemu ndogo zaidi ya kushika kwa kuzingatia umbali na upande wa uso. Katika Goal mpya, **Nakili mkao wa uigaji…** hunakili umbo la matokeo ya fizikia yaliyounganishwa ili ulihariri na kulitumia kama lengo la uigaji mpya. Katika **Uigaji**, **Kiolezo cha utepe mrefu** huwasha kikomo kikali cha hitilafu, MAS na utabiri wa kasi kwa kundi zima la vitatuzi. Hifadhi toleo la awali na ulinganishe mtaro wa ncha iliyo huru baada ya kuachilia.
- Katika **Wrap · Ufungaji**, [kagua wavu wa mwisho](../../Docs/ShotReview.md) au vipeo au nyuso ulizochagua. **Chunguza madoadoa ya mwonekano…** huonyesha umbali wa kukata picha kwa kamera ya sasa. Unda onyesho huru la marekebisho ya mkao au linganisha UVs, nyenzo na vipeo vilivyofungwa. Kabla ya kuhamisha mkao uliorekebishwa, kagua wavu wote katika kipindi husika. Kwenye **Matokeo**, tumia **Soma tena vipeo vya mfululizo wa mwisho…** kusoma tena sampuli zilizohamishwa.
- Kwenye **Akiba**, [tafuta ingizo la kwanza lililobadilika na uone muda uliotumika kwa kila hatua ya kazi](../../Docs/Timing.md). **Nenda kwenye hatua ndogo yenye marudio mengi zaidi** hukupeleka kwenye hatua ndogo yenye marudio mengi zaidi ya Newton. Uigaji wa kawaida unaoanza katika hali tulivu huruhusu marudio 100 kwa kila hatua ndogo. Kwenye **Uigaji**, chagua **Hadi marudio 320** kuongeza kikomo bila kubadili kiwango kinachokubalika cha hitilafu. **Kikomo kikali cha hitilafu** tayari huruhusu 320. Ukibadili uigaji, endesha hesabu yote tena. Ukibadili mwonekano pekee, kagua mwonekano upya na usasishe matokeo yanayoutegemea.
- Tumia [zana za ukaguzi](../../Docs/Inspections.md) kabla ya kuhariri. **Uchunguzi wa mshiko…** huonyesha hitilafu ya kila nukta katika toleo lililounganishwa. **Hakiki uboreshaji wa eneo…** hulinganisha maeneo ya nukta mpya. Tumia **Hakiki jozi…** kabla ya kushona na **Ona jozi…** kwa mshono uliohifadhiwa. **Mpangilio wa tabaka hapa…** hukagua eneo kwa mwelekeo wa nje uliochagua. Hakikisho huhifadhi wavu na mishono. Ukaguzi wa mwanzo bado huamua kama kazi inaweza kutumwa.

## Unda programu kwenye Windows x64

Tumia CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) au toleo jipya zaidi pamoja na zana za Visual Studio za C++ za kompyuta za mezani. Endesha amri hizi katika PowerShell ukiwa kwenye mzizi wa hazina ya msimbo.

### 1. Mchakato unaojitegemea (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Moduli ya Maya

Tumia Maya 2022 au 2025 pamoja na faili za vichwa vya SDK na maktaba zake za kuingiza. Ikiwa Maya imesakinishwa sehemu tofauti na ile ya kawaida, weka `MAYA_LOCATION_2022` au `MAYA_LOCATION_2025` katika ganda la amri la sasa.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Unda programu ya uchakataji mara moja. Endesha kundi la amri linalolingana na kila toleo la Maya unalotumia. Sakinisha kila faili ya `.mll` kwenye saraka ya moduli yake.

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

Baada ya kuhariri hati za Python, endesha `./Tools/Install-MayaScripts.ps1` ili kusasisha moduli zote mbili. Ongeza `-MayaVersion 2025` ili kusasisha Maya 2025 pekee.

Jaribio la awali la Maya hutumia `mayapy` kupakia, kuondoa na kupakia tena programu-jalizi iliyoandaliwa. Hulinganisha toleo lake na lile la mchakataji aliyesakinishwa. Ili ujaribu mradi wa Maya uliopo, toa `-DPYRRHA_TEST_PROJECT="<project root>"` unaposanidi `maya2022` au `maya2025`. Folda hiyo lazima iwe na `workspace.mel`.

Ili kujaribu moduli, ongeza `build/stage/2022` au `build/stage/2025` kwenye `MAYA_MODULE_PATH` kwa kipindi hiki kabla ya kuanzisha Maya. Endesha amri hizi kwenye Python Script Editor ya Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Baada ya kupakia `PyrrhaMaya` katika kipindi cha Maya, zana nyingine zinaweza kufungua Physics Manager au kuileta mbele kwa kutumia `maya.cmds.pyrrha_physics_tools()` katika Python au `pyrrha_physics_tools;` katika MEL. Amri hii haihitaji hoja zozote.

Pia unaweza kutumia `./Tools/Open-Maya2022.ps1 -Project "<project root>"` au `./Tools/Open-Maya2025.ps1 -Project "<project root>"`. Hufungua kipindi tofauti cha Maya pamoja na moduli iliyoandaliwa na kidhibiti. Ongeza `-Scene "scenes/example.mb"` ikiwa unafungua mandhari unayoamini ndani ya mradi huo. Tumia `-Textured -Camera PortraitCam` kurudisha mwonekano uliohifadhiwa ikiwa mandhari ina nodi ya mabadiliko ya kamera hiyo. Chagua [msimbo wa lugha ya paneli](../../Docs/Localization.md), kwa mfano `-Language zh-TW`, kuweka lugha ya kipindi hiki. Tumia `-Frame 60` kukagua fremu yenye namba kamili ndani ya muda wa uchezaji. Ikiwa mandhari ina taa, ongeza `-SceneLights` kuzitumia kwenye dirisha la mwonekano. Kwa kitambaa cheusi, jaribu `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` katika mipangilio ya kawaida ya rangi ya Maya 2022. Chaguo hizi huathiri dirisha la mwonekano pekee. Tumia `-Check` kuthibitisha upakiaji katika mchakato tofauti wa majaribio kisha utoke.

Unapopakia programu-jalizi, kitufe cha **Pyrrha** huongezwa kwenye rafu ya **Custom** ya Maya. Bofya nembo nyekundu ili kufungua au kuleta mbele kidirisha kilekile kinachofunguliwa na **Pyrrha > Physics Manager**. Rafu uliyokuwa ukitumia itabaki imechaguliwa. Ikiwa umeondoa rafu ya Custom, tumia menyu.

#### Lugha ya paneli

Fungua **Pyrrha > Physics Manager**. Orodha ya lugha iliyo juu ina [chaguo 24](../../Docs/Localization.md), zikiwemo Kichina kilichorahisishwa na Kichina cha jadi. Unapofungua kidirisha kwa mara ya kwanza, kinatumia lugha ya kiolesura cha Maya. Ikiwa lugha hiyo haipatikani, kinatumia Kiingereza. Maya hukumbuka chaguo lako. Nafasi ikiwa finyu, utaona majina mafupi ya vichupo au orodha ya kuchagua ukurasa. Weka kishale juu ya kichupo ili kuona jina kamili.

Mpangilio huu unahusu kurasa nane za kidhibiti. Lugha hubadilika mara moja katika madirisha ya kurekebisha fremu moja, kuhakiki klipu, ramani za klipu na tabaka za mikunjo. Ulichoteua na matokeo yanayosubiri uthibitisho hubaki kama yalivyo. Menyu za Maya, Attribute Editor, zana tofauti na ujumbe wa moja kwa moja wa mchakato wa ukokotoaji zinaweza kutumia lugha nyingine. Majina ya mandhari, amri, njia za faili za akiba na alama za vipimo hazibadiliki.

### 3. Mchakato asilia wa hiari

Tazama [Toleo la CUDA kwa wasanidi](../../Docs/CudaDevelopment.md) kwa maelezo ya kitatuzi huru cha C++20, majaribio ya CUDA na namna ya kuandaa moduli kwa matumizi ya wasanidi pekee.

Kwa kutumia CPU pekee, [zana ya kukagua mwendo](../../Docs/Motion.md) hupima jinsi kitambaa kinavyotulia na mwendo wa mwisho kwenye akiba zilizochapishwa. Inaweza pia kupima vipeo ulivyochagua kwenye matokeo.

### 4. Ramani za uso kwa mikao

Unganisha matokeo ya uigaji wa fizikia, kisha uchague **Pyrrha > Bake Pose Maps…**. Unapounda mchakataji huru, [PyrrhaBakeWorker](../../Docs/PoseBaking.md) husakinishwa. Hukagua mikao ya uigaji uliyochagua na kutengeneza ramani za normal katika mfumo wa tanjenti, maski za hatari na vipimo vya mkengeuko wa uso kwa wavu sahili unaolingana.

Ili kurekebisha wavu unaopokea umbo moja kwa moja katika fremu moja, tumia **Rekebisha fremu moja…** baada ya ukaguzi. Katika [utaratibu wa kurekebisha mkao mmoja](../../Docs/PoseFit.md) unakagua malengo yaliyorekodiwa, nafasi kati ya sehemu za wavu wenyewe na hitilafu ya urekebishaji. Pitia hitilafu kubwa zaidi na uthibitishe usakinishaji wa blend shape ya Maya unaoweza kutenguliwa. Pia, [mchakataji wa kurekebisha mikao mfululizo](../../Docs/FitClip.md) unaweza kuchapisha na kucheza tena mfululizo wa fremu zilizorekebishwa kila moja kivyake. Chaguo la kukagua mwendo huhifadhi maumbo ya fremu kamili na hukagua mapengo kati ya sampuli za mikao dhidi ya malengo yaliyorekodiwa na nyuso za kitambaa zisizopakana. Tumia **Rekebisha na uhakiki klipu…** kisha [rekebisha mikao ya kipindi cha fremu, fungua klipu tena na uikague katika Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) bila kubadili uhuishaji wa wavu unaopokea umbo. Chagua **Ramani za klipu…** kisha [tengeneza ramani za mfululizo uliorekebishwa na uhakiki matokeo](../../Docs/ClipMaps.md#maya-window). Nyenzo huunganishwa na onyesho huru la awali. Unaweza kutengua badiliko kwa hatua moja.

Kwa ramani mbili au zaidi za RGB16 zilizokamilika, tumia **Pyrrha > Normal Atlas…**. [Chagua mkao wa kawaida](../../Docs/NormalAtlas.md#maya-window), pitia tabaka na uhamishe mfululizo uliohakikiwa wa ramani zilizochanganywa za normal na za hatari. Unaweza kuunda atlasi katika mandhari tupu ya mradi asili. Maya hupa faili za ramani zinazohamishwa namba kuanzia 0001. Orodha ya faili huoanisha kila fremu ya mandhari na namba ya faili yake. Angalia [kupanga muda wa nodi ya faili](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Endesha uchunguzi

Pakia moduli ya ndani kama ilivyoelezwa hapo juu. Katika mradi wenye mhimili Y unaoelekea juu, chagua wavu mmoja wa pembetatu unaoweza kuhaririwa na usiotumiwa kama nakala shirikishi. Tumia **Pyrrha > Create Cloth**. Uhuishaji wa awali unabaki kwenye umbo la kati la ingizo. Umbo la matokeo hutumia nodi ileile ya mabadiliko. **Pyrrha > Physics Manager** huonyesha mahusiano katika mandhari, masafa ya uigaji na orodha ya akiba. Attribute Editor na kidhibiti vyote huhariri nodi ileile ya kitatuzi.

1. Fungua **Uigaji**, weka kipindi chenye namba kamili za fremu, ukijumuisha fremu ya kwanza na ya mwisho. Kagua mandhari.
2. Endesha uchunguzi. Maya huchukua sampuli za fremu kwa hatua fupi na kurudisha muda na uteuzi wa awali. Mchakataji huru huongeza 1 cm kwenye mhimili Y wa ulimwengu kwa kila fremu iliyopita tangu mwanzo. Haubadili wavu asili.
3. Kwenye **Akiba**, unganisha toleo unalotaka mwenyewe. Badili kati ya ingizo na akiba au tendua muunganisho. Kusogeza kitelezi cha muda hakuanzishi mchakataji. Linganisha maingizo ili uchukue sampuli tena na kukokotoa hashi bila kuunda kazi.

Kwa mavazi mawili kwenye kitatuzi kimoja, [kagua nafasi ya mwanzo kati yao na uendeshe uigaji wa pamoja](../../Docs/Layers.md#maya) katika hali ya CUDA ya **Uigaji**. Unganisha matokeo ya pamoja kwenye **Akiba** ili ukague pande zote mbili za mgusano wa karibu zaidi.

Ili kukagua kitambaa kati ya fremu, washa **Rekodi hatua ndogo** kabla ya uigaji wa CUDA wenye angalau hatua ndogo mbili kwa kila fremu. Kagua makadirio ya nafasi inayohitajika, kisha unganisha matokeo mapya ya **Cheza hatua ndogo ×N**. [Uchezaji na hifadhi](../../Docs/SubstepPlayback.md) inaeleza kazi za vazi moja na za mavazi mawili. Chaguo hili limezimwa mwanzoni.

Katika [ukaguzi wa wavu wa kuonyesha](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), bofya **Linganisha na akiba**. Weka **Nafasi ndani ya kipindi** kwenye 0% ili kukagua nyakati halisi za rekodi. Rudia ukaguzi kwa 50% na 99% ili kuona katikati na muda mfupi kabla ya rekodi inayofuata. Kwa kawaida kitambaa hudumisha mkao uliotangulia wakati vitu vilivyohuishwa vinaweza kusogea.

Ukiwa na nyavu kadhaa za kulinganisha, chagua wavu mmoja katika **Pengo kwa**. Chagua **Pengo dogo zaidi** au **Uso wa kulinganisha** na ubofye **Tafuta kilele au pengo dogo zaidi**. Tumia **Nenda kwenye sampuli na uchague** kutafuta uso husika. Kubadili wavu hutumia tena matokeo ya ukaguzi uleule.

Kwenye **Akiba**, jaribu **Kadiria kwa mstari** kwa toleo lililounganishwa lenye hatua ndogo. Nafasi za kati hukadiriwa kwa mstari mnyoofu kutoka nafasi zilizorekodiwa bila kuiga tena. Kwenye toleo la pamoja, mavazi yote mawili hubadilika pamoja. Kagua miguso tena. Njia iliyonyooka inaweza kukatiza kizuizi. Unapounganisha toleo chaguo hili huzimwa. [maelezo ya uchezaji](../../Docs/SubstepPlayback.md#between-recorded-poses)

Tumia **Akiba → Linganisha akiba…** kulinganisha matokeo mawili ya kitambaa kimoja. Kwa kawaida husomwa fremu kamili tu. Washa [Linganisha hatua ndogo za pamoja](../../Docs/SubstepPlayback.md#compare-shared-substeps) ili kutumia nyakati halisi zilizorekodiwa na matoleo yote mawili. Kwa mfano, rekodi zenye hatua ndogo 6 na 8 zina fremu kamili na nusu fremu kwa pamoja. Grafu inaweza kuonyesha mara ya kwanza kizingiti kilipovukwa na kipeo chenye tofauti kubwa zaidi bila kubadili akiba iliyounganishwa.

Linganisha vazi zima kwanza. Chagua vipeo vya mshiko au vya tegemeo kwenye matokeo yaliyounganishwa ya uigaji. Bofya **Tumia vipeo teule** na ulinganishe tena ili kuona [vilele vya eneo teule na nyakati za kuzidi kikomo](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Kuruka hadi thamani ya kilele huhifadhi kikundi. Bofya **Tumia vipeo teule** tena kukibadilisha au **Tumia wavu wote** kukifuta.

Mandhari huhifadhi njia inayohusiana na mzizi wa mradi chini ya `cache/pyrrha/<jobId>/`. Unapohamisha mradi, beba folda nzima. Kila kazi huru huchapisha `result.json` ya mwisho. Kwa [matokeo ya uigaji wa pamoja kwa CUDA](../../Docs/Layers.md), weka folda ya kikundi pamoja na folda za mavazi yote mawili. Faili ya pamoja ya `complete.json` huchapisha matokeo yote mawili. Majaribio yaliyositishwa hukaa kando. `pyrCache.outStatus` huripoti `cache`, `input` au sababu ya kutumia ingizo badala ya akiba. Ukibadili kitambulisho au mpangilio wa pembetatu, muunganisho huzuiwa. Tazama [mipangilio na uoanifu wa kazi za fizikia](../../Docs/PhysicalJobs.md) kwa vigezo vya kila toleo na ukaguzi wa uchezaji. Faili zikikosekana au fremu ikiwa batili, huonyeshwa ingizo lililohuishwa.

**Toleo la majaribio kwa wasanidi.** Vitambulisho vya aina za nodi ni vya muda. Tumia mandhari ya majaribio unayoweza kufuta pekee. Pata vitambulisho rasmi vya Maya kabla ya kusambaza programu-jalizi au vipengee vya kudumu. Chagua njia ya mradi ambayo Maya inaweza kufungua moja kwa moja. Katika baadhi ya mipangilio ya Windows, Maya 2022 na OS hutumia kurasa tofauti za usimbaji wa herufi.

## Kuiga mwendo wa vazi

Andaa [mchakato wa hiari wa CUDA](../../Docs/CudaDevelopment.md). Baada ya **Unda kitambaa**, fungua kidhibiti na uhakikishe kuwa jaribio la CUDA linaonyesha kifaa. Kurasa nane ni **Mipangilio**, **Nyenzo**, **Vifungo**, **Uigaji**, **Akiba**, **Wrap · Ufungaji**, **Matokeo** na **Utatuzi**.

1. Weka muda wa uigaji na uende kwenye fremu ya kwanza. Chagua kucheza ingizo. Umbo kwenye fremu hii ndilo uso wa mwanzo. Kasi ya mwanzo ni sifuri. Tumia pembetatu safi zenye eneo lisilo sifuri na mpangilio mmoja wa kuzunguka vipeo.
2. Bofya **Funga fremu tulivu** katika **Mipangilio**. Uteuzi hupuuzwa na vipeo vilivyofungwa hubaki ikiwa topolojia haijabadilika. Kwenye **Vifungo**, chagua vipeo vya kitambaa na ubofye **Funga vipeo teule** ili vibaki katika nafasi za fremu tulivu kwa viwianishi vya dunia. Ikiwa malengo yaliyohuishwa au vifungo vingine vinategemeza kitambaa, si lazima kufunga vipeo.
3. Kila kitambaa huanza na nyenzo mpya ya kifizikia. Kwenye **Nyenzo**, unaweza kukipa nodi iliyopo ya mandhari na kuona mavazi yatakayoathiriwa kabla ya kuihariri katika Attribute Editor. **Tenga nakala kwa vazi hili** hunakili thamani na kuunganisha upya vazi hili pekee kwa kitendo kimoja kinachoweza kutenduliwa. **Hifadhi kama…** huhifadhi nakala isiyotumika. Mipangilio iliyotayarishwa ni ya kuanzia na haijasawazishwa kwa vipimo halisi. Weka unene wote wa kitambaa kwa mm. Sifa za nyenzo ni masi kwa eneo (g/m²), kigezo cha kunyooshwa (Pa), kigezo cha mtelezo wa tabaka na ugumu wa kupinda (N·m). Kitatuzi hutumia nusu ya unene wote kukokotoa mgusano.

   Ili kuhifadhi mkunjo, chagua nyenzo katika orodha. Jaribu kuweka **Kasi ya kubadili mkunjo** kuwa 6/s, **Kizingiti cha mpindo** kuwa 30/m na **Kikomo cha badiliko la pembe** kuwa 85°. Kunja kitambaa kwa Goal na utumie fremu muhimu kupunguza nguvu yake hadi sifuri. Kasi ikiwa 0, kitambaa hurudi katika umbo lake. Ukiweka **Muda wa kubadili mkunjo** kuwa 0, pembe za asili zinaweza kubadilika wakati wote wa tukio. Weka muda kwa s ili kuhifadhi pembe hizo baada ya hatua ya kwanza ya kuunda umbo. [Mkunjo wa kudumu](../../Docs/PhysicalJobs.md#bending-plasticity) huhitaji toleo la CUDA lenye marekebisho.
4. Ukihitaji, chagua wavu mwingine wa pembetatu uliohuishwa na utumie **Unda kizuizi**. Umbali wa mwanzo lazima uzidi jumla ya radiusi mbili za mgusano. Katika kila hatua ndogo, mchakataji husogeza uso wa mgusano wenye unyumbufu kuelekea lengo. Hukagua ufuatiliaji na umbali hadi wavu unaoonekana kwenye sampuli. Vipimo tofauti vya umbali havihakikishi nafasi iliyopo kati ya sampuli. Kwenye **Mipangilio**, chagua kizuizi uhariri radiusi kwa mm au kigawo cha msuguano. Thamani ya kawaida ni 0.35 na sifuri huondoa msuguano. Zima **Washa mshono** ili kuacha muundo nje ya rekodi bila kuufuta. **Chagua wavu** huchagua ingizo lake. Kwa kawaida acha **Kujigonga** ikiwa imewashwa. Ikiwa wavu wa mkono uliohuishwa una pembetatu nyingi ndogo, angalia nafasi kati ya vidole katika mwendo wote. Ikiwa nafasi inatosha, unaweza kuzima chaguo hilo kwa kizuizi cha mkono pekee. Mgusano wa kitambaa, kujigusa kwake na mgusano na vizuizi vingine hudhibitiwa kila moja kivyake. Kagua mwendo wa vidole katika kipindi chote kabla na baada ya uigaji.
5. Chagua **Iga kitambaa · CUDA** katika **Uigaji**, kagua na uendeshe uigaji. Unganisha matokeo unayotaka mwenyewe katika **Akiba**. Ukibadili ugumu wa kupinda, unene au vigezo vya pamoja, endesha uigaji tena ili kuona mwendo mpya. Matoleo ya zamani yanapatikana bila kukokotolewa tena. Kubadili fremu hakusasishi toleo lililohifadhiwa.

Kwenye **Uigaji**, **Uvutano Y** huweka mchapuko wa pamoja wa wima kwa m/s². Thamani chaguomsingi ni -9.81. Weka sifuri ili kuzima uvutano. Zima **Kitambaa kujigonga** ikiwa tu unakubali kitambaa kipite ndani yake chenyewe. Mgusano na vitu vingine utaendelea kufanya kazi. Mipangilio hii na ya vizuizi hubaki ileile wakati wa uigaji. Chaguo la awali la **Kitayarishi cha mfumo** hutumia ulalo wa matriki. Kuchagua MAS kunaweza kupunguza muda wa kukokotoa nyavu kubwa, ingawa maandalizi huongezeka na mikunjo inaweza kubadilika. Orodha ya **Akiba** huonyesha mbinu iliyorekodiwa kwa kila tokeo. Tabaka la maelezo la **Akiba** huonyesha radiusi na msuguano uliorekodiwa hata ukibadili mipangilio ya sasa. Matoleo ya zamani bado yanachezeka. Ukaguzi wa maingizo huonyesha kuwa mipangilio ya zamani ya kitatuzi imepitwa na wakati, kwa sababu rekodi mpya hutumia pia kikomo kidogo zaidi cha hitilafu katika utatuzi wa milinganyo ya mstari. Angalia [kazi za uigaji wa fizikia](../../Docs/PhysicalJobs.md).

Chaguo la awali la **Uigaji → Utabiri wa kasi** ni **Otomatiki · Nyavu kubwa**. Utabiri huanza ikiwa uigaji una jumla ya vipeo vya kitambaa visivyopungua 32768. Kwa mavazi mawili, vipeo vya mavazi yote hujumlishwa. Vizuizi havihesabiwi. Tumia **Imewashwa daima** au **Imezimwa daima** kubadili chaguo la kikundi cha kitatuzi. **Imezimwa daima** hurudisha njia ya awali ya kukokotoa. Utabiri unahitaji [toleo la CUDA lenye marekebisho](../../Docs/CudaDevelopment.md#velocity-prediction) na unaweza kupunguza marudio huku ukidumisha hatua ndogo na vikomo vya hitilafu. Mikunjo ya sehemu fulani inaweza kuhama. Linganisha matoleo kwenye **Akiba** kabla ya kuchagua utakalotumia.

Kitatuzi kimoja hudhibiti kipindi, idadi ya hatua ndogo na vizuizi vya pamoja. Chagua vazi moja au tumia orodha ya kidhibiti kuanzisha kazi na kukagua kitambaa hicho. Kwa kawaida kila kitambaa huigwa kivyake. Tumia **Iga mavazi mawili…** kwa mavazi mawili. Nyenzo za fizikia haziathiri vivuli na rangi za uonyeshaji wa mwisho.

## Kuanza kwa nguvu ya uvutano

Baada ya **Funga fremu tulivu**, chagua **Uigaji → Uanzishaji** kwa vazi linalotumika. **Kawaida** hudumisha mwanzo wa kawaida usio na mkazo wa ndani, pamoja na vipeo vilivyofungwa, malengo nyumbufu au mishono. Kwa vazi linalotegemezwa na mwili, endesha miigo miwili tofauti ya CUDA kwa umbo lilelile la mwanzo, nyenzo ileile, mwendo uleule na uvutano uleule.

1. Washa kizuizi. Kwa **Mgusano tu**, achilia vipeo vilivyofungwa na uondoe malengo yote nyumbufu, kisha uzime mishono. Huu ni msingi wa kulinganisha wenye mgusano bila mkazo wa awali.
2. Chagua **Bila kulegea**. Tumia **Kagua tegemeo la mwanzo…** kukagua mapengo na kuchagua vipeo vinavyoweza kugusana. Chaguo la kitambaa kujigonga likiwashwa, tumia **Chagua nyuso mbili za vazi moja zilizo karibu zaidi** kukagua tabaka za karibu. Tenganisha kila jozi yenye nafasi iliyobaki ya sifuri au chini ya hapo. Endesha tena. Mchakataji hukokotoa mkazo wa ndani mara moja kabla ya kuanza mwendo. Nafasi za mwanzo na masi hubaki vilevile. Vipeo vilivyo huru vinaweza kuteleza, kuinuka na kuanguka tegemeo likiondoka.
3. Unganisha kila toleo kwenye **Akiba**. Kagua **Angalia vipimo vya uigaji** na utumie **Chagua sehemu ya wavu** kwenye safu ya thamani ya kilele. Baada ya kubadili maingizo, endesha **Kagua maingizo** na uige tena kusasisha hali ya nyenzo.

Kila sehemu iliyojitenga inahitaji tegemeo. Pale ambapo mwili unategemeza kitambaa, umbali wa mwanzo lazima uzidi jumla ya radiusi za pande zote mbili kwa kiasi kilicho chini ya 0.5 mm. Hesabu ya ulinganishaji hutegemea nguvu za msukumo zilizo wima kwa uso bila kutegemea msuguano. Unaweza pia kutumia pini ulizoweka mwenyewe katika **Bila kulegea**. Kwa uigaji wa pamoja tumia **Kawaida**. Tazama [usanidi, uchunguzi na mipaka](../../Docs/SagFree.md).

Katika uigaji mpya wa **Bila kulegea**, vipengele chanya vya mkazo wa mwanzo vinavyotegemea mraba wa urefu wa ukingo hujumuishwa kwa njia fiche wakati wa mwendo. Akiba za zamani za **Bila kulegea v1** bado zinachezeka. Iga tena ili kutumia njia mpya.

## Kusimamia vipeo vilivyofungwa

Sehemu ya **Vipeo visivyosogea** juu ya ukurasa wa **Vifungo** huonyesha idadi ya vipeo vilivyofungwa kwenye kitambaa cha sasa. Bofya **Chagua vilivyofungwa** kukagua kikundi katika Maya. Rekebisha uteuzi kisha bofya **Badilisha kwa uteuzi** kuweka kikundi kipya badala ya cha awali. **Achilia vipeo** huachilia vipeo vyote vilivyofungwa. Unaweza kutengua mabadiliko yote mawili. Fremu tulivu, uzito wa kufuata na nodi za vifungo hubaki vilevile. Topolojia ikibadilika, achilia kikundi cha awali, funga mkao mpya tulivu na uchague vipeo tena. Iga upya kuona mabadiliko katika akiba.

Katika Python ya Maya, tumia `cmds.pyrBindRest(cloth=cloth, restOnly=True)` kufunga fremu tulivu pekee, `cmds.pyrSetFixedVertices(cloth=cloth)` kubadili kikundi kwa uteuzi mpya na `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` kukiondoa. Kwa utangamano, amri ya awali ya `pyrBindRest` bado hufunga mkao tulivu na kuzuia vipeo teule visisogee kwa hatua moja. Chaguo lake la `noFixed=True` bado huachilia vipeo vyovyote vilivyofungwa wakati wa kufunga mkao.

## Kuhuisha vifungo

Tumia ukurasa wa **Vifungo** au **Pyrrha > Create Constraint**. Chagua vipeo kwenye kitambaa, kisha uchague aina ya kifungo.

- **Pin · Pini nyumbufu** huanza kwa nguvu ya 1 na hushikilia nukta karibu na nafasi zake za dunia za wakati wa kuundwa. Vipeo vilivyofungwa katika **Vifungo** hupewa kipaumbele.
- Nguvu ya **Attach · Ambatisha** huanza kwa 1 na ya **Grab · Shika** kwa 0. Kwa zote mbili, chagua Locator, nodi ya mabadiliko au kiungo kisichotumiwa kama instance na ubofye **Tumia uteuzi**. Ufungaji hutumia mabadiliko ya lengo katika fremu ya kuunda kifungo hata ukilichagua wakati tofauti. Kila kipeo hudumisha uhamisho wake. Ikiwa akiba halali ya awali inaonekana, nafasi za kufungia hutoka katika mkao unaoonyeshwa. Kwa Grab, **Kizidishi cha ugumu wa mshiko** huzidisha ugumu wa mvuto huu pekee kwa kipimo cha 1 hadi 4. Thamani kubwa zinaweza kuongeza kunyooka na kurudi kwa mshtuko. Chagua [njia ya kuachilia](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) katika **Vuta na uachie…**. Mikunjo ya kupunguza nguvu ya daraja la pili na la tatu hupunguza mzigo mapema zaidi. **Kupungua kwa ulinganifu (mkunjo wa S)** hubadili nguvu polepole mwanzoni na mwishoni na kwa kasi zaidi katikati. Kagua jinsi kitambaa kinavyorudi baada ya kuachia. Kwa kawaida, fremu muhimu za baadaye zinaweza kuvuta tena. Ili kuachia kabisa, chagua **Dumisha nguvu sifuri baada ya kuachilia hadi F…**. Hii hupanua kipindi cha kuhariri hadi mwisho wa uigaji. Kagua kipindi kabla ya kuruhusu uandikaji upya. Kutendua hurudisha fremu muhimu za awali. Iga tena ili kuona mwendo mpya.
- **Goal** hufuata wavu huru wa pembetatu uliohuishwa kwa kulinganisha vitambulisho vya vipeo. Chagua vipeo vya kitambaa, unda Goal, chagua wavu na ubofye **Tumia uteuzi**. Weka vitambulisho vya vipeo na mpangilio wa pembetatu sawa. Kila hatua ndogo hutumia nafasi za dunia za lengo moja kwa moja bila mkengeuko wa kufunga. Tumia Goal moja kwa kila umbo, ikiwa na uzito wake uliopakwa na fremu muhimu za nguvu zake. Athari za malengo nyumbufu yanayopishana hujumlishwa. Mistari ya kijani inaelekea kwenye vipeo vya lengo.
- **Surface · Ambatisha** hufuata wavu huru wa pembetatu uliohuishwa, hata ukiwa na topolojia tofauti. Unda kifungo hicho kwenye vipeo ulivyochagua, kisha uchague wavu kwa **Tumia uteuzi**. Nafasi ya awali hudumu. Rekebisha **Uhamisho kwa mwelekeo wa normal** kwa mm ikihitajika. **Radiusi ya kuteleza** ikiwa 0, lengo ni nukta iliyofungwa. Thamani chanya huruhusu kuteleza kando ya uso kwa umbali wa karibu unaopimwa kwa mm. Pete za kijani zinaonyesha mahali nguvu nyumbufu ya kurudisha inapoanza. Kwenye uso uliopinda tumia radiusi ndogo na uongeze kizuizi tofauti cha mgusano. [Kuunganisha kwenye uso na kuteleza](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Tegemeo la upande mmoja** huanza kwa nguvu ya 0. Chagua kidhibiti kigumu ambacho mhimili wake wa ndani wa +Y unaelekea upande ulio huru. Kusogea na kuzunguka kwake hubeba kimo cha kila nukta iliyofungwa. Kitambaa kinaweza kusogea pembeni na kuinuka bila kizuizi. Tumia **Vuta na uachie…** kuongeza nguvu taratibu hadi kufikia mkao na kuudumisha hadi fremu ya mwisho. Kagua umbo la nje. Tumia umbo tofauti la mgongano kwa mgusano. [Kutegemeza upindo wa vazi linalosogea](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Fuata ingizo** huendesha sehemu iliyochaguliwa kwa mwendo wa wavu wa ingizo uliohuishwa. Jaza uzito kwenye sehemu uliyochagua au vazi zima na uweke nguvu.

Tumia **Sitisha nguvu** kwenye Pin, Attach, Grab, Goal, Surface au Hold kurekodi kila hatua kwa nguvu ya sifuri. Mkunjo wa uhuishaji, uzito, mwendo wa lengo na miguso hubaki. Kisanduku kilichofifia huonyesha thamani iliyohifadhiwa. Ondoa alama ya tiki ili kuirejesha. Kagua maingizo na uige upya kwa kila ulinganisho. Mpangilio huhifadhiwa kama `pyrConstraint.muteStrength`, unaweza kutenduliwa na unatumika kwa rekodi nzima. Ili kuachia katika fremu moja tumia mkunjo.

Tumia **K** kuweka fremu muhimu ya nguvu. Ikiwa nguvu tayari imehuishwa, kubadili thamani yake katika kidhibiti huweka fremu muhimu wakati wa sasa. Tumia Graph Editor ya Maya kurekebisha mkunjo. Nguvu ikifika sifuri, kitambaa huachana na lengo na kuendelea kwa kasi na mwelekeo kilivyokuwa navyo wakati huo. Uzito usiobadilika na nguvu zilizopimwa katika sampuli ziko ndani ya [0, 1]. Zikizidishwa pamoja, thamani hiyo hubadili nishati ya kifungo nyumbufu cha nafasi. Athari za malengo kadhaa kwa nukta moja hujumlishwa. Kagua hitilafu za kufuata kila lengo katika `drives.csv`. Kitatuzi huchukua sampuli kwa kila hatua ndogo. Ukibadili mpangilio wa pembetatu, funga upya na uweke uzito mpya. Matumizi ya brashi au uhariri wa mikunjo hayaanzishi uigaji.

### Kushona vipande vya kitambaa na kuachilia mshono

Fungua **Vifungo → Stitch · Mshono** au **Pyrrha > Create Constraint > Stitch…**. Chagua mnyororo mmoja wazi wa kingo na ubofye **Hifadhi upande A**. Chagua wa pili na ubofye **Shona kwenye B**. Kwa mshono wa nukta moja, tumia kipeo kimoja kila upande. Kwa kawaida idadi ya nukta lazima ilingane. Ikiwa idadi ni tofauti, washa **Linganisha kwa urefu wa tao** kabla ya kuunda mshono. Hakikisha pande mbili hazishiriki vipeo. Kagua mistari ya bluu kwenye **Utatuzi**. Ikiwa inavukana tumia **Geuza upande B**.

Nyuzi huvuta tu. **Urefu bila mvutano** hupimwa kwa mm na huzingatia unene wa kitambaa iwapo mgusano wa kitambaa na chenyewe umewashwa. Muda wa **Ucheleweshaji** huhesabiwa tangu mwanzo wa uigaji. **Kukaza** hudhibiti ukazaji na **Zipu** husambaza ukazaji kando ya mshono. Thamani hasi ya **Zipu** hugeuza mpangilio. Weka **Kushikilia** juu ya sifuri ili mshono ufunguke baada ya idadi hiyo ya fremu tangu kufungwa. Sifuri hudumisha mshono. Topolojia ya awali ya wavu hubaki. Iga tena baada ya kuhariri. Ili kushona mavazi mawili, tumia **Iga mavazi mawili…**. Tumia mipangilio sawa ya mkunjo wa kudumu, washa kujigonga kwa mavazi yote mawili na uanze kwa **Kawaida**. Tazama [mipangilio na amri ya mshono](../../Docs/PhysicalJobs.md#stitching).

### Kuonyesha vifungo wakati wa uchezaji

Kwenye **Utatuzi**, washa **Onyesha vifungo** kwa vazi linalotumika. Tumia paneli ya kawaida ya Viewport 2.0. Unaweza kubadilisha vichupo au uteuzi na kucheza mfululizo wa muda bila kuingia kwenye zana ya kupaka uzito.

- Nyekundu inaonyesha vipeo vilivyofungwa. Hivi hupewa kipaumbele kuliko vifungo nyumbufu.
- Njano inaonyesha kipeo cha sasa cha Pin. Kikiondoka kwenye nafasi yake ya dunia ya wakati wa kufunga, msalaba wa rangi ya machungwa huonyesha nukta ile ya awali. Mstari wa njano uliokatika huiunganisha na kipeo.
- Kwa Hold, mistari ya kijani huonyesha upungufu wa kimo kwenye mhimili wa ndani wa +Y.
- Alama za kijani hutambulisha Grab na Attach. Mistari ya kijani inayoendelea huunganisha vipeo vinavyoonekana na malengo yake ya sasa, pamoja na mikengeuko ya kufunga. Mstari uliokatika hutoka kwenye kituo cha malengo kilichokokotolewa kwa uzito hadi asili ya kidhibiti. Ncha zikikutana mahali pamoja, hakuna mstari.
- Alama huonekana ikiwa uzito ni chanya. Mwangaza wake hufuata uzito uliozidishwa kwa nguvu ya sasa. Alama hafifu iliyo tupu katikati inaonyesha nguvu ya sifuri. Vikundi vyenye msongamano hutumia nukta ndogo na maumbo ya almasi yaliyo tupu. Tumia **Paka uzito** kukagua chaneli moja au ramani ya kufuata ingizo.

Tabaka la maelezo husoma mipangilio ya sasa kwenye wavu wa uigaji unaoonyeshwa. Baada ya kuhariri vifungo, iga tena na uunganishe akiba mpya ili kusasisha mwendo. Tabaka halionekani kwenye paneli zinazotumia render override nyingine. Hufungwa pamoja na kidhibiti na hurudi hali ya awali unapofungua au kuunda mandhari.

### Kukagua au kusasisha ufungaji

Chagua Pin, Attach, Grab au Hold kwenye **Vifungo**. Tumia **Nenda kwenye fremu ya kufunga** kwenda kwenye fremu ya mwanzo ya kifungo hicho. Chagua uhuishaji wa ingizo au unganisha akiba inayofaa, kisha ubofye **Kagua ufungaji**. Kagua chanzo, fremu ya sampuli na hatua ndogo. Wakati unapolingana kabisa na muda wa sampuli, utaona mkao uliorekodiwa wakati huo. Kati ya sampuli mbili, kwa kawaida utaona mkao wa hatua ndogo iliyotangulia au, kwa akiba ya kawaida, fremu kamili iliyotangulia. Ikiwa umewezesha uchanganyaji, kagua nyakati zote mbili za chanzo na uwiano wa mchanganyiko kabla ya kutumia mkao unaoonyeshwa. Akiba ya uigaji wa zamani bado inaweza kufaa iwapo unataka mkao huo hasa.

Jedwali huonyesha umbali kwa mm kutoka nafasi za dunia zilizohifadhiwa hadi kitambaa kinachoonekana, pamoja na kipeo kilichobadilika zaidi. RMS hutumia uzito uliopakwa isipokuwa katika safu ya kitambaa kizima. Safu mbili za mwisho hulinganisha mkao unaoonekana na malengo ya sasa na yanayopendekezwa kabla ya kuweka nguvu. Mabadiliko ya kidhibiti katika fremu ya kufunga yanaweza kuacha mkengeuko hata ukisasisha nukta. Chagua lengo tena ikiwa tu unataka kubadili pia kinyume cha matriki yake.

**Thibitisha kusasisha vipeo** hubadili nafasi zote za kifungo hiki, ikijumuisha vipeo vyenye uzito wa sifuri ambavyo unaweza kupaka baadaye. Wakati wa kufunga, lengo, uzito, fremu muhimu za nguvu na akiba iliyounganishwa hubaki. Kutengua na kurudia katika Maya hurejesha makundi hayo mawili ya nafasi. Badiliko linaweza kuathiri mikunjo na miguso. Iga toleo tofauti ili kulinganisha mwendo.

Katika hati za programu, soma JSON inayorejeshwa na `cmds.pyrRebindConstraint(constraint=node)`. Baada ya kukagua kipimo, pitisha `token` yake kama hoja ya `confirm` kwa amri ileile kwenye fremu ileile. Amri hukagua data tena kabla ya kuhariri. Hakiki tena onyesho lililopitwa na wakati.

## Kukagua matokeo au sababu ya hitilafu

Chaguo la ubora hubadili tu idadi ya hatua ndogo kwa kila fremu. Thamani ulizoweka mwenyewe huhifadhiwa na unaweza kuhariri sifa hiyohiyo katika Attribute Editor. Uigaji ukishindwa, kidhibiti hutambua aina zinazojulikana za hitilafu na kukuwezesha kwenda kwenye muda na kitu kilichoripotiwa ikiwa vitambulisho vya awali vya mandhari bado ni halali. Akiba ya awali hubaki imeunganishwa.

Chagua toleo la uigaji wa fizikia kwenye **Akiba** na ubofye **Angalia vipimo vya uigaji** kusoma majedwali ya hiari ya mgusano na viendeshi. Huonyesha hitilafu kubwa zaidi za kufuata, nafasi ndogo zaidi baada ya kuondoa radiusi za mgusano, eneo lililofunikwa na nyakati za kuachilia. Linganisha eneo tulivu kwa uzito na RMS iliyopimwa kwa eneo kwenye nyavu zenye misongamano tofauti. Chagua hitilafu ya kilele au uzito wake uliopakwa kisha utumie **Chagua sehemu ya wavu** kupata kipeo. Huenda majedwali ya zamani yasiwe na [safu wima za eneo na uzito](../../Docs/PhysicalJobs.md#drive-coverage). Kwa Hold, [umbali wa kuteleza kando ya uso na wa kuinuka kutoka kwenye uso](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) hupima mwendo unaoruhusiwa kuhusiana na lengo linalosogea. Unaweza kutafuta kila kilele chanya kivyake. Huenda majedwali ya zamani yasiwe na vipimo hivi. Tumia **Pima masafa teule** kuchunguza kipindi cha kushikilia au kuachilia pekee. Chaneli yenye nguvu za sehemu na nguvu kamili huonyesha pia kilele tofauti cha kipindi cha nguvu kamili. Kwa toleo la pamoja, fungua **Pengo kati ya mavazi… → Viendeshi kwa kila vazi…** kutafuta kipeo cha awali kwenye mojawapo ya mavazi hayo. Hizi ni sampuli za kitatuzi katika nyakati maalumu. Kwenda kwenye sehemu ya fremu hakuundi fremu mpya katika akiba. Faili za CSV ni rekodi za uchunguzi zilizo tofauti na uthibitishaji wa akiba ya nafasi. Kazi mpya za fizikia zenye vizuizi hujumuisha [rekodi ya mgusano](../../Docs/ContactRecording.md) yenye malengo na nafasi zilizoonekana katika fremu kamili.

Kwenye **Akiba**, tumia **Angalia kizuizi** kukagua toleo **lililounganishwa** katika Viewport 2.0. Toleo lililoandikwa kwenye kitufe hutambulisha rekodi. Chagua kizuizi na fremu kamili. Rangi ya majenta inaonyesha sampuli ya uhuishaji iliyochukuliwa wakati wa kazi. Rangi ya samawati angavu inaonyesha uso uliokokotolewa. Mistari ya njano inaonyesha tofauti kutoka kwenye lengo hadi nafasi iliyokokotolewa. Unaweza kuikuza mistari hiyo. Nyuso zote mbili na thamani kubwa zaidi kwa mm hubaki katika kipimo halisi. Katika hali ya kuonyesha nyuso mbili, kila ukingo hugawanywa kati ya nyuso hizo. Tumia **Upeo tu** kuonyesha vekta kubwa zaidi peke yake. Bonyeza **Q** kutoka. Data ya mgusano ikikosekana au kuharibika, matokeo ya kitambaa bado ni halali.

## Kupaka ramani ya uzito

Tumia **Pyrrha > Paint Weights** kuchagua **Fuata ingizo** au kifungo maalumu cha vazi linalotumika. Kila kipengee huonyesha jina la nodi na lengo lililounganishwa ikiwa lipo. Unaweza pia kutumia **Paka uzito** kwenye ukurasa wa **Vifungo**. Zana huonyesha uzito kwa vivuli vya kijivu kwa muda juu ya matokeo ya uigaji katika Viewport 2.0. Haibadili seti ya rangi za wavu, nyenzo wala historia ya uundaji.

- Pete ya nje huonyesha radiusi kwa cm. Pete ya ndani hufunika eneo lenye athari kamili ya brashi. Athari hupungua ikifuata kingo za wavu kutoka pembetatu iliyoguswa. Tumia **Vipeo teule tu** kuhariri tu vipeo ulivyochagua kwenye vazi hili kabla ya kufungua zana.
- Chagua kubadilisha, kuongeza kwa thamani chanya au hasi, au kulainisha. Kila mpigo wa brashi hutumia kiwango kikubwa zaidi kwa kila kipeo. Kusogeza brashi polepole hakupaki mara nyingi pale pale.
- Buruta kuona badiliko, kisha achilia ili kuhifadhi mpigo mmoja unaoweza kutenguliwa. **Esc** hughairi mpigo unaoendelea. **Q** hutoka kwenye zana na kurejesha uteuzi. Badili chaneli katika kidhibiti. Baada ya mabadiliko, kagua tena akiba iliyopo. Kuanza kurekodi pia hufunga zana.
- Unaweza kuchagua kwenye matokeo ya uigaji pekee. Tenga kitu kinachohusika ili maumbo mengine ya mandhari yasikuzuie.

## Kufunga wavu wa kuonyesha kwa Wrap

Chagua wavu huru wa poligoni na uufunge kwenye kitambaa kwa `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Matokeo hutumia mpangilio wa vipeo, UVs, vikundi vya nyenzo na uhuishaji wa lengo. Uoanishaji wa kila kipeo huwekwa mwanzoni mwa uigaji. Kagua pengo kwenye wavu wa mwisho kila mara. Tazama [Kufunga wavu huru wa kuonyesha katika Maya](../../Docs/MayaWrap.md) kwa amri, vikomo na uthibitishaji.

## Kuhamisha mfululizo wa maumbo

Tumia **Pyrrha > Export Deformation…** au ukurasa wa **Matokeo** katika Physics Manager. Hamisha umbo la kitambaa au la mwonekano lililounganishwa pamoja na fahirisi zisizobadilika za poligoni na UV, mgawanyo wa pembetatu kwa kila sampuli, mabadiliko ya nafasi na, ukipenda, ingizo la kufunga. Tazama [mwongozo wa mfululizo](../../Docs/Sequence.md) kwa amri za Maya, kanuni za ukaguzi, mpangilio wa data jozi na kisomaji huru cha Python. [mwongozo wa Alembic](../../Docs/Alembic.md) hueleza ubadilishaji na usomaji upya wa kujitegemea kwa kutumia kifasiri cha Python kinachoambatana na Maya 2022 au 2025. Tumia `Tools/Preview-Alembic.ps1 -MayaVersion 2022` au `Tools/Preview-Alembic.ps1 -MayaVersion 2025` kukagua tokeo moja lililothibitishwa au matokeo mawili bega kwa bega bila kupakia moduli ya Pyrrha ya Maya.

## Jaribio la kuinua upindo wa vazi

Baada ya kusakinisha mchakataji asilia, weka `MAYA_MODULE_PATH` kwenye folda ya moduli iliyoandaliwa na `PYRRHA_TEST_PROJECT` kwenye mradi unaoweza kufuta baada ya jaribio. Endesha `Tests/Maya/hem_demo.py` kwa mayapy ya Maya 2022 au 2025. Hii huunda kwa msimbo jezi yenye skinning, kiwiliwili na kiwakilishi cha kiganja kilichohuishwa. Kwa kawaida kila jaribio huunda mandhari nne katika umbizo la jozi chini ya `scenes/HemLift_<id>` na folda inayolingana katika `data` yenye orodha ya kazi na vipimo. Jaribio la kawaida hutumia 30 fps, hatua ndogo sita kila fremu na uwiano wa nguvu ya kuendesha mwili wa 4000. Hii ni mipangilio maalumu kwa mandhari hii.

Linganisha mandhari ya kuinua na ya kuchelewa kuachia kwenye fremu ya 87. Katika toleo la tatu, eneo linaloguswa na brashi pekee ndilo hubadilika. Hati hukagua malengo yanayofanana katika hatua ndogo zote, mwendo baada ya kuachia, ufuatiliaji wa mgusano, thamani za kuhakiki fremu na uchezaji katika mandhari zilizofunguliwa upya. Endesha `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` au `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` kupata picha za mwonekano zinazolingana. Tumia amri ileile pamoja na `-Suite ContactView` katika onyesho la mandhari nne kujaribu mwonekano, kutenga hitilafu na kusafisha baada ya jaribio.

Ili kutumia wavu wenye msongamano mkubwa zaidi, ongeza `--segments 4 --pair` katika amri ya mayapy. Kila ukingo wa umbo la awali hugawanywa katika sehemu nne, na kutoa vipeo 12462 kwa wasifu wa kawaida. Matoleo ya kuachia huru na kuinua huendeshwa. Tumia `--method mas` kuchagua MAS kwa matoleo yote ya onyesho jipya. Vipeo vya awali vya vazi huhifadhi namba zake. Chanzo cha kila pembetatu, uzito wa skinning na kola uliokadiriwa kati ya vipeo na UVs zenye fahirisi huru huwezesha kulinganisha maingizo. Athari ya brashi hupimwa kwenye kila uso mpya baada ya kitambaa kutulia. Kagua eneo husika kabla ya kulinganisha mwendo. Ikiwa nvidia-smi inapatikana, ripoti za muda zinajumuisha sampuli za matumizi ya kumbukumbu **kwa kifaa kizima**.

Endesha `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` kwa usakinishaji tofauti wa Python wenye [NumPy](https://numpy.org/). Uchambuzi wa hiari hulinganisha miigo huru na pia hupima mwendo ndani ya pembetatu ya wavu wenye msongamano mdogo kwa kutumia tu matokeo ya wavu wenye msongamano mkubwa. Mradi huu hausambazi NumPy wala kuipakia kwenye Maya.

## Ukaguzi wa ziada

- Majaribio ya masharti ya mawasiliano ya mchakataji hutumia kifasiri tofauti cha Python 3.7+ pamoja na maktaba yake ya kawaida. Ukijenga kwa `-DBUILD_TESTING=OFF`, kifasiri hicho hakihitajiki.
- Programu ya hiari `ClearanceProbe <job directory> <new.csv> [stride]` hupima umbali wa mgusano katika fremu kamili zilizohifadhiwa ikiwa data za nyuso zote mbili zinapatikana. Hukagua kila jozi ya vitambulisho vya pembetatu iliyorejeshwa kivyake.
- Majaribio ya Maya huunda miradi midogo ya muda. Majaribio ya CTest yanajumuisha muundo wa nodi za mandhari, uchukuaji wa sampuli, kushughulikia hitilafu, utekelezaji usiosubiri kazi nyingine na ufikiaji wa fremu yoyote moja kwa moja.
- Kwa jaribio la hiari la kiolesura, fungua mchakato mpya wa PowerShell na uendeshe `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` au `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Hufungua na kufunga kipindi chake cha Maya. Rudia kwa `-Scale 1.5` kukagua mwonekano uliokuzwa. Tumia `-Suite Languages` kukagua lugha zote za paneli, mipangilio myembamba na mapendeleo yaliyohifadhiwa. Tumia `-Physics -Suite Environment` kujaribu uvutano, vidhibiti vya mgusano na ulinganisho dhidi ya mipangilio iliyorekodiwa. Ongeza `-Physics` kwenye kifurushi kamili cha majaribio kujumuisha CUDA na uchezaji wa mgusano. Ongeza `-Suite Paint` kujaribu ingizo halisi la Viewport 2.0, tabaka la maelezo na nyavu kubwa. Kumbukumbu na picha za majaribio hubaki katika mradi wa majaribio.
- Weka moduli iliyoandaliwa katika `MAYA_MODULE_PATH`, kisha endesha `Tests/Maya/benchmark.py` kwa mayapy ya Maya 2022 au 2025. Unaweza kutoa jina la faili jipya la JSON la ripoti kama hoja ya ziada. Jaribio hupima muda wa uchunguzi wa nukta 100000 pamoja na I/O ya programu mwenyeji.

## Mpangilio wa msimbo chanzo

- `Source/CPP/PyrrhaCore` ina msimbo wa C++ usiotegemea programu mwenyeji na unaotumiwa katika matoleo yote mawili.
- `Source/CPP/PyrrhaWorker` ni programu huru inayojengwa bila Maya.
- `Source/CPP/PyrrhaBake` hushughulikia ukaguzi kwa CPU, matokeo ya PNG ya rangi za mstari na uhakiki wa pamoja wa faili nyingi.
- `Source/CPP/PyrrhaUipc` ni kiunganishi cha hiari cha C++20 kwa uigaji asilia wa CUDA.
- `Source/CPP/PyrrhaMaya` ni kiunganishi cha Maya SDK kinachojengwa bila maktaba za kitatuzi.
- `Source/Python/pyrrha_physics` na `Source/MEL` zina hati na violezo vya Maya.
- `Packaging`, `cmake` na `Tests` zinahusu ufungashaji wa moduli, kanuni za ujenzi na ukaguzi.

## Msimbo chanzo wa wahusika wengine

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) imejumuishwa kama faili moja la kichwa. [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) yake husakinishwa katika folda ya leseni za moduli.

Toleo maalumu la [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) limewekwa kama moduli ndogo ya Git kwa mchakataji wa hiari wa CUDA. Tumia amri hii kupata msimbo wa toleo hilo.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Moduli iliyoandaliwa haijumuishi libuipc. [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE) na [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) za mradi asili na masharti ya faili mahususi bado hutumika kwa msimbo wake. Hii inajumuisha MPL-2.0 kwa kitatuzi cha thamani eigen kilichotokana na Eigen. Maya SDK ni kitegemezi cha nje.
