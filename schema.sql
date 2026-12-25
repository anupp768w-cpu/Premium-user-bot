-- Fresh userbot settings. Supabase > SQL Editor me ek baar run karo
-- (idempotent hai, dobara run karne se kuch nahi bigdega).
-- Purani bot_settings table se alag nayi table hai - purana format gaya.
create table if not exists userbot_settings (
  id int primary key,
  enabled boolean not null default false,
  group_target text not null default '',
  interval_seconds int not null default 30,
  jitter_seconds int not null default 10,
  -- [{"key": "chatgpt_plus", "always": false}, ...] order = list order
  -- All selected products appear by default. In Per item mode only,
  -- always=true includes a sold-out product and always=false hides it.
  selected jsonb not null default '[]'::jsonb,
  -- {"header": {"id": "123", "fallback": "🔥"}, ...} manual override
  emoji_slots jsonb not null default '{}'::jsonb,
  -- packs se automatic fetched premium slots (cache), manual jeet-ta hai
  auto_emoji_slots jsonb not null default '{}'::jsonb,
  -- {"chatgpt_plus": {"id": "456", "fallback": "🤖"}, ...} manual override
  brand_emojis jsonb not null default '{}'::jsonb,
  -- product logo/icon automatic (store logo / brand icon / category icon)
  auto_logos boolean not null default true,
  -- footer_mode: bot | own | bio | custom | none (URL kabhi nahi)
  footer_mode text not null default 'bot',
  bot_username text not null default 'TheCupponsStoreBot',
  own_username text not null default '',
  footer_text text not null default '',
  delete_previous boolean not null default true,
  edit_instead boolean not null default false,
  last_posted jsonb not null default '{}'::jsonb,
  -- rotating sale headlines: custom pool (khaali = default), on/off, index
  headlines jsonb not null default '[]'::jsonb,
  headlines_enabled boolean not null default true,
  headline_index int not null default 0,
  -- auto-safety pause state: {"paused_until": epoch, "reason": "...",
  -- "consecutive_errors": n, "manual": bool}
  safety jsonb not null default '{}'::jsonb
);

insert into userbot_settings (id) values (1) on conflict (id) do nothing;

-- Pehle se deploy hai to naye columns idempotent tareeke se add karo
-- (schema.sql dobara run karne se sirf naye columns judenge, data safe hai)
alter table userbot_settings
  add column if not exists auto_emoji_slots jsonb not null default '{}'::jsonb,
  add column if not exists auto_logos boolean not null default true,
  add column if not exists headlines jsonb not null default '[]'::jsonb,
  add column if not exists headlines_enabled boolean not null default true,
  add column if not exists headline_index int not null default 0,
  add column if not exists safety jsonb not null default '{}'::jsonb;

-- Sirf service_role key se access (RLS on, koi public policy nahi)
alter table userbot_settings enable row level security;
grant usage on schema public to service_role;
grant select, insert, update, delete on public.userbot_settings to service_role;
notify pgrst, 'reload schema';
