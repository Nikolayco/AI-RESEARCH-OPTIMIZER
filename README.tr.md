# AI Research Optimizer

**AI Agent'lar İçin Yerel Web Araştırma Skill'i ve Bağlam Optimize Edici**

[English README](./README.md) | [Detaylı Performans Raporu](./docs/PERFORMANCE_REPORT.md) | [Kurulum](./docs/INSTALLATION.md) | [Platform Entegrasyonu](./docs/PLATFORM_INTEGRATION.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-green.svg)](https://www.python.org/)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-purple.svg)](./SKILL.md)

AI Research Optimizer, AI agent'ların web araştırması sırasında modele gönderdiği gereksiz HTML gürültüsünü azaltmak, token tüketimini düşürmek ve çıkarılan bilgileri kaynaklarıyla doğrulamak için geliştirilmiş açık kaynaklı, yerel çalışan bir Python aracı ve `SKILL.md` paketidir.

---

## Özellikler

- **Kaynak Keşfi (`aro/discovery.py`)**: `robots.txt`, `sitemap.xml` (256 KB akış tavanlı), `llms.txt`, `Accept: text/markdown`, JSON-LD / Schema.org, RSS/Atom ve açık JSON uç noktalarını kontrol eder.
- **Akıllı İndirme (`aro/fetcher.py`)**: Desteklenen en hafif formatı tercih eder (`text/markdown` → `json` → `html`/`pdf`), HTTP/2 + Brotli/Gzip kullanır ve hata durumunda alternatif yollara geçer.
- **Yapılandırılmış Çıkarma (`aro/extractor.py`)**: Ana metin, Markdown tabloları, `<dl>` teknik özellik listeleri, JSON-LD verileri, sayfa bazlı PDF bölümleri, görsel `alt` metaverisi, bağlantılar ve `<track>` altyazı referanslarını çıkarır.
- **HTTP Uyumlu Önbellek (`aro/cache.py`)**: SQLite önbelleği; SHA-256 hash takibi, `ETag`/`Last-Modified` ile `HTTP 304 Not Modified`, uyarlanabilir TTL, bölüm bazlı fark tespiti ve gizlilik filtresi (`private`/`no-store`, auth/cookie istekleri ve hassas URL yolları saklanmaz).
- **Bağlam Optimize Edici (`aro/optimizer.py`)**: Tekrarlı blokları temizler, sorguya göre bölümleri sıralar, belirlenen token bütçesi (`tiktoken`) içinde paketler, görülen çelişkileri ve belirsizlikleri korur.
- **Kaynak Doğrulama ve Eksiksizlik Kontrolü (`aro/verifier.py`, `aro/completeness.py`)**: Kaynak URL, tarih ve birebir alıntı ekler; istenen alanlar eksikse aynı alan adındaki ilgili alt sayfayı kontrol eder.
- **Ölçüm ve Telemetri (`aro/telemetry.py`)**: Wire byte, decoded byte, HTTP istek sayısı, `304`/önbellek kullanımı, `tiktoken` tahmini ve varsa gerçek LLM API token verilerini ayrı raporlar.

---

## Test Özeti (10 Web Sitesi, 30 Soru)

10 farklı sektörden açık web sitesinde (Otomotiv, E-ticaret, Teknoloji, Haber, Kurumsal, Ürün Kataloğu, Teknik Dokümantasyon, Eğitim, Bulut Hizmeti ve 33 sayfalık arXiv PDF), aynı model (`Claude Haiku`) ve eşit soğuk önbellek koşullarında düz tam-sayfa HTML→Markdown çekimi ile karşılaştırıldı:

| Metrik (10 Site Soğuk Önbellek Toplamı) | Normal Çekim | AI Research Optimizer | Fark |
| :--- | ---: | ---: | :---: |
| **Payload Token (`tiktoken`)** | 107,253 | 26,761 | -%75.05 |
| **API Prompt Token (`Claude Haiku`)** | 189,743 | 64,471 | -%66.02 |
| **API Completion Token** | 11,981 | 10,961 | -%8.51 |
| **Doğruluk (75 Gerçek)** | 69/75 (%92.0) | 73/75 (%97.3) | +5.3 puan |
| **Toplam Süre (Soğuk Önbellek)** | 91.84 sn | 89.88 sn | -%2.13 |
| **Wire Veri Aktarımı (Soğuk Önbellek)** | 1,114.6 KB | 1,210.0 KB* | +%8.56* |
| **2. Ziyaret / HTTP 304 (MIT OCW)** | 10.2 KB / 518 ms | 0 B / 133–195 ms | -%100 gövde verisi |

*\*Not: `Accept: text/markdown` destekleyen sitelerde soğuk wire veri aktarımı %88.7'ye kadar düşerken, e-ticaret testinde eksik alan kontrolünün 1 ek alt sayfa (+176 KB) çekmesi toplam soğuk wire byte'ı artırmıştır. Site bazlı tüm ham veriler ve sınırlamalar için [docs/PERFORMANCE_REPORT.md](./docs/PERFORMANCE_REPORT.md) dosyasına bakabilirsiniz.*

![Genel Özet](./benchmarks/results/charts/04_overall_savings_summary.png)

---

## Hızlı Başlangıç

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync

# Örnek araştırma komutu
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "Aracın motor, şanzıman, yakıt tüketimi ve bagaj hacmi nedir?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Sitenin desteklediği formatları önceden incele
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"

# HTTP 304 / değişim kontrolü ile yeniden sorgula
uv run aro research "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/" \
  --query "Dersin eğitmenleri ve kullanılan programlama dili nedir?" --revalidate
```

---

## Desteklenen Agent Platformları

Açık `SKILL.md` (`agentskills.io`) standardına uyduğu için destekleyen tüm agent sistemlerine kurulabilir:

```bash
# Desteklenen tüm platformlara kurulum
python3 scripts/install.py --platforms all

# Veya belirli platform(lar) seçerek kurulum
python3 scripts/install.py --platforms antigravity claude-code codex opencode hermes openclaw

# Veya başka herhangi bir SKILL.md uyumlu dizine kurulum
python3 scripts/install.py --target /agent/dizininiz/skills/ai-research-optimizer

# Kurulum doğrulaması
python3 scripts/verify_platforms.py
```

| Platform | Varsayılan Global Dizin |
| :--- | :--- |
| Google Antigravity | `~/.agents/skills/ai-research-optimizer/` |
| Anthropic Claude Code | `~/.claude/skills/ai-research-optimizer/` |
| OpenAI Codex | `~/.codex/skills/ai-research-optimizer/` |
| OpenCode | `~/.config/opencode/skills/ai-research-optimizer/` |
| Hermes | `~/.hermes/skills/ai-research-optimizer/` |
| OpenClaw | `~/.openclaw/skills/ai-research-optimizer/` *(`~/.agents/skills/` yolunu da tanır)* |

> **OpenClaw notu:** `~/.openclaw/skills/` altına kurulum sonrası gateway açıksa `openclaw gateway restart` çalıştırın.
> **Hermes notu:** Motor `~/.hermes/plugins/ai-research-optimizer` altında tutulup `~/.hermes/skills/ai-research-optimizer` yoluna sembolik link verilerek de kullanılabilir.

---

## Testler ve Tekrarlanabilirlik

```bash
uv run pytest -v
uv run python benchmarks/run_benchmark.py
uv run python benchmarks/run_advanced_tests.py
uv run python benchmarks/plot_results.py
```

## Bilinen Sınırlamalar

- Headless tarayıcı çalıştırmaz; yalnızca istemci tarafında JS ile render edilen ve SSR, JSON-LD veya Markdown sunmayan sayfalarda eksik içerik dönebilir.
- CAPTCHA, giriş duvarı veya hız sınırlarını (`403`/`429`) aşmaya çalışmaz; erişim engelini olduğu gibi raporlar.
- Gömülü metin katmanı olmayan taranmış PDF dosyaları için harici OCR gerekir.

## Lisans

[MIT](./LICENSE)
