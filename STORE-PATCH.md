# Store bot patch (optional) — animated brand logos userbot tak automatic

Ye patch **optional** hai. Iske bina bhi userbot har product line par
automatic logo icon lagata hai (brand keyword icon / category icon).
Patch lagane ke baad store ke asli animated brand logos
(`theme.brand_id(p)` wale custom emojis) catalog JSON me aayenge aur
userbot unhe bina kuch set kiye har list post me automatic lagayega.

## Kya badalna hai

File: store bot ki `website.py`, function `_pub(p)` (catalog JSON
`/w/api/products` banata hai). `theme` wahan pehle se `import theme as T`
hai, isliye sirf return dict me ek field add karni hai:

```diff
 def _pub(p: dict) -> dict:
     unit = ctx.markup(p["price"], p["key"])
     raw = p.get("raw") or {}
     desc = next((str(raw[k]).strip()[:2000] for k in ("description", "short_description", "desc") if isinstance(raw.get(k), str) and raw[k].strip()), "")
     return {"key": p["key"], "id": T.pkh(p["key"]), "name": T.nice(p["name"]), "category": T.category_of(p), "desc": desc,
-            "usd": _num(unit), "inr": _num(_inr(unit)), "stock": max(int(p["stock"]), 0), "max": int(ctx.qty_limit(p))}
+            "usd": _num(unit), "inr": _num(_inr(unit)), "stock": max(int(p["stock"]), 0), "max": int(ctx.qty_limit(p)),
+            "brand_emoji_id": T.brand_id(p)}
```

`T.brand_id(p)` pehle se ye sab check karta hai: supplier ka
`custom_emoji_id` / `emoji_id` / `icon_emoji_id` field, phir admin ke
`/brand` keyword map (`BRANDS`), typo correction ke saath. Logo na mile
to `None` aata hai — userbot us product par automatic brand/category
icon laga dega, kuch tootega nahi.

## Deploy ke baad

1. Store bot redeploy karo (Render).
2. Userbot ko kuch nahi karna — agle cycle se catalog me
   `brand_emoji_id` aayega aur list me animated logo automatic lagega.
3. Panel → Status me logo sources me `store logo N` dikhega.
4. Animated logo dikhne ke liye posting wale user account par Telegram
   Premium hona chahiye; warna wahi line par saaf unicode brand icon
   dikhega.

Note: website frontend is naye field ko ignore karegi, isliye site par
koi asar nahi padta. Userbot manual brand emoji override hamesha isse
upar rakhta hai.
