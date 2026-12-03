<div align="center">

# AI Research Optimizer

**AI Agent'lar İçin Akıllı Web Araştırma Optimizasyon Motoru**

*Research Smarter. Use Less. Know More.*

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-6B4FBB.svg)](./SKILL.md)
[![Version](https://img.shields.io/badge/Version-0.1.0-informational.svg)](./pyproject.toml)

[English README](./README.md) · [Mimari (EN)](./docs/ARCHITECTURE.md) · [Kurulum](./docs/INSTALLATION.md) · [Kullanım (EN)](./docs/USAGE.md) · [Benchmark (EN)](./docs/BENCHMARKS.md) · [Performans Raporu (TR)](./docs/PERFORMANCE_REPORT.md)

</div>

---

AI Research Optimizer (`aro`), AI agent'ların web araştırması sırasında gereksiz prompt token tüketimini ve tekrarlı veri işlemeyi azaltmak, yapılandırılmış içerik çıkarmak ve bilgileri kaynaklarıyla doğrulanabilir şekilde korumak için geliştirilmiş açık kaynaklı, yerel çalışan bir Python motoru ve taşınabilir Agent Skill (`SKILL.md`) paketidir.

Ham HTML dökümlerini modele göndermek yerine en hafif erişilebilir içerik formatını (`Accept: text/markdown`, `llms.txt`, JSON-LD, RSS/Atom, açık JSON uç noktaları) keşfeder; HTTP önbelleğinden (`ETag`/`Last-Modified`/`HTTP 304`) yararlanır; bölümleri sorguya göre sıralayıp token bütçesi içinde paketler ve birebir kaynak alıntıları ekler.

> **Kanıt Odaklı İlke:** Token ve ağ tasarrufu hedef sitenin yapısına ve önbellek durumuna göre değişir. Aşağıdaki tüm veriler [`benchmarks/results/`](./benchmarks/results/) içindeki ham JSON kayıtlarından alınmıştır ve tasarruf sağlanamayan durumlar gizlenmemiştir.

---

## Temel Özellikler

- **Protokol Farkında Keşif (`aro/discovery.py`):** `robots.txt`, `sitemap.xml` (256 KB akış tavanlı), `llms.txt`, yerel `Accept: text/markdown`, JSON-LD / Schema.org, RSS/Atom ve açık JSON uç noktalarını inceler.
- **Uyarlanabilir İndirme (`aro/fetcher.py`):** HTTP/2 + Brotli/Gzip ile `text/markdown` → `json` → `html`/`pdf` önceliğini dener; 8 MB akış güvenlik sınırı ve otomatik geri dönüş zinciri içerir.
- **Çok Formatlı Çıkarma (`aro/extractor.py`):** Ana metin, Markdown tabloları, `<dl>` teknik özellikler, JSON-LD verileri, sayfa bazlı PDF bölümleri, görsel `alt` metaverisi (görsel indirmez), linkler ve `<track>` altyazı referanslarını çıkarır.
- **HTTP-Doğal Akıllı Önbellek (`aro/cache.py`):** SQLite üzerinde SHA-256 hash, `ETag`/`Last-Modified` (`HTTP 304 Not Modified`), uyarlanabilir TTL, bölüm bazlı fark tespiti ve gizlilik filtresi (`private`/`no-store`, auth/cookie ve hassas URL yolları saklanmaz).
- **Sorgu Odaklı Bağlam Optimize Edici (`aro/optimizer.py`):** Tekrarlı metinleri temizler, çift dilli (EN/TR) BM25 + yapısal önceliklendirmeyle `tiktoken` bütçesine sığdırır, çelişki ve belirsizlikleri korur.
- **Kaynak Doğrulama & Eksiksizlik Kontrolü (`aro/verifier.py`, `aro/completeness.py`):** Kanonik URL, tarih ve birebir alıntı ekler; istenen alanlar eksikse aynı alan adındaki ilgili alt sayfayı kontrol eder.

---

## Gerçek Benchmark Özeti (10 Web Sitesi, 30 Soru, 75 Gerçek)

Aynı model (`Claude Haiku`), eşit soğuk önbellek koşulları ve sabit 30 soruyla elde edilen ham sonuçlar ([`ab_benchmark_results.json`](./benchmarks/results/ab_benchmark_results.json)):

| Metrik (10 Site Soğuk Önbellek Toplamı) | Ölçüm Kaynağı | Normal Çekim (Test A) | AI Research Optimizer (Test B) | Fark |
| :--- | :--- | ---: | ---: | :---: |
| **Gerçek API Prompt Token** | `Claude Haiku` API kaydı | 189,743 | **64,471** | **-%66.02** |
| **Gerçek API Completion Token** | `Claude Haiku` API kaydı | 11,981 | **10,961** | **-%8.51** |
| **Tahmini İçerik Payload Token** | `tiktoken` (`cl100k_base`) | 107,253 | **26,761** | **-%75.05** |
| **Liste Fiyatı API Maliyeti ($1/$5 / 1M)** | Gerçek API token'larından hesap | $0.2496 | **$0.1193** | **-%52.22** |
| **Ağ Wire Veri Aktarımı (Soğuk)** | Sıkıştırılmış HTTP wire byte | 1,114.6 KB | 1,210.0 KB | +%8.56* |
| **Toplam Araştırma Süresi (Soğuk)** | Ağ + yerel işleme + LLM | 91.84 sn | **89.88 sn** | **-%2.13** |
| **Doğruluk (75 Gerçek)** | Kural tabanlı rubrik | 69/75 (%92.00) | **73/75 (%97.33)** | **+5.33 puan** |
| **Tekrar Ziyaret / HTTP 304 (MIT OCW)** | Canlı önbellek testi | 10.2 KB / 518 ms | **0 B / 133–195 ms** | **-%100 gövde** |

*\*Token tasarrufu ile ağ bant genişliği tasarrufu farklı metriklerdir. `Accept: text/markdown` destekleyen sitelerde soğuk wire byte -%88.7'ye kadar düşmüş; toplam soğuk wire byte artışı yalnızca Prusa testinde eksiksizlik kontrolünün 1 ek politika sayfası (+176 KB) çekmesinden kaynaklanmıştır. Tüm ayrıntılar ve metodoloji notları için [docs/PERFORMANCE_REPORT.md](./docs/PERFORMANCE_REPORT.md) ve [docs/BENCHMARKS.md](./docs/BENCHMARKS.md) dosyalarına bakın.*

![Genel Özet](./benchmarks/results/charts/04_overall_savings_summary.png)

---

## Hızlı Başlangıç ve Kurulum

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync

# Örnek araştırma
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "Aracın motor, şanzıman, yakıt tüketimi ve bagaj hacmi nedir?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Agent platformlarına kurulum (Antigravity, Claude Code, Codex, OpenCode, Hermes, OpenClaw)
python3 scripts/install.py --platforms all

# Veya özel herhangi bir SKILL.md dizinine kurulum
python3 scripts/install.py --target /agent/dizininiz/skills/ai-research-optimizer
```

---

## Yol Haritası

- **V0.1 (Tamamlandı):** Çekirdek A–H motoru, `SKILL.md`, 6 platform kurucusu, ilk 10 site A/B benchmark ve 10 ileri test.
- **V0.2 (Planlandı):** Site başına 5× tekrarlı testler (cold/warm, ortalama/medyan/min/max), eşit kapsamlı (parity) kıyas, CPU/bellek telemetrisi, kısa KPI kartı düzeltmesi.
- **V0.3 (Planlandı):** Çok katmanlı doğruluk değerlendirmesi (kural + bağımsız yargıç + insan değerlendirme rubriği), boş JS-SPA için isteğe bağlı tarayıcı fallback'i.
- **V0.4 (Planlandı):** Platformlarda gerçek uçtan uca agent çalıştırma testleri ve isteğe bağlı ince MCP sarmalayıcı.
- **V1.0 (Planlandı):** Kararlı Python API, GitHub Actions CI ve PyPI paketi.

---

## Katkı, Güvenlik ve Lisans

- Katkı rehberi: [CONTRIBUTING.md](./CONTRIBUTING.md)
- Güvenlik politikası: [SECURITY.md](./SECURITY.md)
- Lisans: [MIT](./LICENSE)
