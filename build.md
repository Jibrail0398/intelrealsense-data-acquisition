# Build & Run: RealSense Collector (Desktop dan APK Android)

Panduan kerja lokal (file ini masuk `.gitignore`). Panduan untuk pengguna akhir ada di `README.md`.
Spesifikasi teknis port Android ada di `android/docs/PARITY.md`.

> **Status per 18 Nov 2026 (branch `feat/android-apk`)**
>
> | Bagian | Status |
> | --- | --- |
> | Desktop (FastAPI + Vue) | ✅ bisa dijalankan sekarang (§2) |
> | Build frontend produksi | ✅ bisa sekarang (§5) |
> | Toolchain Android + build `librealsense.aar` | ✅ dieksekusi 21 Nov 2026: `android/tools/build-librealsense-aar.sh` (otomatis instal paket SDK, clone, patch, build, vendor) |
> | Proyek `android/` Fase 1 (Gradle, app diagnostik) | ✅ `./gradlew :app:assembleDebug` dan `:app:assembleRelease` lulus, unit test 6/6. applicationId `com.stuntingdetection.rscollector` |
> | Fase 2–5 (server lokal, WebView, `build-apk.sh`) | ⏳ perintah bertanda ⏳ di §6–§9 baru berlaku setelah fase terkait selesai |

---

## 0. Ringkasan alur

```
        ┌──────── desktop ─────────┐            ┌──────────────── APK ─────────────────┐
backend/ (FastAPI :8000)            │  frontend/ ──npm run build──► dist/ ──► android/app assets
frontend/ (Vite :5173, proxy /api)  │  librealsense v2.59.2 ──gradle──► librealsense.aar ──► android/app/libs
./start.sh                          │  android/ ──gradlew :app:assembleDebug──► app-debug.apk ──adb──► HP
```

Urutan terbaik untuk mesin baru:
1. Jalankan versi desktop dalam mode mock (§2). Ini memastikan Python, Node, dan frontend sehat.
2. Siapkan toolchain Android (§3). Cukup sekali per mesin.
3. Build `librealsense.aar` (§4). Cukup sekali per versi librealsense.
4. Build frontend (§5), lalu APK (§6).
5. Uji di emulator dengan mode mock (§8), baru di HP dengan D435 (§7).

---

## 1. Kebutuhan

| Komponen | Versi | Untuk | Catatan |
| --- | --- | --- | --- |
| Python | 3.12 (pyenv, `backend/.python-version`) | desktop | |
| Node.js | **24** (`.nvmrc`), minimal 22.18 | frontend | Mesin ini masih punya `v22.14.0`. Jalankan `nvm install && nvm use` dulu |
| JDK | **21 LTS** | Gradle/AGP | **Jangan pakai JDK 25 bawaan Fedora 44**: Gradle 8.x tidak berjalan di JDK 25. Fedora 44 tidak punya paket `java-21-openjdk` (§3.1) |
| Android SDK | `~/Android/Sdk` | APK | Sudah ada: platform `android-37`, build-tools `36.0.0`, platform-tools, emulator |
| Android cmdline-tools (`sdkmanager`) | latest | instal paket SDK | **Belum ada** di mesin ini |
| NDK | **28.0.13004108** (persis, dipin oleh `librealsense/build.gradle` upstream) | build AAR | belum ada |
| CMake (SDK) | 3.22.1 | build AAR | belum ada |
| Platform SDK | `android-35` + build-tools `35.0.0` | build AAR (`compileSdk 35`, AGP 8.9.1) | belum ada |
| Gradle | 8.11.1 atau lebih baru di seri 8.x | build AAR | Upstream tidak menyertakan `gradle-wrapper.jar` (§4.2) |
| HP Android | Android 8.0+ (API 26), USB‑C dengan dukungan OTG, idealnya port USB 3 | runtime | |
| Kabel | USB‑C ke USB‑C yang mendukung **data USB 3** (bukan kabel charge saja) | runtime | |

---

## 2. Menjalankan versi desktop (sudah bisa)

Instalasi lengkap ada di `README.md` §3. Setelah itu:

```bash
# Uji cepat tanpa kamera
sed -i 's/^CAMERA_BACKEND=.*/CAMERA_BACKEND=mock/' backend/.env     # kembalikan ke auto setelah selesai
./start.sh                                                         # buka http://127.0.0.1:5173
```

Tes yang wajib lulus sebelum mengerjakan Android:

```bash
cd backend && .venv/bin/python -m pytest          # 18 passed
cd ../frontend && npx vitest run                  # 4 passed
npm run type-check
```

> Jangan memanggil `POST /api/v1/system/pick-directory` dari skrip otomatis di desktop. Endpoint itu
> membuka dialog folder di layar dan menunggu hingga 10 menit.

Perbarui kontrak setiap kali backend berubah:

```bash
backend/.venv/bin/python android/contract/dump_contract.py
git diff --stat android/contract/            # perubahan kontrak = pekerjaan untuk sisi Android
```

---

## 3. Toolchain Android (sekali per mesin)

### 3.1 JDK 21
Pilih salah satu:
- **Android Studio** (paling mudah): JBR bawaannya adalah JDK 21.
  `export JAVA_HOME=/opt/android-studio/jbr` (sesuaikan dengan lokasi instalasi).
- **SDKMAN**: `sdk install java 21.0.<x>-tem` lalu `sdk use java 21.0.<x>-tem` (pilih build 21 terbaru dari `sdk list java`).
- **Tarball Temurin 21** dari adoptium.net, diekstrak ke `~/.jdks/`.

Cek: `java -version` harus menampilkan `21.x`. Jangan mengganti JDK sistem. Cukup set `JAVA_HOME` per shell
atau lewat `org.gradle.java.home` di `~/.gradle/gradle.properties`.

### 3.2 Android cmdline-tools + paket SDK
1. Unduh *Command line tools only* untuk Linux dari <https://developer.android.com/studio#command-line-tools-only>.
2. Ekstrak sehingga strukturnya menjadi `~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager`.
3. Tambahkan ke `~/.bashrc`:

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
```

4. Instal paket (ukurannya beberapa GB; NDK sendiri paling besar):

```bash
sdkmanager --licenses
sdkmanager --install \
  "platform-tools" \
  "platforms;android-35" "build-tools;35.0.0" \
  "ndk;28.0.13004108" "cmake;3.22.1" \
  "system-images;android-35;google_apis;x86_64"      # untuk emulator mode mock (§8)
```

5. Cek: `sdkmanager --list_installed`.

---

## 4. Build `librealsense.aar` v2.59.2 (sekali per versi)

Tidak ada AAR siap pakai: rilis GitHub tidak menyertakannya, repo Maven `egiintel.jfrog.io` sudah mati, dan
Maven Central tidak punya artefaknya (detail di `PARITY.md` §0). Karena itu AAR di-build dari source.

### 4.1 Ambil source (dipin ke tag)

```bash
mkdir -p ~/src && cd ~/src
git clone --depth 1 --branch v2.59.2 https://github.com/realsenseai/librealsense.git librealsense-2.59.2
cd librealsense-2.59.2
git rev-parse HEAD        # harus e535e2445cfd00c31f67761ec13e0f99cb31c2dc
```

Clone penuh diperlukan (bukan sparse), karena CMake mem-build seluruh library dari root repo.

### 4.2 Siapkan Gradle wrapper (tidak ada di upstream)
`wrappers/android/gradlew` ada, tetapi `gradle/wrapper/gradle-wrapper.jar` dan `.properties` **tidak ada**,
sehingga `./gradlew` langsung gagal. Buat wrapper-nya dengan Gradle lokal:

```bash
# Gradle 8.11.1: lewat SDKMAN (sdk install gradle 8.11.1) atau unduh dari https://gradle.org/releases/
cd wrappers/android
echo "sdk.dir=$ANDROID_HOME" > local.properties
gradle wrapper --gradle-version 8.11.1
```

### 4.3 Build (hanya modul library)

```bash
export JAVA_HOME=<path JDK 21>
./gradlew :librealsense:assembleRelease --no-daemon
```

- Proses ini meng-compile librealsense C++ untuk `arm64-v8a` dan `x86_64` dan bisa makan waktu lama (puluhan menit
  di laptop 8 core). Gunakan `:librealsense:` agar contoh-contoh aplikasinya tidak ikut di-build.
- Hasilnya: `wrappers/android/librealsense/build/outputs/aar/librealsense-release.aar`.

### 4.4 Vendor ke repo

```bash
mkdir -p <repo>/android/app/libs
cp librealsense/build/outputs/aar/librealsense-release.aar <repo>/android/app/libs/librealsense-2.59.2.aar
sha256sum <repo>/android/app/libs/librealsense-2.59.2.aar
```

Catat versi, commit, NDK, dan sha256 di `android/app/libs/README.md` (dibuat di Fase 1). Cara menyimpan
file biner ini di git (commit langsung atau Git LFS) masih menunggu keputusan.

---

## 5. Build frontend untuk APK (sudah bisa)

```bash
cd frontend
nvm use                 # Node 24
npm ci                  # instal bersih sesuai package-lock.json
npm run build           # type-check + vite build -> frontend/dist/
```

`dist/` sama persis untuk desktop dan Android karena base URL API-nya relatif (`/api/v1`). ⏳ Mulai Fase 5,
task Gradle akan menjalankan perintah ini otomatis dan menyalin `dist/` ke assets APK, jadi langkah manual ini
hanya untuk debugging.

---

## 6. Build APK debug ⏳ (setelah Fase 2)

```bash
cd android
./build-apk.sh                      # ⏳ dibuat di Fase 5: build frontend + :app:assembleDebug
# atau langsung:
./gradlew :app:assembleDebug        # ⏳
ls app/build/outputs/apk/debug/     # app-debug.apk
```

Mode kamera dipilih saat build (setara `CAMERA_BACKEND`), mis. `-PcameraBackend=mock` untuk emulator.
Nama properti finalnya ditetapkan di Fase 2.

---

## 7. Instal & uji di HP dengan D435 ⏳

**Port USB‑C HP akan dipakai kamera**, jadi gunakan **wireless debugging** (Android 11+) untuk `adb`:

```bash
# HP: Opsi pengembang -> Wireless debugging -> Pair device with pairing code
adb pair <ip>:<port-pairing>        # masukkan kode
adb connect <ip>:<port>
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

Lalu:
1. Colok D435 ke HP dengan kabel USB‑C ↔ C data USB 3. Aplikasi seharusnya menawarkan diri untuk dibuka (filter VID `0x8086`).
2. Izinkan akses USB.
3. Ikuti checklist di `android/docs/MANUAL_TEST_PHASE1.md` (⏳ Fase 1): tipe USB 2.x vs 3.x, FPS per resolusi,
   streaming 10 menit, serta cabut lalu colok ulang kamera.

Log:

```bash
adb logcat -s "librs DeviceWatcher" "librs Enumerator" "librs UsbUtilities" "librs MessagesHandler"   # tag dari AAR
adb logcat --pid=$(adb shell pidof -s <applicationId>)                                                # ⏳ app ID ditetapkan di Fase 1
```

Kalau HP tidak menyediakan daya cukup, kamera akan hilang-muncul. Coba kabel lain, matikan penghemat
baterai, atau gunakan hub OTG berdaya.

---

## 8. Emulator mode mock & contract test ⏳

```bash
avdmanager create avd -n rs-mock -k "system-images;android-35;google_apis;x86_64"
emulator -avd rs-mock &
adb install -r android/app/build/outputs/apk/debug/app-debug.apk     # build dengan mode mock
adb forward tcp:<PORT> tcp:<PORT>                                    # ⏳ PORT ditetapkan di Fase 2
curl http://127.0.0.1:<PORT>/api/v1/system/health
```

Contract test yang sama dijalankan terhadap kedua implementasi (⏳ Fase 6):

```bash
BASE_URL=http://127.0.0.1:8000  <perintah contract test>     # FastAPI, CAMERA_BACKEND=mock
BASE_URL=http://127.0.0.1:<PORT> <perintah contract test>    # APK mock via adb forward
```

---

## 9. Build release & signing ⏳

Keystore dan password **tidak pernah** masuk repo.

```bash
# Sekali saja, simpan di luar repo (mis. ~/keys/) dan backup
keytool -genkeypair -v -keystore ~/keys/realsense-collector.jks -alias collector \
  -keyalg RSA -keysize 4096 -validity 10000
```

Simpan kredensial di `~/.gradle/gradle.properties` (di luar repo) atau di variabel environment CI:

```properties
RSC_KEYSTORE=/home/<user>/keys/realsense-collector.jks
RSC_KEYSTORE_PASSWORD=...
RSC_KEY_ALIAS=collector
RSC_KEY_PASSWORD=...
```

```bash
./gradlew :app:assembleRelease                                    # ⏳ signingConfig membaca properti di atas
$ANDROID_HOME/build-tools/35.0.0/apksigner verify --print-certs app/build/outputs/apk/release/app-release.apk
```

Untuk release, aktifkan R8 dengan aturan keep untuk kelas `com.intel.realsense.librealsense.**`. Wrapper
memakai JNI dan intrinsics dibaca lewat reflection (`PARITY.md` §5.2).

---

## 10. Mengambil dataset dari HP ke PC ⏳ (lokasi final ditetapkan di Fase 4)

Rencana default: `/storage/emulated/0/Android/data/<applicationId>/files/…`

- **MTP (kabel)**: colok HP ke PC, pilih mode *File transfer*, lalu buka folder `Android/data/<applicationId>/files`.
- **adb**: `adb pull /storage/emulated/0/Android/data/<applicationId>/files/datasets ./datasets-hp`

Struktur `{folder}/{format}/{kelas}/{kelas}-NNNN.ext` sama dengan desktop, sehingga dataset dari kedua platform
bisa langsung digabung. Pastikan nomor urut tidak bentrok dengan memakai nama project yang berbeda per perangkat.

---

## 11. Pemecahan masalah build

| Gejala | Penyebab | Solusi |
| --- | --- | --- |
| `Unsupported class file major version 69` atau Gradle menolak JVM | Gradle berjalan di JDK 25 | Set `JAVA_HOME` ke JDK 21 (§3.1) |
| `./gradlew: ... gradle-wrapper.jar` tidak ditemukan | Upstream tidak menyertakan wrapper | §4.2 |
| `NDK not configured` / `[CXX1101] NDK at ... did not have a source.properties` | NDK `28.0.13004108` belum terpasang | `sdkmanager --install "ndk;28.0.13004108"` |
| `SDK location not found` | `local.properties` tidak ada | `echo "sdk.dir=$ANDROID_HOME" > local.properties` |
| CMake tidak ditemukan | paket SDK `cmake` belum ada | `sdkmanager --install "cmake;3.22.1"` |
| Build native kehabisan memori | build CMake paralel di RAM 16 GB | Tutup aplikasi lain dan jalankan ulang dengan `--max-workers=2`. Tambahkan `-Pandroid.native.buildOutput=verbose` untuk melihat langkah yang gagal |
| `Option.java:102: error: enum constant not expected here` | Bug di tag v2.59.2 (`OPTION_SAFETY_MODE(96);`) | Skrip build mem-patch otomatis; lihat `android/app/libs/README.md` |
| `Manifest merger failed : Attribute application@allowBackup` | Manifest AAR memakai `allowBackup=true` | Sudah ditangani dengan `tools:replace` di manifest app |
| `librealsense-2.59.2.aar belum ada` saat sync Android Studio | AAR belum di-build | `android/tools/build-librealsense-aar.sh` |
| `npm run build` gagal di Node 22.14 | Versi Node di bawah 22.18 | `nvm install && nvm use` (Node 24) |
