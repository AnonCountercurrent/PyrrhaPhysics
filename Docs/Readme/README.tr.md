# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Türkçe | [Tüm diller](README.md)

Yüksek doğrulukta kumaş animasyonu ve çevrimdışı üretim süreçleri için GPU hızlandırmalı, açık kaynaklı bir fizik simülasyonu altyapısı.

Maya 2022 ve 2025 tanılama modunda animasyondan örnekler alır, bağımsız bir hesaplama süreci başlatır, sonuçları doğrular ve projeye göre tanımlanan yollardan önbellekleri oynatır. Tanılama modülü, doğrulama için noktaları önceden bilinen bir miktar kadar kaydırır. Her iki varsayılan derleme de CUDA veya fizik kitaplığı gerektirmeden çalışır.

## Windows’ta ZIP dosyasından kurulum

Ortak ZIP dosyasını Maya 2022 ve 2025 için bir kez kurmanız yeterlidir. Maya’yı kapatın ve önceki PyrrhaPhysics kurulumlarını modül arama yollarının dışına taşıyın. Tek bir ZIP dosyasından `PyrrhaPhysics.mod` dosyasını ve `PyrrhaPhysics` klasörünü doğrudan `Documents\maya\modules` dizinine çıkarın. Maya’yı açıp eklenti yöneticisinden `PyrrhaMaya` eklentisini yükleyin. Maya 2022’de Python 3 kullanın.

## Bir çekimi inceleme ve düzeltme

- **Simülasyon** sekmesinde her çarpıştırıcının kendiyle temasını ve başlangıç aralıklarını denetleyin. [İki giysiyi birlikte simüle ederken](../../Docs/Layers.md) her biri için ayrı malzeme ve çarpıştırıcıyla ayrı sürtünme katsayısı belirleyebilirsiniz. Parmak ucunun girişini, çıkışını ve iki yanında kalan boşluğu **Giriş kesiti ve hedefler…** ile inceleyin. Sürtünme sıfır olsa bile normal yönündeki temas korunur.
- **Kısıtlar** sekmesinde **Çek ve bırak…** ile kavrama erişimini, ağırlıkları, durağan durumdaki ağırlıklı alanı ve etki gücü anahtarlarını inceleyin. **Şeridi aşamalı bırak…** ile durağan şeridin yay uzunluğuna göre bölümler tanımlayın. **Çek ve bırak…** penceresindeki [Kavrama net aralığı…](../../Docs/ShotReview.md#grip-clearance), ağırlık boyadığınız köşeleri kayıtlı çarpıştırıcıyla karşılaştırır. Ağırlıkları değiştirmeden önce aralık ve kumaşın yönüne göre daralttığınız kavrama bölgesini önizleyin. Yeni bir Goal kanalında **Simülasyon pozunu al…** komutu, bağlı fizik simülasyonu sonucundan sonraki simülasyonda kullanabileceğiniz düzenlenebilir bir hedef kopyalar. **Simülasyon** sekmesindeki **Şerit ön ayarı**, tüm simülasyon grubu için sıkı yakınsamayı, MAS ve hız tahminini etkinleştirir. Önceki sürümü saklayın ve bıraktıktan sonra serbest ucun şeklini karşılaştırın.
- **Aktarım** sekmesinde [son ağı denetleyin](../../Docs/ShotReview.md) ya da yalnızca seçili köşeleri veya yüzleri inceleyin. **Görünümdeki noktaları incele…** etkin kameranın kırpma mesafelerini gösterir. Poz düzeltmesi için bağımsız bir önizleme oluşturabilir veya UVs, malzemeler ve sıfır ağırlıklı noktalar arasında karşılaştırma yapabilirsiniz. Poz düzeltmesini dışa aktarmadan önce etkilenen kare aralığının tamamında bütün ağı denetleyin. Çıktıdaki örnekleri geri okumak için **Çıktı** sekmesinde **Son diziyi nokta nokta denetle…** seçeneğini kullanın.
- **Önbellek** sekmesinde [girdilerin ilk kez nerede farklılaştığını bulun ve işlem sürelerini inceleyin](../../Docs/Timing.md). **En çok yineleme yapılan alt adıma git** komutuyla en çok Newton yinelemesi yapılan alt adıma gidin. Durağan durumdan standart başlangıçta her alt adım için sınır 100 yinelemedir. Toleransı değiştirmeden sınırı artırmak için **Simülasyon** sekmesinde **En çok 320 yineleme** seçeneğini işaretleyin. **Sıkı yakınsama** etkinse zaten 320 yinelemeye izin verilir. Simülasyon girdileri değiştiğinde simülasyonu baştan çalıştırın. Yalnızca görünür geometri değiştiyse görünür ağı yeniden denetleyip bu ağdan üretilen çıktıları güncelleyin.
- Düzenlemeden önce [inceleme araçlarını](../../Docs/Inspections.md) kullanın. **Kavrama tanısı…** bağlı sürümdeki her noktanın hatasını gösterir. **Yerel sıklaştırma önizlemesi…** eklenen köşelerin dağılımını karşılaştırır. Dikişten önce **Eşleşme önizlemesi…**, kayıtlı dikiş için **Eşleşmeleri gör…** seçeneğini kullanın. **Yerel katman sırası…** belirttiğiniz dış yönde bir bölgeyi denetler. Önizleme ağı ve dikişleri korur. Gönderim izni hâlâ başlangıç kontrolüne bağlıdır.

## Windows x64 üzerinde derleme

CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) veya daha yeni bir sürümünü ve Visual Studio C++ masaüstü geliştirme araçlarını kullanın. Komutları deponun kök dizininde PowerShell ile çalıştırın.

### 1. Bağımsız hesaplama süreci (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya modülü

Maya 2022 veya 2025 ile birlikte SDK başlık dosyaları ve içe aktarma kitaplıkları gerekir. Maya varsayılan konuma kurulmadıysa geçerli kabukta `MAYA_LOCATION_2022` veya `MAYA_LOCATION_2025` değişkenini ayarlayın.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Bağımsız hesaplama sürecini bir kez derleyin. Kullandığınız her Maya sürümü için ilgili komut bloğunu çalıştırın. Her `.mll` dosyasını kendi modül dizinine yükleyin.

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

Python betiklerini düzenledikten sonra her iki modülü de güncellemek için `./Tools/Install-MayaScripts.ps1` komutunu çalıştırın. Yalnızca Maya 2025'i güncellemek için `-MayaVersion 2025` ekleyin.

Maya hızlı denetimi, hazırlanan eklentiyi `mayapy` ile yükler, kaldırır ve yeniden yükler. Ardından eklentinin sürümünü kurulu hesaplama sürecinin sürümüyle karşılaştırır. Mevcut bir Maya projesiyle sınamak için `maya2022` veya `maya2025` yapılandırılırken `-DPYRRHA_TEST_PROJECT="<project root>"` seçeneğini belirtin. Bu dizinde `workspace.mel` bulunmalıdır.

Modülü etkileşimli olarak denemek için başlatmadan önce mevcut Maya oturumunda `build/stage/2022` veya `build/stage/2025` yolunu `MAYA_MODULE_PATH` değişkenine ekleyin. Maya içindeki Python Script Editor penceresinde şu kodu çalıştırın.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Etkileşimli Maya oturumunda `PyrrhaMaya` yüklendiğinde diğer araçlar Python ile `maya.cmds.pyrrha_physics_tools()` veya MEL ile `pyrrha_physics_tools;` komutunu kullanarak Physics Manager panelini açabilir ya da öne getirebilir. Komut parametre almaz.

Alternatif olarak `./Tools/Open-Maya2022.ps1 -Project "<project root>"` veya `./Tools/Open-Maya2025.ps1 -Project "<project root>"` komutuyla hazırlanan modülü ve Physics Manager panelini ayrı bir Maya oturumunda açabilirsiniz. Projedeki güvenilir bir sahneyi açmak için `-Scene "scenes/example.mb"` ekleyin. Sahne belirtilen kamera dönüşüm düğümünü içeriyorsa kayıtlı görünümü `-Textured -Camera PortraitCam` ile açabilirsiniz. Bu oturumun dili için bir [panel dili kodu](../../Docs/Localization.md) belirtin. Örneğin `-Language zh-TW` kullanabilirsiniz. Sahnenin oynatma aralığında bir tam kareyi incelemek için `-Frame 60` ekleyin. Sahnedeki ışıkları görünüm alanında kullanmak için `-SceneLights` ekleyin. Koyu renkli kumaşlarda Maya 2022 varsayılan renk ayarlarıyla `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` seçeneğini deneyin. Bu seçenekler yalnızca görünüm alanını etkiler. `-Check` ile yükleme ayrı bir test sürecinde doğrulanır ve süreç sona erer.

Eklenti yüklendiğinde Maya içindeki **Custom** rafına bir **Pyrrha** düğmesi eklenir. Kırmızı simgeye tıklayınca **Pyrrha > Physics Manager** ile aynı panel açılır veya zaten açıksa öne gelir. Etkin raf seçili kalır. Custom rafını kaldırdıysanız menüyü kullanın.

#### Panel dili

**Pyrrha > Physics Manager** panelini açın. Üstteki dil listesinde basitleştirilmiş ve geleneksel Çince dahil [24 seçenek](../../Docs/Localization.md) bulunur. Panel ilk açılışta Maya arayüzünün dilini kullanır. Bu dil desteklenmiyorsa İngilizce açılır. Maya seçiminizi hatırlar. Dar bir alana kenetlenen panelde sekme adları kısaltılır veya sayfa seçici gösterilir. Tam adı görmek için imleci kısaltılmış sekmenin üzerine getirin.

Ayar, Physics Manager içindeki sekiz sayfa için geçerlidir. Tek kare uyarlama, klip önizleme, klip haritaları ve kıvrım katmanları pencerelerinin dili hemen değişir. Seçiminiz ve onay bekleyen sonuçlar korunur. Maya menüleri, Attribute Editor, ayrı araçlar ve arka plan sürecinin özgün iletileri başka bir dilde olabilir. Sahnedeki adlar, komutlar, önbellek yolları ve birim simgeleri değişmez.

### 3. İsteğe bağlı yerel süreç

Ayrı C++20 çözücüsü, CUDA testleri ve yalnızca geliştiricilere yönelik hazırlama işlemleri için [CUDA geliştirme derlemesi](../../Docs/CudaDevelopment.md) kılavuzuna bakın.

Yalnızca CPU kullanan [hareket inceleme aracı](../../Docs/Motion.md), yayımlanan önbelleklerde hareketin yatışmasını ve sonradan oluşan hareketleri ölçer. Seçili çıkış köşelerini de ölçüme dahil eder.

### 4. Poz dokuları

Fizik simülasyonu sonucunu bağladıktan sonra **Pyrrha > Bake Pose Maps…** seçeneğini kullanın. Bağımsız hesaplama süreci derlenirken [PyrrhaBakeWorker](../../Docs/PoseBaking.md) de kurulur. Araç, seçili simülasyon pozlarını inceler, karşılık gelen düşük poligonlu ağ için teğet uzayında normal haritaları ve risk maskeleri üretir ve yüzey sapmasını ölçer.

Doğrudan alıcı ağı tek bir karede uyarlamak için incelemeden sonra **Tek kareyi uyarla…** seçeneğini kullanın. [statik poz uyarlama](../../Docs/PoseFit.md) iş akışı kaydedilen hedefleri, kumaşın kendi yüzeyleri arasındaki açıklığı ve uyarlama hatasını denetler. En büyük sapmaları inceleyip Maya içinde bir blendShape oluşturulmasını onaylayın. İşlem geri alınabilir. Ayrıca [sürekli uyarlama süreci](../../Docs/FitClip.md), tek tek uyarlanmış karelerden oluşan bir aralığı yayımlayıp oynatabilir. İsteğe bağlı hareket denetimi tam karelerdeki uyarlamayı korur. Örneklenen pozların arasında kayıtlı hedeflere ve kumaşın komşu olmayan yüzlerine olan mesafeyi denetler. Alıcı ağın animasyonunu değiştirmeden [bir kare aralığını uyarlama, klibi yeniden açma ve Maya içinde inceleme](../../Docs/FitClip.md#motion-preview-in-the-manager) için **Klibi uyarla ve önizle…** seçeneğini kullanın. [uyarlanmış bir dizi için harita üretme ve sonucu önizleme](../../Docs/ClipMaps.md#maya-window) için **Klip haritaları…** seçeneğini açın. Malzeme bağımsız önizlemeye bağlanır ve bağlantı tek adımda geri alınabilir.

İki veya daha fazla RGB16 haritası hazırsa **Pyrrha > Normal Atlas…** komutunu kullanın. [Nötr pozu seçin](../../Docs/NormalAtlas.md#maya-window), katmanları inceleyin ve karıştırılmış normal ve risk haritalarının doğrulanmış dizisini dışa aktarın. Özgün proje içinde boş bir sahnede de atlas oluşturabilirsiniz. Maya dışa aktarılan dokuları 0001 ile başlayarak numaralandırır. Bildirim dosyası her sahne karesini dosya numarasıyla eşleştirir. Ayrıntılar için [dosya düğümünün zamanlaması](../../Docs/NormalAtlas.md#timing-a-maya-file-node) bölümüne bakın.

## Tanılamayı çalıştırma

Yerel modülü yukarıda gösterildiği gibi yükleyin. Y ekseninin yukarı baktığı bir projede örneği olmayan, düzenlenebilir tek bir üçgen ağ seçip **Pyrrha > Create Cloth** komutunu çalıştırın. Özgün animasyon ara giriş şeklinde kalır. Sonuç şekli aynı dönüşüm düğümünü kullanır. **Pyrrha > Physics Manager** panelinde sahnedeki bağlantıları, simülasyon aralığını ve önbellek listesini görebilirsiniz. Attribute Editor ile Physics Manager aynı çözücü düğümünü düzenler.

1. **Simülasyon** sekmesini açın, ilk ve son kare numaralarını tam sayı olarak girip sahneyi denetleyin. İki uç da aralığa dahildir.
2. Tanılamayı çalıştırın. Maya kareleri kısa adımlarla örnekleyip özgün zamanı ve seçimi geri yükler. Bağımsız süreç, başlangıçtan itibaren geçen her kare için dünya Y koordinatına 1 cm ekler. Kaynak ağ değişmez.
3. **Önbellek** sekmesinde istediğiniz sürümü bağlayın. Girdi ile önbellek arasında geçiş yapabilir veya bağlantıyı geri alabilirsiniz. Zaman sürgüsünü hareket ettirmek hesaplama sürecini başlatmaz. Yeni bir iş oluşturmadan özet değerini yeniden hesaplamak için girdileri karşılaştırın.

Aynı çözücüyü kullanan iki giysi için **Simülasyon** sekmesinde CUDA moduna geçin ve [başlangıç aralığını denetleyip ortak simülasyon başlatın](../../Docs/Layers.md#maya). Aralığın en dar olduğu yeri iki taraftan da incelemek için **Önbellek** sekmesinde sonuç çiftini bağlayın.

Kareler arasındaki kumaş hareketini incelemek için CUDA simülasyonundan önce kare başına en az iki alt adım ayarlayın ve **Alt adımları kaydet** seçeneğini açın. Tahmini depolama alanını denetleyin, ardından yeni **Alt adım oynatma ×N** sonucunu bağlayın. [Oynatma ve depolama](../../Docs/SubstepPlayback.md) bölümü hem tekli hem ortak işleri kapsar. Kayıt varsayılan olarak kapalıdır.

[Görünür ağ denetimi](../../Docs/ShotReview.md#inspect-the-last-visible-mesh) sırasında **Önbelleğe göre böl** düğmesine tıklayın. Kayıt anlarını denetlemek için **Aralıktaki konum** değerini 0% olarak bırakın. Her aralığın ortasını ve bir sonraki kayıttan hemen önceki anı incelemek için denetimi önce 50%, ardından 99% değerinde tekrarlayın. Varsayılan olarak kumaş önceki pozunu korurken animasyonlu nesneler hareket edebilir.

Birden fazla karşılaştırma ağı varsa **Aralık ölçülen nesne** alanında bir ağ seçin. **En küçük aralık** veya **Karşılaştırma yüzü** seçeneğini belirleyip **Zirveyi veya en küçük aralığı bul** düğmesine tıklayın. İlgili yüzü bulmak için **Geçerli örneğe git ve seç** komutunu kullanın. Ağı değiştirdiğinizde aynı taramanın sonuçları kullanılır.

Alt adım kaydı içeren bir sürüm bağlıyken **Önbellek** sekmesinde **Doğrusal interpolasyon** seçeneğini deneyin. Yeni bir simülasyon çalıştırmadan kayıtlı konumlar arasında doğrusal interpolasyon yapılır. Ortak sürümde iki giysinin modu birlikte değişir. Düz bir yol bir engelin içinden geçebilir. Temasları yeniden denetleyin. Bir sürümü bağlamak bu seçeneği kapatır. [Oynatma detayları](../../Docs/SubstepPlayback.md#between-recorded-poses)

Aynı kumaşın iki sonucunu **Önbellek → Önbellekleri karşılaştır…** ile karşılaştırın. Varsayılan olarak yalnızca tam kareler okunur. İki sürümde de gerçekten kaydedilen anları karşılaştırmak için [Ortak alt adımları karşılaştır](../../Docs/SubstepPlayback.md#compare-shared-substeps) seçeneğini açın. Örneğin kare başına 6 ve 8 alt adımlı kayıtlarda tam ve yarım kareler ortaktır. Grafikte bağlı önbelleği değiştirmeden eşiğin ilk aşıldığı anı ve en büyük sapmanın görüldüğü köşeyi bulabilirsiniz.

Önce tüm giysiyi karşılaştırın. Bağlı simülasyon çıktısında kavrama veya destek noktalarını seçip **Seçili noktaları kullan** düğmesine tıklayın. [yerel tepe noktalarını ve eşik aşımlarını](../../Docs/SubstepPlayback.md#compare-a-vertex-selection) görmek için yeniden karşılaştırın. Bir tepe noktasına gitmek kayıtlı seçimi değiştirmez. Seçimi değiştirmek için yeniden **Seçili noktaları kullan**, temizlemek için **Tüm ağı kullan** düğmesine tıklayın.

Sahne, `cache/pyrrha/<jobId>/` altında projeye göre tanımlanmış bir yol saklar. Projeyi taşırken dizinin tamamını birlikte taşıyın. Tekli işler sonunda `result.json` dosyasını oluşturur. [Ortak CUDA sonuçları](../../Docs/Layers.md) için grup dizinini ve iki giysinin dizinlerini bir arada tutun. Ortak `complete.json` dosyası iki sonucu birlikte yayımlar. Yarıda kesilen denemeler ayrı tutulur. `pyrCache.outStatus` alanında `cache`, `input` veya girdiye dönme nedeni görünür. Kimlik ya da üçgen sırası değişirse bağlantı engellenir. Sürümlere göre saklanan simülasyon parametreleri ve oynatma denetimleri için [simülasyon işi ayarları ve uyumluluk](../../Docs/PhysicalJobs.md) bölümüne bakın. Dosyalar eksikse veya kareler geçersizse animasyonlu girdiye dönülür.

**Geliştirme sürümü.** Düğüm türü kimlikleri geçicidir. Yalnızca gözden çıkarabileceğiniz test sahnelerini kullanın. Bir eklentiyi veya kalıcı varlıkları dağıtmadan önce Maya için atanmış kimlikler edinin. Maya uygulamasının doğrudan açabildiği bir proje yolu seçin. Bazı Windows yapılandırmalarında Maya 2022 ile işletim sistemi (OS) farklı kod sayfaları kullanır.

## Bir giysiyi simüle etme

Kurulum dizininde [isteğe bağlı CUDA hesaplama süreci](../../Docs/CudaDevelopment.md) bileşenini hazırlayın. **Kumaş oluştur** işleminden sonra yöneticiyi açın ve CUDA denetiminde bir aygıt göründüğünü doğrulayın. Sekiz sayfanın adları **Ayarlar**, **Malzemeler**, **Kısıtlar**, **Simülasyon**, **Önbellek**, **Aktarım**, **Çıktı** ve **Hata ayıklama** şeklindedir.

1. Aralığı belirleyip başlangıç karesine gidin. Oynatmayı girdiye geçirin. Bu karedeki şekil başlangıç yüzeyini tanımlar. Başlangıç hızı sıfırdır. Köşeleri tutarlı yönde sıralanmış, alanı sıfır olmayan üçgenler kullanın.
2. **Ayarlar** sekmesinde **Durağan kareyi bağla** düğmesine tıklayın. İşlem seçimi dikkate almaz. Topoloji değişmediyse sabit köşeler korunur. **Kısıtlar** sekmesinde kumaştaki bazı köşeleri seçip **Seçili köşeleri sabitle** düğmesine tıklayın. Bu köşeler durağan karedeki dünya konumlarına sabitlenir. Kumaşı animasyonlu hedefler veya diğer kısıtlar destekliyorsa köşeleri sabitlemeniz gerekmez.
3. Her kumaş yeni bir fiziksel malzemeyle başlar. **Malzemeler** sekmesinde sahnedeki bir malzeme düğümünü atayabilir, Attribute Editor içinde düzenlemeye başlamadan önce hangi giysilerin etkileneceğini görebilirsiniz. **Yalnızca bu giysiye özel yap** değerleri kopyalayıp yalnızca bu giysiyi kopyaya bağlar. Tek adımda geri alınabilir. **Farklı kaydet…** kullanılmayan bir kopyayı saklar. Ön ayarlar, ölçümlerle kalibre edilmemiş başlangıç değerleridir. Toplam kalınlığı kumaş üzerinde mm cinsinden ayarlayın. Yüzey yoğunluğu g/m², çekme parametresi Pa, eğilme rijitliği N·m cinsinden verilir. Bunlar ve kayma parametresi malzemeye aittir. Çözücü temas hesabında toplam kalınlığın yarısını kullanır.

   Bir kat izini korumak için listeden malzemeyi seçin. **Akış hızı** için 6/s, **Akma eğriliği** için 30/m ve **En fazla açı değişimi** için 85° değerlerini deneyin. Goal ile kat oluşturup anahtar karelerle etki gücünü sıfıra indirin. Akış hızı 0 olduğunda kumaş elastik kalır. **Akış süresi** için 0 seçilirse doğal açılar çekim boyunca değişebilir. İlk şekillendirmeden sonra açıları korumak için süreyi s cinsinden girin. [Eğilmede plastiklik](../../Docs/PhysicalJobs.md#bending-plasticity) için yamalı CUDA derlemesi gerekir.
4. İsterseniz ayrı bir animasyonlu üçgen ağ seçip **Çarpıştırıcı oluştur** komutunu kullanın. Başlangıçtaki boşluk, iki temas yarıçapının toplamından büyük olmalıdır. Hesaplama süreci her alt adımda esnek temas yüzeyini hedefe doğru yönlendirir. Yüzeyin hedefi ne kadar yakından izlediği ve örnekleme anlarında görünür ağa olan mesafesi denetlenir. Bu ölçümler örnekler arasında da yeterli boşluk olduğunu garanti etmez. **Ayarlar** sekmesinde bir çarpıştırıcı seçip yarıçapı mm cinsinden veya sürtünme katsayısını ayarlayın. Varsayılan katsayı 0.35 değerindedir. Sürtünmesiz temas için sıfır kullanın. Modeli silmeden kayıt dışında tutmak için **Etkin** işaretini kaldırın. **Ağı seç** komutu girdi ağını seçer. Normalde **Kendiyle temas** seçeneğini açık bırakın. Animasyonlu elin ağı sık dokuluysa çekim boyunca parmak aralarındaki boşluğu kontrol edin. Boşluk yeterliyse bu seçeneği yalnızca el çarpıştırıcısı için kapatabilirsiniz. Kumaşla temas, kumaşın kendiyle teması ve diğer çarpıştırıcılarla temas bundan bağımsızdır. Simülasyondan önce ve sonra çekim boyunca parmakların hareketini denetleyin.
5. **Simülasyon** sekmesinde **Kumaş hesabı · CUDA** seçeneğini belirleyin, sahneyi denetleyin ve simülasyonu çalıştırın. İstediğiniz sonucu **Önbellek** sekmesinde bağlayın. Eğilme rijitliği, kalınlık veya ortak parametreler değişirse yeni hareketi görmek için simülasyonu tekrarlayın. Eski sürümlere yeniden hesaplama yapmadan erişebilirsiniz. Kare değiştirmek kayıtlı sürümü güncellemez.

**Simülasyon** altında **Yer çekimi Y**, ortak düşey ivmeyi m/s² cinsinden ayarlar. Varsayılan değer -9.81 olup sıfır seçildiğinde yer çekimi devre dışı kalır. **Kendiyle çarpışma** seçeneğini yalnızca kumaşın kendi içinden geçmesi kabul edilebiliyorsa kapatın. Dış temaslar açık kalır. Bu ayarlar ve çarpıştırıcı ayarları simülasyon boyunca sabit kalır. **Ön koşullandırıcı** için varsayılan yöntem köşegendir. Büyük ağlarda MAS seçimi simülasyonu hızlandırabilir. Hazırlık süresi uzayabilir ve kıvrımların biçimi değişebilir. **Önbellek** listesinde her sonuç için kaydedilen yöntem görünür. **Önbellek** görünümü, geçerli ayarlar değişse bile kayıttaki yarıçapı ve sürtünmeyi gösterir. Eski sürümler oynatılabilir. Yeni kayıtlarda doğrusal sistem çözülürken daha sıkı bir tolerans uygulanır. Bu nedenle girdi denetimi önceki çözücü ayarlarını güncelliğini yitirmiş olarak işaretler. Ayrıntılar için [fizik simülasyonu görevleri](../../Docs/PhysicalJobs.md) bölümüne bakın.

**Simülasyon → Hız tahmini** için varsayılan seçenek **Otomatik · Büyük ağlar**. Tahmin, simülasyonda en az 32768 kumaş köşesi olduğunda çalışır. Ortak simülasyonda iki giysinin köşeleri birlikte sayılır. Çarpıştırıcıların köşeleri sayılmaz. Grubun tamamında varsayılanı değiştirmek için **Her zaman açık** veya **Her zaman kapalı** seçeneğini kullanın. **Her zaman kapalı** ile çözücü eski çalışma biçimine döner. Tahmin için [yamalı CUDA derlemesi](../../Docs/CudaDevelopment.md#velocity-prediction) gerekir. Alt adım sayısı ve toleranslar değişmeden yineleme sayısı azalabilir. Bazı kıvrımların yeri değişebilir. Sonucu seçmeden önce **Önbellek** sekmesinde sürümleri karşılaştırın.

Ortak kare aralığını, alt adım sayısını ve çarpıştırıcıları tek bir çözücü yönetir. Belirli bir giysinin simülasyonunu başlatıp incelemek için giysiyi sahnede veya Physics Manager listesinden seçin. Varsayılan olarak her giysi ayrı hesaplanır. İki giysi için **İkisini simüle et…** komutunu kullanın. Fiziksel malzemeler render sırasında kullanılan gölgelendiricileri etkilemez.

## Yer çekimi altında başlatma

**Durağan kareyi bağla** işleminden sonra etkin giysi için **Simülasyon → Başlatma** ayarını seçin. **Standart** modu sabit köşeler, yumuşak hedefler veya dikişlerle her zamanki gerilimsiz başlangıcı korur. Vücuda yaslanan bir giysi için başlangıç şeklini, malzemeyi, hareketi ve yer çekimini değiştirmeden iki ayrı CUDA simülasyonu çalıştırın.

1. Çarpıştırıcıyı etkinleştirin. **Yalnızca temas** için köşe sabitlemelerinin ve yumuşak hedeflerin tümünü kaldırın, ardından dikişleri kapatın. Böylece temas içeren gerilimsiz bir karşılaştırma sonucu elde edersiniz.
2. **Sarkmasız** seçeneğini kullanın. **İlk desteği denetle…** ile aralıkları denetleyip aday köşeleri seçin. Kendiyle temas açıksa yakın katmanları **Kumaşın en yakın yüzlerini seç** ile inceleyin. Boşluk payı sıfır veya negatif olan çiftleri ayırın. Simülasyonu yeniden çalıştırın. Hesaplama süreci ilk adımdan önce iç gerilmeyi bir kez hesaplar. Başlangıç konumları ve kütle değişmez. Destek uzaklaştığında serbest köşeler kayabilir, yükselebilir ve düşebilir.
3. Her sürümü sırayla **Önbellek** sekmesinde bağlayın. **Simülasyon ölçümleri** bölümünü inceleyin ve tepe değerinin bulunduğu satırda **Ağ bileşenini seç** komutunu kullanın. Girdileri değiştirdikten sonra malzeme durumunu güncellemek için **Girdileri kontrol et** komutunu çalıştırıp simülasyonu tekrarlayın.

Birbirine bağlı olmayan her parça ayrı ayrı desteklenmelidir. Gövdenin desteklediği temas noktalarında başlangıç mesafesi, yarıçapların toplamından büyük olmalı ve aradaki fark 0.5 mm değerinden küçük olmalıdır. Hesap yalnızca yüzeye dik basma kuvvetlerini dikkate alır ve sürtünmeye dayanmaz. **Sarkmasız** modunda köşeleri doğrudan sabitlemek de mümkündür. Ortak simülasyon için **Standart** seçeneğini kullanın. Ayrıntılar için [kurulum, tanılama ve sınırlar](../../Docs/SagFree.md) bölümüne bakın.

Yeni **Sarkmasız** simülasyonlarında, başlangıç gerilmesinin kenar uzunluğunun karesine bağlı pozitif terimleri hareket sırasında örtük olarak entegre edilir. Eski **Sarkmasız v1** önbellekleri oynatılabilir. Yeni yöntemi kullanmak için simülasyonu yeniden çalıştırın.

## Sabit köşeleri yönetme

**Kısıtlar** sayfasının üst kısmındaki **Sabit köşeler** bölümünde geçerli kumaşın sabit köşe sayısı gösterilir. Kümeyi Maya içinde incelemek için **Sabit köşeleri seç** düğmesine tıklayın. Seçimi değiştirin ve tüm kümeyi yenisiyle değiştirmek için **Seçimle değiştir** düğmesine tıklayın. **Sabitlemeyi kaldır** tüm sabit köşeleri serbest bırakır. Her iki işlem de geri alınabilir. Durağan kare, girdiyi izleme ağırlıkları ve kısıt düğümleri değişmez. Topoloji değişirse eski sabitlemeleri kaldırın, yeni durağan pozu bağlayın ve köşeleri yeniden seçin. Değişiklikleri önbellekte görebilmek için simülasyonu tekrarlayın.

Maya içinde Python kullanırken yalnızca durağan kareyi bağlamak için `cmds.pyrBindRest(cloth=cloth, restOnly=True)` çağrısını kullanın. `cmds.pyrSetFixedVertices(cloth=cloth)` sabit köşe kümesini geçerli seçimle değiştirir, `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` ise kümeyi temizler. Uyumluluk için eski `pyrBindRest` çağrısı durağan pozu bağlayıp seçili köşeleri aynı anda sabitlemeye devam eder. `noFixed=True` seçeneği eskisi gibi bağlama sırasında tüm köşe sabitlemelerini kaldırır.

## Kısıtları canlandırma

**Kısıtlar** sekmesini veya **Pyrrha > Create Constraint** menüsünü açın. Kumaştaki köşeleri seçin, ardından kısıt türünü belirleyin.

- **Pin · Esnek sabitleme** için başlangıç gücü 1 değerindedir. Noktaları oluşturma anındaki dünya konumlarına yakın tutar. **Kısıtlar** sekmesinde sabitlenen köşeler önceliklidir.
- Başlangıç gücü **Attach · Bağlama** için 1, **Grab · Kavrama** için 0 değerindedir. Her iki durumda da örneği olmayan bir locator, dönüşüm düğümü veya eklem seçin ve **Seçimi kullan** düğmesine tıklayın. Hedefi başka bir zamanda seçseniz bile bağlama için oluşturma karesindeki dönüşümü kullanılır. Her köşe kendi ofsetini korur. Geçerli bir önceki önbellek görüntüleniyorsa bağlama konumları görünen pozdan alınır. Grab için **Kavrama sertliği çarpanı** yalnızca bu kavramanın sertliğini 1 ile 4 arasında bir katsayıyla çarpar. Yüksek değerler uzamayı ve geri sıçramayı artırabilir. **Çek ve bırak…** penceresinde bir [bırakma yöntemi](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) seçin. İkinci dereceden ve kübik azalmada çekme etkisi daha erken hafifler. **Simetrik azalma (S eğrisi)** ile etki gücü iki uçta yavaş, ortada en hızlı değişir. Bıraktıktan sonraki geri sıçramayı denetleyin. Varsayılan olarak sonraki anahtar kareler kumaşı yeniden çekebilir. Kalıcı olarak bırakmak için **Bıraktıktan sonra F… karesine kadar gücü sıfırda tut** seçeneğini kullanın. Yazma aralığı simülasyonun sonuna kadar uzar. Değiştirmeyi yeniden etkinleştirmeden önce aralığı denetleyin. Geri alma önceki anahtar kareleri geri yükler. Yeni hareketi görmek için simülasyonu tekrarlayın.
- **Goal**, bağımsız bir animasyonlu üçgen ağdaki aynı numaralı köşeleri izler. Kumaş köşelerini seçin, Goal oluşturun, ağı seçip **Seçimi kullan** düğmesine tıklayın. Köşe numaraları ve üçgen sırası aynı olmalı. Her alt adımda hedefin dünya konumları bağlama ofseti olmadan doğrudan kullanılır. Her şekil için ayrı bir Goal oluşturun, ağırlıklarını boyayın ve etki gücünü anahtar karelerle ayarlayın. Çakışan yumuşak hedeflerin etkileri toplanır. Yeşil çizgiler hedef köşeleri gösterir.
- **Surface · Yüzey bağı** topolojisi farklı olsa bile bağımsız bir animasyonlu üçgen ağı izler. Kısıtı seçili kumaş köşelerinde oluşturun, ardından **Seçimi kullan** ile ağı seçin. İlk aralık korunur. Gerekirse **Normal doğrultusunda ofset** değerini mm cinsinden ayarlayın. **Kayma yarıçapı** değeri 0 ise hedef, bağlama noktasıdır. Pozitif bir değer, yerel teğet doğrultusunda izin verilen hareket mesafesini mm cinsinden belirtir. Yeşil halkalar yumuşak geri çağırma kuvvetinin devreye girdiği sınırı gösterir. Eğri yüzeylerde küçük yarıçaplar kullanın ve temas için ayrı bir çarpıştırıcı ekleyin. [Yüzeye bağlama ve kayma](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · Tek yönlü destek** için başlangıç gücü 0 değerindedir. Yerel +Y ekseni serbest tarafa bakan rijit bir denetleyici seçin. Her noktanın bağlama anındaki yüksekliği denetleyicinin öteleme ve dönme hareketini izler. Yana kayma ve yukarı ayrılma serbesttir. **Çek ve bırak…** ile istenen poza kadar etki gücünü kademeli olarak artırın ve son kareye kadar koruyun. Silüeti inceleyin ve temas için ayrı bir çarpışma geometrisi kullanın. [Hareketli etek ucunu destekleme](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Animasyon izleme** seçili bölgeyi animasyonlu girdi ağına göre hareket ettirir. Seçime veya giysinin tamamına ağırlık atayıp etki gücünü ayarlayın.

Pin, Attach, Grab, Goal, Surface veya Hold için **Kuvveti duraklat** seçeneğini açarak her adımı sıfır etki gücüyle kaydedin. Animasyon eğrisi, ağırlıklar, hedef hareketi ve temaslar korunur. Soluk alanda kayıtlı değer görünür. Bu değeri yeniden kullanmak için işareti kaldırın. Her karşılaştırma için girdiyi tekrar denetleyip yeni bir simülasyon çalıştırın. Ayar `pyrConstraint.muteStrength` olarak kaydedilir ve geri alınabilir. Kaydın tamamına uygulanır. Belirli bir karede bırakmak için eğriyi kullanın.

Etki gücüne anahtar kare eklemek için **K** düğmesini kullanın. Güç zaten animasyonluysa panelde değeri değiştirdiğinizde geçerli kareye anahtar eklenir. Eğriyi Maya içindeki Graph Editor ile düzenleyin. Sıfır güç hedefi serbest bırakır ve simülasyondaki hızı korur. Statik ağırlıklar ve örneklenen etki güçleri [0, 1] aralığındadır. Çarpımları yumuşak konum kısıtının enerjisini ölçekler. Aynı noktayı etkileyen hedeflerin katkıları toplanır. Her hedefin izleme hatasını `drives.csv` dosyasında denetleyin. Çözücü her alt adımda örnek alır. Üçgen sıralamasındaki değişiklikler yeniden bağlama ve yeni ağırlıklar gerektirir. Fırça veya eğri düzenlemeleri simülasyonu başlatmaz.

### Kumaş parçalarını dikme ve dikişi açma

**Kısıtlar → Stitch · Dikiş** veya **Pyrrha > Create Constraint > Stitch…** seçeneğini açın. Açık bir kenar zinciri seçip **A tarafını kaydet** düğmesine tıklayın. İkinci zinciri seçip **B'ye dik** düğmesine tıklayın. Tek bir tutturma dikişi için her iki taraftan birer köşe seçin. Varsayılan olarak nokta sayıları eşit olmalı. Sayılar farklıysa dikişi oluşturmadan önce **Yay uzunluğuna göre eşleştir** seçeneğini etkinleştirin. İki tarafın ortak noktası olmamalı. **Hata ayıklama** sekmesinde mavi çizgileri denetleyin. Birbirlerini kesiyorlarsa **B tarafını ters çevir** seçeneğini kullanın.

İplikler yalnızca çeker. **Serbest uzunluk** değeri mm cinsindendir ve kumaşın kendiyle teması açıkken kalınlığını hesaba katar. **Gecikme** simülasyon başlangıcından itibaren sayılır. **Sıkma** sıkmayı denetler, **Fermuar** ise sıkmayı dikiş boyunca dağıtır. **Fermuar** negatifse sıra tersine döner. **Tutma** için pozitif bir değer girerseniz dikiş kapandıktan bu kadar kare sonra açılır. Sıfırda dikiş kapalı kalır. Ağın özgün topolojisi korunur. Düzenlemeden sonra simülasyonu tekrarlayın. İki giysiyi birbirine dikmek için **İkisini simüle et…** seçeneğini kullanın. İki giyside de eğilme plastikliğini aynı ayarlayın, kendiyle teması açın ve başlangıç yöntemi olarak **Standart** seçeneğini kullanın. Ayrıntılar için [dikiş ayarları ve komut](../../Docs/PhysicalJobs.md#stitching) bölümüne bakın.

### Oynatma sırasında kısıtları gösterme

**Hata ayıklama** sekmesinde etkin giysi için **Görünümde kısıtları göster** seçeneğini açın. Standart bir Viewport 2.0 paneli kullanın. Boyama aracını açmadan sekme değiştirebilir, seçimi değiştirebilir veya animasyonu oynatabilirsiniz.

- Kırmızı işaretler sabit köşeleri gösterir. Bu sabitlemeler yumuşak kısıtlardan önceliklidir.
- Sarı, mevcut Pin köşesini işaret eder. Dünya uzayındaki bağlama konumundan uzaklaştığında, o sabit nokta turuncu bir çarpı ile işaretlenir ve bu nokta ile köşe arasında kesikli sarı bir çizgi oluşur.
- Hold için yeşil çizgiler yerel +Y yönündeki yükseklik açığını gösterir.
- Grab ve Attach yeşil gösterilir. Kesintisiz yeşil çizgiler görünen köşeleri bağlama ofsetleri dahil geçerli hedeflerine bağlar. Kesikli çizgi, bu hedeflerin ağırlıklı merkezinden denetleyicinin koordinat başlangıcına uzanır. Çakışan uç noktalar arasında çizgi bulunmaz.
- Ağırlığı pozitif olan noktalarda bir işaret görünür. Parlaklığı ağırlıkla geçerli etki gücünün çarpımına bağlıdır. İçi boş soluk işaret sıfır gücü gösterir. Yoğun gruplarda küçük noktalar ve içi boş baklava şekilleri kullanılır. Tek bir kanalı veya girdiyi izleme ağırlık haritasını incelemek için **Ağırlıkları boya** komutunu kullanın.

Gösterge katmanı görünür simülasyon ağındaki geçerli ayarları okur. Kısıtları düzenledikten sonra hareketi güncellemek için simülasyonu tekrarlayıp yeni önbelleği bağlayın. Katman, başka bir render override kullanan panelleri atlar. Physics Manager ile birlikte kapanır ve sahne açıldığında veya oluşturulduğunda sıfırlanır.

### Bir bağı inceleme veya güncelleme

**Kısıtlar** sekmesinde Pin, Attach, Grab veya Hold seçin. İlk bağlama karesine gitmek için **Bağlama karesine git** komutunu kullanın. Girdi animasyonunu seçin veya uygun bir önbellek bağlayın, ardından **Bağlamayı kontrol et** düğmesine tıklayın. Kaynağı, örnekleme karesini ve alt adımları denetleyin. Tam örnekleme anında o anın kayıtlı pozunu görürsünüz. İki örnek arasında varsayılan olarak önceki alt adımın pozu korunur. Normal önbellekte bu, önceki tam karenin pozudur. İnterpolasyon açıksa görünen pozu kullanmadan önce iki kaynak zamanını ve karışım oranını denetleyin. Belirli bir poz gerekiyorsa önceki bir simülasyonun önbelleğinden de yararlanabilirsiniz.

Tablo, kayıtlı dünya konumlarıyla görünen kumaş köşeleri arasındaki mesafeleri mm cinsinden gösterir ve en çok değişen köşeyi belirtir. Kumaşın tamamına ait satır dışında RMS hesabında boyanmış ağırlıklar kullanılır. Son iki satır, etki gücü uygulanmadan önce görünen pozu geçerli ve önerilen hedeflerle karşılaştırır. Denetleyicinin bağlama anındaki dönüşümü değişmişse noktalar güncellendikten sonra bile bir ofset kalabilir. Sadece ters matrisini de değiştirmek istiyorsanız hedefi tekrar seçin.

**Bağlama konumlarını güncelle** bu kısıttaki tüm konumları değiştirir. Daha sonra ağırlık boyanabilecek sıfır ağırlıklı noktalar da buna dahildir. İlk bağlama zamanı, hedef, ağırlıklar, etki gücü anahtarları ve bağlı önbellek korunur. Maya içinde geri alıp yineleyerek iki konum kümesi arasında geçebilirsiniz. Bu değişiklik kıvrımları ve temasları etkileyebilir. Hareketi karşılaştırmak için ayrı bir sürüm hesaplayın.

Betikte `cmds.pyrRebindConstraint(constraint=node)` komutunun döndürdüğü JSON verisini okuyun. Ölçümü inceledikten sonra aynı karede aynı komuta `token` değerini `confirm` parametresi olarak iletin. Komut, düzenlemeden önce verileri yeniden denetler. Güncelliğini yitiren bir önizlemeyi tekrar inceleyin.

## Sonucu veya hatayı inceleme

Kalite seçimi yalnızca kare başına alt adım sayısını değiştirir. Özel değerler korunur. Aynı öznitelik Attribute Editor içinde de düzenlenebilir. Simülasyon başarısız olursa Physics Manager bilinen hata türlerini tanır. Sahnedeki özgün kimlikler geçerli olduğu sürece bildirilen zamana ve nesneye geçebilirsiniz. Önceki önbellek bağlı kalır.

**Önbellek** sekmesinde bir fizik simülasyonu sürümü seçin ve isteğe bağlı temas ve sürücü tablolarını okumak için **Simülasyon ölçümleri** düğmesine tıklayın. Görünüm en büyük izleme hatalarını, temas yarıçapları çıkarıldıktan sonraki en küçük aralıkları, kapsamı ve bırakma anlarını listeler. Farklı ağ yoğunluklarında durağan durumdaki ağırlıklı alanı ve alana göre ağırlıklandırılmış RMS değerini karşılaştırın. En yüksek hatayı veya o noktaya boyanan ağırlığı seçip **Ağ bileşenini seç** komutuyla köşeyi bulun. Eski tablolarda [alan ve ağırlık sütunları](../../Docs/PhysicalJobs.md#drive-coverage) bulunmayabilir. Hold için [teğetsel yer değiştirme ve yüzeyden ayrılma](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) ölçümleri, hareketli hedefe göre izin verilen hareketi gösterir. Her pozitif tepe değerine ayrı ayrı gidebilirsiniz. Eski tablolarda bu ölçümler olmayabilir. Yalnızca tutma veya bırakma evresini incelemek için **Seçili aralığı ölç** seçeneğini kullanın. Hem kısmi hem tam güç içeren kanallarda tam güçteki en yüksek değer ayrıca gösterilir. Ortak simülasyon sürümünde iki giysiden birinin özgün köşesini bulmak için **Giysiler arası aralık… → Giysi bazında sürücü ölçümleri…** komutunu kullanın. Bunlar çözücünün ayrı zamanlarda aldığı örneklerdir. İki kare arasındaki bir ana gitmek önbellekte yeni bir kare oluşturmaz. CSV dosyaları, konum önbelleğinin doğrulanmasından bağımsız tanılama kayıtlarıdır. Çarpıştırıcı kullanılan yeni fizik simülasyonlarında tam karelerdeki hedef ve gözlenen konumları içeren bir [temas kaydı](../../Docs/ContactRecording.md) bulunur.

Viewport 2.0 içinde **bağlı** sürümü incelemek için **Önbellek** sekmesinde **Çarpıştırıcıları görüntüle** düğmesine tıklayın. Düğmedeki sürüm etiketi hangi kaydın gösterildiğini belirtir. Bir çarpıştırıcı ve bir tam kare seçin. İş sırasında örneklenen animasyon macenta, hesaplanan yüzey camgöbeği renkte gösterilir. Sarı çizgiler hedeften hesaplanan konuma olan farkı gösterir. Çizgileri isterseniz büyütebilirsiniz. İki yüzey ve mm cinsinden bildirilen en büyük değer gerçek ölçeğini korur. İkili modda her kenar iki yüzey arasında bölünür. Yalnızca en uzun vektörü görmek için **Yalnızca en büyük sapma** seçeneğini açın. Çıkmak için **Q** tuşuna basın. Eksik veya bozuk temas verileri kumaş sonucunu geçersiz kılmaz.

## Ağırlık haritası boyama

**Pyrrha > Paint Weights** ile etkin giyside **Animasyon izleme** seçeneğini veya belirli bir kısıtı seçin. Her girdide düğüm adı ve varsa bağlı hedef yer alır. **Kısıtlar** sayfasındaki **Ağırlıkları boya** seçeneğini de kullanabilirsiniz. Araç, Viewport 2.0 içinde ağırlıkları simülasyon çıktısının üzerinde geçici olarak gri tonlarda gösterir. Ağın renk seti, malzemesi ve oluşturma geçmişi değişmez.

- Dış halka yarıçapı cm cinsinden gösterir. İç halka tam opaklık bölgesini sınırlar. Etki, fırçanın değdiği üçgenden başlayıp ağ kenarları boyunca azalır. Düzenlemeyi aracı açmadan önce bu giyside seçtiğiniz köşelerle sınırlamak için **Yalnızca seçili köşeler** seçeneğini kullanın.
- Değiştirme, pozitif veya negatif değer ekleme ya da yumuşatma modunu seçin. Her fırça darbesinde her köşenin en yüksek kapsama değeri kullanılır. Fırçayı yavaş hareket ettirirseniz aynı noktaya tekrar tekrar boya uygulanmaz.
- Önizlemek için sürükleyin. Fare düğmesini bıraktığınızda tek adımda geri alınabilecek bir fırça darbesi uygulanır. **Esc** tamamlanmamış darbeyi iptal eder. **Q** araçtan çıkar ve seçimi geri yükler. Kanalları Physics Manager üzerinden değiştirin. Düzenlemeden sonra mevcut önbelleği yeniden denetleyin. Kaydı başlattığınızda da araç kapanır.
- Yalnızca simülasyon çıktısı üzerinde seçim yapılabilir. Sahnedeki diğer nesnelerin araya girmemesi için nesneyi izole edin.

## Hareketi görünür ağa aktarma

Bağımsız bir çokgen ağ seçip `cmds.pyrBindWrap(cloth="Jersey_Cloth")` ile kumaşa bağlayın. Sonuç, hedef ağdaki köşe sırasını, UVs verilerini, gölgeleme gruplarını ve animasyonu korur. Her köşenin eşlemesi simülasyon başlangıcında sabitlenir. Son ağdaki aralığı her zaman denetleyin. Komutlar, sınırlar ve doğrulama için [Maya içinde ayrı bir görünür ağa aktarım](../../Docs/MayaWrap.md) bölümüne bakın.

## Deformasyon dizilerini dışa aktarma

**Pyrrha > Export Deformation…** komutunu veya Physics Manager içindeki **Çıktı** sekmesini kullanın. Bağlı kumaşı veya görünür şekli sabit çokgen ve UV indeksleri, her örnekteki üçgenleme ve dönüşümlerle dışa aktarın. İsterseniz bağlama anındaki girdi geometrisini de ekleyin. [Dizi kılavuzu](../../Docs/Sequence.md) içinde Maya komutları, denetim kuralları, ikili dosya yapısı ve bağımsız Python okuyucusu açıklanır. [Alembic kılavuzu](../../Docs/Alembic.md) ise Maya 2022 veya 2025 ile gelen Python yorumlayıcısıyla dönüştürme ve sonucu bağımsız olarak geri okuma adımlarını anlatır. Pyrrha Maya modülünü yüklemeden doğrulanmış tek bir çıktıyı incelemek veya iki çıktıyı yan yana karşılaştırmak için `Tools/Preview-Alembic.ps1 -MayaVersion 2022` veya `Tools/Preview-Alembic.ps1 -MayaVersion 2025` komutunu kullanın.

## Etek ucunu kaldırma kabul testi

Yerel hesaplama sürecini kurduktan sonra `MAYA_MODULE_PATH` değerini hazırlama dizinine, `PYRRHA_TEST_PROJECT` değerini gözden çıkarabileceğiniz bir test projesine ayarlayın. `Tests/Maya/hem_demo.py` betiğini Maya 2022 veya 2025 ile gelen mayapy üzerinden çalıştırın. Betik, iskelete bağlanmış bir forma, gövde ve avuç içini temsil eden animasyonlu bir vekil ağ oluşturur. Varsayılan olarak her çalıştırmada `scenes/HemLift_<id>` altında dört ikili sahne dosyası oluşturulur. İş listesi ve ölçümler `data` altındaki ilgili dizine yazılır. Standart testte kare hızı 30 fps, kare başına alt adım sayısı altı ve gövde hareketini izleme kuvvetinin oranı 4000 olarak ayarlanır. Bu sahneler için özel ayarlardır.

87 numaralı karede kaldırma ve gecikmeli bırakma sahnelerini karşılaştırın. Üçüncü varyasyonda yalnızca fırçanın kapsadığı alan değişir. Betik tüm alt adımlarda ortak hedefleri, bırakma sonrasındaki hareketi, temas takibini, kare sağlama toplamlarını ve yeniden açılan sahnelerde oynatmayı denetler. İlgili görünüm alanı görüntülerini almak için `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` veya `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` komutunu çalıştırın. Dört sahneli örnekte görüntüleme, hataları ayırma ve temizleme testleri için aynı komutu `-Suite ContactView` seçeneğiyle çalıştırın.

Daha sık bir ağ için mayapy çağrısına `--segments 4 --pair` ekleyin. Durağan şekildeki her kenar dört parçaya bölünür. Varsayılan profilde 12462 köşe elde edilir. Serbest hareket ve kaldırma varyantları çalıştırılır. Yeni örneğin tüm varyantlarında MAS kullanmak için `--method mas` ekleyin. Giysinin özgün köşe numaraları korunur. Yeni üçgenlerin kaynak üçgenlerle ilişkisi, ara değerleri hesaplanan skinning ve yaka ağırlıkları ve bağımsız indekslenen UVs verileri girdilerin karşılaştırılabilmesini sağlar. Kumaş durulduktan sonra fırçanın etkisi her yeni yüzeyde hesaplanır. Hareketi karşılaştırmadan önce kapsanan alanı denetleyin. nvidia-smi kullanılabiliyorsa süre raporlarına **aygıt genelinde** ölçülen bellek kullanımı da eklenir.

`python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` komutunu [NumPy](https://numpy.org/) içeren ayrı bir Python kurulumuyla çalıştırın. İsteğe bağlı analiz bağımsız simülasyonları karşılaştırır. Ayrıca yalnızca sık ağdaki simülasyonu kullanarak seyrek ağın bir üçgeni içindeki hareketi ölçer. Bu proje NumPy paketini dağıtmaz veya Maya içine yüklemez.

## Ek doğrulama

- Hesaplama sürecinin arayüz testleri için standart kitaplığı içeren ayrı bir Python 3.7+ yorumlayıcısı kullanılır. `-DBUILD_TESTING=OFF` ile derlerken bu yorumlayıcı gerekmez.
- İsteğe bağlı `ClearanceProbe <job directory> <new.csv> [stride]` aracı, iki yüzeyin de kaydı bulunan tam karelerde temas mesafelerini ölçer. Döndürülen her üçgen numarası çiftini ayrı ayrı denetler.
- Maya testleri geçici alt projeler oluşturur. CTest paketleri sahne grafiğini, örneklemeyi, hata yönetimini, eşzamansız yürütmeyi ve rastgele erişimi sınar.
- İsteğe bağlı arayüz testi için yeni bir PowerShell sürecinde `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` veya `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1` komutunu çalıştırın. Test kendi Maya oturumunu açıp kapatır. Ölçeklendirilmiş görünümü incelemek için `-Scale 1.5` ile tekrarlayın. Tüm panel dillerini, dar yerleşimleri ve kayıtlı tercihleri denetlemek için `-Suite Languages` kullanın. Yer çekimini, temas ayarlarını ve kayıtlı ayarlarla karşılaştırmayı sınamak için `-Physics -Suite Environment` kullanın. CUDA ve temas oynatma testlerini eklemek için tam paketi `-Physics` ile çalıştırın. Gerçek Viewport 2.0 girdilerini, gösterge katmanlarını ve büyük ağları denetlemek için `-Suite Paint` ekleyin. Günlükler ve ekran görüntüleri test projesinde kalır.
- Hazırlanan modülü `MAYA_MODULE_PATH` yoluna ekleyin ve `Tests/Maya/benchmark.py` betiğini Maya 2022 veya 2025 ile gelen mayapy üzerinden çalıştırın. İsteğe bağlı parametreyle rapor için yeni bir JSON dosya adı verebilirsiniz. Test, ana uygulamadaki I/O işlemleri dahil 100000 noktalı tanılama sürecinin süresini ölçer.

## Kaynak kodun yapısı

- `Source/CPP/PyrrhaCore` her iki derlemenin kullandığı ve ana uygulamadan bağımsız olan C++ kodunu içerir.
- `Source/CPP/PyrrhaWorker` Maya olmadan derlenen bağımsız uygulamayı içerir.
- `Source/CPP/PyrrhaBake` CPU üzerinde inceleme, doğrusal PNG çıktısı ve toplu doğrulama işlemlerini yürütür.
- `Source/CPP/PyrrhaUipc` yerel CUDA simülasyonu için isteğe bağlı C++20 bağdaştırıcısını içerir.
- `Source/CPP/PyrrhaMaya` çözücü kitaplıkları olmadan derlenen Maya SDK bağdaştırıcısını içerir.
- `Source/Python/pyrrha_physics` ve `Source/MEL` Maya betiklerini ve şablonlarını içerir.
- `Packaging`, `cmake` ve `Tests` sırasıyla modül paketleme, derleme kuralları ve testler için kullanılır.

## Üçüncü taraf kaynak kodu

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) tek bir başlık dosyası olarak eklenmiştir. Lisansı [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) modülün lisans dizinine kurulur.

İsteğe bağlı CUDA hesaplama süreci için [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) belirli bir sürüme sabitlenmiş Git alt modülüdür. Bu sürümün kaynak kodunu almak için aşağıdaki komutu çalıştırın.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Hazırlanan modüle libuipc dahil değildir. Bu kaynak kodu için özgün projedeki [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) ve dosyaya özel koşullar geçerliliğini korur. Eigen tabanlı özdeğer çözücüsü için MPL-2.0 da buna dahildir. Maya SDK harici bir bağımlılıktır.
