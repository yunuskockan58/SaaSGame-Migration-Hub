# SaaSGame Godot 4 → Unity (C#) Adım Adım Dönüşüm Prosedürü

Bu doküman, konuşulan tüm kararların **noktasına virgülüne** uygulanabilir, kalite kapılı (Quality Gate) teknik prosedürüdür.

---

## 1. Colab Üzerinde Açık Kaynak LLM Seçimi

| Colab GPU | Önerilen Model | VRAM / Quantization | Not |
|---|---|---|---|
| **Ücretsiz T4 (16 GB)** | `Qwen2.5-Coder-7B-Instruct` veya `14B` (4-bit) | 4-bit (bnb/GGUF/AWQ) | Çalışır ama ~69K satırda dosya arası tutarlılık ve Godot→Unity API eşleşmesinde sık hata yapar. Sadece basit `sim/` dosyalarında idare eder. |
| **Colab Pro — L4 (24 GB)** | `Qwen2.5-Coder-32B-Instruct` | 4-bit (AWQ / GGUF ~20 GB) | **En iyi fiyat/performans seçeneği.** |
| **Colab Pro+ — A100 (40/80 GB)** | `Qwen2.5-Coder-32B-Instruct` veya `Codestral-22B` | 8-bit / fp16 | Hızlı üretim + daha geniş context (bağımlı sınıf imzalarını birlikte vermek için kritik). |
| **Alternatif (Hafif MoE)** | `DeepSeek-Coder-V2-Lite` (16B) | 4-bit / fp16 | Hızlıdır ama 32B dense modeller kadar tutarlı C# mimarisi üretmez. |

> **Karar:** Minimum **L4 (24 GB)** üzerinde 4-bit `Qwen2.5-Coder-32B-Instruct` hedeflenir. `temperature = 0.0` veya `0.1` ile deterministik kod üretimi yapılır.

---

## 2. En Büyük Tuzak: Derleyicisiz Çeviri Yapma

LLM'e "dosyayı C#'a çevir ve pushla" demek yüzlerce derleme hatası biriktirir. Bu yüzden proje iki doğrulama katmanına bölünür:

1. **`scripts/sim/` + `tests/` → Saf C# (.NET 8):** Colab'a `.NET 8 SDK` kolayca kurulur. Her dosyadan sonra `dotnet build` ve `dotnet test` çalıştırılır; hata çıktısı LLM'e geri beslenir (max 3 retry).
2. **`scripts/office/`, `scripts/ui/`, `scripts/qa/` → Unity Adapter + Unity Editor:** Colab Linux ortamında Unity Editor lisans/kurulumu zahmetlidir. Bu dosyalar ince bir `Adapters/` katmanına dayanacak şekilde çevrilir ve final derleme doğrulaması lokal Unity Editor veya CI runner'da yapılır.

---

## 3. Hedef GitHub Repo Yapısı (`SaaSGame-Unity`)

```text
SaaSGame-Unity/
├── UnityProject/                 # Tam Unity projesi
│   ├── Assets/
│   │   ├── Data/                 # data/*.json birebir kopyası
│   │   ├── Art/                  # .glb, .png (glTFast paketi ile doğrudan yüklenir)
│   │   ├── Scenes/               # Main.unity, Menu.unity
│   │   └── Scripts/
│   │       ├── Core/             # scripts/sim/ karşılığı (UnityEngine bağımsız)
│   │       ├── Office/           # scripts/office/ karşılığı
│   │       ├── UI/               # scripts/ui/ karşılığı
│   │       ├── QA/               # scripts/qa/ karşılığı
│   │       └── Adapters/         # Godot→Unity yardımcı katmanı (JSON, IO, RNG, Log)
│   ├── Packages/manifest.json    # glTFast + TextMeshPro + Newtonsoft.Json
│   └── ProjectSettings/
├── dotnet/
│   ├── SaaSGame.Core.csproj      # UnityProject/Assets/Scripts/Core'u derler (Colab doğrulaması)
│   └── SaaSGame.Tests.csproj     # tests/ karşılığı xUnit/NUnit testleri
├── migration/
│   ├── manifest.json             # Tüm dosyaların çeviri sırası ve durumu
│   ├── api_contracts.json        # Çevrilmiş C# sınıf/metot imzaları (tutarlılık için)
│   ├── glossary.md               # Sabit GDScript → C# eşleşme kuralları
│   └── logs/                     # Dosya bazlı build/test hata kayıtları
└── .gitignore                    # Standart Unity + .NET + Colab çıktıları
```

**Avantaj:** `Core/` (simülasyon) hem Colab'da `.NET SDK` ile derlenip test edilir, hem de Unity içinde sıfır değişiklikle çalışır.

---

## 4. 7 Fazlı Katı Dönüşüm Prosedürü

Bir fazın **Çıkış Kapısı (Quality Gate)** geçilmeden sonraki faza geçilmez.

### Faz 0 — Envanter ve Bağımlılık Grafiği
- `scripts/build_manifest.py` ile tüm `scripts/**/*.gd` ve `tests/**/*.gd` taranır.
- Her dosya için `extends`, `class_name`, `preload`/`load` bağımlılıkları çıkarılır.
- Topolojik sıralama yapılır (önce bağımlılığı olmayan dosyalar, en son `main.gd` ve `menu_080.gd`).
- Çıktı: `migration/manifest.json` (`status: "pending"`).
- **Çıkış Kapısı:** Tüm 146 uygulama scripti ve 174 test scripti manifest'te kayıtlı olmalı.

### Faz 1 — Veri ve Görsel Varlıkların Taşınması
- `data/*.json` → `UnityProject/Assets/Data/` (değiştirilmeden).
- `assets/**/*.glb` ve `assets/**/*.png` → `UnityProject/Assets/Art/` (`.import`, `.uid` hariç; `.blend` dosyaları istenirse `SourceArt/` altına ayrılır).
- Unity `Packages/manifest.json` içine `com.unity.cloud.gltfast` ve `com.unity.nuget.newtonsoft-json` eklenir.
- **Çıkış Kapısı:** Veri ve `.glb`/`.png` dosya sayısı birebir tutmalı; hiçbir `.import` veya `.uid` kopyalanmamış olmalı.

### Faz 2 — `scripts/sim/` → Saf C# (`Core/`)
- `migration/glossary.md` kuralları her LLM çağrısının system prompt'una eklenir.
- Her dosya çevrildiğinde:
  1. `dotnet build dotnet/SaaSGame.Core.csproj` çalıştırılır.
  2. Hata varsa compiler çıktısı LLM'e geri verilir (**max 3 retry**).
  3. 3 denemede geçmezse dosya `status: "blocked"` işaretlenir, hata `migration/logs/` altına yazılır ve durup/raporlanır.
  4. Geçerse sınıf/metot imzaları `migration/api_contracts.json` içine kaydedilir ve commit/push edilir.
- **Çıkış Kapısı:** 56/56 `sim` dosyası sıfır compiler hatası ile `dotnet build` geçmeli.

### Faz 3 — `tests/` → C# xUnit/NUnit (`SaaSGame.Tests`)
- 174 test dosyası manifest sırasıyla çevrilir (önce `sim` testleri).
- Her test dosyasında `dotnet test dotnet/SaaSGame.Tests.csproj` çalıştırılır (max 3 retry).
- **Çıkış Kapısı:** `sim` kapsamındaki tüm testler yeşil. Başarısız olan testler gerçek davranış farkı olarak analiz edilip `Core/` düzeltilir.

### Faz 4 — Unity Adapter Katmanı (`Adapters/`)
- `office/`, `ui/` ve `qa/` katmanlarının ihtiyaç duyduğu Godot API'lerini tek noktada karşılayan ince C# yardımcı sınıfları oluşturulur:
  - `JsonLoader` (`FileAccess` + `JSON`)
  - `AssetLoader` (`ResourceLoader` + `.glb` için glTFast wrapper)
  - `NodeHelpers` (`Node3D`, `Transform`, `MeshInstance3D`, `StandardMaterial3D`)
  - `UiHelpers` (`Control`, `Theme`, `StyleBox`, `Button`, `Label`, `VBoxContainer`/`HBoxContainer`)
  - `LogAdapter` (`push_error`, `push_warning`, `print`)
- **Çıkış Kapısı:** Tüm adapter imzaları `migration/api_contracts.json` içine işlenir.

### Faz 5 — `scripts/office/` → Unity 3D (`Office/`)
- Önce `RefCounted` olan 21 dosya, ardından 3 `Node3D`, 1 `Node`, 1 `Control` dosyası çevrilir.
- Godot node hiyerarşisi → `GameObject` + `Transform` + `MonoBehaviour`.
- `.glb` yükleme → `AssetLoader` (glTFast).
- **Çıkış Kapısı:** 26/26 dosya çevrilmiş ve `api_contracts.json` güncel olmalı.

### Faz 6 — `scripts/ui/` ve `scripts/qa/` → Unity UI (`UI/` & `QA/`)
- **`menu_071.gd` → `menu_080.gd` zinciri** kesinlikle alttan üste, tek tek çevrilir. Her dosya bir öncekinin `api_contracts.json` imzasını alır.
- `Control` / `Theme` → Unity `uGUI` (`Canvas`, `RectTransform`, `Button`, `TMP_Text`) veya `UI Toolkit`.
- `scripts/qa/` altındaki 12 dosya çevrilir.
- **Çıkış Kapısı:** 52 `ui` + 12 `qa` dosyası `done` veya açıkça belgelenmiş `blocked` durumunda olmalı.

### Faz 7 — Unity Editor Final Derleme & Godot İzlerini Sıfırlama
- Hedef repoda `*.gd`, `*.tscn`, `*.tres`, `*.import`, `*.uid`, `project.godot` araması → **0 sonuç** olmalı.
- Unity Editor'de proje açılır: `0` Console Error, `Menu.unity` → `Main.unity` geçişi, `1280×720` çözünürlük ve temel oynanış smoke testi yapılır.
- Kalan tüm `blocked` dosyalar tek listede kapatılır.

---

## 5. Colab Kesintisine Karşı Zorunlu Güvenlik ve Süreklilik Kuralları

1. **Tek dosya = tek checkpoint:** Her başarılı dosya çevirisinden sonra `manifest.json` ve `api_contracts.json` güncellenir, ardından `git commit && git push` yapılır.
2. **Kaldığı yerden devam:** Colab oturumu kopsa bile notebook yeniden başlatıldığında `status == "pending"` olan ilk dosyadan devam eder.
3. **Bağlam disiplini:** Bir LLM isteğinde tüm proje gönderilmez. Yalnızca:
   - Çevrilecek tek `.gd` dosyası,
   - `migration/glossary.md`,
   - O dosyanın bağımlı olduğu sınıfların `migration/api_contracts.json` imzaları gönderilir.
4. **Sır güvenliği:** GitHub token yalnızca Colab Secrets (`GH_TOKEN`) üzerinden okunur; asla notebook hücresine veya git'e yazılmaz.
5. **Retry limiti:** Dosya başına en fazla **3 düzeltme denemesi**. Aşılırsa `blocked` işaretlenir, sonsuz döngüye girilmez.
