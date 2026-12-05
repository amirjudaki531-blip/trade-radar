# 📡 Trade Radar · رادار معامله

**نسخه زنده / Live app:** https://amirjudaki531-blip.github.io/trade-radar/

تحلیل روزانه پرایس‌اکشن برای کریپتو و فارکس، کاملاً خودکار روی GitHub Actions، با یک اپ وب فارسی (PWA) که روی آیفون به صفحه اصلی اضافه می‌شود و آفلاین هم آخرین داده را نشان می‌دهد.

> ⚠️ **توصیه مالی نیست.** این پروژه فقط ابزار تحلیل و آموزش است؛ هیچ معامله‌ای انجام نمی‌دهد و مسئولیت تصمیم‌ها با خود کاربر است. *Not financial advice. Analysis only — it never places trades.*

---

## فارسی

### چه کار می‌کند؟
- **روزی دو بار** (۰۸:۰۰ و ۱۶:۰۰ به وقت تهران) موتور تحلیل اجرا می‌شود و فایل‌های `data/*.json` را به‌روز می‌کند.
- **هر ساعت** نتیجه سیگنال‌ها (TP1 / TP2 / حد ضرر / انقضا) پیگیری و کارنامه به‌روز می‌شود.
- **هر صبح** «بازبینی تحلیل‌های دیروز» ساخته می‌شود: نمره ستاپ‌ها (منتشرشده و نزدیک)، دقت بایاس هر تایم‌فریم، نگه‌داشتن سطوح کلیدی، دقت ۷ و ۳۰ روزه به تفکیک دسته، درس‌های خودکار و **تنظیم محدود امتیاز** هر نوع ستاپ (حداقل ۱۰ نمونه، سقف ±۱۰ امتیاز).
- پس از هر اجرا سایت به‌صورت خودکار روی GitHub Pages منتشر می‌شود.

### نمادها
BTC، ETH، SOL، BNB، XRP (جفت USDT) + EURUSD، GBPUSD، USDJPY، AUDUSD، USDCAD، XAUUSD. در تعطیلی آخر هفته، فارکس و طلا فقط نمایش داده می‌شوند و ستاپی برایشان صادر نمی‌شود.

### روش تحلیل (قانون‌محور و تست‌شده)
- **Top-down:** بایاس Daily/H4 ← ساختار H1 ← تریگر M15 (برای سوئینگ: نواحی H4 و تریگر H1).
- تشخیص سوئینگ با فرکتال + فیلتر ATR، ساختار HH/HL/LH/LL، **BOS** و **CHoCH**.
- خوشه‌بندی حمایت/مقاومت چند تایم‌فریمی، نواحی عرضه/تقاضا، **اوردربلاک**، **FVG**، جمع‌آوری نقدینگی سقف/کف‌های قبلی و **رنج آسیا**، الگوهای کندلی (پین‌بار، پوشا، اینساید بار) فقط در نواحی کلیدی.
- تأییدیه‌ها: EMA 20/50/200، واگرایی RSI(14)، ATR(14) برای بافر حد ضرر، حجم نسبی؛ برای کریپتو: فاندینگ و تغییر OI.
- **امتیاز ۰ تا ۱۰۰:** ۷۵ تکنیکال (با جزئیات اجزا) + ۲۵ فاندامنتال (کسر امتیاز برای خبر پراهمیت ±۲ ساعت، DXY خلاف جهت، فاندینگ شلوغ، ترس/طمع شدید) + تنظیم بازبینی.
- فقط ستاپ‌های **امتیاز ≥ ۷۰** و **R:R ≥ ۱:۲** (تا TP1 یا TP2) منتشر می‌شوند؛ امتیاز ۵۵ تا ۶۹ در «نزدیک به ستاپ».
- کارنامه: ورود لیمیت در میانه ناحیه، خروج نیمی از حجم در TP1 و انتقال حد ضرر به نقطه ورود.

### اجرای دستی
در ریپو: **Actions ← Analyze ← Run workflow**. (برای پیگیری فوری نتیجه‌ها: **Track ← Run workflow**؛ برای انتشار دوباره سایت: **Deploy Pages ← Run workflow**.)

### نصب روی آیفون
آدرس بالا را در **Safari** باز کنید ← دکمه Share ← **Add to Home Screen**.

---

## English

### Architecture
```
engine/            Python 3.11 analysis engine (run by GitHub Actions)
  sources.py       data: Binance mirror (data-api.binance.vision) → OKX → Kraken fallbacks,
                   OKX/Bybit funding & OI, yfinance (FX, GC=F gold, DX-Y.NYB), alternative.me F&G,
                   ForexFactory weekly calendar (→ Asia/Tehran), CoinGecko → CoinPaprika BTC dominance
  ta/              indicators, swings/structure (BOS/CHoCH), zones (FVG/OB/S&D/S-R/sweeps/Asian range), candles
  analysis.py      top-down multi-timeframe setup builder + technical score (75)
  scoring.py       fundamental filter (25)
  tracker.py       outcome simulation (limit at zone mid, half at TP1, SL→BE) + journal stats
  review.py        daily self-review, rolling 7/30-day accuracy, lessons, bounded score feedback
  run.py           `python -m engine.run analyze | track`
tests/             pytest on synthetic data (structure, BOS/CHoCH, FVG, OB, sweeps, scoring, tracker, review)
web/               static PWA (vanilla JS modules, no build step), Persian RTL, self-hosted Vazirmatn +
                   TradingView Lightweight Charts (no external widgets), manifest + service worker
data/              JSON written by the engine: report, candles/<SYM>, history, journal, calendar,
                   predictions, review, review_history
.github/workflows/ analyze.yml (08:00 & 16:00 Tehran), track.yml (hourly), pages.yml (deploy)
```
Every data source has retries and fallbacks. Numbers are never invented: a missing source is marked as missing in the report and in each setup's notes.

### Run manually
GitHub → **Actions → Analyze → Run workflow**. Locally:
```bash
pip install -r requirements.txt
python -m pytest -q tests
python -m engine.run analyze      # writes data/*.json
python -m engine.run track
mkdir -p _site && cp -r web/. _site/ && cp -r data _site/data && python -m http.server -d _site 8000
```

### Pages
https://amirjudaki531-blip.github.io/trade-radar/ — deployed by `pages.yml` on every push and after each successful Analyze/Track run.
