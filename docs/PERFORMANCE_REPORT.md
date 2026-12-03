# AI Research Optimizer — Kapsamlı Performans ve Değerlendirme Raporu

**Tarih:** 2026-12-03  
**Test Edilen Model (Gerçek API):** Claude Haiku (`claude --model haiku`, gerçek API kullanım kayıtları + `tiktoken cl100k_base` payload ölçümü)  
**Test Kapsamı:** 10 farklı sektörden gerçek web sitesi, 30 standart soru, 75 bağımsız doğrulama gerçeği (ground-truth facts), 10 ileri uç durum testi ve 3 agent platformu canlı doğrulaması.

---

## 1. Proje Mimarisi

**AI Research Optimizer (`aro`)**, harici ödeme/API anahtarı gerektirmeden yerel çalışan, 8 bileşenli (A–H) bir web araştırma optimizasyon motoru ve açık standart (`agentskills.io`) Agent Skill paketidir:

```mermaid
flowchart LR
    Q["Kullanıcı Sorgusu + URL + Gerekli Alanlar"] --> A["A. Smart Discovery\n(robots, llms.txt, Markdown, API, JSON-LD)"]
    A --> B["B. Smart Fetch\n(HTTP/2, br/gzip, Accept: text/markdown, Fallback)"]
    B <--> D["D. Smart Cache\n(SQLite, SHA-256, ETag/304, Delta Diff, Gizlilik)"]
    B --> C["C. Intelligent Extraction\n(Trafilatura, Tablolar, JSON-LD, PDF Sayfa, Altyazı)"]
    C --> E["E. Context Optimizer\n(Dedup, BM25, Token Bütçesi, Çelişki & Belirsizlik)"]
    E --> F["F. Source Verification\n(URL, Yayın/Güncelleme/Erişim Tarihi, Birebir Alıntı)"]
    E --> G["G. Completeness Check\n(Eksik Alan Kontrolü -> Hedefli Alt Sayfa Takibi)"]
    G -->|Eksik alan varsa| B
    F --> H["H. Cost Benchmark & Telemetry\n(Wire/Decoded Byte, HTTP, tiktoken & Gerçek API)"]
```

| Bileşen | Dosya | Görev |
| :--- | :--- | :--- |
| **A. Smart Discovery** | `aro/discovery.py` | `robots.txt`, `sitemap.xml` (256 KB güvenlik tavanı), `llms.txt`, `Accept: text/markdown`, JSON-LD, RSS/Atom, REST JSON API tespiti |
| **B. Smart Fetch** | `aro/fetcher.py` | İçerik pazarlığı (`text/markdown` -> `json` -> `html`/`pdf`), HTTP/2 + Brotli/Gzip, koşullu `304`, otomatik geri dönüş zinciri |
| **C. Intelligent Extraction** | `aro/extractor.py` | Metin, Markdown tablo, `<dl>` teknik özellikler, JSON-LD ürün/fiyat, sayfa bazlı PDF, görsel `alt` metaverisi, link, `<track>` video altyazı |
| **D. Smart Cache** | `aro/cache.py` | SQLite kalıcı önbellek, SHA-256 hash, `ETag`/`Last-Modified` (`304`), dinamik TTL, bölüm bazlı delta diff, gizlilik filtresi (`private`/`no-store`/auth/hassas URL önbelleklenmez) |
| **E. Context Optimizer** | `aro/optimizer.py` | Tekrarlı paragraf/shingle temizleme, çift dilli (EN/TR) sorgu/alan BM25 sıralama, token bütçesi, çelişki ve belirsizlik koruma |
| **F. Source Verification** | `aro/verifier.py` | Kanonik URL, yayın/güncelleme/erişim tarihi, çıkarma yöntemi ve kaynaktan birebir kanıt alıntısı |
| **G. Completeness Check** | `aro/completeness.py` | İstenen tüm bilgi alanlarının çıkarılan içerikte doğrulaması; eksikse aynı alan adındaki ilgili alt sayfayı otomatik takip |
| **H. Cost Benchmark** | `aro/telemetry.py`, `benchmarks/` | Sıkıştırılmış wire byte, decoded byte, HTTP isteği, 304/önbellek tekrar kullanımı, `tiktoken` tahmini ve gerçek LLM API token/maliyet kaydı |

---

## 2. Kurulum ve Kullanım

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync

# 3 platforma tek komutla kurulum (kopyalama modu — Antigravity güvenlik sınırına tam uyumlu)
python3 scripts/install.py --platforms all

# Platform doğrulaması ve otomatik testler
python3 scripts/verify_platforms.py
uv run pytest -v

# Örnek optimize araştırma
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "What are the engine options, gearbox, fuel consumption, and boot capacity?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"
```

---

## 3. Desteklenen Platformlar (Canlı Doğrulama Sonuçları)

Aynı temel `SKILL.md` ve ortak Python motoru (`aro/` + `scripts/aro_run.py`), küçük platform adaptörleriyle birlikte **üç hedef platformun gerçek CLI'larında canlı olarak doğrulandı** (`benchmarks/results/platform_live_verification.json`):

| Platform | Kurulu CLI Sürümü | Kurulum Yolu | Adaptör | Canlı Skill Tanıma Testi |
| :--- | :--- | :--- | :--- | :---: |
| **Google Antigravity** | `agy 1.5.23` | `.agents/skills/ai-research-optimizer/` | `adapters/antigravity/skills.json` | **BAŞARILI (`YES`)** *(kopya modu gerekli — dış symlink taranmıyor)* |
| **OpenAI Codex** | `codex-cli 0.146.0` | `.codex/skills/ai-research-optimizer/` | `agents/openai.yaml` | **BAŞARILI (`YES`)** |
| **Anthropic Claude Code** | `claude 2.1.334` | `.claude/skills/ai-research-optimizer/` | `adapters/claude-code/SKILL.claude.md` (`allowed-tools`, `user-invocable`) | **BAŞARILI (`YES`)** |

> **Önemli Platform Bulgusu:** İlk testte `install.py` varsayılan olarak symlink kullanırken Google Antigravity, çalışma alanı dışına işaret eden symlink skill klasörünü güvenlik sınırı nedeniyle listelemedi. `install.py` varsayılanı `--mode copy` yapılıp `.aro_source_root` ile `.venv` paylaşımı eklenince üç platformun tamamı %100 tanıma ve çalışma sağladı.

---

## 4. Test Edilen 10 Gerçek Web Sitesi

| # | Sektör | Web Sitesi | Tam URL | Algılanan Format / Özellikler |
| :-: | :--- | :--- | :--- | :--- |
| 1 | **Otomotiv** | Renault UK Official (Clio E-Tech) | `https://www.renault.co.uk/hybrid-cars/clio/specifications.html` | HTML + JSON-LD + `<dl>` teknik özellikler *(Not: `renault.com.tr/binek-araclar/clio.html` ana sayfaya yönlendirdiği için Renault'nun resmî teknik veri sayfası seçildi)* |
| 2 | **E-ticaret** | Prusa Research Official Store (MK4S) | `https://www.prusa3d.com/product/original-prusa-mk4s-3d-printer-5/` | HTML (833 KB) + JSON-LD Product/Offer + Karşılaştırma Tabloları |
| 3 | **Teknoloji** | Cloudflare Official Blog | `https://blog.cloudflare.com/markdown-for-agents/` | **Yerel `Accept: text/markdown`** (6.1 KB wire!) |
| 4 | **Haber** | BBC News Technology | `https://www.bbc.co.uk/news/articles/c804wv23dk5yo` | HTML + ETag + Yayın/Güncelleme Tarihleri |
| 5 | **Kurumsal şirket** | Siemens Global Official | `https://www.siemens.com/global/en/company/about.html` | **Yerel `Accept: text/markdown`** (Normal HTML iskeleti JS-ağırlıklı boş!) |
| 6 | **Ürün katalogları** | Apple MacBook Air Tech Specs | `https://www.apple.com/macbook-air/specs/` | HTML (324 KB) + JSON-LD + Yoğun Teknik Özellik Listesi |
| 7 | **Teknik dokümantasyon** | Cloudflare Workers Limits | `https://developers.cloudflare.com/workers/platform/limits/` | **Yerel `Accept: text/markdown`** + `llms.txt` + Yoğun Markdown Tabloları |
| 8 | **Eğitim** | MIT OpenCourseWare 6.0001 | `https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/` | HTML + ETag + Last-Modified + JSON-LD + Ders Bilgi Paneli |
| 9 | **Hizmet sektörü** | DigitalOcean Droplets Pricing | `https://www.digitalocean.com/pricing/droplets` | HTML (567 KB) + ETag + JSON-LD + Fiyat/Ölçek Detayları |
| 10 | **PDF ve doküman ağırlıklı** | arXiv ReAct Paper (33 Sayfa PDF) | `https://arxiv.org/pdf/2210.03629` | `application/pdf` (633 KB, 33 sayfa) + ETag + Last-Modified |

---

## 5. Her Site İçin Standart Test Soruları (Toplam 30 Soru / 75 Doğrulama Gerçeği)

Sorular test öncesinde `benchmarks/sites.json` dosyasında sabitlenmiş ve Test A ile Test B'de tek harf değiştirilmeden uygulanmıştır:

1. **Renault UK Clio (10 gerçek):** (1) Motor tipi, hacmi (cc), max güç (hp/kW), max tork (Nm)? (2) Şanzıman tipi, ileri vites sayısı, çekiş sistemi? (3) Birleşik WLTP yakıt tüketimi (MPG), CO2 (g/km) ve min/max bagaj hacmi (litre)?
2. **Prusa MK4S (8 gerçek):** (1) Liste fiyatı ve stok durumu? (2) Baskı hacmi, filament çapı, katman yüksekliği, ekstrüder tipi ve ağırlık? (3) Garanti, kargo ve iade politikaları/bağlantıları mevcut mu?
3. **Cloudflare Blog (7 gerçek):** (1) Markdown for Agents'ı tetikleyen HTTP başlığı? (2) Raporlanan token tasarruf yüzdesi ve HTML vs Markdown örnek token sayıları? (3) Dönen özel yanıt başlıkları (`x-markdown-tokens`, `content-signal`) ve desteklenen planlar?
4. **BBC News (6 gerçek):** (1) Fidye ödemesi yasaklanacak kurum türleri? (2) Önlemleri açıklayan bakan ve ulusal plan adı? (3) Öngörülen yaptırımlar/cezalar ve veri sızdırma şantajının kapsamı?
5. **Siemens Global (7 gerçek):** (1) Ana sektörler ve öne çıkarılan iş kolları/bölümler? (2) FY2025 Almanya rakamları (çalışan, müşteri, gelir) ve kuruluş yılı? (3) Küresel erişim (ülke sayısı) ve sürdürülebilirlik etkisi (önlenen CO2e, iş yüzdesi)?
6. **Apple MacBook Air (8 gerçek):** (1) Baz model çip, CPU/GPU/Neural Engine çekirdekleri ve bellek bant genişliği? (2) 13.6" ekran boyutu, çözünürlüğü ve parlaklığı (nit)? (3) Birleşik bellek, SSD, pil ömrü ve port seçenekleri?
7. **Cloudflare Workers Limits (8 gerçek):** (1) Free vs Paid günlük istek, CPU süresi ve alt istek limitleri? (2) Bellek, Worker boyutu ve başlangıç süresi limitleri? (3) URL boyutu, başlık boyutu ve Cron Trigger limitleri?
8. **MIT OCW 6.0001 (8 gerçek):** (1) Dersin eğitmenleri kimler? (2) Bölüm, akademik seviye ve işlendiği dönem? (3) Kullanılan Python sürümü ve sunulan öğrenme kaynak türleri?
9. **DigitalOcean Droplets (6 gerçek):** (1) En düşük aylık paket başlangıç fiyatı ve General Purpose Dedicated CPU saatlik başlangıç fiyatı? (2) 1 Ocak 2026 itibarıyla faturalama değişikliği ve minimum ücret? (3) Tek Droplet'ta desteklenen maksimum vCPU, RAM ve ağ hızı?
10. **arXiv ReAct PDF (7 gerçek):** (1) Yazarlar, kurumlar ve yayınlandığı konferans? (2) ReAct'in temel yaklaşımı ve HotpotQA/FEVER'da kullandığı harici API? (3) ALFWorld ve WebShop'ta raporlanan mutlak başarı artışı?

---

## 6 & 7. Karşılaştırmalı Test Sonuçları (Test A: Normal vs Test B: Skill — Eşit Soğuk Önbellek Koşulu)

> **Adil Ölçüm Notu:** Her iki testte de önbellek sıfırlanmış (cold cache), aynı 30 soru, aynı model (`claude-haiku`), aynı sistem promptu ve aynı bağımsız doğrulama puanlayıcısı kullanılmıştır. Test A basit raw HTML saman adamı yerine, standart `mcp-server-fetch` benzeri tam sayfa `markdownify` (ve PDF'te tam metin) kullanır.

| Site | Wire Byte (Normal → Skill) | Decoded Byte (Normal → Skill) | Payload Token `tiktoken` (Normal → Skill) | Gerçek API Prompt Token (Normal → Skill) | Completion Token (Normal → Skill) | HTTP İstek (N→S) | Süre ms (Normal → Skill) | Doğruluk (Normal → Skill) | Kaynak Doğruluğu |
| :--- | ---: | ---: | ---: | ---: | ---: | :-: | ---: | :---: | :---: |
| **1. Renault UK** | 61.9K → 61.9K (0.0%) | 430.4K → 430.4K | 5,012 → 2,422 (**-51.7%**) | 9,788 → 5,979 (**-38.9%**) | 757 → 783 | 1→1 | 7,947 → 7,599 (-4.4%) | 10/10 (100%) → 10/10 (**100%**) | 100% / 100% |
| **2. Prusa MK4S** | 121.9K → 297.8K (-144.4%)* | 833.9K → 2,068K* | 12,281 → 3,259 (**-73.5%**) | 21,183 → 7,348 (**-65.3%**) | 1,525 → 1,332 | 1→2 | 10,711 → 10,925 (+2.0%) | 8/8 (100%) → 8/8 (**100%**) | 100% / 100% |
| **3. CF Blog** | 54.5K → **6.2K (-88.7%)** | 319.1K → **18.8K** | 13,126 → 3,200 (**-75.6%**) | 24,473 → 7,374 (**-69.9%**) | 876 → 912 | 1→1 | 7,856 → 7,550 (-3.9%) | 7/7 (100%) → 7/7 (**100%**) | 100% / 100% |
| **4. BBC News** | 63.7K → 64.5K (+1.4%) | 407.4K → 413.5K | 4,524 → 1,705 (**-62.3%**) | 9,208 → 4,902 (**-46.8%**) | 1,177 → 928 | 1→5 | 8,835 → 7,725 (-12.6%) | 6/6 (100%) → 6/6 (**100%**) | 100% / 100% |
| **5. Siemens** | 16.2K → **14.4K (-11.4%)** | 111.8K → **18.9K** | 1,715 → 3,275 (+91.0%)† | 4,947 → 7,335 (+48.3%)† | 1,225 → 1,269 | 1→4 | 9,130 → 10,237 (+12.1%) | 2/7 (28.6%) → 6/7 (**85.7%**) | 100% / 100% |
| **6. Apple MBA** | 52.2K → 52.2K (0.0%) | 324.4K → 324.4K | 8,262 → 2,891 (**-65.0%**) | 15,539 → 6,920 (**-55.5%**) | 2,055 → 2,136 | 1→1 | 12,079 → 12,629 (+4.5%) | 8/8 (100%) → 8/8 (**100%**) | 100% / 100% |
| **7. CF Workers** | 40.3K → **9.0K (-77.6%)** | 258.8K → **28.8K** | 14,801 → 3,046 (**-79.4%**) | 27,200 → 7,219 (**-73.5%**) | 909 → 934 | 1→1 | 8,111 → 7,866 (-3.0%) | 8/8 (100%) → 8/8 (**100%**) | 100% / 100% |
| **8. MIT OCW** | 10.2K → 10.2K (0.0%) | 72.8K → 72.8K | 3,429 → 1,065 (**-68.9%**) | 7,576 → 3,841 (**-49.3%**) | 635 → 647 | 1→1 | 6,243 → 6,849 (+9.7%) | 8/8 (100%) → 8/8 (**100%**) | 100% / 100% |
| **9. DigitalOcean** | 60.0K → 60.0K (0.0%) | 567.1K → 567.1K | 10,356 → 3,220 (**-68.9%**) | 18,755 → 7,301 (**-61.1%**) | 1,122 → 739 | 1→1 | 8,880 → 8,397 (-5.4%) | 5/6 (83.3%) → 5/6 (83.3%) | 100% / 100% |
| **10. arXiv PDF** | 633.8K → 633.8K (0.0%) | 633.8K → 633.8K | 33,747 → 2,678 (**-92.1%**) | 51,074 → 6,252 (**-87.8%**) | 1,700 → 1,281 | 1→1 | 12,047 → 10,104 (-16.1%) | 7/7 (100%) → 7/7 (**100%**) | 100% / 100% |
| **TOPLAM (10 Site)** | **1,114.6K → 1,210.0K (+8.6%)** | **3,959.5K → 4,576.8K (+15.6%)** | **107,253 → 26,761 (-75.05%)** | **189,743 → 64,471 (-66.02%)** | **11,981 → 10,961 (-8.5%)** | **10→18** | **91.84s → 89.88s (-2.13%)** | **69/75 (92.0%) → 73/75 (97.33%)** | **100% / 100%** |

*\*Prusa'da Completeness Check garanti/iade politikasını doğrulamak için 1 hedefli alt sayfa (`help.prusa3d.com/article/refunds-returns_2286`) çekti; buna rağmen prompt token'ları **-%73.5** azaldı ve Prusa'daki gerçek fiyat çelişkisi (JSON-LD $929 vs tablo $999/$729) tespit edilip modele bildirildi.*  
*†Siemens'te Normal GET yalnızca boş bir JS kabuğu aldığı için 1,715 token gönderip **%28.6** doğrulukta kaldı; Skill ise `Accept: text/markdown` ile gerçek kurumsal içeriği alıp **%85.7** doğruluğa (+57.1 puan) ulaştı.*

---

## 8. Token Tasarrufu

![Token Karşılaştırması](../benchmarks/results/charts/01_token_comparison.png)

- **Araştırma İçeriği Tokenları (`tiktoken cl100k_base`):** `107,253` → `26,761` (**%75.05 azalma / 4.01× daha az token**).
- **Gerçek API Prompt Tokenları (Claude Haiku kullanım kayıtları):** `189,743` → `64,471` (**%66.02 azalma**). (Sabit CLI sistem promptu ~3.5K token dahil olduğu için oran %75 yerine %66 olarak gerçekleşmiştir.)
- **Gerçek API Completion Tokenları:** `11,981` → `10,961` (**%8.51 azalma** — daha temiz bağlam daha net yanıt üretti).
- **Liste Fiyatı Bazlı API Maliyeti ($1/$5 per 1M):** `$0.2496` → `$0.1193` (**%52.22 maliyet düşüşü**). *(Not: Oturum içi Claude API `total_cost_usd` alanı prompt-cache okuma/yazma farklılıklarından dolayı `$0.0137` vs `$0.0184` görünmüştür; tarafsız kıyas için liste fiyatı maliyeti ve ham API token sayısı esas alınmalıdır.)*
- **En yüksek tasarruf:** 33 sayfalık arXiv PDF (**-%92.1** payload / **-%87.8** API token) ve Cloudflare Workers Docs (**-%79.4** payload / **-%73.5** API token).

---

## 9. Veri Aktarım Tasarrufu ve Önbellek (Cache) Etkisi

![Veri Aktarımı ve Önbellek](../benchmarks/results/charts/02_bytes_and_cache.png)

- **Soğuk Önbellekte `Accept: text/markdown` Destekleyen Sitelerde Muazzam Tasarruf:**
  - Cloudflare Blog: `54.5 KB → 6.2 KB` (**-%88.7 wire byte**, **-%94.1 decoded byte**).
  - Cloudflare Workers Docs: `40.3 KB → 9.0 KB` (**-%77.6 wire byte**, **-%88.9 decoded byte**).
  - Siemens Global: `16.2 KB → 14.4 KB` (**-%11.4 wire byte**, **-%83.1 decoded byte**).
- **Soğuk Önbellekte HTML-Only Sitelerde:** Sunucu tek HTML temsili döndürdüğü için ilk ziyarette wire byte eşittir (`%0.0` fark). Prusa'daki 1 ekstra Completeness Check alt sayfası (+176 KB) nedeniyle 10 sitelik soğuk önbellek toplam wire byte değeri Normal'den **+%8.56** yüksek çıkmıştır (Prusa hariç 9 sitede soğuk wire byte **-%8.1** tasarruf sağlar).
- **Tekrar Ziyaret ve HTTP 304 (Canlı MIT OCW Testi):**
  - 1. Ziyaret (Soğuk): `10,218 B` wire, `517.7 ms`.
  - 2. Ziyaret (Yerel Taze Önbellek): **`0 B` wire (-%100)**, `133.3 ms` (**-%74.3 süre**), `72,812 B` önbellekten tekrar kullanım.
  - Zorunlu Yeniden Doğrulama (Canlı **HTTP `304 Not Modified`**): **`0 B` gövde (-%100)**, `195.4 ms` (**-%62.3 süre**).

---

## 10. Zaman Tasarrufu ve Doğruluk Karşılaştırması

![Doğruluk ve Gecikme](../benchmarks/results/charts/03_accuracy_and_latency.png)

- **Toplam Araştırma Süresi (Soğuk Önbellek):** `91.84 s` → `89.88 s` (**%2.13 daha hızlı**). 10 sitenin 6'sında Skill daha hızlıydı (arXiv'de **-%16.1**, BBC'de **-%12.6**, DigitalOcean'da **-%5.4**, Renault'da **-%4.4**). Yerel çıkarma/sıralama ~100–450 ms sürerken, modele 3–12× daha az token gitmesi LLM prefill süresini kısalttı. Sıcak önbellekte ağ süresi ~%74 düştü.
- **Doğruluk Karşılaştırması:**
  - **Normal (Test A):** `69 / 75` (**%92.00**) — 6 eksik gerçek (özellikle Siemens JS kabuğunda 5/7 eksik).
  - **AI Research Optimizer (Test B):** `73 / 75` (**%97.33**, **+5.33 puan artış!**) — 10 sitenin 8'inde **%100.0** tam doğruluk.
  - **Çelişki Tespiti Başarısı:** Prusa sayfasında JSON-LD (`USD 929.00`) ile karşılaştırma tablosu (`999 USD assembled / 729 USD kit`) arasındaki gerçek fiyat farkı tespit edilip modele açıkça raporlandı.

![Genel Tasarruf Özeti](../benchmarks/results/charts/04_overall_savings_summary.png)

---

## 11. İleri Uç Durum Testleri (10/10 Başarılı)

| # | Senaryo | Hedef | Durum | Ölçülen Sonuç |
| :-: | :--- | :--- | :---: | :--- |
| 1 | Aynı siteye 2. ziyaret + HTTP 304 | MIT OCW (Canlı) | **GEÇTİ** | Yerel: `0 B` wire (`133 ms`); Canlı `304`: `0 B` gövde (`195 ms`) |
| 2 | Değişmiş sayfa delta tespiti | Yerel dinamik sunucu (`$29→$39`) | **GEÇTİ** | SHA-256 değişimi + bölüm diff algılandı, `$39` çıkarıldı |
| 3 | Çok büyük web sayfası (1.18 MB) | RFC 9110 (`rfc-editor.org`) | **GEÇTİ** | `376,166 → 2,357` token (**-%99.37**), `3.81 s`, `304/ETag` tam doğru |
| 4 | Çok görselli sayfa | Wikimedia Commons Main Page | **GEÇTİ** | `1` HTTP isteği, **0 görsel indirme**, **-%98.23** token (`837 ms`) |
| 5 | Büyük çok sayfalı PDF | arXiv ReAct (33 sayfa, 633 KB) | **GEÇTİ** | `33,604 → 1,796` token (**-%94.66**), 2/32 sayfa seçildi, `34%` korundu |
| 6 | Tablo ağırlıklı sayfa | Cloudflare Workers Limits | **GEÇTİ** | Native Markdown (`9.0 KB`), tablolar bozulmadan korundu (`276 ms`) |
| 7 | Bozuk/eksik sitemap | Bozuk XML + site içi garanti linki | **GEÇTİ** | Hatalı XML'de çökmedi; linkten `/warranty-info` bulup %100 tamamladı |
| 8 | Markdown sunmayan site | Renault UK Specifications | **GEÇTİ** | Temiz HTML + `<dl>` fallback (**-%98.4** ham HTML token), tüm veriler tam |
| 9 | Erişim engeli (`403` / `429`) | `frame.work` (403), `store.arduino.cc` (429) | **GEÇTİ** | CAPTCHA/koruma aşılmadı; geri dönüş zinciri denendi, engel dürüstçe raporlandı |
| 10 | Yavaş sunucu / Timeout | 1.5s gecikme + 4.5s timeout (`timeout=2.5s`) | **GEÇTİ** | 1.5s gecikmeyi başarıyla aldı; 4.5s aşımda temiz timeout uyarısı verdi |

---

## 12. Başarısız Testler ve Kök Neden Analizi (Şeffaf İterasyon Günlüğü)

Geliştirme ve test sırasında tespit edilen ve gerçek ölçümlerle kök nedeni bulunup çözülen arızalar:
1. **Tur 1 — Completeness Check Sorgu Yankısı Hatası (`pytest` yakaladı):** `evaluate_completeness` ilk sürümde başlıkta yer alan `**Query:** ...` satırını da taradığı için eksik alanları "bulundu" sayıyordu. Yalnızca `## Extracted Relevant Content` gövdesi taranacak şekilde düzeltildi.
2. **Tur 1 — MIT OCW `navbar-offcanvas` Paneli Silinmesi:** `NOISE_CLASS_RE` içindeki `navbar` kuralı, MIT OCW'nin eğitmen listesini içeren `course-info-drawer` panelini siliyordu. Bilgi panellerini koruyan `PRESERVE_CLASS_RE` + `Structured Info Panel` çıkarma eklendi.
3. **Tur 1 — Siemens 3.57 MB PDF Takip Hatası:** `select_followup_urls` ilk turda `assets.new.siemens.com/.../kurzversion.pdf` dosyasını otomatik takip edip 3.57 MB indirdi. `.pdf`/CDN alt alanları otomatik takipten hariç tutuldu.
4. **Tur 2 — Siemens 8.54 MB Kurumsal `sitemap.xml` Hatası:** Eksik alan için sitemap araması Siemens'in 8.5 MB'lık dev `sitemap.xml` dosyasını indirip süreyi 35.4 saniyeye çıkardı. `HEAD` boyut kontrolü (>512 KB atla) ve `256 KB` akış tavanı eklenerek sorun tamamen giderildi (`8.54 MB → 14.3 KB`).
5. **Tur 1 — `adv_05_large_pdf` Özet Sayfası Atlanması:** 33 sayfalık PDF'te 2,000 token bütçesinde iç sayfalar `ALFWorld` tekrarından dolayı Sayfa 1'i (Abstract) eledi. PDF Sayfa 1 için `+6.0` yapısal çapa eklenerek **10/10** başarı sağlandı.
6. **Kalan Küçük Eksikler (Tur 3):**
   - DigitalOcean'da `64 vCPU` yanıtında her iki yöntemde de (Normal & Skill) eksik sayılan 1 gerçek (`max_scale`) modelin belirli bir alt terimi farklı yazmasından/eksik belirtmesinden kaynaklandı (`5/6 = 83.3%`).
   - Siemens'te `694 million metric tons CO2e` bloğu 2,600 token bütçesinde sıralama dışı kaldı (`6/7 = 85.7%`, Normal ise `2/7 = 28.6%`).

---

## 13. Bilinen Sınırlamalar

1. **Saf Client-Side SPA (JS-Only) Siteler:** Headless browser (Playwright/Chromium) kullanılmadığı için, sunucu tarafında render edilmeyen ve `Accept: text/markdown` / JSON-LD / API sunmayan tamamen JS tabanlı sayfalarda (örn. Siemens'e `Accept: text/html` ile gidildiğinde olduğu gibi) içerik eksik kalabilir.
2. **WAF / Anti-Bot / CAPTCHA Engelleri:** `frame.work` (403) veya `store.arduino.cc` (429) gibi bot korumalı kaynaklar kasıtlı olarak aşılmaz; yalnızca dürüst hata raporu ve alternatif kaynak önerisi sunulur.
3. **Görüntü Tabanlı (Taranmış) PDF'ler:** `pypdf` gömülü metin katmanını okur; OCR gerektiriyorsa harici OCR katmanı gerekir.
4. **Soğuk Önbellek Wire Byte Sınırı:** Hedef sunucu yalnızca tek bir HTML dosyası sunuyorsa (`Accept: text/markdown` veya JSON API yoksa), ilk ziyarette ağdan inen sıkıştırılmış byte azaltılamaz; tasarruf yerel bağlam budaması (token) ve 2. ziyaret/304 önbelleğinde elde edilir.
5. **Aşırı Sıkı Token Bütçesi Riski:** Çok çoklu-sorulu sayfalarda `--max-tokens` çok küçük (örn. <1,500) tutulursa ikincil gerçekler (Siemens CO2e örneğindeki gibi) kırpılabilir.

---

## 14. Yaklaşım Farkı ve Tasarım Odakları

Web araştırma ekosistemindeki araçlar farklı katmanlara odaklanır (doğrudan URL çekiciler, yerel HTML çıkarıcı kütüphaneler, tarayıcı tabanlı tarayıcılar veya arama odaklı servisler). **AI Research Optimizer**, bu araçların yerine geçmekten ziyade **yerel, protokol-farkında bir ön işleme ve bağlam optimizasyon katmanı** olarak şu yetenekleri tek bir `SKILL.md` paketinde birleştirir:

- **İçerik pazarlığı ve hafif kaynak keşfi:** `Accept: text/markdown`, `llms.txt`, JSON-LD, RSS/Atom ve açık JSON uç noktalarını önceliklendirme.
- **Sorgu ve alan odaklı bağlam paketleme:** Tüm sayfayı modele göndermek yerine BM25 + tablo/JSON-LD önceliğiyle belirli token bütçesinde toplama.
- **HTTP-doğal önbellek:** SQLite üzerinde SHA-256, `ETag`/`Last-Modified` (`HTTP 304`) ve bölüm bazlı fark tespiti + gizlilik filtresi.
- **Eksiksizlik kontrolü ve kanıt doğrulama:** Eksik alanlar için aynı alan adında sınırlı alt sayfa takibi, çelişki/belirsizlik koruma ve kaynak alıntısı.
- **Çoklu agent platformu uyumluluğu:** Google Antigravity, Anthropic Claude Code, OpenAI Codex ve OpenCode için tek çekirdek ve minimal adaptörler.

---

## 15. Son Karar (Dürüst Değerlendirme)

1. **Skill gerçekten token tasarrufu sağlıyor mu?**  
   **EVET — kesin ve kanıtlanmış.** 10 gerçek sitede `tiktoken` payload token'ları **%75.05** (`107,253 → 26,761`), gerçek Claude Haiku API prompt token'ları **%66.02** (`189,743 → 64,471`), liste fiyatı API maliyeti **%52.22** azaldı.
2. **Normal web araştırmasından daha hızlı mı?**  
   **SOĞUK ÖNBELLEKTE HAFİFÇE DAHA HIZLI (%2.13), SICAK ÖNBELLEKTE ÇOK DAHA HIZLI (%62–74).** Soğuk ilk ziyarette yerel çıkarma maliyeti (~100–450 ms) çoğu sitede daha kısa LLM prefill süresiyle dengelenip 6/10 sitede hız kazancı verdi; büyük PDF'te %16.1, BBC'de %12.6 daha hızlıydı. Ancak ekstra alt sayfa takip edildiğinde veya küçük sayfalarda 0.5–1.1s yavaşlama görülebilir.
3. **Aynı bilgiyi eksiksiz bulabiliyor mu?**  
   **EVET — hatta daha yüksek doğrulukla.** 75 bağımsız gerçekte Normal **%92.00** (69/75) alırken Skill **%97.33** (73/75, **+5.33 puan**) elde etti ve 8/10 sitede %100.0 doğruluğa ulaştı. Ayrıca Prusa'daki gerçek fiyat çelişkisini yakaladı.
4. **Hangi web sitesi türlerinde en başarılı?**  
   `Accept: text/markdown` destekleyen siteler (Cloudflare, Siemens), büyük çok sayfalı PDF'ler (arXiv, **-%92.1** token), yoğun teknik dokümantasyon/tablolar, ürün katalogları (Apple, Prusa), otomotiv teknik sayfaları (Renault) ve tekrar ziyaret edilen ETag/Last-Modified destekli siteler (MIT OCW).
5. **Hangi sitelerde başarısız / zayıf?**  
   WAF/anti-bot korumalı siteler (`403`/`429` — `frame.work`, `store.arduino.cc`), yalnızca tarayıcı JS'siyle çalışan ve Markdown/JSON-LD sunmayan SPA'lar, ve soğuk tek ziyarette ekstra alt sayfa gerektiren durumlarda wire byte tasarrufu sağlanamaz.
6. **Cache performansı nasıl?**  
   **Mükemmel.** Canlı MIT OCW üzerinde yerel önbellekte **`0 B` wire (-%100)** ve **-%74.3 süre**; zorunlu yeniden doğrulamada canlı **`HTTP 304 Not Modified`** ile **`0 B` gövde** ve **-%62.3 süre**; değişen içerikte SHA-256 + bölüm bazlı delta tespiti doğrulandı.
7. **Üç farklı agent platformunda çalışıyor mu?**  
   **EVET — canlı olarak doğrulandı.** Google Antigravity (`agy 1.5.23`), OpenAI Codex (`codex-cli 0.146.0`) ve Anthropic Claude Code (`claude 2.1.334`) üzerinde kurulum, skill keşfi ve runner yürütmesi %100 geçti.
8. **Geliştirmeye devam etmeye değer mi?**  
   **KESİNLİKLE EVET.** Gerçek API ölçümleriyle **%66–75 token tasarrufu** sağlarken doğruluğu **%92.0 → %97.3** seviyesine çıkarması, bu mimarinin üretime değer olduğunu kanıtlıyor. Sonraki aşamada isteğe bağlı hafif JS-render fallback'i (Playwright yalnızca boş SPA tespitinde) ve çoklu-URL paralel çalışma desteği eklenerek kalan sınırlar da aşılabilir.
