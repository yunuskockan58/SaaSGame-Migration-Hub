# SaaSGame-Migration-Hub (Public)

**SaaSGame** projesini Google Colab üzerinde açık kaynak kodlama LLM'leri (`Qwen2.5-Coder-32B-Instruct-AWQ`) kullanarak **tamamen Godot bağımsız Unity 6 / C#** yapısına dönüştüren orkestrasyon reposudur.

## Public Repolar
- **Migration Hub (bu repo):** `https://github.com/yunuskockan58/SaaSGame-Migration-Hub`
- **Hedef Unity / C# Repo:** `https://github.com/yunuskockan58/SaaSGame-Unity` (Faz 1 veri & asset'ler, `CoreRuntime.cs`, `Adapters/`, `.csproj` ve `SmokeTests` hazır!)

> **Kaynak Repo:** `yunuskockan58/SaaSGame` (private, salt-okunur). Colab notebook `GH_TOKEN` Secret'ını kullanarak klonlar; kaynak repoya hiç yazılmaz.

## Güncel Manifest Özeti (v2)
- Toplam: **320 dosya / 68.792 satır GDScript**
- **Faz 2 — Saf C# `Core/` (71 dosya):** `sim` (56) + `core_office` (15 saf `RefCounted` kural dosyası) → Colab'da `.NET 8` ile doğrudan derlenir!
- **Faz 5 — Unity 3D `Office/` (11 dosya):** `Node3D`/`Node`/`Control` kullanan dosyalar
- **Faz 6 — Unity `UI/` (52) + `QA/` (12):** `menu_071 → menu_080` zinciri alttan üste sıralı
- **Faz 7 — `tests/` (174 dosya):** xUnit test projesi (`dotnet test`)

## Hızlı Başlangıç (Google Colab)
1. GitHub'da **Fine-grained PAT** oluştur (`Contents: Read and write` — `SaaSGame`, `SaaSGame-Migration-Hub`, `SaaSGame-Unity`).
2. `colab/saasgame_godot_to_unity_colab.ipynb` dosyasını Google Colab'a yükle.
3. GPU olarak **L4 (24 GB)** veya **A100 (40/80 GB)** seç.
4. Colab **Secrets** → `GH_TOKEN` ekle.
5. Hücreleri sırasıyla çalıştır. `LAYER_FILTER` sırası: `'sim'` → `'core_office'` → `'office'` → `'ui'` → `'qa'` → `'tests'`.
