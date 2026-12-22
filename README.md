# Cuppons Store Group Ads Userbot — Fresh

Bilkul naya build. **Ek userbot, ek promotion group, ek premium list post
har 30 second** — sirf tumhare selected products, har post se pehle store
se **live price + stock** fresh. Bot me price change hua to agli list me
naya price automatic.

**Group post me kabhi inline buttons ya URL nahi jate** (group URLs
restrict karta hai, aur user account buttons bhej bhi nahi sakta).
Saara control **inline-button panel** se hota hai.

## Do hisse, ek service

1. **Userbot (tumhara user account session)** — group me list post karta hai.
2. **Control bot (NAYA alag BotFather bot)** — inline-button panel.
   Ye **Cuppons Store bot nahi hai**; store bot ka username sirf group
   list ke footer text me aata hai (`@TheCupponsStoreBot` default).
   Panel sirf tum (`ADMIN_ID`) use kar sakte ho, baaki sab ignore.

Panel se sab control hota hai: **On/Off, Post Now, Preview, Send Test**
(exact list tumhare chat me test ke liye), **Status, Interval, Group,
Products select** (live catalog, tap = select/unselect, pages ke saath),
**Selected** (per-product "Sold out bhi dikhe" toggle), **Footer**
(bot username / mera username / link in bio / custom / none),
**Delete-previous toggle, Edit-instead toggle, Premium emojis + Auto Logos (dono automatic)**.
Jo cheez type karni padti hai (group username, custom interval, footer
text, premium emoji) wahan bot poochta hai, tum reply karte ho, save ho
jata hai. Changes bina restart agle cycle se apply hote hain.

## List kaisi dikhegi

```
🔥 Cuppons Store — Live Prices
━━━━━━━━━━━━━━━━━━
🏷️ AI Tools
🤖 ChatGPT Plus 1M — 💎 1.615 USDT · ✅ 12 in stock
✂️ CapCut Pro 30D — 💎 3.00 USDT · ⚠️ Low stock · only 3 left

🏷️ Music
🎵 Spotify 3 Months — 💎 0.50 USDT · ❌ Sold out
━━━━━━━━━━━━━━━━━━
🛒 Buy here: @TheCupponsStoreBot
Prices update live · stock limited — order before it sells out!
```

Divided sections, **ek line par ek hi product**, koi URL nahi, koi
button nahi. Har product ke liye tum decide karte ho: stock khatam par
list se hide ho (restock par automatic wapas) ya **Sold out** mark ke
saath dikhta rahe.

Live price store website ke public catalog se aata hai
(`https://cupponsstore.shop/w/api/products`, `usd` = final sell price),
isliye userbot ko store database/wallet access nahi chahiye. Catalog
fetch fail ho to us cycle me **post skip** hota hai — purana price kabhi
post nahi hota — aur panel bot tumhe alert bhejta hai.

## Setup (step-by-step)

1. **Control bot banao**: Telegram me @BotFather → `/newbot` → naam aur
   username do (jaise `CupponsControlBot`). BotFather ek **token** dega.
   ⚠️ Token sirf Render env me daalna hai — **kabhi chat ya code me mat
   bhejo**, kisi ko mat do.
2. **Apni user id pata karo**: @userinfobot ko message karo, woh tumhari
   numeric id dega. Wahi `ADMIN_ID` hai.
3. **Supabase**: SQL Editor me `schema.sql` poora run karo (nayi
   `userbot_settings` table banegi, purani settings se alag).
4. **Render**: Web Service banao/redeploy karo.
   - Build command: `pip install -r requirements.txt`
   - Start command: `python bot.py`
5. **Environment variables** (Render → Environment):

   | Variable | Zaroori? | Note |
   |---|---|---|
   | `API_ID` | Haan | my.telegram.org se |
   | `API_HASH` | Haan | secret |
   | `SESSION_STRING` | Haan | `generate_session.py` apne PC par chala kar banao; secret |
   | `SUPABASE_URL` | Haan | settings wale Supabase project ka URL |
   | `SUPABASE_KEY` | Haan | service_role key; secret |
   | `CONTROL_BOT_TOKEN` | Panel ke liye haan | naye control bot ka token; sirf Render env me |
   | `ADMIN_ID` | Panel ke liye haan | tumhari Telegram user id |
   | `STORE_API_URL` | Nahi | default `https://cupponsstore.shop/w/api/products` |

6. Deploy ke baad apne **control bot** ko `/panel` bhejo. Pehle
   **test group** me try karo, phir asli promotion group lagao.

## Panel use karna

```
/panel  →  👥 Group (group set karo)
        →  🛍 Products select (tap karke products chuno)
        →  📌 Selected (sold-out wala toggle per product)
        →  👁 Preview / 🧪 Send Test (exact list pehle khud dekho)
        →  ⏱ Interval (30 sec preset hai)
        →  ▶️ On karo
```

- **Post Now** = abhi ek list post (group me, bina buttons/URL).
- **Preview / Send Test** = exact list tumhare chat me; group me kuch nahi jata.
- **Status** = on/off, group, interval, selected count, last post,
  last catalog fetch.
- **Footer** default bot username hai. Apna username, Link in bio,
  custom text ya footer band — sab panel se.
- **Delete previous** default ON: nayi list jaane ke baad purani delete,
  group me sirf latest list. **Edit instead** ON karne par repost ki
  jagah wahi post edit hoga (group upar nahi aayega).

## Premium emojis + product logos — sab automatic

**Tumhe manually kuch set nahi karna padta.**

- **Premium slot emojis automatic**: startup par (aur pehli zaroorat par)
  userbot known custom-emoji packs (`FinanceEmoji`, `NewsEmoji`,
  `EffectEmoji`, `VariousAnimations9`, `TONEmoji`, `ApplicationEmoji`,
  `streaming_emojis`) se header/category/product/price/stock/low-stock/
  sold-out/footer ke premium emojis khud dhoondh kar cache kar leta hai.
  Har cycle fetch nahi hota. Panel → **⭐ Premium emojis** →
  **🔄 Auto Premium Emojis** se kabhi bhi refresh kar sakte ho.
- **Product logo automatic**: har line par product ka icon khud aata hai —
  pehle store catalog ka animated logo (`brand_emoji_id`, dekho
  `STORE-PATCH.md` — optional store patch ke baad asli animated logos
  aayenge), warna brand naam se automatic icon (ChatGPT 🤖, Spotify 🎵,
  Netflix 🍿, CapCut ✂️, Canva 🎨, VPN 🔒 …), warna category icon.
  Panel me **🏷 Auto Logos** toggle hai (default ON), aur Status me
  dikhta hai kitne logo kahan se aaye.
- **Manual sirf override hai**: chaaho to Panel → **⭐ Premium emojis** →
  slot tap karke apna premium emoji bhej do, ya **Brand emoji** me kisi
  product ka apna logo set kar do. Manual hamesha auto se jeet-ta hai;
  na karo to bhi sab automatic chalega.

Dhyan do: premium (animated) emoji dikhne ke liye posting wale account
par **Telegram Premium** hona chahiye. Premium na ho ya pack fetch fail
ho jaye to saaf unicode emoji/icon dikhega, layout nahi tootega aur
poster rukega nahi.

## Saved Messages backup commands

Panel primary hai, lekin userbot ke Saved Messages me ye bhi chalte hain:
`/on` `/off` `/postnow` `/preview` `/test` `/status` `/help`
`/autoemojis` (premium slots packs se refresh)
`/setemoji <slot> <premium emoji>` `/setbrandemoji <key> <premium emoji>`
(dono sirf manual override ke liye hain, zaroori nahi)

## ⚠️ Safety — 30 second wala cycle

- Ek group me har ~30 sec repost **aggressive** hai: Telegram flood-wait/
  restriction de sakta hai, group admin hata bhi sakta hai — chahe
  promotion allowed ho. Pehle test group, phir asli group me observe karo.
- **Delete-previous ON** rakho (default) taaki group me posts ka dher na lage.
- Har cycle me +0–10 sec random jitter hai taaki timing robot-jaisi na lage.
- Flood-wait aaye to bot rukta hai aur panel par alert bhejta hai.
- Sirf wahi group lagao jahan promotion allowed hai. Bot khud group join nahi karta.
- Control bot ka token aur session string kisi ko mat do — token sirf
  Render env me rakho, chat/code me kabhi nahi.

## Tests

```
python3 -m unittest discover -s tests -v
```

Mock catalog/panel par: one-product-per-line layout, premium emoji
entity UTF-16 offsets, unicode fallback, dono stock flags, live price
change, footer modes (URL kabhi nahi), panel transitions (select toggle,
always toggle, interval, footer, group prompt), admin authorization,
fetch-fail = no stale post, delete-previous. Live Telegram/Supabase test
deploy ke baad panel se Preview + Post Now test group me karna hai.
