# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · Hafif React kodlama ajanı** — yerel büyük dil modellerini, kodlama araçlarını, izin onaylarını ve görsel masaüstü çalışma alanını hafif, denetlenebilir ve çevrimdışı çalışabilen bir uygulamaya sığdırır.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · **Türkçe** · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Durum**: Mevcut önizleme sürümü `0.2.2` (v1.0 değil); Web ve Electron masaüstü istemcileri temel kodlama döngüsünü uçtan uca çalıştırdı, OpenCode 2.6.7 `code` şablonunun P1 yetenekleriyle uyumu tamamladı ve resmi Spec Kit komutlarına dayalı SDD iş akışını ve `1.3.0` yerleşik şablon System Prompt'unu destekliyor.

> **Bağımsız uygulama beyanı**: freestudio bağımsız bir açık kaynak projesidir; OpenCode, Cherry Studio, LangChain / LangGraph vb. ile bağlı değildir, yetkilendirilmemiştir ve iş birliği içinde değildir. OpenCode 2.6.7 yalnızca `code` şablonu için yetenek referans temeli, Cherry Studio yalnızca UI etkileşimi ve bilgi mimarisi için referans nesnesidir; freestudio'nun kodu, arayüzü, simgeleri ve belgeleri kendi uygulamasıdır. Yetenek farkları depo kök dizinindeki `COMPAT.md` esas alınır.

| Kamuoyu taahhüdü | Anlamı |
|---|---|
| **Yerel öncelikli** | Çekirdek çalışma zamanı yalnızca `127.0.0.1` adresini dinler; oturumlar, yapılandırmalar, kimlik bilgileri ve Agent verileri yerel `~/.freestudio/` dizininde saklanır; harici veritabanı, vektör deposu veya bulut kontrol düzlemine bağımlı değildir |
| **Hafif ve odaklı** | Yalnızca React kodlama ajanı yapar; **RAG bilgi tabanı, vektör arama, Embedding/Reranker entegrasyonu ve not özelliği sunmaz**; çalışmak için yalnızca CPU gerekir |
| **Güvenli ve kontrollü** | Araç çağrıları `action + resource + effect` ile değerlendirilir; varsayılan olarak hata durumunda kapatma (fail-closed); geri alınamaz işlemler kök oturumda insan onayı gerektirir; kimlik bilgileri şifreli saklanır, günlükler maskelenir |
| **Açık kaynak ve özerk** | MIT lisansı; kendi açık kaynak ekosistemi freegraph / freechain (bağımsız uygulama, LangChain ürünü değil) üzerine kuruludur |

## Neden freestudio

- **Kodlama görevlerini gerçekten yerelde tamamlar**: Varsayılan `code` şablonu dosya okuma/yazma/düzenleme, dizin ve regex/anahtar kelime arama, çok dosyalı yama, ön plan/arka plan Shell, Todo planlama, Subagent delegasyonu, Skills, Worktree ve `AGENTS.md` proje talimatı yüklemeyi kapsar.
- **Yerel Spec Kit SDD desteği**: Resmi `specify` CLI tarafından üretilen `speckit.*` komut istemlerini doğrudan kullanır; `.specify/` betiklerini, şablonlarını ve proje constitution'ını başlatır; `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement` gibi eksiksiz akışları destekler, **resmi komut metinlerini yeniden yazmaz**.
- **Bireysel geliştiriciler için eksiksiz çalışma alanı**: Web ve Electron aynı React UI'ı paylaşır; model sağlayıcısı GUI yapılandırması, oturum yönetimi, araç onayları, bağlam sıkıştırma, zaman çizelgesi ayrıntı düzeyleri, beş kademeli zaman çizelgesi ön ayarları ve yerleşik Chromium tarayıcısını destekler; dört yerleşik şablonun System Prompt'ları `1.3.0` sürümüne yükseltilmiştir; kodlama iş akışı, araç politikası, onay/güvenlik sınırları ve çıktı gereksinimleri açıkça tanımlanır.
- **Yüksek riskli işlemler her zaman insanın kontrolünde**: Çalışma alanı dışına çıkma, hassas dosyalar, geri alınamaz silme/taşıma, dinamik Shell, harici MCP, yazma/değerlendirme türü tarayıcı eylemleri vb. varsayılan olarak insan onayına gider; "büyük model otomatik onayı" desteklenmez.
- **Özel modellere uygun**: İlk sürümde OpenAI-compatible protokolü desteklenir; OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, LM Studio gibi uç noktalara bağlanabilir; API Key sistem güvenli deposu veya yerel şifreleme ile korunur; yerel/uzak etiketleme, uzak gönderim onayı, `local_only` ve fallback model zinciri desteklenir.
- **Genişletilebilir ama ağır değil**: Agent'e özel Skills, özel `@tool` Python araçları (sandbox/güvenilir ikili durum), MCP (stdio / HTTP-SSE), özel Subagent yapılandırma dosyaları, alt ajan arka plan oturumları ve Git Worktree araçları her Agent için bağımsız olarak yapılandırılabilir.
- **Süreç şeffaf ve doğrulanabilir**: Proje `AGENTS.md` proje anayasasını, `COMPAT.md` yetenek matrisini, `harness/` araştırma/kabul/haftalık kayıtlarını ve Python + TypeScript + Playwright çok katmanlı testlerini sürdürür.

## Neler yapabilirsiniz

| Oluşturmak istediğiniz… | freestudio'nun sağladığı |
|---|---|
| Yerel kişisel kodlama asistanı | Varsayılan `code` Agent: dosya/arama/yama/Shell/Todo/Subagent/Skills/tarayıcı/çevrimiçi araçlar, çalışma alanı izolasyonu ve insan onayı |
| Şartname odaklı geliştirme (SDD) | Resmi Spec Kit entegrasyonu: `.freestudio/commands/speckit.*.md`, `.specify/` betikleri/şablonları/constitution, eğik çizgi menüsü ve parametre genişletme; araç izinleri ve insan onayı değişmez |
| Özel veya dahili büyük model bağlama | OpenAI-compatible Provider GUI yapılandırması, bağlantı testi, model yetenek beyanı, gelişmiş örnekleme parametreleri, bağlam ve maksimum çıktı yapılandırması, fallback zinciri |
| Güvenlik açısından hassas görev otomasyonu | Standart/sıkı izin ön ayarları, sıralı istisna kuralları, yerleşik kırmızı çizgiler, dar kapsamlı "her zaman izin ver", geri alınamaz işlemler için tek seferlik onay, denetim olayları |
| Çoklu görev/çoklu oturum iş birliği | Aynı Agent'ta birden fazla oturum, farklı oturumların paralel çalışması, oturum içinde Run'ların kesinlikle sıralı olması, çalışma sırasında steer/queue, iptalden sonra checkpoint ile kurtarma |
| Zamanlanmış görevler | Beş alanlı cron + saat dilimi + ana Agent/ana oturum + Prompt; kaçırılan görev bildirimi, çakışmalarda skip/queue, sınırlı yeniden deneme ve başarısızlıkta duraklatma |
| Masaüstü tarayıcı otomasyonu | Yerleşik Chromium BrowserHost (paketlendikten sonra uygulamanın kendi Electron'unu kullanır) veya Chrome MV3 uzantı köprüsü; sekme/anlık görüntü/bulma/bekleme/değerlendirme/konsol/ağ/yükleme-indirme/performans trace |
| Canlı zaman çizelgesi ve tarayıcı | Araç çağrıları çalışma sırasında canlı gösterilir; kompakt mod ardışık araç çağrılarını tek bir açılabilir özet satırına indirger; `browser_open()` bağımsız değişken olmadan yerleşik tarayıcı penceresini açar ve URL veya çalışma alanı dosyası da kabul eder; masaüstü uygulaması etkin browser köprüsünü port veya token yoklamadan otomatik yeniler |
| Ofis ve araştırma görevleri | Yerleşik `office` ve `research` şablonları, genişletilebilir Skills/özel araçlar |
| Çoklu istemci evrimi | Web, Electron, CLI, mobil uyarlanabilir Web/PWA ve VSCode WebView ince istemcisi için aynı runtime HTTP REST + SSE sözleşmesi |

## Mimariye genel bakış

```mermaid
flowchart TB
    subgraph Client["İstemciler (paylaşılan React + TypeScript + Vite UI)"]
        WEB["Web tarayıcısı"]
        DESK["Electron masaüstü kabuğu<br/>preload / minimum IPC / sandbox"]
    end
    subgraph Runtime["Yerel Python Runtime (yalnızca 127.0.0.1 dinler)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + ara katmanlar"]
        POL["Araç izin politikası<br/>action + resource + effect"]
        CTX["Bağlam yönetimi<br/>araç çıktısı kırpma + döngüsel özet"]
        STORE["SQLite (WAL)<br/>oturum / olay / checkpoint / anlık görüntü"]
    end
    subgraph Upstream["Üst kaynak açık kaynak paketler (sürüm kilitli)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Model ve harici yetenekler"]
        LLM["OpenAI-compatible Provider<br/>bulut veya yerel uç nokta"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome uzantı köprüsü"]
    end
    WEB --> API
    DESK --> API
    API --> RUNNER
    RUNNER --> POL
    RUNNER --> CTX
    RUNNER --> STORE
    RUNNER --> FC --> FG
    RUNNER --> LLM
    RUNNER --> MCP
    RUNNER --> BROWSER
```

### Depo yapısı

```text
apps/
  web/                  React + TypeScript(strict) + Vite ön yüz (Web ve Electron ortak)
  desktop/              Electron ana süreç, preload, BrowserHost, Chrome uzantı köprüsü
packages/
  core/                 Runtime API istemcisi ve ön/arka uç tip sözleşmesi
  shared/               Protokol sürümü ve paylaşılan sabitler
  ui/                   Paylaşılan UI bileşenleri
runtime/                Python yerel çalışma zamanı (FastAPI / Agent Runner / SQLite)
scripts/                Kendi kendine yeten Python çalışma zamanı için platformlar arası hazırlık betikleri
.freestudio/commands/   Çalışma alanına özel eğik çizgi komutları (resmi Spec Kit üretilmiş komutlar dahil)
.specify/               Spec Kit paylaşılan iskeleti (betik / şablon / constitution / iş akışı)
tests/e2e/              Playwright temel senaryoları ve P1 yetenek kabulü
harness/                Proje anayasası, öneriler, araştırma raporları, kabul kayıtları ve haftalık raporlar (Basitleştirilmiş Çince)
```

**Teknoloji yığını**

- Ön yüz: React 19 + TypeScript strict + Vite + Zustand, yerel CSS değişkeni tasarım sistemi
- Masaüstü: Electron 45 + electron-builder; `contextIsolation` / `sandbox` açık, `nodeIntegration` kapalı, yalnızca minimum preload IPC beyaz listesi
- Çalışma zamanı: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (standart kütüphane `sqlite3`, WAL)
- Ajan çekirdeği: `freechain==0.1.4` (Agent Loop / ara katmanlar) + `freegraph==0.0.7` (grafik çalışma zamanı / checkpoint / kesinti kurtarma)
- Protokol: yerel HTTP REST + SSE, olay protokolü sürümlü; ön yüz yalnızca birleşik API sözleşmesi üzerinden iletişim kurar
- Test: pytest, Vitest, Node test, Playwright; CI Windows / macOS / Linux kapsar

## Temel yetenekler

### Varsayılan `code` şablonu (OpenCode 2.6.7 P1 ile uyumlu)

| Kategori | Yetenek |
|---|---|
| Dosya ve yama | `ls`, `read_file` (varsayılan 2000 satır / 50 KiB, model vision destekliyorsa görsel/PDF okur), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (ekleme/güncelleme/silme/yeniden adlandırma/atomik commit) |
| Arama | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literal/büyük-küçük harf/limit/timeout/gizli dosyalar/üç çıktı modu) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; çalışma alanı içinde `workdir`, zaman aşımı, arka plan durumu ve çıktıyı diske yazma; geri alınamaz/dinamik komutlar onay gerektirir |
| Planlama ve etkileşim | `write_todos`, `ask_user_question`, sohbet girişinde `@` dosya referansı (`#L10-L20` satır aralığı destekler), `!` Shell kısayol komutu, geçmişe kaydedilmeyen yan sorular için `/btw`, `Ctrl/Cmd+K` komut paleti; görsel ekleri (en fazla 4 adet, tanesi ≤ 5 MB, modelde vision etkin olmalı) |
| Şartname odaklı (SDD) | Çalışma alanı `.freestudio/commands/*.md` özel eğik çizgi komutları (resmi Spec Kit `speckit.*` dahil); `/` menüsü, `/help` ve komut paletinde görünür; frontmatter `description` okunur, `$ARGUMENTS` normal kullanıcı mesajına genişletilir ve mevcut kuyruk/öncelik verme ve izin onayı akışı yeniden kullanılır |
| Talimatlar ve bağlam | Global/çalışma alanı/üst dizin zinciri `AGENTS.md`, `CLAUDE.md` fallback, Agent `instructions` dosya/glob/`~/`/URL, iç içe isteğe bağlı keşif ve sıcak güncelleme; bağlam bütçesi, eski araç çıktısı kırpma, döngüsel özet ve `/compact` |
| Skills ve araç genişletme | Agent'e özel Skills (kademeli açığa çıkarma, ek dosya örnekleri, `autoinvoke`/`disable-model-invocation`), Agent'e özel `tools/*.py` özel `@tool`, MCP (stdio / HTTP-SSE) |
| Alt ajanlar ve worktree | Yerleşik `general` / `explore` alt ajanları ve özel Subagent yapılandırma dosyaları; arka plan child session, raporlama/devam sohbeti, eşzamanlılık ve derinlik sınırları, onayların ana oturuma yönlendirilmesi; `worktree_create/list/remove` ve oturum taşıma |
| Çevrimiçi ve tarayıcı | `web_fetch` (doğrudan HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, API Key şifreli, hız sınırlama, devre dışı bırakılabilir); 15 tarayıcı aracı çoklu sekme, anlık görüntü, bulma, bekleme, değerlendirme, konsol, ağ, yükleme/indirme ve performans trace kapsar |
| Anlık görüntü ve kurtarma | Her model adımında dosya anlık görüntüsü, bağımsız `/undo` / `/redo` (Git dışı çalışma alanlarında dahili blob arka ucu dahil), düzenle-yeniden gönder/Git anlık görüntü geri alma, checkpoint ile kaldığı yerden devam |

Yeteneklerin madde madde karşılaştırması için `COMPAT.md` dosyasına bakın; durum etiketleri `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED` şeklindedir.

### Yerleşik Agent şablonları

| Şablon | Sürüm | Konum ve varsayılan System Prompt |
|---|---|---|
| `code` | `1.3.0` | Varsayılan kodlama ajanı: temel kodlama döngüsü, dosya/arama/yama/Shell/tarayıcı/çevrimiçi/alt ajan/Worktree; Prompt önce incele sonra değiştir, en küçük değişiklik, araç seçim stratejisi, doğruladıktan sonra raporla, güvenilmeyen web/araç çıktısı, onayların atlatılamazlığı ve Spec Kit `.specify/` iş akışını vurgular |
| `general` | `1.3.0` | Genel görev ajanı: günlük soru-cevap, araç çağrıları ve görev ayrıştırma; Prompt belirsizlikleri netleştirme, Todo planlama, olgu doğrulama ve çıktı özetini vurgular |
| `office` | `1.3.0` | Ofis ajanı: belge, tablo, sunum gibi ofis dosyası görevleri; Prompt biçim/hedef kitleyi netleştirme, orijinal dosyaları koruma, oluşturduktan sonra yeniden açılabildiğini doğrulamayı vurgular |
| `research` | `1.3.0` | Araştırma ajanı: bilimsel araştırma, hesaplama ve makale ile ilgili işler; Prompt olgu/varsayımı ayırma, kaynak kaydetme, hesaplama adımlarını gösterme, atıf uydurmama vurgular |

Yerleşik şablonlar salt okunurdur ve sürüm numarası taşır; özel şablon olarak fork edilebilir veya varsayılan yapılandırmaya geri döndürülebilir; her Agent bağımsız model yapılandırmasına, sistem istemine, Skills, özel araçlar, MCP, Subagents ve varsayılan çalışma alanına sahiptir. Agent'ın System Prompt'u görüntülenebilir, düzenlenebilir ve sürüm geçmişi tutulabilir (`{{workspace_path}}` gibi değişkenler ve tek tıkla geri yükleme desteklenir); mevcut Agent'lar şablon yükseltmesiyle otomatik olarak ezilmez; `1.3.0` istemini kullanmak için "şablon varsayılan yapılandırmasını geri yükle" veya yeni Agent oluşturmak gerekir.

### Spec Kit (SDD) uyarlaması

- GitHub Spec Kit resmi `generic` entegrasyonuyla projeyi başlatın; resmi komut istemleri olduğu gibi `.freestudio/commands/` dizinine üretilir (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **resmi akış yeniden yazılmaz veya kısaltılmaz**.
- `.specify/` resmi betikleri (Python/Bash), şablonları, iş akışlarını ve proje constitution'ını sağlar; freestudio deposundaki `.specify/memory/constitution.md` kök dizindeki `AGENTS.md` ile tutarlıdır.
- Başka bir çalışma alanında etkinleştirmek için:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- `/` yazıldığında menüden `/speckit.specify` gibi komutlar seçilip parametre girilebilir; runtime komutları mevcut oturumun çalışma alanına (harici çalışma alanı ve Git worktree dahil) göre yükler ve `$ARGUMENTS` değerini genişletir, ardından normal kullanıcı mesajı olarak mevcut kuyruk/öncelik verme, uzak model onayı ve araç onayı akışına girer.
- Mevcut sınırlar: Spec Kit komut frontmatter'ındaki `handoffs` UI devir düğmeleri ve extensions mandatory hook otomatik yürütmesi henüz bağlanmamıştır; bir sonraki komutun kullanıcı tarafından açıkça başlatılması veya ana oturumun izin onayıyla yürütmesi gerekir.

### Araç izinleri ve onay

- Birleşik model: `action + resource + effect` (`allow` / `ask` / `deny`) sıralı kurallar, **son eşleşme geçerlidir**; eşleşmeyen veya ayrıştırılamayan durumlar varsayılan `ask` (hata durumunda kapatma)
- Üç ön ayar: **Standart** (çalışma alanı içinde salt okunur, geri alınabilir yazma, kanıtlanabilir salt okunur Shell otomatik izinli), **Sıkı** (salt okunur dışında insan onayı gerekir) ve **serbest mod** (varsayılan olarak kapalı; araç izinleri sayfasında risk uyarısı ve açık onay gerektirir; tüm onay pencerelerini kaldırır ancak araçların kendi dosya/çalışma alanı sınırlamalarını korur ve her çağrı yine denetlenir)
- Yerleşik kırmızı çizgiler yalnızca sıkılaştırılabilir; ön ayarlar, kullanıcı kuralları veya onay kayıtlarıyla geçersiz kılınamaz: hassas dosyalar, çalışma alanı dışına çıkma, geri alınamaz işlemler, dinamik/ayrıştırılamayan Shell komutları vb. (açık serbest mod istisnası hariç)
- Geri alınamaz işlemler için "her zaman izin ver" seçeneği yoktur ve büyük model tarafından otomatik onaylanamaz; onay seçenekleri tek seferlik izin / her zaman izin ver (yalnızca dar resource pattern) / reddet (açık serbest mod istisnası hariç)
- Sub Agent bağımsız izin moduna sahip değildir; üst oturumun ön ayarını ve kurallarını devralır; onay/soru talepleri birleşik olarak kök ana oturuma yönlendirilir
- Her izin kararı kalıcı olay günlüğüne yazılır; denetim için kullanılır ve kimlik bilgilerini sızdırmaz
- Varsayılan olarak Plan/Build mod anahtarı yoktur; çalışma ve sohbet tek bir Agent'ta birleşir, yetenek sınırları araç izin politikasıyla kontrol edilir

### Model ve gizlilik

- İlk sürüm protokolü: **OpenAI-compatible**; GUI üzerinden Base URL, API Key, model listesi, bağlam uzunluğu, maksimum çıktı, araç çağırma/akış/görsel/akıl yürütme yetenekleri, düşünme yoğunluğu ve gelişmiş örnekleme parametreleri (varsayılan kapalı) yapılandırılır
- Global varsayılan, şablon önerisi, Agent/alt ajan/oturum düzeyinde model geçersiz kılma ve fallback model zinciri desteklenir
- Her Provider açıkça yerel/uzak olarak etiketlenir; uzak Provider'a ilk gönderim onay gerektirir, seçim Agent/sağlayıcı bazında hatırlanabilir; Agent düzeyinde "yalnızca yerel model" desteklenir
- **Token maliyet tahmini ve istatistiği sunulmaz**: farklı sağlayıcıların tokenizer'ları tutarsızdır, tahmin hatası büyüktür; gerçek kullanım için Provider konsoluna gidin
- API Key / Header kimlik bilgileri şifreli saklanır ve maskelenir; dışa aktarılan Agent paketi Provider kimlik bilgilerini içermez

### Depolama, kurtarma ve yedekleme

- İşaretçi dosyası: `~/.freestudio.toml` (izin `0600`, depolama dizini, örnek UUID'si, kimlik doğrulama token'ı, runtime host/port ve oluşturulma zamanını kaydeder)
- Varsayılan depolama dizini: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent'e özel yapılandırma, Skills, özel araçlar, Subagents, `default_workspace/`
  - `data/freestudio.db`: tek SQLite ana veritabanı (WAL, `agent_id` ile mantıksal izolasyon)
  - `data/snapshots/`: adım anlık görüntüsü manifesti ve içerik adresli blob'lar
  - `config/`, `logs/`, `cache/`, `tmp/`
- Tüm kalıcı yapılar `schemaVersion` taşır, yükseltmeden önce otomatik yedek alınır; daha yüksek sürümlü veritabanı sessiz düşürmeyi reddeder
- Depolama dizini değiştirme desteklenir (izin/alan doğrulaması, çalışma sırasında engelleme, aynı dosya sisteminde atomik taşıma veya farklı dosya sisteminde kopyalayıp doğrulama, runtime'ın otomatik yeniden başlatılması)
- Temizlik ve günlük rotasyonu, kimlik bilgisi şifreleme ve denetim, Agent tanımı/tam geçiş ZIP içe-dışa aktarma desteklenir
- S3 uyumlu depolama ve WebDAV uzak yedekleme/geri yükleme desteklenir (kimlik bilgileri şifreli, `logs/`, `cache/`, `tmp/` hariç)
- Ayarlar sayfasında birleşik yönetim: model yönetimi, çevrimiçi ve talimatlar, depolama güvenliği (depolama dizini değiştirme, temizlik ve günlük güvenliği, kimlik bilgisi güvenliği, senkronizasyon ve uzak yedekleme)

### Zamanlanmış görevler

- Kesinlikle Linux crontab beş alanlı `dakika saat gün ay haftanın günü` biçimi kullanılır, yerel saat dilimi veya açık saat dilimi desteklenir
- Üçlü anlam: `cron - ana Agent ID (ana oturum) + istem`
- Runtime yerleşik zamanlayıcı sürekli çalışır; kaçırılan görevler `missed` olarak işaretlenir ve sonraki başlatmada bildirilir; skip/queue çakışma politikası, sınırlı yeniden deneme, ardışık başarısızlıkta duraklatma ve sistem bildirimi desteklenir
- Sub Agent'ın zamanlanmış görev oluşturması veya bağlaması yasaktır (API katmanı ve veritabanı kısıtları birlikte engeller)

## Hızlı başlangıç

### Ortam gereksinimleri

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / Linux ana dağıtımları veya modern tarayıcı
- Electron masaüstü uygulamasını derlemek için ilgili platformun Electron bağımlılıkları gerekir

### Yerel geliştirme

```bash
# 1. Ön yüz bağımlılıklarını yükle
pnpm install

# 2. Python runtime bağımlılıklarını yükle
cd runtime && uv sync

# 3. Yerel runtime'ı başlat (varsayılan 127.0.0.1:20001 dinler, port doluysa otomatik +1)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. Başka bir terminalde Web ön yüzünü başlat (Vite)
pnpm --filter @freestudio/web dev
```

Terminalin önerdiği yerel adresi açın (varsayılan `http://127.0.0.1:5173/`). Web geliştirme modu runtime bağlantı bilgilerini `~/.freestudio.toml` dosyasından okur.

Electron masaüstü geliştirme:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### İlk kullanım

1. **Ayarlar → Model Yönetimi** bölümünü açın, ön ayar seçin veya özel OpenAI-compatible Base URL, API Key ve model bilgilerini girip "Bağlantıyı test et"e tıklayın
2. **Ajanlar** bölümünde bir Agent oluşturun; şablon, model ve çalışma alanını (varsayılan veya harici çalışma alanı) seçin
3. Yeni bir oturum açıp görevi yazın; Agent çalışma alanındaki `AGENTS.md` dosyasını okur ve gerektiğinde araçları çağırır
4. Yüksek riskli işlemler oturumda bir onay formu açar; izin politikalarını, kimlik bilgilerini ve depolama durumunu **Ayarlar → Depolama Güvenliği** bölümünden görebilirsiniz
5. `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, `/help` gibi yerleşik eğik çizgi komutlarının yanı sıra `@` dosya referansı, `!` Shell kısayol komutu ve `Ctrl/Cmd+K` komut paleti desteklenir
6. Çalışma alanı `.freestudio/commands` içeriyorsa (örneğin yukarıdaki gibi Spec Kit başlatıldıysa), eğik çizgi menüsü `/speckit.*` gibi komutları gösterir; `/speckit.specify gereksinim açıklaması` yazarak SDD akışını başlatabilirsiniz

### Derleme ve paketleme

```bash
# Ön yüz + Electron masaüstü derlemesi
pnpm build

# Linux: kendi kendine yeten Python runtime'ı hazırla, sonra deb / rpm paketle
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Paket çıktıları `apps/desktop/release/` dizininde bulunur; masaüstü uygulaması kendi kendine yeten Python çalışma zamanı ve Electron Chromium'u içerir, kullanıcı sistemindeki Python'a bağımlı değildir. Paketlenmiş Electron tarayıcı ana bilgisayarı `--freestudio-browser-host` ile uygulamanın kendi Chromium'unu kullanarak başlar.

### Test ve kod kontrolü

```bash
# JS/TS
pnpm lint
pnpm typecheck
pnpm lint:e2e
pnpm typecheck:e2e
pnpm test
pnpm build

# Python
cd runtime
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest

# Uçtan uca (gerçek runtime + yerel sahte model + Playwright)
pnpm test:e2e
```

## Açık sınırlar ve yapılmayacaklar listesi

- **RAG / vektör arama / Embedding / Reranker / not özelliği yapılmaz**: Kodlamada arama öncelikle `grep`, düzenli ifadeler ve anahtar kelime aramasıyla yapılır; bu yöntemler düşük maliyetli, hızlıdır ve CPU'da çalışır; belge ayrıştırma, parçalama, gömme, yeniden sıralama ve dizin bakımı karmaşıklığını getirmez
- **Token maliyet istatistiği ve tahmini yapılmaz** (madde 56)
- **Çok kişili gerçek zamanlı iş birliği, herkese açık eklenti pazarı, bulut barındırma hizmeti yapılmaz**
- **Prototip aşamasında yapılmaz**: Code Mode (`execute` JS sandbox), OpenCode eklenti ekosistemi uyumluluğu, `generate_image`/video üretimi gibi çok modlu üretim, kurumsal yönetim politikası/MDM, eksiksiz uzaktan eşleştirme/Console
- **Protokol sınırı**: İlk sürümde yalnızca OpenAI-compatible; Anthropic/Gemini yerel protokolleri sonra değerlendirilir
- **Platform sınırı**: İlk sürüm Web ve Electron GUI'ye odaklanır; CLI, mobil uyarlanabilir PWA, VSCode eklentisi sonraki kilometre taşlarında alt küme yeteneklerle ilerler
- **Spec Kit genişletme sınırı**: Resmi çekirdek komutlar ve `.freestudio/commands` özel komutları uyarlandı; komut `handoffs` UI devir düğmeleri ve extensions mandatory hook otomatik yürütmesi henüz bağlanmadı, sonraki komut kullanıcı tarafından açıkça başlatılmalıdır
- **Üst kaynak bağımlılık ilkesi**: freegraph / freechain bağımsız üst kaynak depolarıdır, kilitli sürümlerle bağımlılık olarak eklenir; freestudio deposunda üst kaynak kodu değiştirilmez, sorun bulunduğunda ilgili üst depoda düzeltilir ve sürüm yükseltilir

## Yol haritası

- **Tamamlandı**: v0.1 temel döngü (Web + Electron GUI, Python runtime, varsayılan `code` şablonu); depolama güvenliği/senkronizasyon yedekleme/zamanlanmış görevler/Agent içe-dışa aktarma; `0.2.2` P1 yetenek uyumu, ayarlar sayfası birleştirmesi, GitHub simgesi ve paketlenmiş Chromium ana bilgisayarı düzeltmesini tamamladı; Spec Kit SDD resmi komut uyarlaması ve dört şablonun System Prompt `1.3.0` güncellemesi
- **Sonraki kilometre taşları**: CLI resmi istemcisi, dikey ekran öncelikli mobil uyarlanabilir PWA, VSCode WebView ince istemcisi, eksiksiz 16 dilli README, Çince/İngilizce kullanıcı belgeleri, tema ve uluslararasılaştırma iyileştirmeleri, Windows/macOS/Linux üç platform sürüm kabulü
- **Şimdilik yapılmayacaklar (P2)**: Code Mode, eklenti pazarı/eklenti çalışma zamanı, görsel/video üretimi, kurumsal yönetim politikası, eksiksiz uzaktan eşleştirme/Console

## İlgili belgeler

| Belge | İçerik |
|---|---|
| `COMPAT.md` | freestudio `code` şablonu ile OpenCode 2.6.7 yeteneklerinin madde madde karşılaştırması ve durum matrisi (Spec Kit uyarlama kaydı dahil) |
| `AGENTS.md` | Proje anayasası ve geliştirme ilkeleri (Basitleştirilmiş Çince) |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD uyarlama planı, komut genişletme mekanizması, System Prompt kısıtları ve sınır açıklamaları |
| `harness/reports/` | Mimari, tarayıcı, izinler, depolama, paketleme, testler vb. araştırma ve kabul raporları (Basitleştirilmiş Çince) |
| `harness/weekly/` | Haftalık geliştirme ve kabul akışı (Basitleştirilmiş Çince) |
| [`LICENSE`](LICENSE) | MIT lisansı |

İlgili açık kaynak projeler:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — üçüncü taraf çalışma zamanı bağımlılığı olmayan grafik çalışma zamanı (Graph Runtime)
- [freechain](https://github.com/yangjiacheng1996/freechain) — freegraph üzerine kurulu hafif Agent çerçevesi

## Katkıda bulunma

- Önce `AGENTS.md` proje anayasasını ve geliştirme ilkelerini okuyun
- `feat/fix/docs/chore` conventional commit biçimini ve üç katmanlı dal iş akışını izleyin (yardımcı kısa dal → modül dalı → release entegrasyon dalı → main)
- Göndermeden önce lint, typecheck, ilgili birim testleri ve E2E'yi geçin; testleri atlayarak veya silerek CI'ı yeşile çevirmeyin
- İzinler, araçlar, depolama, protokol veya platformlar arası davranışı ilgilendiren değişikliklerde `COMPAT.md`, testler ve `harness/` belgelerini eşzamanlı güncelleyin
- OpenCode / Cherry Studio / LangChain gibi projelerin kaynak kodunu, ticari markalarını veya telif hakkı korumalı materyallerini kopyalamayın

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub deposu](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)
