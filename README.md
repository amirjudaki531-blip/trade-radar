# 📡 Trade Radar · رادار معامله

**نسخه زنده / Live app:** https://amirjudaki531-blip.github.io/trade-radar/

تحلیل روزانه پرایس‌اکشن برای کریپتو، فارکس و **بازار طلا و ارز ایران**، کاملاً خودکار روی GitHub Actions، با یک اپ وب فارسی (PWA) که روی آیفون به صفحه اصلی اضافه می‌شود و آفلاین هم آخرین داده را نشان می‌دهد.

> ⚠️ **توصیه مالی نیست.** این پروژه فقط ابزار تحلیل و آموزش است؛ هیچ معامله‌ای انجام نمی‌دهد و مسئولیت تصمیم‌ها با خود کاربر است. *Not financial advice. Analysis only — it never places trades.*

---

## فارسی

### چه کار می‌کند؟
- **روزی دو بار** (۰۸:۰۰ و ۱۶:۰۰ به وقت تهران) موتور تحلیل اجرا می‌شود و فایل‌های `data/*.json` را به‌روز می‌کند.
- **هر ۳۰ دقیقه** نتیجه سیگنال‌ها (TP1 / TP2 / حد ضرر / انقضا) پیگیری و کارنامه به‌روز می‌شود.
- **هر صبح** «بازبینی تحلیل‌های دیروز» ساخته می‌شود: نمره ستاپ‌ها (منتشرشده و نزدیک)، دقت بایاس هر تایم‌فریم، نگه‌داشتن سطوح کلیدی، دقت ۷ و ۳۰ روزه به تفکیک دسته، درس‌های خودکار و **تنظیم محدود امتیاز** هر نوع ستاپ (حداقل ۱۰ نمونه، سقف ±۱۰ امتیاز).
- پس از هر اجرا سایت به‌صورت خودکار روی GitHub Pages منتشر می‌شود.


### تازه‌های نسخه ۲
- **بازار ایران** (تب «بازار ایران» و خلاصه در خانه): طلای ۱۸ و ۲۴ عیار، مثقال، سکه امامی/بهار/نیم/ربع/گرمی، دلار آزاد و انس — همه به **تومان** با اعداد فارسی، از tgju.org. تحلیل پرایس‌اکشن روزانه/هفتگی روی طلای ۱۸، سکه امامی، مثقال و دلار؛ **حباب سکه** نسبت به ارزش ذاتی (انس × دلار × ۸٫۱۳۳ × ۰٫۹ ÷ ۳۱٫۱۰۳۵) و **پریمیوم/دیسکانت طلای ۱۸** (انس × دلار ÷ ۳۱٫۱۰۳۵ × ۰٫۷۵)، تاریخچه یک‌ساله حباب، و ستاپ‌های «سوئینگ روزانه» با همان قانون امتیاز ≥۷۰ و R:R ≥ ۱:۲. ساعات بازار (شنبه تا چهارشنبه، پنجشنبه نیمه‌وقت، جمعه تعطیل) و قدیمی بودن هر قیمت علامت‌گذاری می‌شود. داده درون‌روزی عمومی وجود ندارد، پس فقط کندل روزانه.
- **ستاپ‌های هوشمندتر:** انقضای خودکار لیمیت‌ها (۲۴ ساعت روزانه، ۷۲ ساعت سوئینگ، ۵ روز ایران)، حذف ستاپی که قبل از ورود به TP1 رسید، **اسکالپ M15** نزدیک قیمت (حداکثر ۱ ATR ساعتی)، **نسبت لانگ/شورت و تغییر OI** از OKX با پرچم لانگ‌اسکوئیز/شورت‌اسکوئیز، **هشدار هم‌بستگی** (چند ستاپ هم‌جهت کریپتو، فارکس هم‌جهت دلار، طلا/سکه داخلی)، **قفل خبری** فارکس/طلا از ۳۰ دقیقه قبل تا ۳۰ دقیقه بعد از خبر پراهمیت.
- **بک‌تست** (تب «بک‌تست»): اجرای همین قوانین روی ۱ سال داده (کریپتو H1/H4/M15، فارکس/طلا فقط سوئینگ، ایران ۲ سال روزانه)؛ نرخ برد، میانگین R، انتظار، PF و بیشترین افت به تفکیک بازار/سبک/نوع ستاپ/نماد/بازه امتیاز. هفته‌ای یک بار اجرا می‌شود و تا جمع شدن نمونه زنده کافی، تنظیم امتیاز بازبینی را با برچسب «بک‌تست» (نیم‌وزن، سقف ±۱۰) بذرگذاری می‌کند.
- **هشدار تلگرام (اختیاری):** ورود قیمت به ناحیه، فعال شدن، TP1/TP2/حد ضرر/سربه‌سر، باطل/منقضی شدن، و خلاصه پس از گزارش‌های ۰۸:۰۰ و ۱۶:۰۰. پیگیری هر ۳۰ دقیقه. بدون Secret هیچ پیامی ارسال نمی‌شود.
- **ابزارهای معامله‌گر:** بینش هوشمند از معاملات ثبت‌شده (ساعت، نماد، نوع ستاپ، هم‌جهت/خلاف سیگنال)، ردیاب حد زیان روزانه/هفتگی با هشدار، محاسبه حجم با سرمایه تومانی و تبدیل ریسک دلاری به تومان، و نمای **چند تایم‌فریمی** چارت.
- **طراحی تازه:** پوسته تیره/روشن، کارت‌های یکدست، جزئیات بازشونده، «امروز در یک نگاه»، کشیدن برای تازه‌سازی.

### قوانین v3 (بهینه‌سازی مبتنی بر داده، آذر ۱۴۰۵)
- **هزینه‌های واقعی** از همه نتایج بک‌تست و کارنامه زنده کم می‌شود: کریپتو ۰٫۱۴٪ رفت‌وبرگشت، فارکس/طلا اسپرد هر جفت، ایران ۱٫۵٪ (طلا/سکه/مثقال) و ۰٫۸٪ (دلار).
- **روش:** همه ستاپ‌های کاندید ۲ سال اخیر با موتور زنده ساخته شد؛ قوانین فقط روی داده قدیمی‌تر (داخل نمونه) انتخاب و روی **۲۴۰ روز اخیر (خارج از نمونه)** آزموده شد. فقط تغییری پذیرفته شد که انتظار خارج از نمونه را بهتر کند.
- **پذیرفته شد:** ورود تأییدی برای کریپتو (لمس ناحیه + بسته شدن کندل M15 بیرون از لبه ناحیه)، حذف اسکالپ از انتشار، سقف هزینه ۰٫۲R، فیلتر نوسان (ATR در صدک ≥۴۰)، جایگزینی امتیاز R:R با «کارایی هزینه» در امتیاز، آستانه کریپتو ۵۵ / فارکس و ایران ۷۰، ایران فقط خرید.
- **رد شد:** فیلتر سشن، الزام هم‌جهتی تایم‌فریم‌ها، خروج نیمی در ۱R/سربه‌سر در ۱R/تریلینگ، ورود تأییدی برای فارکس، فیلتر ناحیه دست‌نخورده، ADX/شیب EMA، فیلتر RSI اشباع، آستانه بالاتر کریپتو.
- ستاپ‌هایی که از قوانین رد می‌شوند در بخش «زیر نظر» با دلیل نمایش داده می‌شوند. تب بک‌تست جدول «قبل و بعد» (v2 بدون/با هزینه و v3) را برای داخل و خارج از نمونه نشان می‌دهد.
- صادقانه: لبه آماری کوچک است و نمونه خارج از نمونه محدود؛ ستاپ‌های روزانه ایران با اسپرد واقعی در هیچ ترکیبی مثبت نشدند.

### قوانین v4 (آذر ۱۴۰۵) — نرخ برد بالاتر با انتظار مثبت + یادگیری خودکار
- **کریپتو:** فیلتر هم‌جهتی مومنتوم — حداقل ۳ از ۴: بازده ۳ روزه، بازده ۱۴ روزه، قیمت نسبت به VWAP هفتگی و شکست ساختار (BOS) هم‌جهت با ستاپ.
- **فارکس/طلا:** فیلتر نوسان ATR از صدک ۴۰ به ۶۰.
- **برنامه معامله:** TP1 در ۰٫۷R (بستن یک‌سوم)، حد ضرر به نقطه ورود، دوسوم تا هدف نهایی (R:R نهایی ≥ ۲ همچنان الزامی).
- **تعریف نرخ برد:** درصد معاملات پرشده‌ای که پیش از حد ضرر به TP1 رسیدند؛ رسیدن به هدف نهایی جداگانه نمایش داده می‌شود.
- **یادگیری خودکار:** نرخ برد و انتظار سود هر نوع ستاپ/نماد به روش بیزی (نتایج زنده + پیش‌فرض بک‌تست)؛ تنظیم امتیاز محدود و خاموشی خودکار بخش‌های زیان‌ده؛ همه تغییرات با تاریخ در `data/rules_log.json`. بک‌تست هر جمعه و اول هر ماه دوباره اجرا می‌شود.
- **ستاپ آزمایشی (سایه) «روند + پولبک H4»:** برگرفته از اکسپرت 2MAAOS (SMA50/200 + اسیلاتور Andean، حد ضرر سوئینگ، حد ضرر متحرک ۵۰٪) — **بدون گرید/مارتینگل** نسخه اصلی. فقط پیگیری و نمایش در «زیر نظر»؛ منتشر نمی‌شود. پس از حداقل ۲۰ معامله آزمایشی در ۴ هفته با انتظار مثبت، «آماده ارتقا» علامت می‌خورد؛ انتشار آن نیاز به تأیید شما دارد چون هدف ثابت ۱:۲ ندارد.

### راه‌اندازی هشدار تلگرام
1. در تلگرام به **@BotFather** پیام دهید، `/newbot` را بفرستید و توکن ربات را بگیرید.
2. ربات خود را باز کنید و **Start** را بزنید.
3. Chat ID خود را از **@userinfobot** (عدد Id) یا از `https://api.telegram.org/bot<TOKEN>/getUpdates` (`chat.id`) بردارید.
4. در ریپو: **Settings → Secrets and variables → Actions → New repository secret** و دو Secret بسازید: `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID`.
5. **Actions → Analyze → Run workflow** را بزنید تا اولین خلاصه برسد. برای قطع، یکی از Secretها را حذف کنید.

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
                   (seeded from backtest stats until live samples suffice)
  iran.py          v2: tgju.org live quotes + daily history (toman), market hours, coin bubble / 18k premium
  backtest.py      v3: 2-year replay, v2 vs v3 rules, costs, in-sample / out-of-sample split → data/backtest.json
  rules.py         v3: publishing gates per market (entry mode, cost cap, ATR percentile, long-only Iran)
  costs.py         v3: round-trip cost model (crypto fees+slippage, FX spreads, Iranian dealer spread)
  alerts.py        v2: optional Telegram alerts, deduped via data/alerts_state.json
  run.py           `python -m engine.run analyze | track | backtest [--days N]`
tests/             pytest on synthetic data (structure, BOS/CHoCH, FVG, OB, sweeps, scoring, tracker, review)
web/               static PWA (vanilla JS modules, no build step), Persian RTL, self-hosted Vazirmatn +
                   TradingView Lightweight Charts (no external widgets), manifest + service worker
data/              JSON written by the engine: report, candles/<SYM>, history, journal, calendar,
                   predictions, review, review_history
.github/workflows/ analyze.yml (08:00 & 16:00 Tehran), track.yml (every 30 min), backtest.yml (weekly, Fri), pages.yml (deploy)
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

### Credits
The shadow "H4 trend pullback" setup (`engine/trend_pullback.py`) is a Python adaptation of the **2MAAOS** expert
advisor and the Andean Oscillator from [geraked/metatrader5](https://github.com/geraked/metatrader5)
(MIT License, Copyright (c) 2023-2024 Geraked), used without its grid/martingale component.

### Pages
https://amirjudaki531-blip.github.io/trade-radar/ — deployed by `pages.yml` on every push and after each successful Analyze/Track run.
