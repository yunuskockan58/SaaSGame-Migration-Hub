# SaaSGame-Migration-Hub (Public)

**SaaSGame** projesini Google Colab üzerinde açık kaynak kodlama LLM'leri kullanarak **tamamen Godot bağımsız Unity 6 / C#** yapısına dönüştüren orkestrasyon reposudur.

## Public Repolar
- **Migration Hub (bu repo):** `https://github.com/yunuskockan58/SaaSGame-Migration-Hub`
- **Hedef Unity 6 / C# Repo:** `https://github.com/yunuskockan58/SaaSGame-Unity`

> **Kaynak Repo:** `yunuskockan58/SaaSGame` (private, salt-okunur). Colab notebook/script `GH_TOKEN` ile klonlar; kaynak repoya hiç yazılmaz.

---

## Çalışma Stratejisi (Güncel: 2026-12-28)
Tüm 320 dosyayı tek seferde çalıştırmak yerine **10'lu partiler (`MAX_TOTAL = 10`)** halinde ilerliyoruz:
- **Aktif GPU / Model:** Google Colab **L4 (24 GB)** + **`Qwen/Qwen2.5-Coder-14B-Instruct-AWQ`** (`--max-model-len 16384`, `--gpu-memory-utilization 0.92`, saatte ~2.73 birim).
  - *(A100/G4 sırası gelirse aynı kodda `MODEL_ID = 'Qwen/Qwen2.5-Coder-32B-Instruct-AWQ'` ve `MAX_CTX = 32768` yapılabilir.)*
- **Katman Sırası:** `core_office` → `sim` → `office` → `ui` → `qa` → `tests`
  - `core_office` (14 saf `RefCounted` kural dosyası) `sim` (56) dosyalarından **önce** çevrilir (ör. `AreaRent` → `FreeformWalls`).
- **Retry Limiti:** `max_retries = 2` (süre israfını önlemek için).
- **Her dosyadan sonra otomatik checkpoint:** `migration/manifest.json`, `migration/api_contracts.json` ve `migration/logs/*.log` GitHub'a push edilir.

### Aktif Kurallar & Uygulanan Düzeltmeler
- `SaaSGame-Unity/UnityProject/Assets/Scripts/Core/CoreRuntime.cs` içinde `Int2`, `Int3`, `ColorRgba`, `LogAdapter`, `SeededRandom`, `JsonHelper`, `MathHelpers` ve `DictExtensions` (`GetOrDefault`, `GetInt`, `GetDouble`, `GetBool`, `GetString`, `GetDict`, `GetList`) hazır.
- `SaaSGame-Unity/dotnet/Directory.Build.props` ile `obj/` klasörleri izole edildi; `SaaSGame.Tests.csproj` içinde `EnableDefaultCompileItems=false` ayarlı.
- `migration/glossary.md`: `const` sadece ilkel tiplerde (`Dictionary`/`List` için `public static readonly`), `public static class` yasak, `: RefCounted` yasak, `NotImplementedException` / uydurma stub yasak.
- `colab/run_batch_10.py`: Zararsız `res://` yollarını otomatik `Data/` / `Art/` olarak temizler.

### Güncel Durum (2026-12-29 Sabah — A100 40 GB + Issue Takibi)
- **Aktif GPU / Model:** Google Colab **A100 (40 GB)** + **`Qwen/Qwen2.5-Coder-32B-Instruct-AWQ`** (`--max-model-len 32768`, `--gpu-memory-utilization 0.92`, `max_out = 12288`).
- **`done` (3):** `scripts/office/equipment_catalog.gd`, `scripts/office/floor_tiles.gd`, `scripts/sim/guided_staff.gd`
- **`blocked` (0):** Önceki 9 takılan dosya `pending` durumuna çekildi.
- **`pending` (317):** `core_office` (12), `sim` (55), `office` (12), `ui` (52), `qa` (12), `tests` (174).
- **Aktif Runner:** `colab/run_day_shift.py` (`MODEL_ID`, `MAX_CTX`, `ONLY_LAYER`, `MAX_FILES` env değişkenlerini destekler; tüm takip [GitHub Issues](https://github.com/yunuskockan58/SaaSGame-Migration-Hub/issues) #1–#24 üzerinden yapılır).

---

## Başka PC'den Ertesi Gün Devam Etme
1. Colab'da **L4 GPU** seç ve **`.NET 8` + repolar + `vLLM (14B)`** kurulum hücresini çalıştır (`GH_TOKEN` için `getpass.getpass`).
2. 10'lu partiyi tek satırla başlat:
   ```python
   !python3 /content/migration_work/hub/colab/run_batch_10.py
   ```
3. Her parti bittiğinde `migration/manifest.json` ve `migration/logs/` çıktısına bakıp gerekirse `glossary.md` / `CoreRuntime.cs` güncelleyerek sonraki 10'lu partiye geç.

---

## Manifest Özeti (v2)
- Toplam: **320 dosya / 68.792 satır GDScript**
- **Faz 2 — Saf C# `Core/` (70 dosya):** `core_office` (14) + `sim` (56) → Colab'da `.NET 8` ile doğrudan derlenir.
- **Faz 5 — Unity 3D `Office/` (12 dosya):** `Node3D`/`Node`/`Control`/görsel yardımcı kullananlar.
- **Faz 6 — Unity `UI/` (52) + `QA/` (12):** `menu_071 → menu_080` zinciri alttan üste sıralı.
- **Faz 7 — `tests/` (174 dosya):** xUnit test projesi (`dotnet test`).
