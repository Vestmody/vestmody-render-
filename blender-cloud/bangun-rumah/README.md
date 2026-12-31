# Bangun Rumah — Animasi Proses 7 Tahap (Eevee GitHub Actions)

Repo publik ini khusus render, agar Actions gratis tanpa makan jatah
menit repo privat. Isinya hanya scene render bangun rumah.

Video vertikal 1080x1920, 24 fps, 480 frame, 20 detik.
Prosesnya: lahan → fondasi → lantai bawah → lantai atas → atap →
detail → selesai (etalase menyala, tahan akhir 4 detik).

Isi folder `blender-cloud/bangun-rumah/`:
- `build_bangun_rumah.py` — script animasi/chunk.
- `Bangun_Rumah_asli.py`, `bank_material_fix.py`,
  `Atmosfer_tes_cycles.py`, `Motion_asli.py` — modul pendukung.
- `bangun-rumah-eevee.yml` — salinan workflow, disalin manual.
- `README.md` — file ini.

## Langkah jalanin

Paket v2: **24 chunk x 20 frame, TAA 8** (run lama chunk 40 frame
TAA 16 cancelled kena timeout 45 menit).

1. Buka repo `Vestmody/vestmody-render-` → folder
   `blender-cloud/bangun-rumah` → file `bangun-rumah-eevee.yml` →
   salin SEMUA isinya. Harus ada baris `chunk: [0, 1, 2, ... 23]`
   dan `TAA_SAMPLES: "8"`.
2. Buat workflow: **Add file → Create new file**, nama persis
   `.github/workflows/bangun-rumah-eevee.yml`, tempel isi tadi,
   **Commit changes** ke `main`.
3. Tab **Actions** → **Bangun Rumah Eevee (proses 7 tahap)** →
   **Run workflow** → tombol hijau **Run workflow**.
4. Tunggu 24 job render + 1 job `gabung` hijau semua.
5. Download artifact **`bangun-rumah-eevee-hasil`**
   (`bangun-rumah-proses-eevee.mp4` + still + `ffprobe.txt`).
   Artifact `bangun-rumah-chunk-*` abaikan.
6. Kalau ada job merah/cancelled: screenshot nama job + baris error
   terakhir, jangan re-run dulu sebelum dicek.

## Catatan teknis

- Blender dipin **4.2.9 LTS** dari mirror resmi, versi diverifikasi.
- Eevee TAA 8, software GL di Actions, resolusi 1080x1920.
- Audio MP4 senyap; suara tahap berikutnya.
