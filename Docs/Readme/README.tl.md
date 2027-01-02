# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Tagalog | [Lahat ng wika](README.md)

Pinabibilis ng GPU ang mga simulasyon ng pisika sa open-source na framework na ito para sa makatotohanang animation ng tela at offline na produksiyon.

Sa Maya 2022 at 2025, kumukuha ang diagnostic tool ng mga sample ng animation, nagpapatakbo ng hiwalay na worker at sinusuri ang resulta. Para sa playback, ginagamit nito ang mga path ng cache na nakabatay sa folder ng proyekto. Naglalapat ang worker ng tiyak na offset sa mga posisyon para masuri kung tama ang resulta. Parehong gumagana ang dalawang karaniwang build nang walang CUDA o library ng pisika.

## Pag-install mula sa ZIP sa Windows

Isang beses lang kailangang i-install ang pinagsamang ZIP para sa Maya 2022 at 2025. Isara ang Maya at ilipat ang lumang PyrrhaPhysics sa labas ng mga folder na hinahanapan ng Maya ng mga module. I-extract ang `PyrrhaPhysics.mod` at ang folder na `PyrrhaPhysics` mula sa iisang ZIP nang direkta sa `Documents\maya\modules`. Buksan ang Maya at i-load ang `PyrrhaMaya` sa Plug-in Manager. Gamitin ang Python 3 sa Maya 2022.

## Suriin at ayusin ang isang eksena

- Sa **Simulasyon**, tingnan kung nagdidikit ang mga bahagi ng bawat collider at sukatin ang mga unang agwat. [I-simulate nang sabay ang dalawang damit](../../Docs/Layers.md) gamit ang magkahiwalay na materyal at hiwalay na alitan ng bawat damit sa collider. Gamitin ang **Seksiyon sa pasukan at pag-scan ng target…** para suriin ang pagpasok, paghugot at natitirang puwang sa magkabilang panig ng dulo. Kahit sero ang alitan, may puwersa pa rin ng contact na patayo sa ibabaw.
- Sa **Mga constraint**, gamitin ang **Paghila at pagbitaw…** para suriin ang abot ng hawak, mga timbang, lawak sa rest frame na may timbang at mga keyframe ng lakas. Para hatiin ang mahabang piraso ayon sa haba nito sa rest frame, buksan ang **Pagbitaw sa laso kada bahagi…**. Sa ilalim ng **Paghila at pagbitaw…**, inihahambing ng [Netong agwat ng hawak…](../../Docs/ShotReview.md#grip-clearance) ang mga vertex na pinintahan ng timbang sa naitalang collider. Bago baguhin ang mga timbang, i-preview ang mas maliit na sakop ng hawak batay sa distansiya at panig ng ibabaw. Sa bagong Goal, gamitin ang **Kunin ang hugis sa simulasyon…** para kumopya ng nae-edit na target mula sa nakakabit na resulta ng pisikal na simulasyon. Magagamit ang kopya sa susunod na simulasyon. Sa **Simulasyon**, ino-on ng **Preset ng mahabang laso** ang mas mahigpit na pamantayan ng convergence, MAS at pagtataya ng bilis para sa buong solver. Panatilihin ang lumang bersiyon at ihambing ang hugis ng malayang dulo matapos bumitaw.
- Sa **Paglipat ng hugis**, [suriin ang huling mesh](../../Docs/ShotReview.md) o ang napiling mga vertex o face. Ipinapakita ng **Suriin ang mga tuldok sa viewport…** ang mga distansiya ng clipping plane ng aktibong camera. Gumawa ng hiwalay na preview ng pose o ihambing ang UVs, mga materyal at mga naka-lock na punto. Suriin ang buong mesh sa apektadong saklaw bago i-export ang binagong pose. Sa **Output**, gamitin ang **Basahing muli ang huling serye bawat punto…** para basahin muli ang mga sample.
- Sa **Cache**, [hanapin ang unang input na nagbago at tingnan ang oras ng bawat yugto ng gawain](../../Docs/Timing.md). Dinadala ka ng **Sa substep na may pinakamaraming pag-ulit** sa substep na may pinakamaraming pag-ulit ng paraang Newton. Hanggang 100 ang pinapayagan sa bawat substep ng karaniwang simulasyon mula sa nakapirming panimulang pose. Para taasan ang limitasyon nang hindi binabago ang tolerance, piliin ang **Hanggang 320 ulit** sa **Simulasyon**. Pinapayagan na ng **Mahigpit na convergence** ang 320. Kapag binago ang simulasyon, ulitin ang buong pagkalkula. Kung sa ipinapakita lang may binago, suriin uli ang display at i-update ang mga output na nakabatay rito.
- Bago mag-edit, gamitin ang [mga kasangkapan sa pagsusuri](../../Docs/Inspections.md). Ipinapakita ng **Pagsusuri ng hawak…** ang paglihis ng bawat punto sa nakalakip na bersyon. Inihahambing ng **Preview ng lokal na pagpapino…** ang lokasyon ng mga dagdag na punto. Gamitin ang **Silipin ang pares…** bago manahi at ang **Tingnan ang pares…** para sa naka-save na tahi. Sinusuri ng **Lokal na ayos ng mga patong…** ang isang bahagi ayon sa itinakdang direksiyon palabas. Mananatili ang mesh at mga tahi sa preview. Ang unang pagsusuri pa rin ang batayan ng pahintulot na magsumite.

## Pagbuo sa Windows x64

Gamitin ang CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) o mas bago at ang mga tool ng Visual Studio para sa C++ sa desktop. Patakbuhin sa PowerShell ang mga command na ito mula sa root ng repository.

### 1. Hiwalay na worker (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya module

Gamitin ang Maya 2022 o 2025 kasama ang mga header at import library ng SDK nito. Kung wala sa karaniwang lokasyon ang Maya, itakda ang `MAYA_LOCATION_2022` o `MAYA_LOCATION_2025` sa kasalukuyang shell.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Isang beses lang i-build ang worker. Patakbuhin ang kaukulang pangkat ng mga utos para sa bawat bersiyon ng Maya na ginagamit mo. I-install ang bawat `.mll` sa sarili nitong folder ng module.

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

Pagkatapos baguhin ang mga script ng Python, patakbuhin ang `./Tools/Install-MayaScripts.ps1` para i-update ang dalawang module. Idagdag ang `-MayaVersion 2025` para sa Maya 2025 lang.

Ginagamit ng paunang pagsubok ng Maya ang `mayapy` para i-load, i-unload at muling i-load ang inihandang plug-in. Inihahambing din nito ang bersiyon sa naka-install na worker. Para subukan sa dati nang proyekto ng Maya, isama ang `-DPYRRHA_TEST_PROJECT="<project root>"` sa pagsasaayos ng `maya2022` o `maya2025`. Kailangang nasa folder ang `workspace.mel`.

Para subukan ang module, idagdag ang `build/stage/2022` o `build/stage/2025` sa `MAYA_MODULE_PATH` para sa kasalukuyang session bago buksan ang Maya. Patakbuhin ang sumusunod sa Python Script Editor ng Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Kapag naka-load ang `PyrrhaMaya` sa interactive na session ng Maya, magagamit ng ibang tool ang `maya.cmds.pyrrha_physics_tools()` sa Python o `pyrrha_physics_tools;` sa MEL para buksan o dalhin sa harap ang Physics Manager. Walang argument ang command na ito.

Puwede ring gamitin ang `./Tools/Open-Maya2022.ps1 -Project "<project root>"` o `./Tools/Open-Maya2025.ps1 -Project "<project root>"`. Nagbubukas ito ng hiwalay na session ng Maya kasama ang inihandang module at Manager. Idagdag ang `-Scene "scenes/example.mb"` para sa isang pinagkakatiwalaang eksena sa proyektong iyon. Gamitin ang `-Textured -Camera PortraitCam` para buksan ang naka-save na tanaw kung nasa eksena ang transform ng camera na iyon. Magtakda ng wika para sa session na ito gamit ang [code ng wika ng panel](../../Docs/Localization.md), halimbawa ay `-Language zh-TW`. Gamitin ang `-Frame 60` para suriin ang isang buong frame sa saklaw ng playback. Kung may mga ilaw sa eksena, idagdag ang `-SceneLights` para magamit ang mga ito sa viewport. Para sa madilim na tela, subukan ang `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` sa karaniwang pagsasaayos ng kulay ng Maya 2022. Sa viewport lang may epekto ang mga opsiyong ito. Gamitin ang `-Check` para tiyakin sa hiwalay na proseso na gumagana ang paglo-load at lumabas pagkatapos.

Kapag ni-load ang plug-in, may madadagdag na button na **Pyrrha** sa shelf na **Custom** ng Maya. I-click ang pulang logo para buksan o dalhin sa harap ang parehong panel na binubuksan ng **Pyrrha > Physics Manager**. Mananatiling napili ang aktibong shelf. Kung inalis mo ang Custom na shelf, gamitin ang menu.

#### Wika ng panel

Buksan ang **Pyrrha > Physics Manager**. May [24 na pagpipilian](../../Docs/Localization.md) sa listahan ng mga wika sa itaas, kasama ang Pinasimple at Tradisyonal na Tsino. Sa unang pagbukas, ginagamit ng panel ang wika ng interface ng Maya. Kung wala iyon sa listahan, Ingles ang gagamitin. Tatandaan ng Maya ang pinili mo. Kapag makitid ang dock, pinaikli ang mga pangalan ng tab o may listahan para pumili ng pahina. Itapat ang pointer sa tab para makita ang buong pangalan.

Saklaw ng setting na ito ang walong pahina ng Manager. Agad ding nagbabago ang wika sa mga window para sa pagtutugma ng isang frame, pag-preview ng clip, mga mapa ng clip at mga layer ng tupi. Mananatili ang pinili mo at ang mga resultang naghihintay ng kumpirmasyon. Maaaring iba ang wika ng mga menu ng Maya, ng Attribute Editor, ng mga hiwalay na tool at ng mga orihinal na mensahe ng worker. Mananatili ang mga pangalan ng eksena, command, path ng cache at simbolo ng yunit.

### 3. Opsyonal na native na worker

Tingnan ang [Build ng CUDA para sa development](../../Docs/CudaDevelopment.md) para sa hiwalay na solver na C++20, mga pagsubok sa CUDA at proseso ng paghahanda ng module para sa mga developer lang.

CPU lang ang gamit ng [tool sa pagsusuri ng galaw](../../Docs/Motion.md) para sukatin kung paano unti-unting humuhupa ang galaw ng tela at kung gaano ito gumagalaw sa bandang huli ng mga nailathalang cache. Maaari ring pumili ng mga vertex ng output.

### 4. Mga texture ng pose

Matapos ikabit ang resulta ng pisikal na simulasyon, piliin ang **Pyrrha > Bake Pose Maps…**. Ini-install ng build ng hiwalay na worker ang [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Sinusuri nito ang mga napiling pose at bina-bake ang mga ito bilang tangent-space normal map, risk mask at mga sukat ng paglihis ng ibabaw para sa katugmang mesh na may mas kaunting polygon.

Para baguhin ang mesh na direktang tumatanggap ng hugis sa isang frame, gamitin ang **Itugma ang isang frame…** pagkatapos ng pagsusuri. Sa [proseso ng pag-aakma ng isang pose](../../Docs/PoseFit.md), sinusuri ang mga naitalang target, pagitan ng mga bahagi ng mesh at error ng pag-aakma. Tingnan ang pinakamalalaking error at kumpirmahing maglalagay ng blend shape sa Maya na puwedeng i-undo. Maaari ding maglabas at mag-play ang [worker para sa magkakasunod na pag-aakma](../../Docs/FitClip.md) ng mga frame na isa-isang iniakma. Sa opsiyong suriin ang galaw, nananatili ang mga hugis sa buong frame. Sinusuri sa pagitan ng mga pose ang agwat mula sa mga naitalang target at mga face ng telang hindi magkatabi. Sa **Itugma at i-preview ang clip…**, puwede mong [iakma ang isang saklaw ng mga frame, buksang muli ang clip at suriin ito sa Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) nang hindi pinapalitan ang animation ng mesh na tatanggap ng hugis. Piliin ang **Mga mapa ng clip…** para [i-bake at i-preview ang naiangkop na sequence](../../Docs/ClipMaps.md#maya-window). Sa hiwalay na preview nakakabit ang materyal at puwede itong i-undo sa isang hakbang.

Para sa dalawa o higit pang tapos nang RGB16 map, gamitin ang **Pyrrha > Normal Atlas…**. [Piliin ang neutral na pose](../../Docs/NormalAtlas.md#maya-window), suriin ang mga layer at i-export ang napatunayang sequence ng mga pinaghalong normal map at risk map. Puwedeng gumamit ng bakanteng eksena sa orihinal na proyekto para sa atlas. Nagsisimula sa 0001 ang numero ng mga texture na ini-export ng Maya. Sa manifest, may katapat na numero ng file ang bawat frame ng eksena. Tingnan ang [pagtatakda ng oras ng file node](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Patakbuhin ang pagsusuri

I-load ang lokal na module ayon sa mga tagubilin sa itaas. Sa proyektong pataas ang Y, pumili ng iisang nae-edit na triangle mesh na walang ibang instance at gamitin ang **Pyrrha > Create Cloth**. Nananatili ang orihinal na animation sa intermediate na input shape. Pareho ang transform ng input at resulta. Ipinapakita ng **Pyrrha > Physics Manager** ang mga ugnayan sa eksena, saklaw ng solver at listahan ng cache. Iisang solver node ang nae-edit sa Attribute Editor at sa Manager.

1. Buksan ang **Simulasyon**, magtakda ng saklaw na may buong numero ng frame kasama ang una at huli, at suriin ang eksena.
2. Patakbuhin ang diagnostic tool. Kumukuha ang Maya ng mga sample nang paunti-unti at ibinabalik ang orihinal na oras at seleksiyon. Nagdaragdag ang hiwalay na worker ng 1 cm sa Y axis ng world space para sa bawat frame na lumipas mula sa simula. Hindi nito binabago ang pinagmulang mesh.
3. Sa **Cache**, ikabit ang gusto mong bersiyon ng cache. Magpalipat-lipat sa input at cache o i-undo ang pagkakabit. Hindi nagpapatakbo ng worker ang paggalaw ng time slider. Kapag inihambing mo ang mga input, kukuha ulit ng mga sample para suriin ang hash nang hindi gumagawa ng bagong gawain.

Kung dalawa ang damit sa iisang solver, [suriin ang panimulang pagitan ng dalawa at patakbuhin ang pinagsamang simulasyon](../../Docs/Layers.md#maya) sa CUDA mode ng **Simulasyon**. Ikabit ang magkaparis na resulta sa **Cache** para makita ang magkabilang panig ng pinakamalapit na pagdikit.

Para makita ang tela sa pagitan ng mga frame, i-on ang **Itala bawat substep** bago magsimula ng CUDA simulasyon na may dalawa o higit pang substep bawat frame. Suriin ang tinatayang laki ng data at ikabit ang bagong resultang **Playback ng substep ×N**. Ipinaliliwanag sa [Playback at imbakan](../../Docs/SubstepPlayback.md) ang gawain para sa isa at dalawang damit. Naka-off sa simula ang opsiyon.

Sa [pagsusuri ng display mesh](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), i-click ang **Hatiin ayon sa cache**. Itakda ang **Posisyon sa pagitan** sa 0% para sa eksaktong oras ng mga naitala. Ulitin sa 50% at 99% para makita ang gitna ng pagitan at ang sandali bago ang susunod na tala. Karaniwang nananatili ang tela sa huling pose habang puwedeng gumalaw ang mga bagay na may animation.

Kung marami ang mesh na ihahambing, pumili ng isa sa **Object para sa agwat**, piliin ang **Pinakamaliit na agwat** o **Ibabaw na paghahambingan** at i-click ang **Hanapin ang tuktok o pinakamaliit na agwat**. Gamitin ang **Pumunta sa kasalukuyang sample at pumili** para hanapin ang katapat na face. Iisang pagsusuri pa rin ang ginagamit kapag lumipat ng mesh.

Sa **Cache**, subukan ang **Linear na interpolasyon sa mga substep** sa nakakabit na bersiyong may mga substep. Tinataya nito ang mga posisyon sa tuwid na linya sa pagitan ng mga tala nang hindi umuulit ng simulasyon. Sabay ang paglipat ng dalawang damit sa pinagsamang bersiyon. Suriin uli ang pagdikit. Puwedeng tumagos sa harang ang tuwid na daan. Nao-off ang opsiyon tuwing magkakabit ng bersiyon. [mga detalye ng pag-play](../../Docs/SubstepPlayback.md#between-recorded-poses)

Gamitin ang **Cache → Ihambing ang mga cache…** para ihambing ang dalawang resulta ng iisang tela. Karaniwang buong frame lang ang binabasa. I-on ang [Ihambing ang mga substep na kapwa naitala](../../Docs/SubstepPlayback.md#compare-shared-substeps) para gamitin ang mga sample na aktuwal na naitala sa parehong bersiyon. Halimbawa, parehong may buo at kalahating frame ang mga talang may 6 at 8 substep. Makikita sa graph kung kailan unang nalampasan ang hangganan at kung aling vertex ang may pinakamalaking diperensiya nang hindi pinapalitan ang nakakabit na cache.

Ihambing muna ang buong damit. Piliin sa nakakabit na output ng simulasyon ang mga vertex na hinahawakan o sinusuportahan. I-click ang **Gamitin ang mga napiling punto** at ihambing muli para makita ang [mga lokal na rurok at mga oras na nalampasan ang hangganan](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Nananatili ang grupo kapag tumalon sa rurok. I-click ulit ang **Gamitin ang mga napiling punto** para palitan ito o **Ibalik ang buong damit** para alisin ito.

Sa eksena, naka-save ang path sa ilalim ng `cache/pyrrha/<jobId>/` mula sa root ng proyekto. Kapag inilipat ang proyekto, isama ang buong folder. Naglalabas ang mga hiwalay na gawain ng pinal na `result.json`. Para sa [mga resulta ng pinagsamang simulasyon sa CUDA](../../Docs/Layers.md), panatilihing magkakasama ang folder ng grupo at ang dalawang folder ng damit. Ang pinagsasaluhang `complete.json` ang naglalabas ng dalawang resulta. Hiwalay ang mga itinigil na pagsubok. Ipinapakita ng `pyrCache.outStatus` ang `cache`, `input` o dahilan ng pagbalik sa input. Hindi maikakabit ang cache kapag nagbago ang pagkakakilanlan o ayos ng mga tatsulok. Tingnan ang [mga setting at compatibility ng mga gawain sa pisika](../../Docs/PhysicalJobs.md) para sa mga parametro ayon sa bersiyon at pagsusuri ng playback. Kapag may nawawalang file o hindi wastong frame, ang animated na input ang ipinapakita.

**Build para sa development.** Pansamantala ang mga ID ng uri ng node. Gumamit lang ng mga eksena sa pagsubok na puwede mong burahin. Kumuha ng mga opisyal na ID para sa Maya bago ipamahagi ang plug-in o mga asset na gagamitin nang matagal. Pumili ng path ng proyekto na direktang mabubuksan ng Maya. Sa ilang pagsasaayos ng Windows, magkaiba ang code page na ginagamit ng Maya 2022 at ng OS.

## I-simulate ang isang damit

Ihanda ang [opsyonal na CUDA worker](../../Docs/CudaDevelopment.md). Pagkatapos ng **Gumawa ng tela**, buksan ang Manager at tingnan kung may device na lumilitaw sa pagsusuri ng CUDA. Ang walong pahina ay **Pag-setup**, **Mga materyal**, **Mga constraint**, **Simulasyon**, **Cache**, **Paglipat ng hugis**, **Output** at **Pag-debug**.

1. Itakda ang saklaw at pumunta sa unang frame. Ilipat sa input ang playback. Ang hugis sa frame na ito ang panimulang ibabaw. Sero ang panimulang bilis. Gumamit ng malilinis na tatsulok na may positibong lawak at pare-parehong direksiyon ng pagkakasunod ng mga vertex.
2. I-click ang **I-bind ang rest frame** sa **Pag-setup**. Hindi nito ginagamit ang kasalukuyang seleksiyon at pinananatili ang mga nakapirming vertex kung pareho ang topology. Sa **Mga constraint**, pumili ng mga vertex sa tela at i-click ang **Ipirmi ang mga napiling vertex** para manatili ang mga ito sa mga posisyon sa world space ng rest frame. Kung sinusuportahan na ng mga target na may animation o iba pang constraint ang tela, puwedeng huwag nang magpirmi ng mga vertex.
3. Bawat tela ay may bagong pisikal na materyal sa simula. Sa **Mga materyal**, puwede kang magtalaga ng dati nang node ng eksena at tingnan kung aling mga damit ang maaapektuhan bago ito i-edit sa Attribute Editor. Kinokopya ng **Ihiwalay para sa damit na ito** ang mga halaga at muling ikinakabit ang damit na ito lang sa isang hakbang na puwedeng i-undo. Nagtatago ang **I-save bilang…** ng kopyang hindi ginagamit. Mga panimulang halaga lang ang mga preset at hindi pa naitugma sa aktuwal na sukat. Baguhin sa tela ang buong kapal sa mm. Mga katangian ng materyal ang masa bawat yunit ng lawak (g/m²), parametro ng pag-unat (Pa), parametro ng shear at tigas sa pagbaluktot (N·m). Ginagamit ng solver ang kalahati ng kabuuang kapal bilang radius ng pagdikit.

   Para manatili ang tupi, piliin ang materyal sa listahan. Subukan ang 6/s para sa **Bilis ng pagdaloy**, 30/m para sa **Yield curvature** at 85° para sa **Max. pagbabago ng anggulo**. Itupi ang tela gamit ang Goal at gumamit ng mga keyframe para ibaba ang lakas nito sa sero. Kapag 0 ang rate, nananatiling elastiko ang tela. Kapag 0 ang **Tagal ng pagdaloy**, maaaring magbago ang mga likas na anggulo sa buong kuha. Maglagay ng tagal sa s para mapanatili ang mga anggulong iyon matapos ang unang paghubog. Kailangan ng [Bending plasticity at pagpapanatili ng tupi](../../Docs/PhysicalJobs.md#bending-plasticity) ang build ng CUDA na may patch.
4. Kung kailangan, pumili ng hiwalay na animated na triangle mesh at gamitin ang **Gumawa ng collider**. Dapat mas malaki ang panimulang agwat kaysa sa kabuuan ng dalawang radius ng pagdikit. Sa bawat substep, inilalapit ng worker sa target ang nababanat na ibabaw na ginagamit sa contact. Sinusuri nito ang pagsunod sa target at mga distansiya sa nakikitang mesh sa mga oras ng sample. Hindi matitiyak ng paisa-isang pagsukat ang puwang sa pagitan ng mga sample. Sa **Pag-setup**, pumili ng collider para baguhin ang radius sa mm o ang koepisyente ng alitan. Karaniwang 0.35 ito. Gamitin ang sero para walang alitan. I-off ang **I-on ang tahi** para hindi maisama ang modelo sa pagrekord nang hindi ito binubura. Pinipili ng **Piliin ang mesh** ang input nito. Karaniwang hayaang naka-on ang **Dikit sa sarili**. Kung siksik ang mesh ng animated na kamay, suriin ang pagitan ng mga daliri sa buong kuha. Kung sapat ang puwang, puwede mo itong i-off para lang sa collider ng kamay. May kanya-kanyang setting pa rin ang pagdikit ng tela sa kamay, pagdikit ng tela sa sarili at pagdikit ng kamay sa ibang collider. Suriin ang paggalaw ng mga daliri sa buong kuha bago at pagkatapos ng simulasyon.
5. Piliin ang **Tela · CUDA** sa **Simulasyon**, suriin, patakbuhin at ikabit mismo ang gustong output sa **Cache**. Ulitin ang simulasyon pagkatapos baguhin ang tigas sa pagbaluktot, kapal o mga pinagsasaluhang parametro para makita ang bagong galaw. Magagamit pa rin ang mga lumang bersiyon nang hindi inuulit ang pagkalkula. Hindi naa-update ng pagpapalit ng frame ang naka-save na bersiyon.

Sa **Simulasyon**, itinatakda ng **Grabidad Y** ang patayong akselerasyon para sa lahat ng tela sa m/s². Ang default ay -9.81. Ilagay ang sero para alisin ang grabidad. I-off lang ang **Self-collision** kung puwedeng tumagos ang tela sa sarili nito. Mananatiling aktibo ang pagdikit sa ibang bagay. Hindi nagbabago sa loob ng isang simulasyon ang mga ito at ang mga setting ng collider. Diagonal ang default sa **Preconditioner**. Sa malalaking mesh, maaaring umikli ang pagkalkula kapag pinili ang MAS. Mas matagal ang paghahanda at puwedeng mag-iba ang mga tupi. Makikita sa listahan ng **Cache** ang naitalang pamamaraan ng bawat resulta. Kahit baguhin ang mga kasalukuyang setting, ang naitalang radius at alitan pa rin ang ipinapakita ng overlay ng **Cache**. Nape-play pa rin ang mga lumang bersiyon. Sa pagsusuri ng input, mamarkahang lipas na ang dating mga setting ng solver dahil mas mahigpit din ang tolerance ng linear solver sa mga bagong pagrekord. Tingnan ang [mga gawain sa pisikal na simulasyon](../../Docs/PhysicalJobs.md).

Nakatakda sa **Auto · Malaking mesh** ang **Simulasyon → Pagtataya ng bilis** sa simula. Gumagana ang pagtataya ng bilis kapag may hindi bababa sa 32768 vertex ng tela sa simulasyon. Sa pares, pinagsasama ang bilang sa dalawang damit. Hindi kasama ang mga collider. Piliin ang **Laging naka-on** o **Laging naka-off** para baguhin ang setting para sa grupo ng solver. Ibinabalik ng **Laging naka-off** ang orihinal na paraan ng pagkalkula. Kailangan ang [build ng CUDA na may patch](../../Docs/CudaDevelopment.md#velocity-prediction) sa pagtataya, na maaaring magpababa ng bilang ng mga pag-ulit kahit pareho ang mga substep at tolerance. Maaaring lumipat ang ilang tupi. Ihambing ang mga bersiyon sa **Cache** bago pumili ng kuha.

Iisang solver ang namamahala sa saklaw, bilang ng mga substep at mga collider na ginagamit ng lahat ng damit sa grupo. Piliin ang damit o gamitin ang listahan sa Manager para isumite at suriin ang partikular na tela. Karaniwang kinakalkula nang hiwalay ang bawat tela. Gamitin ang **Isabay ang dalawa…** para sa dalawang damit. Walang epekto ang mga pisikal na materyal sa mga shader na gamit sa pag-render.

## Magsimula nang may grabidad

Pagkatapos ng **I-bind ang rest frame**, piliin ang **Simulasyon → Pagsisimula** para sa aktibong damit. Sa **Karaniwan**, gaya ng karaniwan, walang panimulang stress kahit may nakapirming vertex, soft target o tahi. Para sa damit na nakapatong sa katawan, subukan ang dalawang hiwalay na simulasyon sa CUDA na pareho ang panimulang hugis, materyal, galaw at grabidad.

1. I-on ang collider. Para sa **Dikit lang**, alisin ang pagkakapirmi ng mga vertex, alisin ang lahat ng soft target at i-off ang mga tahi. Ito ang batayan ng paghahambing na may contact at walang paunang stress.
2. Piliin ang **Walang laylay**. Gamitin ang **Suriin ang unang suporta…** para suriin ang mga agwat at pumili ng mga vertex na puwedeng suportahan. Kapag naka-on ang pagdikit sa sarili, gamitin ang **Piliin ang pinakamalapit na pares ng face sa iisang tela** para siyasatin ang magkakalapit na layer. Paghiwalayin ang bawat pares na sero o negatibo ang natitirang puwang. Patakbuhin muli. Isang beses lang kinakalkula ng worker ang panloob na stress bago simulan ang galaw. Walang pagbabago sa mga panimulang posisyon at masa. Maaari pa ring dumulas, umangat at bumagsak ang mga malayang vertex kapag lumayo ang suporta.
3. Ikabit ang bawat bersiyon sa **Cache**. Suriin ang **Tingnan ang mga sukatan** at gamitin ang **Piliin ang bahagi ng mesh** sa hilera ng pinakamataas na halaga. Kapag nabago ang mga input, patakbuhin ang **Suriin ang input** at ulitin ang simulasyon para ma-update ang kalagayan ng materyal.

Kailangan ng suporta ang bawat hiwalay na bahagi. Sa mga punto kung saan sinusuportahan ng katawan ang tela, dapat mas malaki ang panimulang distansiya kaysa sa kabuuan ng dalawang radius. Dapat mas mababa sa 0.5 mm ang diperensiya. Sa pag-aakma, ang tanging puwersang isinasaalang-alang ay ang pagtulak na patayo sa ibabaw. Hindi ito umaasa sa alitan. Sa **Walang laylay**, puwede mo ring piliin kung aling mga vertex ang ipipirmi. Gamitin ang **Karaniwan** para sa pinagsamang simulasyon. Tingnan ang [pag-set up, pag-diagnose at mga limitasyon](../../Docs/SagFree.md).

Sa mga bagong simulasyon ng **Walang laylay**, isinasama sa paggalaw sa paraang implicit ang mga positibong termino ng panimulang stress na nakabatay sa kuwadrado ng haba ng gilid. Nape-play pa rin ang mga dating cache ng **Walang laylay v1**. Ulitin ang simulasyon para gamitin ang bagong paraan ng integrasyon.

## Pamahalaan ang mga nakapirming vertex

Sa itaas ng **Mga constraint**, ipinapakita ng seksiyong **Mga nakapirming vertex** ang bilang sa kasalukuyang tela. I-click ang **Piliin ang mga nakapirmi** para suriin ang grupo sa Maya. Ayusin ang seleksiyon at i-click ang **Palitan ng mga napili** para palitan ang buong grupo. Pinakakawalan ng **Alisin ang pagkakapirmi** ang lahat ng nakapirming vertex. Puwedeng i-undo ang dalawang pagbabago. Mananatili ang rest frame, mga timbang sa pagsunod at mga node ng constraint. Kung nagbago ang topology, alisin ang dating grupo, i-bind ang bagong rest pose at piliin muli ang mga vertex. Magpatakbo ng bagong simulasyon para makita ang mga pagbabago sa cache.

Sa Python ng Maya, gamitin ang `cmds.pyrBindRest(cloth=cloth, restOnly=True)` para ang rest frame lang ang i-bind, `cmds.pyrSetFixedVertices(cloth=cloth)` para palitan ang grupo ng napili at `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` para alisin ito. Para sa compatibility, sabay pa ring bina-bind ng orihinal na `pyrBindRest` ang rest pose at ipinipirmi ang mga napiling vertex. Kapag ginamit ang opsiyong `noFixed=True`, inaalis ang pagkakapirmi ng lahat ng vertex habang nagba-bind.

## I-animate ang mga constraint

Gamitin ang pahinang **Mga constraint** o ang **Pyrrha > Create Constraint**. Pumili ng mga vertex sa tela at saka piliin ang uri.

- Nagsisimula sa lakas na 1 ang **Pin · Nababanat na pang-ipit** at pinananatili ang mga punto malapit sa mga posisyon nila sa world space noong nilikha ito. Mas mataas ang priyoridad ng mga nakapirming vertex sa **Mga constraint**.
- Nagsisimula sa 1 ang **Attach · Kabit** at sa 0 ang **Grab · Hawak**. Para sa alinman, pumili ng locator, transform o joint na walang ibang instance at i-click ang **Gamitin ang kasalukuyang pinili**. Ang transform ng target sa frame kung kailan ginawa ang constraint ang ginagamit sa pag-bind kahit sa ibang oras ito piliin. Nananatili ang sariling offset ng bawat vertex. Kung nakikita ang wastong dating cache, sa ipinapakitang pose kinukuha ang mga posisyon ng pag-bind. Sa Grab, gamitin ang **Multiplier ng tigas ng hawak** para itakda ang tigas ng hawak na ito sa 1 hanggang 4 na beses ng orihinal na halaga. Kapag tinaasan mo ito, puwedeng mas maunat ang tela at mas malakas ang balik nito pagkabitaw. Pumili ng [paraan ng pagbitaw](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) sa **Paghila at pagbitaw…**. Mas maagang humihina ang kapit sa quadratic at cubic na kurba ng pagbitaw. Sa **Simetrikong paghina (kurbang S)**, mabagal ang pagbabago ng lakas sa magkabilang dulo at pinakamabilis sa gitna. Suriin ang pagtalbog matapos bumitaw. Karaniwang puwedeng humila muli ang mga susunod na keyframe. Para sa huling pagbitaw, piliin ang **Panatilihing 0 ang lakas pagkabitaw hanggang F…**. Umaabot ang pag-edit hanggang dulo ng simulasyon. Suriin ang saklaw ng mga frame bago muling payagang palitan ang mga keyframe. I-undo para maibalik ang mga dating keyframe. Ulitin ang simulasyon para makita ang bagong galaw.
- Sumusunod ang **Goal** sa hiwalay na animated na triangle mesh batay sa magkatugmang ID ng mga vertex. Piliin ang mga vertex ng tela, gumawa ng Goal, piliin ang mesh at i-click ang **Gamitin ang kasalukuyang pinili**. Dapat magkapareho ang mga ID ng vertex at pagkakasunod ng mga tatsulok. Sa bawat substep, tuwirang ginagamit ang mga posisyon ng target sa world space nang walang bind offset. Gumamit ng hiwalay na Goal para sa bawat hugis na may sariling ipinintang mga timbang at mga keyframe ng lakas. Nagsasama-sama ang epekto ng magkakapatong na soft target. Itinuturo ng berdeng guhit ang mga target na vertex.
- Sumusunod ang **Surface · Kapit** sa hiwalay na animated na triangle mesh, kahit magkaiba ang topology. Gawin ito sa napiling mga vertex ng tela at piliin ang mesh gamit ang **Gamitin ang kasalukuyang pinili**. Nananatili ang dating pagitan. Ayusin ang **Offset sa normal** sa mm kung kailangan. Kapag 0 ang **Radius ng pagdulas**, ang puntong pinagkakabitan ang target. Kapag positibo ang halaga, ito ang radius sa mm na puwedeng galawan ng vertex sa tangent plane ng tatsulok na pinagkabitan nito. Ipinapakita ng berdeng mga singsing kung saan nagsisimula ang banayad na puwersang pabalik. Gumamit ng maliit na radius sa mga kurbadong ibabaw at magdagdag ng hiwalay na collider para sa contact. [Pagkakabit sa ibabaw at pagdulas](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- Nagsisimula sa 0 ang **Hold · Suportang paitaas**. Pumili ng rigid na control na nakaturo ang lokal na +Y sa malayang panig. Sumasabay sa paglipat at pag-ikot ng control ang taas ng bawat nakataling punto. Malaya itong gumalaw patagilid at umangat. Gamitin ang **Paghila at pagbitaw…** para unti-unting dagdagan ang lakas habang papunta sa pose at panatilihin ito hanggang sa huling frame. Suriin ang tabas at gumamit ng hiwalay na hugis para sa mga banggaan. [Pagsuporta sa gumagalaw na laylayan](../../Docs/ShotReview.md#hold-a-moving-hem)
- Kinukuha ng **Pagsunod sa animation** ang galaw ng napiling rehiyon mula sa animated na input mesh. Lagyan ng timbang ang seleksiyon o buong damit at itakda ang lakas.

Gamitin ang **Ihinto muna ang puwersa** sa Pin, Attach, Grab, Goal, Surface o Hold para maitalang sero ang lakas sa bawat hakbang. Nananatili ang animation curve, mga timbang, galaw ng target at mga contact. Makikita pa rin sa mapusyaw na field ang naka-save na halaga. Alisin ang tsek para ibalik ito. Suriin muli ang input at magpatakbo ng bagong simulasyon para sa bawat paghahambing. Naka-save ang opsiyon bilang `pyrConstraint.muteStrength` at puwedeng i-undo. Saklaw nito ang buong pagrekord. Para bumitaw sa isang frame, gamitin ang curve.

Gamitin ang **K** para maglagay ng keyframe ng lakas. Kapag may animation na ang lakas, ang pag-edit ng halaga sa Manager ay naglalagay ng key sa kasalukuyang frame. Gamitin ang Graph Editor ng Maya para ayusin ang curve. Kapag umabot sa sero ang lakas, bibitaw ang tela sa target at mapapanatili ang bilis at direksiyon nito sa sandaling iyon. Nasa [0, 1] ang mga nakapirming timbang at ang lakas sa bawat sample. Ang produkto ng dalawa ang ipinangmumultiplika sa enerhiya ng soft constraint sa posisyon. Pinagsasama ang mga epekto ng maraming target sa iisang punto. Suriin sa `drives.csv` ang error sa pagsunod sa bawat isa. Kumukuha ng sample ang solver sa bawat substep. Kapag nagbago ang pagkakasunod-sunod ng mga tatsulok, mag-bind muli at magtakda ng mga bagong timbang. Hindi nagsisimula ng simulasyon ang paggamit ng brush o pag-edit ng curve.

### Pagtahi ng mga piraso at pagbukas ng tahi

Buksan ang **Mga constraint → Stitch · Tahi** o **Pyrrha > Create Constraint > Stitch…**. Pumili ng isang bukas na hanay ng magkakasunod na gilid at i-click ang **Itala ang gilid A**. Pumili ng ikalawang hanay at i-click ang **Itahi sa B**. Para sa isang tusok, tig-isang vertex ang piliin sa bawat panig. Karaniwang kailangang pareho ang bilang ng mga punto. Kung magkaiba, i-on ang **Batay sa haba ng arko** bago tahiin. Tiyaking walang vertex na kabilang sa magkabilang panig. Suriin ang asul na mga guhit sa **Pag-debug** at gamitin ang **Baligtarin ang ayos ng B** kung nagkakrus ang mga ito.

Humihila lamang ang mga sinulid. Nasa mm ang **Haba kapag maluwag** at isinasaalang-alang nito ang kapal ng tela kapag naka-on ang pagdikit sa sarili. Nagsisimula ang bilang ng **Antala** sa umpisa ng simulasyon. Kinokontrol ng **Paghigpit** ang paghigpit at ikinakalat ito ng **Pag-zip** sa haba ng tahi. Binabaligtad ng negatibong **Pag-zip** ang pagkakasunod-sunod. Itakda ang **Tagal ng paghawak** sa mas mataas sa sero para bumukas ang tahi pagkaraan ng ganoong karaming frame mula nang magsara. Kapag sero, mananatiling nakasara ang tahi. Hindi nagbabago ang orihinal na topology. Ulitin ang simulasyon pagkatapos mag-edit. Para sa tahi ng dalawang damit, gamitin ang **Isabay ang dalawa…**. Itugma ang mga setting ng bending plasticity, i-on ang pagdikit sa sarili ng bawat damit at gamitin ang **Karaniwan** sa pagsisimula. Tingnan ang [mga setting at command ng tahi](../../Docs/PhysicalJobs.md#stitching).

### Ipakita ang mga constraint habang nagpe-play

Sa **Pag-debug**, i-on ang **Ipakita ang mga constraint** para sa aktibong damit. Gumamit ng karaniwang panel ng Viewport 2.0. Maaari kang lumipat ng tab, magbago ng seleksiyon o mag-play ng timeline nang hindi binubuksan ang tool sa pagpipinta.

- Pula ang mga nakapirming vertex. Mas mataas ang priyoridad ng mga ito kaysa sa mga soft constraint.
- Dilaw ang kasalukuyang vertex ng Pin. Kapag lumayo ito sa posisyon sa world space noong pag-bind, may kulay-kahel na krus sa orihinal na punto at putol-putol na dilaw na guhit papunta sa vertex.
- Para sa Hold, ipinapakita ng berdeng guhit ang kakulangan sa taas sa kahabaan ng lokal na +Y.
- Berde ang Grab at Attach. Pinagdurugtong ng tuloy-tuloy na berdeng guhit ang ipinapakitang mga vertex at ang kasalukuyang mga target, kasama ang mga bind offset. Mula sa sentro ng mga target ayon sa timbang, may putol-putol na guhit papunta sa pinagmulan ng controller. Walang guhit kung nasa iisang posisyon ang magkabilang dulo.
- May marka kung positibo ang timbang. Ang liwanag ng marka ay nakabatay sa produkto ng timbang at kasalukuyang lakas. Mapusyaw at walang laman ang marka kapag sero ang lakas. Maliit na tuldok at mga balangkas na diyamante ang gamit sa siksik na grupo. Gamitin ang **Ipinta ang mga timbang** para tingnan ang isang channel o ang mapa ng pagsunod sa input.

Binabasa ng overlay ang kasalukuyang mga setting sa ipinapakitang mesh ng simulasyon. Pagkatapos mag-edit ng mga constraint, ulitin ang simulasyon at ikabit ang bagong cache para baguhin ang galaw. Nilalaktawan ng overlay ang mga panel na may ibang render override. Kasabay itong nagsasara ng Manager at bumabalik sa paunang kalagayan kapag nagbukas o gumawa ng eksena.

### Suriin o i-update ang binding ng constraint

Pumili ng Pin, Attach, Grab o Hold sa **Mga constraint**. Gamitin ang **Sa bind frame** para pumunta sa frame kung kailan ito unang na-bind. Piliin ang input animation o ikabit ang angkop na cache, pagkatapos ay i-click ang **Suriin ang pag-bind**. Suriin ang pinagmulan, frame ng sample at mga substep. Kung tumapat ang oras sa isang naitalang sample, makikita mo ang pose ng sample na iyon. Sa pagitan ng dalawang sample, karaniwang nananatili ang pose ng naunang substep o, sa ordinaryong cache, ang naunang buong frame. Kung naka-on ang blending, suriin ang oras ng dalawang sample at ang proporsiyon ng paghahalo bago gamitin ang nakikitang pose. Magagamit pa ang cache mula sa mas naunang simulasyon kung iyon mismo ang pose na kailangan.

Ipinapakita ng talahanayan ang layo sa mm mula sa mga nakaimbak na posisyon sa world space hanggang sa ipinapakitang tela, kasama ang vertex na may pinakamalaking pagbabago. Ginagamit ng RMS ang ipinintang mga timbang maliban sa hilera para sa buong tela. Inihahambing ng huling dalawang hilera ang nakikitang pose sa kasalukuyan at iminungkahing mga target bago ilapat ang lakas. Kung binago ang controller sa oras ng pag-bind, maaaring may natitirang offset kahit na na-update na ang mga punto. Piliin lang ulit ang target kung balak ding palitan ang inverse matrix nito.

Pinapalitan ng **Kumpirmahin ang mga bagong posisyon** ang lahat ng posisyon sa constraint na ito, kasama ang mga puntong sero ang timbang na maaari pang pintahan. Nananatili ang orihinal na oras ng pag-bind, target, mga timbang, keyframe ng lakas at nakakabit na cache. Naibabalik ng undo at redo sa Maya ang dalawang hanay ng mga posisyon. Puwedeng magbago ang mga tupi at contact. Gumawa ng hiwalay na bersiyon ng simulasyon para ihambing ang galaw.

Sa script, basahin ang JSON na ibinalik ng `cmds.pyrRebindConstraint(constraint=node)`. Pagkatapos suriin ang sukat, ipasa ang `token` nito bilang argumentong `confirm` sa parehong command sa parehong frame. Muling sinusuri ang data bago mag-edit. Kapag luma na ang preview, suriin ulit.

## Suriin ang resulta o sanhi ng pagkabigo

Bilang lang ng mga substep sa bawat frame ang mababago kapag pumili ka ng kalidad. Pinananatili ang sariling mga halaga ng user. Puwede ring baguhin ang parehong attribute sa Attribute Editor. Kapag nabigo ang simulasyon, tinutukoy ng Manager ang mga kilalang uri ng error. Kung wasto pa ang mga orihinal na ID sa eksena, maaari kang tumalon sa iniulat na oras at bagay. Mananatiling nakakabit ang dating cache.

Pumili ng bersiyon ng pisikal na simulasyon sa **Cache** at i-click ang **Tingnan ang mga sukatan** para basahin ang mga opsiyonal na talahanayan ng contact at drive. Makikita ang pinakamalalaking error sa pagsunod, pinakamaliit na puwang matapos ibawas ang mga radius ng pagdikit, sakop at mga oras ng pagbitaw. Ihambing ang lawak sa rest frame na may timbang at ang RMS na tinimbang ayon sa lawak sa mga mesh na iba-iba ang densidad. Piliin ang rurok ng error o ang ipinintang timbang nito at gamitin ang **Piliin ang bahagi ng mesh** para makita ang vertex. Maaaring wala sa lumang talahanayan ang [mga kolum ng lawak at timbang](../../Docs/PhysicalJobs.md#drive-coverage). Sa Hold, sinusukat ng [paglihis na kahilera ng ibabaw at layo ng pag-angat mula rito](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) ang pinapayagang galaw kaugnay ng gumagalaw na target. Puwedeng hanapin nang magkahiwalay ang bawat positibong rurok. Maaaring walang ganitong sukat sa mga lumang talahanayan. Gamitin ang **Sukatin ang napiling saklaw** para suriin lang ang paghawak o pagbitaw. Kung may mga sample na bahagya ang lakas at mayroon ding buong lakas sa iisang channel, makikita nang hiwalay ang pinakamataas na sukat sa buong lakas. Para sa pinagsamang bersiyon, buksan ang **Agwat sa pagitan ng mga damit… → Mga sukatan ng driver bawat damit…** para hanapin ang orihinal na vertex sa alinmang damit. Mga sample ito ng solver sa magkakahiwalay na oras. Hindi gumagawa ng bagong cache frame ang pagpunta sa isang subframe. Ang mga CSV file ay mga tala para sa pagsusuri at hiwalay sa pagpapatunay ng cache ng mga posisyon. May [tala ng contact](../../Docs/ContactRecording.md) ang mga bagong pisikal na simulasyon na may collider. Nasa tala ang mga target at naobserbahang posisyon sa buong frame.

Gamitin ang **Tingnan ang mga collider** sa **Cache** para suriin sa Viewport 2.0 ang bersiyong **nakakabit**. Makikita sa button kung aling bersiyon ang pinagmulan ng rekord. Pumili ng collider at isang buong frame. Magenta ang animation gaya ng nakuhang sample sa simulasyon. Cyan ang nakalkulang ibabaw. Dilaw ang mga guhit ng diperensiya mula target hanggang nakalkulang posisyon. Maaari mong pahabain ang mga ito. Nasa tunay na sukat pa rin ang dalawang ibabaw at ang iniulat na pinakamalaking halaga sa mm. Sa dalawahang tanaw, hati sa dalawang ibabaw ang bawat gilid. Gamitin ang **Pinakamalaki lang** para ihiwalay ang pinakamalaking vector. Pindutin ang **Q** para lumabas. Wasto pa rin ang resulta ng tela kahit kulang o sira ang data ng contact.

## Magpinta ng mapa ng timbang

Gamitin ang **Pyrrha > Paint Weights** para piliin ang **Pagsunod sa animation** o isang constraint ng aktibong damit. Kasama sa bawat entry ang pangalan ng node at ang nakakabit na target kung mayroon. Puwede ring gamitin ang **Ipinta ang mga timbang** sa pahinang **Mga constraint**. Pansamantalang ipinapakita ng tool ang mga timbang sa iba’t ibang antas ng kulay abo sa ibabaw ng output ng simulasyon sa Viewport 2.0. Hindi nito binabago ang color set, materyal o kasaysayan ng pagbuo ng mesh.

- Ipinapakita ng panlabas na singsing ang radius sa cm. Buong opacity ng brush ang gamit sa loob ng panloob na singsing. Humihina ang bisa sa kahabaan ng mga gilid mula sa tatsulok na tinamaan. Gamitin ang **Mga napiling vertex lang** para ang ma-edit lang ay mga vertex na pinili sa damit na ito bago buksan ang tool.
- Pumili ng pagpapalit, pagdaragdag ng positibo o negatibong halaga, o pagpapakinis. Pinakamalaking sakop sa bawat vertex ang ginagamit sa isang hagod. Hindi paulit-ulit na naglalapat ng pintura sa parehong bahagi ang mabagal na paggalaw.
- I-drag para sa preview at bitawan para maitala ang isang hagod na puwedeng i-undo. Kinakansela ng **Esc** ang kasalukuyang hagod. Isinasara ng **Q** ang tool at ibinabalik ang seleksiyon. Lumipat ng channel sa Manager. Suriin uli ang kasalukuyang cache pagkatapos magbago ng timbang. Isinasara rin ng pagsisimula ng pagrekord ang tool.
- Sa output lang ng simulasyon maaaring pumili. Ihiwalay sa tanaw ang bagay para walang humarang na ibang hugis sa eksena.

## I-wrap ang mesh na ipinapakita

Pumili ng hiwalay na polygon mesh at i-bind sa tela gamit ang `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Ginagamit sa resulta ang pagkakasunod ng mga vertex, UVs, shading group at animation ng target. Itinatakda sa simula ng simulasyon ang katapat ng bawat vertex. Palaging suriin ang puwang sa panghuling mesh. Tingnan ang [Pag-wrap ng hiwalay na display mesh sa Maya](../../Docs/MayaWrap.md) para sa mga command, limitasyon at pagpapatunay.

## I-export ang mga serye ng pagbabago ng hugis

Gamitin ang **Pyrrha > Export Deformation…** o ang pahinang **Output** sa Physics Manager. I-export ang hugis ng telang may nakakabit na cache o ang display shape nito kasama ang hindi nagbabagong mga index ng polygon at UV, triangulation sa bawat sample, mga transform at opsiyonal na bind input. Nasa [gabay sa sequence](../../Docs/Sequence.md) ang mga command ng Maya, tuntunin ng pagsusuri, ayos ng binary data at hiwalay na Python reader. Tinatalakay sa [gabay sa Alembic](../../Docs/Alembic.md) ang conversion at hiwalay na pagbasa muli gamit ang Python interpreter na kasama ng Maya 2022 o 2025. Gamitin ang `Tools/Preview-Alembic.ps1 -MayaVersion 2022` o `Tools/Preview-Alembic.ps1 -MayaVersion 2025` para suriin ang isang na-verify na output o paghambingin nang magkatabi ang dalawa nang hindi nilo-load ang module ng Pyrrha para sa Maya.

## Pagsubok sa pag-angat ng laylayan

Kapag naka-install na ang native worker, itakda ang `MAYA_MODULE_PATH` sa folder ng inihandang module at ang `PYRRHA_TEST_PROJECT` sa isang pansamantalang proyekto. Patakbuhin ang `Tests/Maya/hem_demo.py` sa mayapy ng Maya 2022 o 2025. Awtomatikong bumubuo ang script ng jersey na may skinning, katawan at animated na proxy ng palad. Sa karaniwang setting, bawat pagpapatakbo ay gumagawa ng apat na binary na eksena sa `scenes/HemLift_<id>` at katumbas na folder sa `data` na may listahan ng gawain at mga sukat. Ginagamit sa karaniwang pagsubok ang 30 fps, anim na substep bawat frame at 4000 na ratio ng lakas sa paggalaw ng katawan. Para sa eksenang ito ang mga setting na iyon.

Sa frame 87, ihambing ang eksena ng pag-angat sa eksenang ipinagpaliban ang pagbitaw. Sa ikatlong bersiyon, saklaw lang ng brush ang binago. Sinusuri ng script ang magkaparehong target sa lahat ng substep, galaw matapos bumitaw, pagsubaybay sa contact, checksum ng mga frame at playback sa mga muling binuksang eksena. Patakbuhin ang `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` o `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` para sa katumbas na mga larawan ng viewport. Gamitin ang parehong command kasama ang `-Suite ContactView` sa demo na may apat na eksena para subukan ang display, paghihiwalay ng error at paglilinis pagkatapos.

Para sa mas siksik na mesh, idagdag ang `--segments 4 --pair` sa pagtawag sa mayapy. Hinahati ang bawat gilid ng rest shape sa apat na bahagi, kaya may 12462 vertex sa karaniwang profile. Pinapatakbo ang malayang bersiyon at ang bersiyong may pag-angat. Gamitin ang `--method mas` para piliin ang MAS sa lahat ng bersiyon ng bagong demo. Nananatili ang ID ng mga orihinal na vertex ng damit. Naikukumpara ang mga input dahil sinusubaybayan ang pinagmulan ng mga tatsulok, ini-interpolate ang mga timbang ng skin at kuwelyo at may sariling mga index ang UVs. Sinusukat ang epekto ng brush sa bawat bagong ibabaw pagkahupa ng galaw. Suriin ang sakop bago ihambing ang galaw. Kung may nvidia-smi, kasama sa ulat ng oras ang mga sample ng paggamit ng memory **sa buong device**.

Patakbuhin ang `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` gamit ang hiwalay na instalasyon ng Python na may [NumPy](https://numpy.org/). Inihahambing ng opsiyonal na pagsusuri ang magkakahiwalay na simulasyon. Sinusukat din nito ang galaw sa loob ng tatsulok ng di-gaanong siksik na mesh gamit lang ang resulta ng simulasyon sa mas siksik na mesh. Walang kasamang NumPy ang proyektong ito at hindi rin nito nilo-load ang NumPy sa Maya.

## Karagdagang pagsusuri

- Gumagamit ang mga pagsubok sa interface ng worker ng hiwalay na Python 3.7+ interpreter at ng karaniwang library nito. Hindi ito kailangan sa build na may `-DBUILD_TESTING=OFF`.
- Sinusukat ng opsiyonal na programang `ClearanceProbe <job directory> <new.csv> [stride]` ang distansiya ng contact sa mga naka-save na buong frame kung may data para sa dalawang ibabaw. Isa-isang sinusuri ang ibinalik na mga pares ng ID ng tatsulok.
- Gumagawa ng pansamantalang mga subproject ang mga pagsubok ng Maya. Saklaw ng CTest ang scene graph, pagkuha ng sample, pagtugon sa mga error, asynchronous na pagpapatakbo at direktang pagbasa sa anumang frame.
- Para sa opsiyonal na pagsubok ng GUI, magbukas ng bagong proseso ng PowerShell at patakbuhin ang `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` o `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Magbubukas at magsasara ito ng sariling session ng Maya. Ulitin gamit ang `-Scale 1.5` para suriin ang pinalaking display. Gamitin ang `-Suite Languages` para subukan ang lahat ng wika ng panel, makikitid na layout at naka-save na kagustuhan. Gamitin ang `-Physics -Suite Environment` para subukan ang grabidad, mga kontrol ng contact at paghahambing sa naitalang setting. Idagdag ang `-Physics` sa buong hanay para isama ang CUDA at playback ng contact. Idagdag ang `-Suite Paint` para sa tunay na input ng Viewport 2.0, overlay at pagsusuri ng malalaking mesh. Nananatili sa pansubok na proyekto ang mga log at larawan.
- Patakbuhin ang `Tests/Maya/benchmark.py` sa mayapy ng Maya 2022 o 2025 na nasa `MAYA_MODULE_PATH` ang inihandang module. May opsiyonal na argumento para sa pangalan ng bagong JSON file ng ulat. Sinusukat nito ang tagal ng pagsusuri sa 100000 punto, kasama ang I/O ng host.

## Pagkakaayos ng source code

- Ang `Source/CPP/PyrrhaCore` ay C++ code na ginagamit ng dalawang build at hindi nakadepende sa host.
- Ang `Source/CPP/PyrrhaWorker` ay hiwalay na programang binubuo nang walang Maya.
- Ang `Source/CPP/PyrrhaBake` ang gumagawa ng pagsusuri sa CPU, linear na PNG output at pag-verify ng mga file nang pangkatan.
- Ang `Source/CPP/PyrrhaUipc` ay opsiyonal na C++20 adapter para sa native na simulasyon sa CUDA.
- Ang `Source/CPP/PyrrhaMaya` ay adapter ng Maya SDK na binubuo nang walang mga library ng solver.
- Nasa `Source/Python/pyrrha_physics` at `Source/MEL` ang mga script at template ng Maya.
- Para sa pagpakete ng module, mga patakaran ng build at mga pagsusuri ang `Packaging`, `cmake` at `Tests`.

## Source code mula sa ibang tagagawa

Iisang header ang kasama para sa [JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0). Ini-install sa folder ng mga lisensiya ng module ang [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) nito.

Nakatakda ang partikular na bersiyon ng [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) bilang Git submodule para sa opsiyonal na CUDA worker. Kunin ang bersiyong iyon gamit ang sumusunod na command.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Hindi kasama ang libuipc sa inihandang module. Saklaw pa rin ng orihinal na [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) at mga tuntunin ng bawat file ang source code nito. Kabilang dito ang MPL-2.0 para sa eigensolver na hango sa Eigen. Hiwalay na kailangan ang Maya SDK.
