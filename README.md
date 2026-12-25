# Cuppons Store Group Ads Userbot — Fresh

Ek regular promotion group ke liye optional auto-post aur ek alag **Stars
group** ke liye manual posting. Har post se pehle selected products ka
live price aur stock store se check hota hai.

**Group post me kabhi inline buttons ya URL nahi jate** (group URLs
restrict karta hai, aur user account buttons bhej bhi nahi sakta).
Saara control **inline-button panel** se hota hai.

## ⭐ Stars group · Manual only

1. Posting account se pehle paid Telegram supergroup join karo. Control
   bot ki private chat mein `/panel` → **⭐ Stars group · Manual only** →
   **Add Stars group** kholo. `ADMIN_ID` posting account ka hi hona chahiye.
2. Group ka `@username`, `t.me` link ya `-100…` ID bhejo. Panel ek group save
   karega. **🔄 Fee** se apne account ki fee, balance aur post ke baad ka
   estimated balance check karo. Group add, fee check aur preview free hain.
3. Products select karke **Fee + preview** dabao. Group aur poori list check
   karo. **Confirm · 1 post** ek baar dabane par sirf wahi list jayegi.
   **Cancel** ya `/cancel` se pending approval hata sakte ho.

Confirmation 2 minute mein expire hota hai. Double tap, purana button,
naya preview ya restart ke baad wahi approval dobara nahi chalega.
Confirm par fee, balance, group aur post recheck hote hain. Fee ya post
badli to naya preview chahiye. Telegram ko sirf approved Stars tak ki
permission milti hai. Timeout par khud group aur Stars history check karo
phir hi naya preview lo.

Is group mein scheduler, regular **Post now**, edit aur delete-previous
kaam nahi karte. Koi paid auto-retry nahi hai. Regular auto-post OFF reh
sakta hai. Safety pause active ho to Stars post bhi rukegi.
Group existing `emoji_slots` mein save hota hai. Nayi SQL ya env setting
ki zaroorat nahi hai. Updated `requirements.txt` install karo.
[Telegram ki Stars fee details](https://core.telegram.org/api/paid-messages)

## Do hisse, ek service

1. **Userbot (tumhara user account session)** — group me list post karta hai.
2. **Control bot (NAYA alag BotFather bot)** — inline-button panel.
   Ye **Cuppons Store bot nahi hai**; store bot ka username sirf group
   list ke footer text me aata hai (`@TheCupponsStoreBot` default).
   Panel sirf tum (`ADMIN_ID`) use kar sakte ho, baaki sab ignore.

Panel se sab control hota hai: **On/Off, Post Now, Preview, Send Test**
(exact list tumhare chat me test ke liye), **Status, Interval, Group,
Products select** (live catalog, tap = select/unselect, pages ke saath),
**Selected** (Show all or Per item), **Footer**
(bot username / mera username / link in bio / custom / none),
**Delete-previous toggle, Edit-instead toggle, Premium emojis + Auto Logos (dono automatic),
🔥 Headlines (rotating sale headline), ▶️ Resume (safety pause hatao)**.
Jo cheez type karni padti hai (group username, custom interval, footer
text, premium emoji) wahan bot poochta hai, tum reply karte ho, save ho
jata hai. Changes bina restart agle cycle se apply hote hain.

## 🤝 Sell for Resellers

Retail pricing stays active until you enable reseller mode. No database
migration is required.

1. Use your existing Cuppons Store reseller key. If you have never generated
   one, open **API → Generate API Key** in the store bot. Regenerating a key
   invalidates the previous key, including for other integrations.
2. In the **Premium User Bot** service on Render, open **Environment** and add
   `RESELLER_API_KEY` as a secret. Save and redeploy. Keep the key private.
   It can authorize purchases, but this integration only reads products.
3. In the private control panel, open **Sell for Resellers: OFF**. Review the
   preview and tap **Enable reseller mode**. Use **Prices ON** to display the
   amounts. Tap **Sell for Resellers: ON** to return to retail pricing.
4. For a single copy, send `/list reseller` in Saved Messages. This respects
   price visibility and leaves scheduled posts unchanged.

The userbot requests `GET https://cupponsstore.shop/api/v1/products` using
the `X-API-Key` header. Each post uses the store's final `price_usd` and
stock for each product key. Only products listed in that feed are eligible.
The bot skips the post if the API is unavailable or no selected products
qualify. It never estimates a discount. The heading **Sell for Resellers**
identifies these posts. Check custom text for any manually typed retail rates.

## ✍️ English message text

**Choose a price format** with `/panel` → **💵 USDT**. ON keeps `1.90 USDT`
(the default). OFF shows `$1.90`. Both formats display exactly two decimal
places, rounding half cents up. For example, `0.7056` appears as `$0.71`.
The choice applies to retail and reseller lists, including Saved Messages.
The original API prices stay unchanged for comparisons and approvals.

**Hide prices for every post** with `/panel` → **💰 Prices** → **OFF**.
Use **Preview** to check the catalog. **💳 Payments** separately controls
the Binance Pay and UPI row. Both switches start ON and save immediately.
Turn **Show stock** off as well for a names-only list.

**Hide prices for one copy** by sending `/list noprice` in Saved Messages.
This leaves scheduled posts unchanged. The normal `/list` command follows
the panel settings.

With prices hidden, the bot switches to catalog headings and introductions
and omits amounts in either format. It skips custom headlines and footers containing
recognized amounts such as $10, ₹499 or 2.50 USDT, and strips these amounts
from product labels. Check custom text for bare amounts or other currencies.
The private product picker still shows live prices. Stars approval still
checks the underlying prices and inventory before a paid post.

Open the private control bot and select `/panel` → **Message text**. Preview a
message with the selected products, then tap **Apply message**. Existing posts
keep the original wording until you apply a change.

- **Rotate** cycles through nine English messages using the same layout. A
  successful regular post or edit advances the rotation. Previews, failed
  sends and manual Stars posts leave the rotation unchanged.
- **Rotate new 6** cycles through **Enquiry**, **Device guide**, **Quick note**,
  **First pick**, **Gift guide** and **For teams**. Choose any one to keep
  that message. All six work with either price setting.
- **Match template** uses the message paired with the selected template.
  Selecting another template also selects its message unless Rotate is on.
- **List only** restores the original price list without an introduction.
- Choose **Welcome**, **Budget**, **Featured**, **Compare**, **Selection**,
  **Renewal**, **Plan guide**, **How to order** or **Quick pick** to keep one
  message. Budget finds the cheapest available product. Featured uses the
  first available product in your selected order. Both use live prices.

Custom headlines and footers remain saved. The standard bot footer
uses the order prompt from the selected message. All designs keep the same
product order, stock visibility, payment methods and logo settings.

## 🎨 Templates & styles

Open **Templates & styles** to preview a layout, header and spacing. Switch
between design and text using the buttons in the preview. **Apply design**
or **Apply message** saves the entire draft. **Saved** restores the current
settings and **Panel** leaves without saving. Each Stars post still needs
a fresh manual confirmation.

**Bloom** frames the heading with flowers. **Ticket** shows a tear-off
divider and item count. **Mono** uses a compact two-line header. Each
works with all nine product templates.

| Template | Product list |
| --- | --- |
| Ledger | Bold product name aur alag monospace amount |
| Collection | Ek Telegram quote mein poori list, italic naam aur bold price |
| Outline | Connected lines ke saath selected order mein products |
| Classic | Logo, naam aur bold price |
| Spotlight | Pehla available product featured quote mein |
| Cards | Har product Telegram ke alag quote mein |
| Numbered | Selected order mein 01, 02, 03… |
| Price first | Price followed by the product logo and name |
| Minimal | Bold naam, italic price |

**Studio** mein quoted heading aur list ka product count hai. **Edition** mein
item count ke saath price list aur payments se pehle order contact hai.
**Original** mein header emoji, **Signature** mein decorative lines,
**Clean** mein simple title aur **Press** mein store ke neeche subtitle
dikhta hai. Inke saath **Spaced**, **Compact** ya **Two lines** use karo.
Spotlight mein featured price hamesha alag line par aayega.

Preview aur Apply se group mein koi message nahi jata. Regular scheduler
agle post se saved design use karega. Stars group ke liye alag se fee check
aur naya confirmation chahiye. Existing settings aur SQL schema same rahenge.

## List kaisi dikhegi

```
🔥 𝗖𝗨𝗣𝗣𝗢𝗡𝗦 𝗦𝗧𝗢𝗥𝗘 🔥
──────────────────
🤖 ChatGPT Plus 1M — 1.62 USDT

✂️ CapCut Pro 30D — 3.00 USDT

🎵 Spotify 3 Months — 0.50 USDT
──────────────────
Pay via  🟡 Binance Pay  ·  📲 UPI
🛒 Order via @TheCupponsStoreBot
```

Products appear in the selected order. Classic uses bold prices. In this example,
**Show stock** is OFF, so all selected items use the same formatting regardless of stock.

**CapCut aur HMA VPN** ke liye purana pack ek baar sync karo. **Product logos**
par dono ka status alag dikhta hai. “Key Hma Android Pc 20 30 Days” HMA VPN
se match hoga. Manual override ho toh product ki logo settings mein pehle
use clear karo. Saved Messages mein `/preview` se posting account par verify karo.

**Payment logos** ke liye `/panel` → **Product logos** → **Create / sync public pack**.
Agar pehle se pack hai to confirm karne par missing product aur payment logos usi pack mein judenge.
Existing product IDs same rehte hain. Bina public pack ke bhi **Binance Pay** ya
**UPI** ka button tap karke apna Telegram custom emoji set kar sakte ho.
Logo ID na hone par 🟡 aur 📲 fallback hain. Payment line sirf information hai.
Bot koi payment collect nahi karta aur UPI ke liye conversion nahi karta.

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
   **Pehle se deploy hai to bhi `schema.sql` dobara run karo** — ye
   idempotent hai, sirf naye columns (`headlines`, `headlines_enabled`,
   `headline_index`, `safety`) judenge, purana data/settings safe rahenge.
   Schema dobara run na bhi karo to bot crash nahi hoga (headlines/safety
   memory me rahenge aur bot alert dega), lekin restart par woh reset ho
   sakte hain — isliye schema run karna best hai.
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
   | `RESELLER_API_KEY` | Reseller mode only | Secret from Cuppons Store → API |

6. Deploy ke baad apne **control bot** ko `/panel` bhejo. Pehle
   **test group** me try karo, phir asli promotion group lagao.

## Panel use karna

```
/panel  →  👥 Group (group set karo)
        →  🛍 Products select (tap karke products chuno)
        →  📌 Selected (Show all or Per item)
        →  👁 Preview / 🧪 Send Test (exact list pehle khud dekho)
        →  ⏱ Interval (30 sec preset hai)
        →  ▶️ On karo
```

- **Post Now** = abhi ek list post (group me, bina buttons/URL).
- **Preview / Send Test** = exact list tumhare chat me; group me kuch nahi jata.
- **Status** = on/off, group, interval, selected count, last post,
  last catalog fetch, **safety pause ki haalat** (reason + kab tak) aur
  agla headline.
- **🔥 Headlines** = rotating sale headline on/off, apni custom
  headlines (ek line me ek), ya default par reset. Preview me agla
  headline dikhta hai.
- **Footer** default bot username hai. Apna username, Link in bio,
  custom text ya footer band — sab panel se.
- **Delete previous** default ON: nayi list jaane ke baad purani delete,
  group me sirf latest list. **Edit instead** ON karne par repost ki
  jagah wahi post edit hoga (group upar nahi aayega).

## List ka design aur MUSE AI logo

- **/panel → Layout** mein **Spaced** default hai. Products ke beech ek
  khaali line aati hai. **Compact** mein extra gap nahi hai. **Two lines**
  mein price aur stock product ke neeche dikhte hain. **Preview** se
  bina group mein post kiye check kar sakte ho.
- **Selected → product ka naam** tap karo. **Top**, **Up** ya **Down** se
  order badlo. **Short name** se 50 characters tak ka naam rakh sakte ho.
  **Original** se catalog ka naam wapas aa jayega. Price, stock aur product
  key same rahenge. Naam badalne se logo matching nahi badlegi.
- **MUSE AI logo → Telegram custom emoji** mein apna emoji bhejo.
  Ye option pack publish kiye bina sab MUSE AI plans par apply hota hai.
  Kisi product ka alag manual logo set hai toh woh sabse pehle lagega.
- **MUSE AI logo → PNG / JPG upload** private chat mein use karo. Sirf
  apni ya permitted static image bhejo, maximum 5 MB aur 12 megapixels.
  Bot 100×100 ki copy banata hai. **Publish & set MUSE logo** tap karne par
  hi us image ka public Telegram emoji pack banega. Nayi image ka alag
  pack banega. Same image ka pack reuse ho sakta hai. Confirmation
  5 minutes mein expire hoti hai. Cancel ke liye `/cancel` bhejo.
- **Default logo** se MUSE AI override reset hota hai. Telegram par bana
  public pack delete nahi hota. Sync karne par manual choices safe rehti hain.

## Stock aur product logos

- **Selected → Show all** is the default for existing and new selections.
  Each selected variant from the active catalog appears in the saved order,
  even if all of them have zero stock.
- **Show stock** controls quantities, low-stock warnings, strikethrough and the
  **Sold out** label. Turn it off to hide all stock indicators in previews and posts.
- **Selected → Per item** restores the saved visibility choices. Check **Show
  if sold out** for individual items you want to keep listed at zero stock.
- **Preview** shows how many selected products are included. **Missing from
  feed** means the product key was absent from the active catalog or had no
  valid price. These products stay selected but cannot be priced or posted
  until the feed supplies them. Reseller posts use only the reseller feed.
- **/panel → 🏷 Product logos → Create / sync public pack** sirf tab
  confirm karo jab in logos ko use karne ki permission ho. Telegram
  admin account ke naam se ek shareable custom emoji pack banega.
  Ismein 30 brand logos, MUSE AI ka M monogram aur do payment marks hain.
  Logo files bot ke saath aati hain. Agar Telegram beech mein rok de toh
  kuch der baad sync dobara karo. Jo logos aa chuke hain, bot unhe skip karega.
  Brand artwork in `brand_icons.json` comes from [Simple Icons](https://simpleicons.org/),
  including version 11.15.0 for older marks. The M monogram is a placeholder.
  The 100×100 icons in `assets/` use the [official CapCut website icon](https://sf16-web-tos-buz.capcutstatic.com/obj/capcut-web-buz-sg/common/images/lv_web-2.ico)
  and the [HMA VPN Android app icon](https://play.google.com/store/apps/details?id=com.hidemyass.hidemyassprovpn).
  Include the assets folder when deploying. Use brands according to their owners’ guidelines.
  Product names, inventory aur prices pack mein nahi jaate.
- Bina pack banaye bhi **Set one product manually** se selected
  product par Telegram custom emoji lag sakta hai. Ye setting store
  aur pack ke logos se pehle apply hoti hai.
- **Saved Messages** mein posting account se `/preview` bhej kar
  check karo. Control bot ka preview Telegram permissions ki wajah se
  alag dikh sakta hai. Group mein preview nahi jayega.
- Dono settings Supabase ke existing `emoji_slots` JSONB mein
  `_show_stock` aur `_brand_pack` keys mein rehti hain. SQL change nahi hai.

- **Premium slot emojis automatic**: startup par (aur pehli zaroorat par)
  userbot known custom-emoji packs (`FinanceEmoji`, `NewsEmoji`,
  `EffectEmoji`, `VariousAnimations9`, `TONEmoji`, `ApplicationEmoji`,
  `streaming_emojis`) se header/product/stock/low-stock/
  sold-out/footer ke premium emojis khud dhoondh kar cache kar leta hai.
  Har cycle fetch nahi hota. Panel → **⭐ Premium emojis** →
  **🔄 Auto Premium Emojis** se kabhi bhi refresh kar sakte ho.
- **Product logo automatic**: har line par product ka icon khud aata hai —
  pehle store catalog ka animated logo (`brand_emoji_id`, dekho
  `STORE-PATCH.md` — optional store patch ke baad asli animated logos
  aayenge), phir synced pack ka logo, phir brand naam se automatic icon (ChatGPT 🤖, Spotify 🎵,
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

## 🔥 Headlines

**Headlines** controls the title independently. A custom list replaces the
built-in titles. **List only** uses the original rotating titles. Turning
headlines off keeps the store name and still allows message rotation.
The rotation uses the existing `headline_index` setting.

## 🛑 Auto safety — account safe rahe

Userbot khud apni hifazat karta hai, tumhe kuch karna nahi padta:

- **FloodWait** mein Status par Telegram request ka naam dikhega,
  agar Telethon ne diya ho. ResolveUsernameRequest ya GetChannelsRequest
  group ki details ke liye hoti hai. SendMessageRequest post bhejti hai.
  App se manual post chal sakta hai jab bot ki koi ek request ruki ho.
- Bot usi group ki details 10 minute tak reuse karta hai. Group badalne par
  fresh lookup hota hai. FloodWait mein koi extra buffer nahi lagta.
  **Status → Refresh** se baaki time dekho. Poster ON ho to wait ke baad
  automatic posting chalegi. Resume button ya /resume FloodWait nahi hatata.
  Purane saved wait ka end time deploy se nahi badlega.
- **60 sec tak** ka wait scheduler khud handle karta hai. Status mein time
  dikhta hai. Iske liye alag alert nahi aata. Lambe wait par alert aata hai.
- **SendMessageRequest par 60 sec se zyada ka FloodWait** aaye to wait ke baad
  pehli successful post par bot saved interval badhata hai. 30 sec ka interval
  5 min ho jaata hai. Phir aisa wait aaya to 5 → 10 → 20 → 30 min tak badh
  sakta hai. Pehle se 30 min se bada interval chhota nahi hoga. **Status**
  mein naya interval pehle se dikhta hai. Save hone ke baad **Interval**
  se badal sakte ho. Ye bot ki setting hai. Telegram ki limit alag ho sakti hai.
- **Post Now** ke baad usi group ki agli auto post ka gap dobara shuru hota
  hai. Restart par bhi last post ka time yaad rehta hai. Double tap se
  duplicate rokne ke liye Post Now mein 20 sec ka minimum gap hai.
  Timeout par bot usi cycle mein message dobara nahi bhejta.
- Agar purane alert mein sirf `FloodWait 19685s` jaise seconds hain aur request
  ka naam nahi hai, owner **Post Now** ya Saved Messages mein `/postnow` se
  ek baar abhi regular group mein post try kar sakta hai. Success par purana
  timer clear hoga. Poster ON hai to automatic posting bhi chalne lagegi.
  Naya FloodWait aaya to uska time aur request naam Status mein dikhega.
  Known waits, manual pauses aur Stars group ke liye ye option nahi hai.
- **Group slowmode** ho to slowmode ke seconds + 2 pause, phir resume.
- **Mute / ban / group private** ho jaye to posting **safety-pause** par
  chali jati hai aur har 30 sec try **nahi** hota (baar-baar try karne se
  account aur risk me padta). Tumhe turant alert milega; group check
  karke panel me **▶️ Resume posting** dabao, tabhi post shuru hoga.
  **Post Now bhi safety pause ko override nahi karta** — pehle Resume.
- **Baaki send errors** par backoff badhta jata hai (30 → 60 → 120 →
  240 → 300 sec). Lagataar **5 fail** par safety-pause + alert. Ek
  successful post par counter reset ho jata hai.
- Safety state Supabase me save rehta hai, **restart/redeploy par bhi
  pause yaad rehta hai** — bot uthte hi spam shuru nahi karega.
- **Preview / Send Test hamesha chalte hain** (group me kuch nahi jata),
  pause ho to woh saaf bata bhi dete hain. Panel ke Home aur Status me
  safety pause ka reason aur samay dikhta hai.

## Saved Messages backup commands

**Khud list forward karne ke liye** usi Telegram account ke Saved Messages
mein sirf `/list` type karke bhejo. Userbot usi message ko live prices,
selected products, headline, formatting aur footer wali list mein badal dega.
Premium account par configured custom emoji bhi dikhenge. List ko long press
karo, **Forward** dabao aur group select karke bhejo.

Ye command group mein khud kuch nahi bhejti. Poster OFF ya paused ho tab
bhi list bana sakte ho, agar Telegram Saved Messages edit karne deta hai.
Timer, headline rotation aur pichhla group post waise hi rahenge.

Panel primary hai, lekin userbot ke Saved Messages me ye bhi chalte hain:
`/on` `/off` `/postnow` `/preview` `/test` `/status` `/help`
`/resume` (manual safety pause hatao)
`/autoemojis` (premium slots packs se refresh)
`/setemoji <slot> <premium emoji>` `/setbrandemoji <key> <premium emoji>`
(dono sirf manual override ke liye hain, zaroori nahi)

## ⚠️ Safety — 30 second wala cycle

- Ek group me har ~30 sec repost **aggressive** hai: Telegram flood-wait/
  restriction de sakta hai, group admin hata bhi sakta hai — chahe
  promotion allowed ho. Pehle test group, phir asli group me observe karo.
- **Delete-previous ON** rakho (default) taaki group me posts ka dher na lage.
- Har cycle me +0–10 sec random jitter hai taaki timing robot-jaisi na lage.
- Flood-wait/slowmode/mute par **auto safety** posting pause kar deta hai
  aur panel par alert bhejta hai (upar wala section dekho). Pause ke
  dauraan baar-baar Resume/Post Now dabakar try mat karo — Telegram ka
  diya samay nikalne do, warna restriction lamba ho sakta hai.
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
fetch-fail = no stale post, delete-previous, **headline rotation
(no-repeat, custom pool, toggle off, premium flank offsets), auto safety
(FloodWait/slowmode pause + auto-resume, mute manual pause + Resume,
backoff + counter reset), schema idempotent columns**. Live
Telegram/Supabase test deploy ke baad panel se Preview + Post Now test
group me karna hai.
