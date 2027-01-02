# PyrrhaPhysics

[English](../../README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Bahasa Indonesia | [Semua bahasa](README.md)

Kerangka kerja simulasi fisika sumber terbuka dengan akselerasi GPU untuk animasi kain yang realistis dan alur produksi luring.

Alur diagnostik Maya 2022 dan 2025 mengambil sampel animasi, menjalankan proses mandiri, memeriksa hasil, dan memutar ulang cache dengan jalur relatif terhadap proyek. Untuk menguji alur ini, backend diagnostik menggeser posisi sebesar nilai yang diketahui. Kedua konfigurasi build bawaan dapat dijalankan tanpa CUDA maupun pustaka fisika.

## Instalasi dari ZIP di Windows

ZIP gabungan cukup dipasang sekali untuk Maya 2022 dan 2025. Tutup Maya dan pindahkan instalasi lama PyrrhaPhysics ke luar jalur pencarian modul. Ekstrak `PyrrhaPhysics.mod` dan folder `PyrrhaPhysics` dari satu ZIP langsung ke `Documents\maya\modules`. Buka Maya dan muat `PyrrhaMaya` di pengelola plug-in. Gunakan Python 3 di Maya 2022.

## Memeriksa dan menyempurnakan satu pengambilan gambar

- Di tab **Simulasi**, periksa kontak diri setiap penumbuk dan jarak awal. [Simulasikan dua pakaian bersama-sama](../../Docs/Layers.md) dengan material masing-masing dan atur gesekan terhadap penumbuk secara terpisah untuk tiap pakaian. Gunakan **Penampang masuk dan pemindaian target…** untuk memeriksa saat jari masuk, saat jari ditarik keluar, dan ruang yang tersisa di kedua sisi ujung jari. Koefisien gesekan 0 tetap mempertahankan kontak sepanjang arah normal.
- Di tab **Batasan**, gunakan **Tarik dan lepas…** untuk memeriksa jangkauan genggaman, bobot, luas berbobot saat diam, dan keyframe kekuatan. Gunakan **Lepas pita per segmen…** untuk membagi pita menurut panjangnya saat diam. Di jendela **Tarik dan lepas…**, [Jarak bersih genggaman…](../../Docs/ShotReview.md#grip-clearance) membandingkan verteks yang sudah diberi bobot dengan penumbuk yang direkam. Sebelum mengedit bobot, persempit area genggaman berdasarkan jarak dan sisi permukaan, lalu periksa pratinjaunya. Pada Goal baru, gunakan **Ambil bentuk dari simulasi…** untuk menyalin pose dari hasil simulasi fisika yang terpasang. Anda dapat mengedit target tersebut untuk simulasi berikutnya. **Preset pita panjang** di tab **Simulasi** mengaktifkan konvergensi ketat, MAS, dan prediksi kecepatan untuk seluruh grup simulasi. Simpan versi lama dan bandingkan bentuk ujung bebas setelah dilepas.
- Di tab **Transfer bentuk**, [periksa seluruh mesh akhir](../../Docs/ShotReview.md) atau hanya verteks atau muka yang dipilih. Gunakan **Periksa bintik di viewport…** untuk melihat jarak potong kamera aktif. Buat pratinjau koreksi pose terpisah atau bandingkan UVs, material, dan titik terkunci. Sebelum mengekspor pose yang sudah dikoreksi, periksa seluruh mesh sepanjang rentang yang terpengaruh. Di tab **Keluaran**, gunakan **Baca ulang rangkaian terakhir per titik…** untuk membaca ulang tiap sampel.
- Di tab **Cache**, [cari perubahan pertama pada masukan dan lihat durasi tugas](../../Docs/Timing.md). Gunakan **Ke sublangkah dengan iterasi terbanyak** untuk menuju sublangkah dengan iterasi Newton terbanyak. Simulasi standar dari keadaan diam mengizinkan 100 iterasi per sublangkah. Di tab **Simulasi**, pilih **Maks. 320 iterasi** untuk menaikkan batas tanpa mengubah toleransi. Opsi **Konvergensi ketat** sudah mengizinkan 320 iterasi. Jika masukan simulasi diubah, jalankan kembali seluruh simulasi. Jika hanya tampilan yang berubah, periksa kembali permukaan tampilan dan perbarui keluaran yang bergantung padanya.
- Sebelum menyunting, gunakan [alat pemeriksaan](../../Docs/Inspections.md). **Diagnostik cengkeraman…** menampilkan galat tiap titik pada versi yang terpasang. **Pratinjau perapatan lokal…** membandingkan sebaran titik tambahan. Gunakan **Pratinjau pasangan…** sebelum menjahit dan **Lihat pasangan…** untuk jahitan tersimpan. **Urutan lapisan lokal…** memeriksa area sesuai arah luar yang Anda tentukan. Pratinjau mempertahankan mesh dan jahitan. Pemeriksaan awal tetap menentukan apakah tugas boleh dikirim.

## Kompilasi di Windows x64

Gunakan CMake 3.21 (Maya 2022) / 3.27.3 (Maya 2025) atau lebih baru dan alat pengembangan desktop C++ dari Visual Studio. Jalankan perintah berikut di PowerShell dari direktori utama repositori.

### 1. Proses mandiri (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Modul Maya

Gunakan Maya 2022 atau 2025 beserta berkas header SDK dan pustaka impornya. Jika Maya tidak terpasang di lokasi bawaan, atur `MAYA_LOCATION_2022` atau `MAYA_LOCATION_2025` pada sesi shell saat ini.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Kompilasi proses mandiri satu kali. Jalankan blok perintah yang sesuai untuk setiap versi Maya yang digunakan. Pasang setiap berkas `.mll` di direktori modulnya sendiri.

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

Setelah mengedit skrip Python, jalankan `./Tools/Install-MayaScripts.ps1` untuk memperbarui kedua modul. Tambahkan `-MayaVersion 2025` untuk memperbarui Maya 2025 saja.

Uji dasar Maya memakai `mayapy` untuk memuat, melepas, lalu memuat ulang plug-in yang disiapkan dan mencocokkan versinya dengan program pekerja yang terpasang. Untuk menguji dengan proyek Maya yang sudah ada, berikan argumen `-DPYRRHA_TEST_PROJECT="<project root>"` saat mengonfigurasi `maya2022` atau `maya2025`. Direktori proyek harus berisi `workspace.mel`.

Untuk mencoba modul secara interaktif, tambahkan `build/stage/2022` atau `build/stage/2025` ke `MAYA_MODULE_PATH` untuk sesi Maya saat ini sebelum memulai. Jalankan kode berikut di Python Script Editor dalam Maya.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Setelah `PyrrhaMaya` dimuat dalam sesi interaktif Maya, alat lain dapat membuka Physics Manager atau membawanya ke depan dengan `maya.cmds.pyrrha_physics_tools()` di Python atau `pyrrha_physics_tools;` di MEL. Perintah ini tidak menerima argumen.

Anda juga dapat menjalankan `./Tools/Open-Maya2022.ps1 -Project "<project root>"` atau `./Tools/Open-Maya2025.ps1 -Project "<project root>"` untuk membuka sesi Maya terpisah dengan modul yang sudah disiapkan dan Physics Manager. Tambahkan `-Scene "scenes/example.mb"` untuk membuka adegan tepercaya dari proyek itu. Gunakan `-Textured -Camera PortraitCam` untuk membuka tampilan tersimpan jika node transformasi kameranya ada dalam adegan. Gunakan [kode bahasa panel](../../Docs/Localization.md), misalnya `-Language zh-TW`, untuk memilih bahasa sesi ini. Gunakan `-Frame 60` untuk memeriksa frame bulat dalam rentang pemutaran adegan. Jika ada lampu di adegan, tambahkan `-SceneLights` untuk menggunakannya di viewport. Untuk kain gelap, coba `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35` dengan konfigurasi warna standar Maya 2022. Opsi ini hanya memengaruhi viewport. Gunakan `-Check` untuk memeriksa pemuatan modul dalam proses uji terpisah yang kemudian akan ditutup.

Saat dimuat, plug-in menambahkan tombol **Pyrrha** ke rak **Custom** di Maya. Klik lambang merah untuk membuka panel yang sama dengan **Pyrrha > Physics Manager** atau membawanya ke depan. Pilihan rak aktif tidak berubah. Jika rak Custom sudah dihapus, gunakan menu.

#### Bahasa panel

Buka **Pyrrha > Physics Manager**. Pemilih bahasa di bagian atas menampilkan [24 pilihan](../../Docs/Localization.md), termasuk bahasa Tionghoa Sederhana dan Tradisional. Saat pertama dibuka, panel mengikuti bahasa antarmuka Maya. Jika bahasa itu belum tersedia, panel memakai bahasa Inggris. Maya menyimpan pilihan Anda. Jika panel yang ditambatkan terlalu sempit, nama tab akan disingkat atau diganti dengan pemilih halaman. Arahkan penunjuk ke tab untuk melihat nama lengkapnya.

Pengaturan ini berlaku untuk delapan halaman Physics Manager. Bahasa jendela penyesuaian satu frame, pratinjau klip, peta per frame, dan lapisan lipatan langsung berubah. Pilihan dan hasil yang menunggu konfirmasi tetap tersimpan. Menu Maya, Attribute Editor, alat terpisah, dan pesan asli dari proses pekerja bisa menggunakan bahasa lain. Nama dalam adegan, perintah, jalur cache, dan simbol satuan tidak berubah.

### 3. Program pekerja native opsional

Lihat [build pengembangan CUDA](../../Docs/CudaDevelopment.md) untuk petunjuk tentang solver C++20 terpisah, pengujian CUDA, dan penyiapan paket khusus pengembang.

Dengan CPU saja, [alat pemeriksa gerak](../../Docs/Motion.md) mengukur kapan gerakan mulai stabil dan seberapa besar gerakan tersisa di akhir cache yang sudah diterbitkan. Pengukuran dapat dibatasi pada verteks keluaran terpilih.

### 4. Tekstur pose

Setelah memasang hasil simulasi fisika, pilih **Pyrrha > Bake Pose Maps…**. Build pekerja mandiri juga memasang [PyrrhaBakeWorker](../../Docs/PoseBaking.md). Program ini memeriksa pose simulasi terpilih dan menghasilkan peta normal dalam ruang tangen, masker risiko, serta ukuran simpangan permukaan untuk mesh low-poly yang sesuai.

Untuk menyesuaikan mesh penerima langsung pada satu frame, gunakan **Sesuaikan satu frame…** setelah pemeriksaan. Dalam [alur penyesuaian pose statis](../../Docs/PoseFit.md), program memeriksa target yang direkam, jarak antara muka pada kain yang sama, dan galat penyesuaian. Tinjau galat terbesar, lalu konfirmasikan pemasangan blend shape di Maya. Tindakan ini dapat diurungkan. [proses penyesuaian klip](../../Docs/FitClip.md) juga dapat menerbitkan dan memutar ulang rangkaian frame yang disesuaikan satu per satu. Mode pemeriksaan gerak opsional mempertahankan hasil pada frame bulat. Di antara pose sampel, mode ini memeriksa jarak terhadap target yang direkam dan terhadap muka kain yang tidak bertetangga. Gunakan **Sesuaikan dan pratinjau klip…** untuk [menyesuaikan serangkaian frame, membuka kembali klip, dan meninjaunya di Maya](../../Docs/FitClip.md#motion-preview-in-the-manager) tanpa mengganti animasi mesh penerima. Pilih **Peta per frame…** untuk [membuat dan meninjau peta untuk rangkaian yang telah disesuaikan](../../Docs/ClipMaps.md#maya-window). Material dipasang pada pratinjau terpisah dan pemasangannya dapat diurungkan dalam satu langkah.

Jika sudah ada dua peta RGB16 atau lebih, buka **Pyrrha > Normal Atlas…**. [Pilih pose netral](../../Docs/NormalAtlas.md#maya-window), tinjau lapisannya, lalu ekspor rangkaian peta normal campuran dan peta risiko yang telah diperiksa. Anda dapat menggunakan atlas dari adegan kosong dalam proyek asal. Saat diekspor untuk Maya, penomoran tekstur dimulai dari 0001. Manifes mencocokkan setiap frame adegan dengan nomor file teksturnya. Lihat [mengatur waktu pemutaran pada node file](../../Docs/NormalAtlas.md#timing-a-maya-file-node).

## Menjalankan diagnostik

Muat modul lokal seperti dijelaskan di atas. Dalam proyek dengan sumbu Y ke atas, pilih satu mesh segitiga yang dapat diedit dan bukan instans, lalu gunakan **Pyrrha > Create Cloth**. Animasi asli tetap berada pada node bentuk masukan perantara. Node bentuk hasil menggunakan transformasi yang sama. **Pyrrha > Physics Manager** menampilkan hubungan antarobjek di adegan, rentang simulasi, dan daftar cache. Attribute Editor dan Physics Manager mengedit node solver yang sama.

1. Buka tab **Simulasi**, masukkan rentang frame bulat yang menyertakan frame awal dan akhir, lalu periksa adegan.
2. Jalankan diagnostik. Maya mengambil sampel frame dalam beberapa langkah singkat, lalu memulihkan waktu dan pilihan semula. Untuk setiap frame yang berlalu sejak awal, proses mandiri menambahkan 1 cm pada koordinat Y dunia. Mesh sumber tidak berubah.
3. Di tab **Cache**, pasang sendiri versi yang diinginkan. Anda dapat beralih antara masukan dan cache atau mengurungkan pemasangan. Menggeser pengatur waktu tidak menjalankan proses pekerja. Bandingkan masukan untuk mengambil sampel ulang dan menghitung hash tanpa membuat tugas baru.

Untuk dua pakaian yang menggunakan solver yang sama, gunakan mode CUDA di tab **Simulasi**, lalu [periksa jarak awal dan jalankan simulasi gabungan](../../Docs/Layers.md#maya). Pasang kedua hasil di tab **Cache** untuk memeriksa kedua sisi pada kontak terdekat.

Untuk memeriksa kain di antara frame, aktifkan **Rekam posisi sublangkah** sebelum menjalankan simulasi CUDA dengan minimal dua sublangkah per frame. Periksa perkiraan ruang disk, lalu pasang hasil baru bertanda **Pemutaran sublangkah ×N**. Petunjuk [Pemutaran dan penyimpanan](../../Docs/SubstepPlayback.md) berlaku untuk tugas tunggal dan gabungan. Opsi perekaman ini nonaktif secara default.

Saat melakukan [pemeriksaan permukaan tampilan](../../Docs/ShotReview.md#inspect-the-last-visible-mesh), klik **Bagi sesuai cache**. Biarkan **Posisi dalam interval** pada 0% untuk memeriksa waktu yang direkam. Ulangi pada 50% dan 99% untuk memeriksa titik tengah dan waktu tepat sebelum sampel berikutnya. Secara default, kain mempertahankan pose sebelumnya sementara objek beranimasi dapat terus bergerak.

Jika ada beberapa mesh pembanding, pilih satu mesh di **Objek pengukuran jarak**, pilih **Jarak minimum** atau **Permukaan pembanding**, lalu klik **Cari puncak atau jarak minimum**. Gunakan **Ke sampel saat ini dan pilih** untuk menemukan muka yang sesuai. Saat Anda berganti mesh, hasil pemindaian yang sama digunakan kembali.

Di tab **Cache**, coba **Interpolasi linear antarsublangkah** pada versi terpasang yang merekam sublangkah. Opsi ini menginterpolasi posisi yang direkam secara linear tanpa menjalankan simulasi lagi. Untuk versi gabungan, opsi ini berlaku serentak pada kedua pakaian. Periksa kembali kontak karena lintasan lurus bisa menembus penghalang. Saat versi dipasang, opsi ini kembali nonaktif. [Detail pemutaran](../../Docs/SubstepPlayback.md#between-recorded-poses)

Gunakan **Cache → Bandingkan versi cache…** untuk membandingkan dua hasil simulasi pada kain yang sama. Secara default, hanya frame bulat yang diperiksa. Aktifkan [Bandingkan sublangkah yang sama](../../Docs/SubstepPlayback.md#compare-shared-substeps) untuk membandingkan sampel yang benar-benar direkam kedua versi. Misalnya, rekaman dengan 6 dan 8 sublangkah memiliki sampel bersama pada setiap frame bulat dan setengah frame. Grafik dapat menunjukkan saat ambang pertama kali terlampaui dan verteks dengan simpangan terbesar tanpa mengganti cache terpasang.

Bandingkan seluruh pakaian terlebih dahulu. Pilih verteks genggaman atau tumpuan pada mesh hasil simulasi yang terpasang, klik **Gunakan verteks terpilih**, lalu bandingkan lagi untuk melihat [puncak lokal dan saat ambang terlampaui](../../Docs/SubstepPlayback.md#compare-a-vertex-selection). Beralih ke puncak tidak mengubah kumpulan verteks ini. Klik **Gunakan verteks terpilih** lagi untuk menggantinya atau **Kembali ke seluruh pakaian** untuk kembali ke seluruh pakaian.

Adegan menyimpan jalur relatif terhadap proyek di bawah `cache/pyrrha/<jobId>/`. Saat memindahkan proyek, pindahkan seluruh direktori beserta isinya. Tugas tunggal menghasilkan berkas akhir `result.json`. Untuk [hasil simulasi gabungan CUDA](../../Docs/Layers.md), simpan direktori grup bersama kedua direktori pakaian. Berkas `complete.json` bersama menandai bahwa kedua hasil sudah diterbitkan. Percobaan yang dihentikan tetap terpisah. `pyrCache.outStatus` melaporkan `cache`, `input`, atau alasan kembali ke masukan. Perubahan ID atau urutan segitiga mencegah pemasangan. Lihat [pengaturan dan kompatibilitas tugas simulasi fisika](../../Docs/PhysicalJobs.md) untuk parameter simulasi per versi dan pemeriksaan pemutaran. Jika file hilang atau frame tidak valid, pemutaran kembali ke animasi masukan.

**Versi pengembangan.** ID jenis node bersifat sementara. Gunakan hanya adegan uji yang dapat dibuang. Dapatkan ID yang dialokasikan untuk Maya sebelum membagikan plug-in atau aset permanen. Gunakan jalur proyek yang dapat dibuka langsung oleh Maya. Pada beberapa konfigurasi Windows, Maya 2022 dan OS menggunakan halaman kode yang berbeda.

## Menyimulasikan kain

Siapkan [program pekerja CUDA opsional](../../Docs/CudaDevelopment.md) di direktori instalasi. Setelah menggunakan **Buat kain**, buka panel dan pastikan pengujian CUDA mendeteksi perangkat. Delapan halaman yang tersedia adalah **Pengaturan**, **Material**, **Batasan**, **Simulasi**, **Cache**, **Transfer bentuk**, **Keluaran**, dan **Debug**.

1. Atur rentang frame dan pindah ke frame awalnya. Alihkan pemutaran ke masukan. Bentuk pada frame ini menentukan permukaan awal dengan kecepatan awal nol. Gunakan mesh segitiga yang bersih dengan urutan verteks konsisten dan tanpa segitiga degenerat.
2. Di tab **Pengaturan**, klik **Ikat frame diam**. Tindakan ini mengabaikan pilihan saat ini dan mempertahankan kunci verteks jika topologi tidak berubah. Di tab **Batasan**, pilih beberapa verteks pada kain dan klik **Kunci verteks terpilih** untuk menahannya pada posisi dunia yang direkam di frame diam. Jika target beranimasi atau batasan lain sudah menopang kain, Anda boleh melewati tahap penguncian verteks.
3. Setiap pakaian mendapat material fisik baru. Di tab **Material**, Anda dapat menetapkan node material yang sudah ada di adegan dan memeriksa pakaian mana saja yang akan terpengaruh sebelum mengeditnya di Attribute Editor. **Pisahkan untuk item ini** menyalin nilai material dan menghubungkan salinan hanya ke pakaian ini. Perubahan dapat diurungkan dalam satu langkah. **Simpan sebagai…** menyimpan salinan tanpa menetapkannya ke pakaian. Nilai awal preset belum dikalibrasi berdasarkan pengukuran. Atur tebal total kain dalam mm pada pakaian. Massa per satuan luas dalam g/m², parameter regangan dalam Pa, parameter geser, dan kekakuan lentur dalam N·m merupakan sifat material. Solver menggunakan setengah ketebalan total untuk kontak.

   Untuk mempertahankan lipatan, pilih material dalam daftar. Coba **Laju aliran plastis** sebesar 6/s, **Kelengkungan luluh** sebesar 30/m, dan **Batas perubahan sudut** sebesar 85°. Bentuk lipatan menggunakan Goal lalu buat keyframe untuk mengurangi kekuatannya sampai nol. Laju 0 membuat kain tetap elastis. Jika **Durasi aliran plastis** bernilai 0, sudut alami dapat berubah sepanjang adegan. Masukkan durasi dalam s untuk mempertahankan sudut tersebut setelah tahap pembentukan awal. Fitur [Plastisitas lentur](../../Docs/PhysicalJobs.md#bending-plasticity) memerlukan build CUDA yang sudah ditambal.
4. Jika diperlukan, pilih mesh segitiga terpisah yang sudah dianimasikan, lalu gunakan **Buat penumbuk**. Jarak awal harus lebih besar daripada jumlah kedua jari-jari kontak. Pada setiap sublangkah, proses pekerja menggerakkan permukaan kontak yang lentur menuju target. Program memeriksa simpangan pengikutan dan mengukur jarak ke mesh yang terlihat pada waktu sampel. Pemeriksaan pada waktu tertentu saja tidak menjamin ruang yang cukup di antara sampel. Di tab **Pengaturan**, pilih penumbuk untuk mengatur jari-jari dalam mm atau koefisien gesekan. Nilai bawaan 0.35, sedangkan 0 berarti tanpa gesekan. Hapus centang **Aktifkan jahitan** untuk mengecualikan model dari perekaman tanpa menghapusnya. Gunakan **Pilih mesh** untuk memilih mesh masukan. Biasanya **Kontak sendiri** dibiarkan aktif. Jika mesh tangan yang dianimasikan rapat, periksa celah antarjari sepanjang adegan. Bila celahnya cukup, Anda dapat menonaktifkan kontak diri khusus untuk penumbuk tangan. Kontak dengan kain, kontak diri kain, dan kontak dengan penumbuk lain tetap diatur secara terpisah. Periksa gerakan jari sepanjang adegan sebelum dan sesudah simulasi.
5. Di tab **Simulasi**, pilih **Simulasi kain · CUDA**, jalankan pemeriksaan, lalu mulai simulasi. Di tab **Cache**, pasang hasil yang diinginkan. Jika kelenturan, ketebalan, atau parameter bersama berubah, jalankan simulasi baru untuk melihat perubahan gerak. Versi lama tetap tersedia tanpa dihitung ulang. Berpindah frame tidak memperbarui versi yang tersimpan.

Di **Simulasi**, **Gravitasi Y** mengatur percepatan vertikal bersama dalam m/s² (nilai bawaan -9.81, nol untuk meniadakan gravitasi). Nonaktifkan **Tabrakan diri** hanya jika kain boleh menembus permukaannya sendiri. Kontak dengan benda lain tetap aktif. Pengaturan ini dan pengaturan penumbuk tetap selama simulasi. Nilai bawaan **Prakondisioner** adalah diagonal. Pada mesh yang lebih besar, memilih MAS dapat mempersingkat waktu simulasi meski tahap persiapannya lebih lama. Bentuk lipatan juga dapat berubah. Daftar di tab **Cache** menunjukkan metode yang direkam untuk tiap hasil. Tampilan di **Cache** memperlihatkan jari-jari dan gesekan yang terekam meski pengaturan saat ini sudah berubah. Versi lama tetap dapat diputar. Ketika memeriksa masukan, pengaturan solver versi lama ditandai kedaluwarsa karena rekaman baru juga memakai toleransi yang lebih ketat untuk sistem linear. Lihat [tugas simulasi fisika](../../Docs/PhysicalJobs.md).

Nilai bawaan **Simulasi → Prediksi kecepatan** adalah **Otomatis · Mesh besar**. Prediksi aktif mulai dari 32768 verteks kain. Untuk simulasi gabungan, jumlahkan verteks kedua pakaian. Verteks penumbuk tidak dihitung. Pilih **Selalu aktif** atau **Selalu nonaktif** untuk mengganti pengaturan bawaan di seluruh grup simulasi. **Selalu nonaktif** mengembalikan metode perhitungan semula. Prediksi memerlukan [build CUDA yang sudah ditambal](../../Docs/CudaDevelopment.md#velocity-prediction) dan dapat mengurangi jumlah iterasi untuk jumlah sublangkah dan toleransi yang sama. Lipatan lokal bisa bergeser. Bandingkan hasil di tab **Cache** sebelum memilih versi.

Satu solver mengelola rentang frame, jumlah sublangkah, dan penumbuk bersama. Pilih pakaian di adegan atau di Physics Manager untuk menjalankan simulasi dan memeriksa hasilnya. Secara default, tiap pakaian disimulasikan terpisah. Gunakan **Simulasikan pasangan…** untuk menyimulasikan dua pakaian bersama. Material fisik tidak memengaruhi shader render.

## Memulai dengan gravitasi

Setelah menjalankan **Ikat frame diam**, buka **Simulasi → Inisialisasi** untuk pakaian aktif. Opsi **Standar** mempertahankan kondisi awal biasa tanpa tegangan dengan verteks terkunci, target lunak, atau jahitan. Untuk pakaian yang bertumpu pada tubuh, coba dua simulasi CUDA terpisah dengan bentuk awal, material, gerak, dan gravitasi yang sama.

1. Aktifkan penumbuk. Untuk **Kontak saja**, buka kunci semua verteks, hapus semua target lunak, lalu nonaktifkan jahitan. Hasilnya menjadi acuan tanpa tegangan awal dengan kontak tetap aktif.
2. Pilih **Tanpa kendur**. Gunakan **Periksa penopang awal…** untuk memeriksa jarak dan memilih calon verteks tumpuan. Jika kontak diri aktif, gunakan **Pilih dua muka terdekat pada kain yang sama** untuk memeriksa lapisan yang berdekatan. Pisahkan setiap pasangan yang marginnya nol atau negatif. Jalankan kembali simulasi. Program pekerja menghitung tegangan internal sekali sebelum langkah pertama. Posisi awal dan massa tetap sama. Verteks bebas masih dapat bergeser, terangkat, atau jatuh saat tumpuan menjauh.
3. Pasang setiap versi di tab **Cache**. Periksa **Lihat metrik solver**, lalu gunakan **Pilih komponen mesh** pada baris nilai puncak. Setelah mengubah masukan, jalankan **Periksa masukan** dan ulangi simulasi untuk memperbarui keadaan material.

Setiap bagian yang terpisah harus ditopang. Di titik tumpuan pada tubuh, jarak awal harus lebih besar daripada jumlah kedua jari-jari, dengan selisih kurang dari 0.5 mm. Perhitungan hanya memperhitungkan gaya reaksi tekan yang tegak lurus terhadap permukaan, tanpa mengandalkan gesekan. Mode **Tanpa kendur** juga mendukung verteks yang dikunci secara eksplisit. Untuk simulasi gabungan, gunakan **Standar**. Lihat [penyiapan, diagnostik, dan batasan](../../Docs/SagFree.md).

Saat kain bergerak, simulasi baru dalam mode **Tanpa kendur** mengintegrasikan secara implisit suku positif tegangan awal yang bergantung pada kuadrat panjang sisi. Cache lama dari **Tanpa kendur v1** tetap dapat diputar. Jalankan kembali simulasi untuk memakai metode integrasi baru.

## Mengelola verteks terkunci

Bagian **Verteks terkunci** di atas tab **Batasan** menunjukkan jumlah verteks terkunci pada kain aktif. Klik **Pilih yang terkunci** untuk melihatnya di Maya. Sesuaikan pilihan, lalu klik **Ganti dengan pilihan** untuk mengganti seluruh kumpulan. Klik **Buka semua kunci** untuk membuka kunci semua verteks. Kedua tindakan dapat diurungkan. Frame diam, bobot pengikutan, dan node batasan tetap sama. Jika topologi berubah, buka semua kunci lama, ikat pose diam yang baru, lalu pilih kembali verteks. Jalankan simulasi baru agar perubahan terlihat di cache.

Di Python dalam Maya, gunakan `cmds.pyrBindRest(cloth=cloth, restOnly=True)` untuk mengikat frame diam saja, `cmds.pyrSetFixedVertices(cloth=cloth)` untuk mengganti kumpulan verteks terkunci dengan pilihan saat ini, dan `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)` untuk membuka semua kunci. Agar tetap kompatibel, perintah lama `pyrBindRest` masih mengikat pose diam sekaligus mengunci verteks yang dipilih. Opsi `noFixed=True` pada perintah tersebut membuka semua kunci verteks saat mengikat pose.

## Menganimasikan batasan

Buka tab **Batasan** atau pilih **Pyrrha > Create Constraint**. Pilih verteks kain lalu tentukan jenis batasan.

- Kekuatan awal **Pin · Pasak elastis** adalah 1. Batasan ini menahan titik di dekat posisi dunianya saat dibuat. Verteks yang dikunci di tab **Batasan** mendapat prioritas.
- Kekuatan awal **Attach · Lekatkan** adalah 1, sedangkan **Grab · Pegang** dimulai dari 0. Untuk keduanya, pilih locator, node transformasi, atau sendi yang bukan instans, lalu klik **Gunakan pilihan saat ini**. Ikatan menggunakan transformasi target pada frame pembuatan batasan meskipun Anda memilih target pada waktu berbeda. Tiap verteks mempertahankan ofsetnya sendiri. Jika cache lama yang valid sedang ditampilkan, posisi ikat diambil dari pose yang terlihat. Untuk Grab, **Pengali kekakuan genggaman** hanya mengubah kekakuan genggaman ini dari 1 hingga 4. Nilai lebih tinggi dapat menambah regangan dan pantulan setelah dilepas. Pilih [mode pelepasan](../../Docs/PhysicalJobs.md#grab-stiffness-and-release) di **Tarik dan lepas…**. Penurunan kuadratik dan kubik mengurangi gaya lebih cepat di awal. Dengan **Penurunan simetris (kurva S)**, kekuatan berubah perlahan di kedua ujung dan paling cepat di tengah. Periksa pantulan setelah dilepas. Secara default, keyframe berikutnya dapat menarik kain kembali. Untuk pelepasan terakhir, pilih **Pertahankan kekuatan nol setelah dilepas hingga F…**. Opsi ini memperpanjang rentang edit hingga akhir simulasi. Periksa rentang tersebut sebelum mengaktifkan kembali penggantian keyframe. Undo memulihkan keyframe sebelumnya. Simulasikan kembali untuk melihat gerakan baru.
- **Goal** mengikuti verteks dengan ID yang sama pada mesh segitiga beranimasi yang terpisah. Pilih verteks kain, buat Goal, pilih mesh target, lalu klik **Gunakan pilihan saat ini**. Pastikan ID verteks serta urutan segitiga sama persis. Setiap sublangkah langsung memakai posisi dunia target tanpa ofset ikatan. Gunakan satu Goal untuk tiap bentuk. Lukis bobot dan buat keyframe kekuatan masing-masing. Pengaruh beberapa target lunak pada titik yang sama dijumlahkan. Garis hijau mengarah ke verteks target.
- **Surface · Lekat** mengikuti mesh segitiga beranimasi yang terpisah, meskipun topologinya berbeda. Buat batasan ini pada verteks kain yang dipilih, lalu ambil mesh target dengan **Gunakan pilihan saat ini**. Jarak awal tetap dipertahankan. Sesuaikan **Offset normal** dalam mm jika perlu. Jika **Radius batas geser** bernilai 0, target tepat pada titik ikat. Nilai positif memungkinkan titik bergeser sepanjang bidang singgung setempat sejauh nilai tersebut dalam mm. Lingkaran hijau menunjukkan batas mulai bekerjanya gaya pemulih lunak. Gunakan jari-jari kecil pada permukaan melengkung dan tambahkan penumbuk terpisah untuk kontak. [Pelekatan dan pergeseran pada permukaan](../../Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- Kekuatan awal **Hold · Tumpuan satu arah** adalah 0. Pilih pengendali kaku dengan sumbu +Y lokal mengarah ke sisi bebas. Tinggi ikat setiap titik mengikuti perpindahan dan rotasi pengendali. Kain bebas bergeser ke samping dan terangkat menjauh. Gunakan **Tarik dan lepas…** untuk menaikkan kekuatan secara bertahap saat membentuk pose lalu menahannya hingga frame terakhir. Periksa siluet dan gunakan geometri tabrakan terpisah untuk kontak. [Menopang kelim pakaian yang bergerak](../../Docs/ShotReview.md#hold-a-moving-hem)
- **Ikuti animasi** menggerakkan area terpilih mengikuti animasi mesh masukan. Isi bobot pada area terpilih atau seluruh pakaian, lalu atur kekuatannya.

Gunakan **Jeda gaya** pada Pin, Attach, Grab, Goal, Surface, atau Hold untuk merekam setiap langkah dengan kekuatan nol. Kurva animasi, bobot, gerakan target, dan kontak tetap sama. Kolom yang diredupkan menampilkan nilai tersimpan. Hapus centang untuk memulihkannya. Periksa masukan dan jalankan simulasi baru untuk tiap perbandingan. Status sakelar disimpan sebagai `pyrConstraint.muteStrength` dan mendukung Undo. Pengaturan ini berlaku untuk seluruh rekaman. Untuk melepaskan pada frame tertentu, gunakan kurva kekuatan.

Gunakan **K** untuk membuat keyframe kekuatan. Jika kekuatan sudah dianimasikan, mengubah nilainya di Physics Manager akan membuat keyframe pada frame saat ini. Atur kurvanya di Graph Editor Maya. Kekuatan nol melepaskan target dan mempertahankan kecepatan hasil simulasi. Bobot statis dan kekuatan yang disampel berada dalam rentang [0, 1]. Hasil kalinya menjadi faktor pengali energi batasan posisi lunak. Pengaruh beberapa target pada satu titik dijumlahkan. Periksa simpangan pengikutan tiap target dalam `drives.csv`. Solver mengambil sampel setiap sublangkah. Jika urutan segitiga berubah, ikat ulang dan tentukan bobot baru. Melukis bobot atau mengedit kurva tidak memulai simulasi.

### Menjahit potongan kain dan melepas jahitan

Buka **Batasan → Stitch · Jahitan** atau **Pyrrha > Create Constraint > Stitch…**. Pilih satu rangkaian tepi terbuka dan klik **Simpan sisi A**. Pilih rangkaian kedua dan klik **Jahit ke B**. Untuk satu tusuk pengikat, gunakan satu verteks di tiap sisi. Secara default, jumlah titik kedua sisi harus sama. Jika berbeda, aktifkan **Cocokkan panjang busur** sebelum membuat jahitan. Pastikan kedua sisi tidak berbagi verteks. Periksa garis biru di tab **Debug** dan gunakan **Balik urutan B** jika garisnya bersilangan.

Benang hanya memberi gaya tarik. Panjang **Panjang kendur** dinyatakan dalam mm dan memperhitungkan tebal kain saat kontak diri aktif. Nilai **Tunda** dihitung dari awal simulasi. Gunakan **Pengencangan** untuk mengatur pengencangan dan **Selang ritsleting** untuk merambatkan pengencangan sepanjang jahitan. Nilai negatif pada **Selang ritsleting** membalik urutannya. Atur **Tahan** ke nilai positif agar jahitan terlepas setelah sejumlah frame tersebut sejak menutup. Nilai nol mempertahankan jahitan. Topologi mesh tidak berubah. Setelah mengedit, jalankan simulasi lagi. Untuk menjahit dua pakaian, gunakan **Simulasikan pasangan…** dengan plastisitas lentur yang sama. Aktifkan kontak dengan diri sendiri pada kedua pakaian lalu pilih metode awal **Standar**. Lihat [pengaturan dan perintah jahitan](../../Docs/PhysicalJobs.md#stitching).

### Menampilkan batasan saat pemutaran

Di tab **Debug**, aktifkan **Tampilkan batasan** untuk pakaian saat ini. Gunakan panel Viewport 2.0 standar. Anda dapat berpindah tab, mengubah pilihan, atau memutar animasi tanpa masuk ke mode lukis.

- Merah menandai verteks terkunci. Kunci ini didahulukan daripada batasan lunak.
- Kuning menandai verteks Pin saat ini. Jika verteks menjauh dari posisi ikat di ruang dunia, tanda silang oranye menunjukkan posisi tersebut dan garis putus-putus kuning menghubungkannya ke verteks.
- Untuk Hold, garis hijau menunjukkan kekurangan tinggi sepanjang sumbu +Y lokal.
- Hijau menandai Grab dan Attach. Garis hijau utuh menghubungkan verteks yang ditampilkan dengan targetnya saat ini, termasuk ofset ikatan. Garis putus-putus menghubungkan pusat berbobot dari target tersebut dengan titik asal pengendali. Jika kedua ujung berimpit, garis tidak digambar.
- Verteks berbobot positif diberi penanda. Kecerahannya mengikuti hasil kali bobot dan kekuatan saat ini. Penanda kosong yang redup berarti kekuatan nol. Pada kelompok yang rapat, penanda berupa titik kecil dan belah ketupat kosong. Gunakan **Lukis bobot** untuk memeriksa satu saluran atau peta pengikutan masukan.

Penanda membaca pengaturan terkini pada mesh simulasi yang terlihat. Setelah mengedit batasan, jalankan simulasi dan pasang cache baru untuk memperbarui gerakan. Penanda tidak muncul di panel yang memakai penggantian render lain. Tampilan penanda ditutup bersama Physics Manager dan diatur ulang saat Anda membuka atau membuat adegan.

### Memeriksa atau memperbarui ikatan

Pilih Pin, Attach, Grab, atau Hold di tab **Batasan**. Gunakan **Ke frame ikat** untuk kembali ke frame ikat semula. Pilih animasi masukan atau pasang cache yang sesuai, lalu klik **Periksa ikatan**. Periksa sumber, frame sampel, dan sublangkah. Tepat pada waktu sampel, pose yang direkam saat itu ditampilkan. Di antara dua sampel, pemutaran secara default mempertahankan pose sublangkah sebelumnya. Untuk cache biasa, pemutaran mempertahankan frame bulat sebelumnya. Jika interpolasi aktif, periksa kedua waktu sumber dan proporsi interpolasi sebelum memakai pose yang terlihat. Anda tetap dapat menggunakan cache dari simulasi lama jika membutuhkan pose tertentu dari versi itu.

Tabel menunjukkan jarak dalam mm dari posisi dunia yang tersimpan ke permukaan kain yang terlihat, termasuk verteks yang paling banyak bergeser. RMS menggunakan bobot yang dilukis, kecuali pada baris seluruh kain. Dua baris terakhir membandingkan pose yang terlihat dengan target saat ini dan target setelah pembaruan, sebelum kekuatan diterapkan. Perubahan pengendali pada frame ikat dapat menyisakan ofset meskipun posisi titik sudah diperbarui. Pilih target lagi hanya jika Anda ingin mengganti matriks inversnya juga.

**Konfirmasi posisi baru** mengganti semua posisi pada batasan ini, termasuk titik berbobot nol yang mungkin dilukis nanti. Waktu ikat semula, target, bobot, keyframe kekuatan, dan cache terpasang tidak berubah. Gunakan Undo dan Redo di Maya untuk beralih antara posisi semula dan posisi baru. Perubahan ini dapat memengaruhi lipatan dan kontak. Jalankan simulasi versi terpisah untuk membandingkan gerakan.

Dalam skrip, baca JSON yang dikembalikan oleh `cmds.pyrRebindConstraint(constraint=node)`. Setelah meninjau hasil pengukuran, jalankan kembali perintah yang sama pada frame yang sama dengan memberikan nilai `token` sebagai argumen `confirm`. Data diperiksa ulang sebelum perubahan diterapkan. Jika pratinjau kedaluwarsa, lakukan pemeriksaan lagi.

## Memeriksa hasil atau kegagalan

Pemilih kualitas hanya mengubah jumlah sublangkah per frame. Nilai khusus yang Anda masukkan tetap tersimpan. Atribut yang sama juga dapat diedit di Attribute Editor. Saat simulasi gagal, Physics Manager mengenali jenis kegagalan yang didukung. Selama ID objek dalam adegan masih valid, Anda dapat berpindah ke waktu dan memilih objek yang dilaporkan. Cache sebelumnya tetap terpasang.

Pilih satu versi simulasi fisika di tab **Cache** lalu klik **Lihat metrik solver** untuk membaca tabel kontak dan penggerak jika tersedia. Anda dapat melihat simpangan pengikutan maksimum, jarak bersih minimum setelah jari-jari kontak dikurangkan, cakupan, dan waktu pelepasan. Untuk membandingkan mesh dengan kepadatan berbeda, gunakan luas berbobot saat diam dan RMS berbobot luas. Pilih galat maksimum atau bobot yang dilukis di titik tersebut, lalu gunakan **Pilih komponen mesh** untuk menemukan verteksnya. Tabel lama mungkin tidak memiliki [kolom luas dan bobot](../../Docs/PhysicalJobs.md#drive-coverage). Pada Hold, [perpindahan tangensial dan jarak terangkat dari tumpuan](../../Docs/PhysicalJobs.md#free-motion-of-a-hold) mengukur gerakan yang diizinkan relatif terhadap target bergerak. Tiap puncak yang bernilai positif dapat ditemukan secara terpisah. Tabel lama mungkin tidak memiliki ukuran ini. Gunakan **Hitung rentang terpilih** untuk memeriksa tahap menahan atau melepas saja. Jika sebuah saluran memakai kekuatan parsial dan penuh, nilai maksimum saat kekuatan penuh ditampilkan terpisah. Untuk hasil simulasi dua pakaian, buka **Jarak antarpakaian… → Metrik penggerak per pakaian…** untuk menemukan verteks asal pada salah satu pakaian. Data ini berasal dari sampel diskret solver. Berpindah ke waktu di antara dua frame tidak menambahkan frame baru ke cache. File CSV merupakan catatan diagnostik yang terpisah dari verifikasi cache posisi. Tugas simulasi fisika baru dengan penumbuk menyertakan [rekaman kontak](../../Docs/ContactRecording.md) berisi target dan posisi teramati pada frame bulat.

Gunakan **Lihat penumbuk** di tab **Cache** untuk memeriksa versi **terpasang** dalam Viewport 2.0. Label versi pada tombol menunjukkan rekaman yang sedang dilihat. Pilih satu penumbuk dan frame bulat. Warna magenta menunjukkan animasi yang direkam saat simulasi. Warna sian menunjukkan permukaan hasil simulasi. Garis kuning menunjukkan simpangan dari target ke posisi hasil simulasi. Anda dapat memperpanjang garis ini tanpa mengubah skala kedua permukaan atau nilai maksimum yang dilaporkan dalam mm. Saat keduanya terlihat, tiap tepi terbagi dua untuk menunjukkan kedua permukaan. Gunakan **Hanya maksimum** untuk menampilkan vektor terbesar saja. Tekan **Q** untuk keluar. Hasil simulasi kain tetap valid jika rekaman kontak hilang atau rusak.

## Melukis peta bobot

Gunakan **Pyrrha > Paint Weights** untuk memilih **Ikuti animasi** atau batasan tertentu pada pakaian aktif. Setiap entri mencantumkan nama node dan target yang terhubung, jika ada. Anda juga dapat memilih **Lukis bobot** di halaman **Batasan**. Alat ini menampilkan bobot sementara dalam skala abu-abu pada mesh hasil simulasi di Viewport 2.0. Set warna mesh, material, dan riwayat konstruksi tetap utuh.

- Lingkaran luar menunjukkan jari-jari dalam cm. Di dalam lingkaran kecil, kuas bekerja dengan opasitas penuh. Pengaruhnya berkurang mengikuti tepi mesh dari segitiga yang terkena kuas. Gunakan **Hanya verteks pilihan** untuk membatasi perubahan pada verteks yang Anda pilih di pakaian ini sebelum mengaktifkan alat.
- Pilih mode ganti, tambah dengan nilai positif atau negatif, atau haluskan. Setiap sapuan menggunakan cakupan terluas pada tiap verteks. Menggerakkan kuas perlahan tidak membuat sapuan yang sama diterapkan berulang kali.
- Seret untuk melihat pratinjau, lalu lepaskan untuk menyimpan satu sapuan yang dapat diurungkan. Tekan **Esc** untuk membatalkan sapuan saat ini atau **Q** untuk keluar dan memulihkan pilihan. Pindah saluran di Physics Manager. Setelah mengedit, periksa kembali cache lama. Memulai perekaman juga menutup mode lukis.
- Anda hanya dapat memilih titik pada mesh hasil simulasi. Isolasi objek agar tidak terhalang geometri lain di adegan.

## Mentransfer bentuk ke mesh tampilan

Pilih mesh poligon terpisah dan ikat ke kain dengan `cmds.pyrBindWrap(cloth="Jersey_Cloth")`. Hasilnya memakai urutan verteks, UVs, grup material, dan animasi target. Pemetaan tiap verteks ditetapkan pada frame awal simulasi. Selalu periksa jarak pada mesh akhir. Lihat [Mentransfer bentuk ke mesh tampilan Maya yang terpisah](../../Docs/MayaWrap.md) untuk daftar perintah, batasan, dan cara memeriksa hasil.

## Mengekspor rangkaian deformasi

Gunakan **Pyrrha > Export Deformation…** atau tab **Keluaran** di Physics Manager. Ekspor kain dengan cache terpasang atau mesh tampilannya. Keluaran mempertahankan indeks poligon dan UV, menyimpan triangulasi di tiap sampel beserta transformasinya, dan dapat menyertakan masukan pada frame ikat. Baca [panduan rangkaian deformasi](../../Docs/Sequence.md) untuk perintah Maya, aturan pemeriksaan, struktur data biner, dan pembaca Python mandiri. Lihat [panduan Alembic](../../Docs/Alembic.md) untuk konversi dan pembacaan ulang secara terpisah dengan interpreter Python bawaan Maya 2022 atau 2025. Gunakan `Tools/Preview-Alembic.ps1 -MayaVersion 2022` atau `Tools/Preview-Alembic.ps1 -MayaVersion 2025` untuk meninjau satu hasil ekspor yang sudah diverifikasi atau membandingkan dua hasil secara berdampingan tanpa memuat modul Pyrrha untuk Maya.

## Adegan uji pengangkatan kelim

Setelah memasang proses simulasi native, arahkan `MAYA_MODULE_PATH` ke direktori staging dan `PYRRHA_TEST_PROJECT` ke proyek uji yang boleh dibuang. Jalankan `Tests/Maya/hem_demo.py` melalui mayapy dari Maya 2022 atau 2025. Skrip membuat kaus dengan skinning, torso, dan proksi telapak tangan yang dianimasikan. Secara default, setiap kali dijalankan, skrip membuat empat adegan biner di `scenes/HemLift_<id>` dan direktori terkait di `data` yang berisi daftar tugas serta hasil pengukuran. Uji standar menggunakan 30 fps, enam sublangkah per frame, dan rasio kekuatan penggerak tubuh 4000. Pengaturan ini khusus untuk adegan uji tersebut.

Bandingkan adegan pengangkatan kelim dan adegan pelepasan tertunda pada frame 87. Varian ketiga hanya mengubah cakupan kuas. Skrip memeriksa target bersama pada semua sublangkah, gerakan setelah pelepasan, pengikutan permukaan kontak, checksum tiap frame, dan pemutaran saat adegan dibuka kembali. Jalankan `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` atau `Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>` untuk menghasilkan gambar viewport yang sesuai. Dalam demo empat adegan, jalankan perintah yang sama dengan `-Suite ContactView` untuk menguji tampilan, isolasi kegagalan, dan pembersihan.

Untuk simulasi dengan mesh lebih rapat, tambahkan `--segments 4 --pair` saat menjalankan mayapy. Setiap tepi pada bentuk diam dibagi menjadi empat bagian sehingga profil bawaan menghasilkan 12462 verteks. Skrip menjalankan varian bebas dan varian pengangkatan kelim. Gunakan `--method mas` untuk mengaktifkan MAS pada semua varian demo baru. Verteks pakaian semula mempertahankan ID masing-masing. Setiap segitiga baru dapat ditelusuri ke segitiga asal. Bobot skinning dan kerah diinterpolasi, sedangkan UVs memiliki indeks tersendiri agar masukan tetap dapat dibandingkan. Cakupan kuas dihitung pada setiap permukaan baru setelah kain stabil. Periksa cakupannya sebelum membandingkan gerakan. Jika nvidia-smi tersedia, laporan waktu juga menyertakan sampel penggunaan memori **di seluruh perangkat**.

Jalankan `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>` menggunakan instalasi Python terpisah yang sudah dilengkapi [NumPy](https://numpy.org/). Analisis opsional membandingkan hasil simulasi yang dijalankan terpisah. Untuk mengukur gerakan di dalam satu segitiga mesh kasar, analisis hanya memakai hasil simulasi mesh rapat. Proyek ini tidak menyertakan NumPy atau memuatnya ke Maya.

## Verifikasi tambahan

- Uji kontrak antarmuka program pekerja memerlukan interpreter Python 3.7+ terpisah dengan pustaka standar. Build dengan `-DBUILD_TESTING=OFF` tidak memerlukannya.
- Program opsional `ClearanceProbe <job directory> <new.csv> [stride]` mengukur jarak kontak pada frame bulat yang memiliki rekaman kedua permukaan. Setiap pasangan ID segitiga yang dikembalikan diperiksa satu per satu.
- Pengujian Maya membuat subproyek sementara. Rangkaian uji CTest mencakup graf adegan, pengambilan sampel, penanganan kegagalan, eksekusi asinkron, dan akses acak.
- Untuk uji antarmuka opsional, buka proses PowerShell baru dan jalankan `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` atau `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`. Skrip membuka dan menutup sesi Maya tersendiri. Ulangi dengan `-Scale 1.5` untuk memeriksa tampilan yang diperbesar. Gunakan `-Suite Languages` untuk memeriksa semua bahasa panel, tata letak sempit, dan preferensi yang tersimpan. Gunakan `-Physics -Suite Environment` untuk menguji gravitasi, kontrol kontak, dan perbandingan dengan pengaturan yang direkam. Tambahkan `-Physics` pada rangkaian uji lengkap untuk menyertakan CUDA dan pemutaran data kontak. Tambahkan `-Suite Paint` untuk menguji interaksi langsung di Viewport 2.0, tampilan penanda, dan mesh besar. Log dan tangkapan layar tetap tersimpan di proyek uji.
- Tambahkan modul yang disiapkan ke `MAYA_MODULE_PATH`, lalu jalankan `Tests/Maya/benchmark.py` dengan mayapy bawaan Maya 2022 atau 2025. Argumen opsional menentukan nama file JSON baru untuk laporan. Pengukuran mencakup alur diagnostik 100000 titik beserta I/O aplikasi induk.

## Struktur kode sumber

- `Source/CPP/PyrrhaCore` berisi kode C++ yang tidak bergantung pada aplikasi induk dan digunakan kedua build.
- `Source/CPP/PyrrhaWorker` berisi program mandiri yang dikompilasi tanpa Maya.
- `Source/CPP/PyrrhaBake` menangani pemeriksaan dengan CPU, keluaran PNG linear, dan verifikasi berkelompok.
- `Source/CPP/PyrrhaUipc` berisi adaptor C++20 opsional untuk simulasi CUDA native.
- `Source/CPP/PyrrhaMaya` berisi adaptor Maya SDK yang dikompilasi tanpa pustaka solver.
- `Source/Python/pyrrha_physics` dan `Source/MEL` berisi skrip dan templat Maya.
- `Packaging`, `cmake`, dan `Tests` memuat berkas pengemasan modul, aturan build, dan pengujian.

## Kode sumber pihak ketiga

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0) disertakan dalam satu berkas header. Berkas [MIT license](../../Source/CPP/ThirdParty/nlohmann/LICENSE.MIT) dipasang di direktori lisensi modul.

[libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) ditetapkan pada versi tertentu sebagai submodul Git untuk program pekerja CUDA opsional. Gunakan perintah berikut untuk mengambil kode sumber versi tersebut.

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

Modul yang disiapkan tidak menyertakan libuipc. Kode sumbernya tetap tunduk pada [Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE), [NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE), serta ketentuan masing-masing berkas dari proyek asal, termasuk MPL-2.0 untuk pemecah nilai eigen yang diturunkan dari Eigen. Maya SDK merupakan dependensi eksternal.
