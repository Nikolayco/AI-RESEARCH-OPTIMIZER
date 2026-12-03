# 🚀 AI Research Optimizer

**AI Agent'lar İçin Evrensel, Düşük Maliyetli ve Yüksek Doğruluklu Web Araştırma Skill'i**

[🇬🇧 English README](./README.md) | [📊 15 Bölümlük Detaylı Performans Raporu](./docs/PERFORMANCE_REPORT.md) | [⚙️ Kurulum Rehberi](./docs/INSTALLATION.md) | [🔌 Platform Entegrasyonu](./docs/PLATFORM_INTEGRATION.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-green.svg)](https://www.python.org/)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-purple.svg)](./SKILL.md)
[![Platforms](https://img.shields.io/badge/Platformlar-Antigravity%20%7C%20Codex%20%7C%20Claude%20Code-orange.svg)](#desteklenen-ai-agent-platformlari)

> **Temel Prensip:** En az gerekli veri ve token ile en yüksek doğrulukta sonuca ulaş — **veri tasarrufu uğruna hiçbir önemli bilgiyi kaçırma!**

Bugün AI agent'lar web araştırması yaparken sayfaların %80–95'ini oluşturan HTML etiketlerini, menüleri, çerez banner'larını ve ilgisiz bölümleri indirip modele göndererek hem token israf ediyor hem de tablolardaki veya JSON-LD içindeki kritik verileri kaçırabiliyor.

**AI Research Optimizer**, harici ücretli API anahtarı gerektirmeden tamamen **yerel (local-first)** çalışan, açık standart (`agentskills.io`) uyumlu bir web araştırma motoru ve Agent Skill paketidir. **Google Antigravity**, **OpenAI Codex** ve **Anthropic Claude Code** üzerinde canlı olarak doğrulanmıştır.

---

## 📊 Gerçek Web Sitelerinde Kanıtlanmış Benchmark Sonuçları

10 farklı sektörden gerçek web sitesinde (Renault UK, Prusa3D, Cloudflare Blog, BBC News, Siemens, Apple, Cloudflare Workers Docs, MIT OCW, DigitalOcean, arXiv 33 sayfalık PDF), **30 sabit soru** ve **75 bağımsız doğrulama gerçeği** üzerinde, **aynı model (`Claude Haiku` gerçek API kullanım kayıtları)** ve **eşit soğuk önbellek** koşullarında test edildi:

| Metrik (10 Site Soğuk Önbellek Toplamı) | Test A — Normal Araştırma | Test B — AI Research Optimizer | Kazanım / Fark |
| :--- | ---: | ---: | :---: |
| **Modele Giden Payload Token (`tiktoken`)** | 107,253 | **26,761** | **-%75.05 (4.01× daha az)** |
| **Gerçek API Prompt Token (`Claude Haiku`)** | 189,743 | **64,471** | **-%66.02** |
| **Gerçek API Completion Token** | 11,981 | **10,961** | **-%8.51** |
| **Liste Fiyatı API Maliyeti ($1/$5 / 1M)** | $0.2496 | **$0.1193** | **-%52.22 maliyet** |
| **Bağımsız Cevap Doğruluğu (75 Gerçek)** | 69/75 (%92.00) | **73/75 (%97.33)** | **+5.33 puan daha doğru** |
| **Toplam Araştırma Süresi (Soğuk)** | 91.84 sn | **89.88 sn** | **-%2.13 daha hızlı** |
| **2. Ziyaret & Canlı HTTP 304 (MIT OCW)** | 10.2 KB / 518 ms | **0 B / 133–195 ms** | **-%100 gövde verisi, -%62–74 süre** |
| **10 İleri Uç Durum Testi** | — | **10 / 10 GEÇTİ** | RFC 9110 (-%99.4 token), 33s PDF (-%94.7), 403/429, bozuk sitemap |

![Genel Tasarruf Özeti](./benchmarks/results/charts/04_overall_savings_summary.png)
![Token Karşılaştırması](./benchmarks/results/charts/01_token_comparison.png)
![Veri Aktarımı ve Önbellek](./benchmarks/results/charts/02_bytes_and_cache.png)
![Doğruluk ve Gecikme](./benchmarks/results/charts/03_accuracy_and_latency.png)

> **Dürüst Not:** `Accept: text/markdown` destekleyen sitelerde soğuk önbellekte bile wire veri aktarımı **-%88.7** (Cloudflare Blog), **-%77.6** (Cloudflare Workers) ve **-%11.4** (Siemens) düştü; üstelik normal HTML'i JS-kabuklu olduğu için Normal yöntemin %28.6'da kaldığı Siemens'te Skill **%85.7** doğruluğa ulaştı! Öte yandan Prusa'da Eksiksizlik Kontrolü (Completeness Check) garanti/iade politikasını doğrulamak için 1 hedefli alt sayfa (+176 KB) çektiğinden 10 sitelik soğuk wire byte toplamı +%8.6 oldu; buna rağmen Prusa'da token tüketimi **-%73.5** düştü ve sayfadaki gerçek fiyat çelişkisi (`$929` JSON-LD vs `$999/$729` tablo) yakalanıp modele raporlandı.

---

## 🧩 8 Bileşenli Mimari (A–H)

| Bileşen | Ne Yapar? |
| :--- | :--- |
| **A. Smart Discovery** (`aro/discovery.py`) | `robots.txt`, `sitemap.xml` (256 KB tavanlı), `llms.txt`, `Accept: text/markdown`, JSON-LD/Schema.org, RSS/Atom ve ücretsiz REST JSON API'lerini (Shopify `.json`, arXiv API, GitHub API, `wp-json`) otomatik keşfeder. |
| **B. Smart Fetch** (`aro/fetcher.py`) | En hafif erişilebilir formatı seçer (`text/markdown` → `json` → `html`/`pdf`), HTTP/2 + Brotli/Gzip kullanır, akış boyut tavanı uygular ve 403/406/429/boş yanıtta otomatik geri dönüş zinciri çalıştırır. |
| **C. Intelligent Extraction** (`aro/extractor.py`) | Temiz metin (Trafilatura + BS4), Markdown tabloları, `<dl>` teknik özellikler, JSON-LD ürün/fiyat verileri, sayfa bazlı seçici PDF çıkarma, görsel `alt` metaverisi (görsel indirmez!), linkler ve `<track>` video altyazılarını destekler. |
| **D. Smart Cache** (`aro/cache.py`) | SQLite tabanlı akıllı önbellek: SHA-256 içerik hash'i, `ETag`/`Last-Modified` ile **`HTTP 304 Not Modified`**, değişim sıklığına göre uyarlanabilir TTL, bölüm bazlı delta diff ve sıkı gizlilik koruması (`private`/`no-store`/auth/hassas URL'leri asla saklamaz). |
| **E. Context Optimizer** (`aro/optimizer.py`) | Tekrarlı metinleri ve reklam/navigasyon gürültüsünü temizler; çift dilli (TR/EN) BM25 + tablo/JSON-LD önceliklendirmesiyle token bütçesini korur; **çelişkili bilgileri ve belirsizlikleri gizlemeden açıkça belirtir**. |
| **F. Source Verification** (`aro/verifier.py`) | Her kanıt için kaynak URL, yayın/güncelleme/erişim tarihi, çıkarma yöntemi ve kaynaktan birebir alıntı üretir. |
| **G. Completeness Check** (`aro/completeness.py`) | İstenen tüm alanların (örn. motor, şanzıman, yakıt tüketimi, bagaj hacmi) bulunup bulunmadığını kontrol eder; eksik varsa aynı alan adındaki ilgili alt sayfayı otomatik araştırır. |
| **H. Cost Benchmark** (`aro/telemetry.py`, `benchmarks/`) | Wire byte, decoded byte, HTTP isteği, 304/önbellek tekrar kullanımı, `tiktoken` tahmini ve gerçek LLM API token/maliyet kayıtlarını birbirinden ayrı raporlar. |

---

## ⚡ Hızlı Başlangıç (Kurulum & Kullanım)

### Gereksinimler
- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) (önerilen) veya standart `venv`

### 1. Kurulum

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync
```

### 2. CLI ile Anında Kullanım

```bash
# Otomotiv örneği (Renault Clio teknik verileri)
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "Aracın motor, şanzıman, yakıt tüketimi ve bagaj hacmi nedir?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Bir sitenin en düşük maliyetli erişim yollarını keşfet
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"

# Koşullu HTTP 304 / değişim (delta) kontrolü ile yeniden araştır
uv run aro research "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/" \
  --query "Dersin eğitmenleri ve kullanılan programlama dili nedir?" --revalidate

# Önbellek istatistiklerini gör veya temizle
uv run aro cache stats
uv run aro cache clear
```

---

## 🔌 Desteklenen AI Agent Platformları

Tek komutla **Google Antigravity**, **OpenAI Codex** ve **Anthropic Claude Code** için skill olarak kurun:

```bash
# Tüm 3 platforma global kurulum (~/.agents/skills, ~/.claude/skills, ~/.codex/skills)
python3 scripts/install.py --platforms all

# Veya yalnızca belirli bir proje klasörüne kurulum
python3 scripts/install.py --platforms all --workspace /proje/yolunuz

# Kurulumu ve platform adaptörlerini doğrula
python3 scripts/verify_platforms.py
```

| Platform | Skill Dizini | Adaptör Dosyası | Canlı Test Durumu |
| :--- | :--- | :--- | :---: |
| **Google Antigravity** | `.agents/skills/ai-research-optimizer/` | `adapters/antigravity/skills.json` | ✅ `agy 1.5.23` doğrulandı |
| **OpenAI Codex** | `.codex/skills/ai-research-optimizer/` | `agents/openai.yaml` | ✅ `codex-cli 0.146.0` doğrulandı |
| **Anthropic Claude Code** | `.claude/skills/ai-research-optimizer/` | `adapters/claude-code/SKILL.claude.md` | ✅ `claude 2.1.334` doğrulandı |

---

## 🆚 Mevcut Çözümlerden Farkımız

| Özellik | `mcp-server-fetch` | `Trafilatura` / `Crawl4AI` | `Firecrawl` / `Jina` | `Tavily` / `Exa` | **AI Research Optimizer** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Yerel & Sıfır API Anahtarı | ✅ | ✅ | ❌ (Bulut API) | ❌ (Ücretli) | **✅** |
| `Accept: text/markdown` + `llms.txt` + API Keşfi | ❌ | ❌ | Kısmi | ❌ | **✅** |
| Sorgu Bazlı Token Bütçeleme & Budama | ❌ | ❌ | ❌ | Parçalı | **✅** |
| HTTP `304` + SHA-256 Bölüm Delta Cache | ❌ | ❌ | Kısmi | ❌ | **✅ + Gizlilik Koruması** |
| Eksiksizlik Kontrolü & Hedefli Alt Sayfa | ❌ | ❌ | ❌ | ❌ | **✅** |
| Çelişki/Belirsizlik Koruma + Kaynak Alıntısı | ❌ | ❌ | ❌ | ❌ | **✅** |
| 3 Platformlu Açık Standart Skill | MCP | Kütüphane | Skill/MCP | MCP | **✅ (Antigravity+Codex+Claude)** |

---

## 🧪 Testleri ve Benchmark'ı Kendiniz Çalıştırın

```bash
# Birim ve entegrasyon testleri (8/8)
uv run pytest -v

# 10 gerçek web sitesinde Normal vs Skill A/B benchmark
uv run python benchmarks/run_benchmark.py

# 10 ileri uç durum ve dayanıklılık testi
uv run python benchmarks/run_advanced_tests.py

# Grafikleri yeniden oluştur
uv run python benchmarks/plot_results.py
```

---

## 📂 Proje Yapısı

```text
ai-research-optimizer/
├── SKILL.md                    # Evrensel Agent Skill tanımı (agentskills.io)
├── README.md                   # İngilizce + özet README
├── README.tr.md                # Kapsamlı Türkçe README
├── agents/openai.yaml          # OpenAI Codex metadata
├── adapters/                   # Antigravity, Claude Code ve Codex adaptörleri
├── aro/                        # A–H çekirdek Python motoru
├── scripts/                    # Taşınabilir çalıştırıcı, kurucu ve doğrulayıcı
├── references/                 # İsteğe bağlı yüklenen derin teknik dokümanlar
├── examples/                   # Hazır araştırma görevi örnekleri
├── benchmarks/                 # 10 site A/B benchmark, ileri testler ve PNG grafikler
├── tests/                      # Otomatik pytest test paketi
└── docs/                       # Kurulum, platform entegrasyonu ve 15 bölümlük rapor
```

## Lisans

[MIT](./LICENSE) — Herkes özgürce kullanabilir, çatallayabilir ve geliştirebilir!
