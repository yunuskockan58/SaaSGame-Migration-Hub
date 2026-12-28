# GDScript → Unity 6 / C# Sabit Dönüşüm Sözlüğü (Glossary)

Bu kurallar Colab orkestratöründe her LLM çağrısının `system` prompt'una sabitlenir.
Amaç: tüm dosyalar arasında **%100 isim, tip, namespace ve mimari tutarlılık** sağlamaktır.

## 1. İsimlendirme Kuralları

| GDScript | C# | Örnek |
|---|---|---|
| `snake_case` dosya adı | `PascalCase` sınıf ve dosya adı | `bank_loans.gd` → `BankLoans.cs` |
| `snake_case` metot adı | `PascalCase` metot adı | `calc_interest()` → `CalcInterest()` |
| `snake_case` public değişken | `PascalCase` property/alan | `max_limit` → `MaxLimit` |
| `_snake_case` private değişken | `_camelCase` private alan | `_last_tick` → `_lastTick` |
| `CONSTANT_NAME` | `PascalCase` `const` veya `static readonly` | `MAX_SLOTS` → `MaxSlots` |

## 2. Namespace & Katman Eşleşmeleri

| Layer (`manifest.json`) | Hedef Klasör | Namespace | UnityEngine |
|---|---|---|---|
| `sim` (56) | `UnityProject/Assets/Scripts/Core/Sim/` | `SaaSGame.Core.Sim` | **YASAK** |
| `core_office` (15) | `UnityProject/Assets/Scripts/Core/Office/` | `SaaSGame.Core.Office` | **YASAK** |
| `office` (11) | `UnityProject/Assets/Scripts/Office/` | `SaaSGame.Office` | Serbest (`SaaSGame.Adapters` kullan) |
| `ui` (52) | `UnityProject/Assets/Scripts/UI/` | `SaaSGame.UI` | Serbest (`SaaSGame.Adapters` kullan) |
| `qa` (12) | `UnityProject/Assets/Scripts/QA/` | `SaaSGame.QA` | Serbest |
| `tests` (174) | `dotnet/Tests/` | `SaaSGame.Tests` | **YASAK** (xUnit) |

## 3. Tip Eşleşmeleri (`Core/` — Unity Bağımsız Saf C#)

| GDScript | C# (`SaaSGame.Core`) | Not |
|---|---|---|
| `int` | `int` veya `long` | Büyük/ekonomi sayaçlarında `long` |
| `float` | `double` | Simülasyon/para hesabında `double` |
| `bool` / `String` | `bool` / `string` | |
| `Array` / `Array[T]` | `List<object>` / `List<T>` | |
| `Dictionary` | `Dictionary<string, object>` | `Newtonsoft.Json` uyumlu |
| `Vector2` / `Vector2i` | `System.Numerics.Vector2` / `SaaSGame.Core.Int2` | `CoreRuntime.cs` içinde hazır |
| `Vector3` / `Vector3i` | `System.Numerics.Vector3` / `SaaSGame.Core.Int3` | `CoreRuntime.cs` içinde hazır |
| `Callable` | `Action` / `Func<...>` | |
| `signal foo(x)` | `public event Action<T> Foo;` | `.emit(x)` → `Foo?.Invoke(x)` |
| `RefCounted` | Normal C# sınıfı | Base class gerekmez |

## 4. Godot API → Hazır Yardımcı Eşleşmeleri

| Godot 4 API | `Core/` (`SaaSGame.Core`) | `Office/` / `UI/` (`SaaSGame.Adapters`) |
|---|---|---|
| `FileAccess.open` / `get_as_text` | `System.IO.File.ReadAllText` | `JsonLoader.ReadText()` |
| `JSON.parse_string` / `stringify` | `JsonHelper.ParseDict` / `Stringify` | `JsonLoader.Load<T>()` |
| `DirAccess` | `System.IO.Directory` | `System.IO.Directory` |
| `print()` | `LogAdapter.Info()` | `Debug.Log()` |
| `push_warning()` | `LogAdapter.Warn()` | `Debug.LogWarning()` |
| `push_error()` | `LogAdapter.Error()` | `Debug.LogError()` |
| `randf()` / `randi_range()` | `SeededRandom` | `SeededRandom` |
| `clamp()` / `lerp()` / `snapped()` | `MathHelpers.*` | `Mathf.*` |
| `Node3D` / `StandardMaterial3D` | *(Kullanılmaz)* | `NodeHelpers.*` / `MonoBehaviour` |
| `Control` / `Label` / `Button` | *(Kullanılmaz)* | `UiHelpers.*` / `RectTransform` / `TMP_Text` |
| `ResourceLoader.load("*.glb")` | *(Kullanılmaz)* | `AssetLoader.LoadGlbAsync(...)` (glTFast) |

## 5. Kesin Yasaklar & Kalite Kuralları

- `using UnityEngine;` ifadesi `UnityProject/Assets/Scripts/Core/` ve `dotnet/Tests/` içinde **KESİNLİKLE YASAK**.
- Hiçbir dosyada Godot API ismi (`Godot.*`, `GD.Print`, `PackedScene`, `Node3D`, `res://`) bırakılmaz.
- Yarım bırakılmış `// TODO: implement`, `NotImplementedException` veya başka dosyanın yerine uydurma stub sınıf tanımlamak **KESİNLİKLE YASAK**.
- **`public static class` YASAK** (diğer dosyalar referans/değişken olarak tutabilsin diye normal `public class` + `static` metotlar kullan).
- **`const` sadece ilkel tipler (`int`, `double`, `string`, `bool`) için kullanılır.** `Dictionary`, `List`, `Vector2`, `Vector3` ve diziler için **daima `public static readonly`** kullan.
- **`RefCounted` kalıtımı YASAK** (`public class Foo : RefCounted` yazma, sadece `public class Foo`).
- **`res://` yolları YASAK** (`res://data/x.json` → `"Data/x.json"`, `res://assets/x.glb` → `"Art/x.glb"`, `preload("res://...")` satırlarını sil ve doğrudan C# sınıfını çağır).
- GDScript `Color(...)` için `Core/` içinde `SaaSGame.Core.ColorRgba(r, g, b, a)` kullan.
- GDScript `dict.get(key, default)` için `SaaSGame.Core.DictExtensions` hazır: `dict.GetOrDefault(key, def)`, `dict.GetInt(key, def)`, `dict.GetDouble(key, def)`, `dict.GetBool(key, def)`, `dict.GetString(key, def)`, `dict.GetDict(key)`, `dict.GetList(key)`.
- `Dictionary<string, object>` içinde `int` anahtar kullanma; gerekirse `key.ToString()` veya `Dictionary<int, object>` kullan.
- `menu_071 → menu_080` kalıtım zinciri **alttan üste** çevrilir (`super.foo()` → `base.Foo()`).
