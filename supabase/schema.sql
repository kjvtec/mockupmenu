-- Schema for Menu Tree Management (prefixed with menu_ to avoid conflicts in shared Supabase projects)
-- Run this once in Supabase Dashboard -> SQL Editor

-- 1. Metadata table for optimistic concurrency control (singleton row id = 1)
CREATE TABLE IF NOT EXISTS public.menu_meta (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  version INTEGER NOT NULL DEFAULT 1,
  saved_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO public.menu_meta (id, version, saved_at)
VALUES (1, 1, now())
ON CONFLICT (id) DO NOTHING;

-- 2. Permission Group
CREATE TABLE IF NOT EXISTS public.menu_permissiongroup (
  seq BIGSERIAL PRIMARY KEY,
  permissiongroupid INTEGER UNIQUE,
  permissioncategoryid INTEGER,
  permissiongrouptype INTEGER,
  permissiongrouporder INTEGER,
  permissiongroupicon TEXT,
  permissiongroupparam TEXT,
  permissiongrouptranslate TEXT,
  permissiongroupcontroller TEXT,
  deleted INTEGER,
  hideselectmenu INTEGER
);

-- 3. Permission Group Name (no unique key on permissiongroupnameid, matching source data)
CREATE TABLE IF NOT EXISTS public.menu_permissiongroupname (
  seq BIGSERIAL PRIMARY KEY,
  permissiongroupnameid INTEGER,
  permissiongroupid INTEGER,
  permissiongroupname TEXT,
  langid INTEGER
);

CREATE INDEX IF NOT EXISTS idx_menu_permissiongroupname_groupid
  ON public.menu_permissiongroupname (permissiongroupid);

-- 4. Permission Item
CREATE TABLE IF NOT EXISTS public.menu_permissionitem (
  seq BIGSERIAL PRIMARY KEY,
  permissionitemid INTEGER UNIQUE,
  permissiongroupid INTEGER,
  permissionitemparam TEXT,
  permissionitemtranslate TEXT,
  permissionitemcontroller TEXT,
  permissionitemurl TEXT,
  permissionitemorder INTEGER,
  permissionitemidparent INTEGER,
  permissionitemassign INTEGER,
  permissionshoptype TEXT,
  permissionfeature INTEGER,
  remark TEXT,
  systemedition INTEGER,
  programtypeid INTEGER,
  deleted INTEGER,
  permissionitemicon TEXT
);

CREATE INDEX IF NOT EXISTS idx_menu_permissionitem_groupid
  ON public.menu_permissionitem (permissiongroupid);

-- 5. Permission Item Name (no unique key on permissionitemnameid, matching source data)
CREATE TABLE IF NOT EXISTS public.menu_permissionitemname (
  seq BIGSERIAL PRIMARY KEY,
  permissionitemnameid INTEGER,
  permissionitemid INTEGER,
  permissionitemname TEXT,
  langid INTEGER
);

CREATE INDEX IF NOT EXISTS idx_menu_permissionitemname_itemid
  ON public.menu_permissionitemname (permissionitemid);

-- 6. Blue Card Settings (singleton row id = 1)
CREATE TABLE IF NOT EXISTS public.menu_bluecard_setting (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  enabled INTEGER NOT NULL DEFAULT 1,
  url TEXT NOT NULL DEFAULT 'https://lmsapi.private.orcloudapp.pttor.com',
  timeout_default INTEGER NOT NULL DEFAULT 15,
  timeout_insert_transpos INTEGER NOT NULL DEFAULT 15,
  timeout_3 INTEGER NOT NULL DEFAULT 15,
  timeout_4 INTEGER NOT NULL DEFAULT 15,
  earn_retry INTEGER NOT NULL DEFAULT 2,
  settlement_retry INTEGER NOT NULL DEFAULT 2,
  settlement_lookback_days INTEGER NOT NULL DEFAULT 60,
  store_forward_interval INTEGER NOT NULL DEFAULT 1200,
  version INTEGER NOT NULL DEFAULT 1,
  saved_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO public.menu_bluecard_setting (id)
VALUES (1)
ON CONFLICT (id) DO NOTHING;

-- 7. Enable Row Level Security on all tables (accessed exclusively via server-side secret key)
ALTER TABLE public.menu_meta ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.menu_permissiongroup ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.menu_permissiongroupname ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.menu_permissionitem ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.menu_permissionitemname ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.menu_bluecard_setting ENABLE ROW LEVEL SECURITY;

-- 8. RPC: Load all 4 menu tables + version in one consistent snapshot
CREATE OR REPLACE FUNCTION public.menu_load_data()
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  v_version INTEGER;
  v_pg JSONB;
  v_pgn JSONB;
  v_pi JSONB;
  v_pin JSONB;
BEGIN
  SELECT version INTO v_version FROM public.menu_meta WHERE id = 1;
  IF v_version IS NULL THEN
    INSERT INTO public.menu_meta (id, version, saved_at) VALUES (1, 1, now())
    ON CONFLICT (id) DO NOTHING;
    SELECT version INTO v_version FROM public.menu_meta WHERE id = 1;
  END IF;

  SELECT COALESCE(jsonb_agg(to_jsonb(t) - 'seq' ORDER BY t.seq), '[]'::jsonb)
    INTO v_pg FROM public.menu_permissiongroup t;

  SELECT COALESCE(jsonb_agg(to_jsonb(t) - 'seq' ORDER BY t.seq), '[]'::jsonb)
    INTO v_pgn FROM public.menu_permissiongroupname t;

  SELECT COALESCE(jsonb_agg(to_jsonb(t) - 'seq' ORDER BY t.seq), '[]'::jsonb)
    INTO v_pi FROM public.menu_permissionitem t;

  SELECT COALESCE(jsonb_agg(to_jsonb(t) - 'seq' ORDER BY t.seq), '[]'::jsonb)
    INTO v_pin FROM public.menu_permissionitemname t;

  RETURN jsonb_build_object(
    'version', v_version,
    'tables', jsonb_build_object(
      'permissiongroup', v_pg,
      'permissiongroupname', v_pgn,
      'permissionitem', v_pi,
      'permissionitemname', v_pin
    )
  );
END;
$$;

-- 9. RPC: Atomically replace all 4 menu tables with optimistic concurrency control
CREATE OR REPLACE FUNCTION public.menu_save_data(
  p_version INTEGER,
  p_tables JSONB,
  p_force_version INTEGER DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  v_current INTEGER;
  v_next INTEGER;
BEGIN
  SELECT version INTO v_current FROM public.menu_meta WHERE id = 1 FOR UPDATE;
  IF v_current IS NULL THEN
    INSERT INTO public.menu_meta (id, version, saved_at) VALUES (1, 1, now())
    ON CONFLICT (id) DO NOTHING;
    SELECT version INTO v_current FROM public.menu_meta WHERE id = 1 FOR UPDATE;
  END IF;

  IF p_force_version IS NULL AND p_version IS DISTINCT FROM v_current THEN
    RETURN jsonb_build_object('saved', false, 'version', v_current);
  END IF;

  DELETE FROM public.menu_permissiongroup WHERE true;
  INSERT INTO public.menu_permissiongroup (
    permissiongroupid, permissioncategoryid, permissiongrouptype,
    permissiongrouporder, permissiongroupicon, permissiongroupparam,
    permissiongrouptranslate, permissiongroupcontroller, deleted, hideselectmenu
  )
  SELECT
    permissiongroupid, permissioncategoryid, permissiongrouptype,
    permissiongrouporder, permissiongroupicon, permissiongroupparam,
    permissiongrouptranslate, permissiongroupcontroller, deleted, hideselectmenu
  FROM jsonb_to_recordset(COALESCE(p_tables->'permissiongroup', '[]'::jsonb)) AS r(
    permissiongroupid INTEGER,
    permissioncategoryid INTEGER,
    permissiongrouptype INTEGER,
    permissiongrouporder INTEGER,
    permissiongroupicon TEXT,
    permissiongroupparam TEXT,
    permissiongrouptranslate TEXT,
    permissiongroupcontroller TEXT,
    deleted INTEGER,
    hideselectmenu INTEGER
  );

  DELETE FROM public.menu_permissiongroupname WHERE true;
  INSERT INTO public.menu_permissiongroupname (
    permissiongroupnameid, permissiongroupid, permissiongroupname, langid
  )
  SELECT
    permissiongroupnameid, permissiongroupid, permissiongroupname, langid
  FROM jsonb_to_recordset(COALESCE(p_tables->'permissiongroupname', '[]'::jsonb)) AS r(
    permissiongroupnameid INTEGER,
    permissiongroupid INTEGER,
    permissiongroupname TEXT,
    langid INTEGER
  );

  DELETE FROM public.menu_permissionitem WHERE true;
  INSERT INTO public.menu_permissionitem (
    permissionitemid, permissiongroupid, permissionitemparam,
    permissionitemtranslate, permissionitemcontroller, permissionitemurl,
    permissionitemorder, permissionitemidparent, permissionitemassign,
    permissionshoptype, permissionfeature, remark, systemedition,
    programtypeid, deleted, permissionitemicon
  )
  SELECT
    permissionitemid, permissiongroupid, permissionitemparam,
    permissionitemtranslate, permissionitemcontroller, permissionitemurl,
    permissionitemorder, permissionitemidparent, permissionitemassign,
    permissionshoptype, permissionfeature, remark, systemedition,
    programtypeid, deleted, permissionitemicon
  FROM jsonb_to_recordset(COALESCE(p_tables->'permissionitem', '[]'::jsonb)) AS r(
    permissionitemid INTEGER,
    permissiongroupid INTEGER,
    permissionitemparam TEXT,
    permissionitemtranslate TEXT,
    permissionitemcontroller TEXT,
    permissionitemurl TEXT,
    permissionitemorder INTEGER,
    permissionitemidparent INTEGER,
    permissionitemassign INTEGER,
    permissionshoptype TEXT,
    permissionfeature INTEGER,
    remark TEXT,
    systemedition INTEGER,
    programtypeid INTEGER,
    deleted INTEGER,
    permissionitemicon TEXT
  );

  DELETE FROM public.menu_permissionitemname WHERE true;
  INSERT INTO public.menu_permissionitemname (
    permissionitemnameid, permissionitemid, permissionitemname, langid
  )
  SELECT
    permissionitemnameid, permissionitemid, permissionitemname, langid
  FROM jsonb_to_recordset(COALESCE(p_tables->'permissionitemname', '[]'::jsonb)) AS r(
    permissionitemnameid INTEGER,
    permissionitemid INTEGER,
    permissionitemname TEXT,
    langid INTEGER
  );

  v_next := COALESCE(p_force_version, v_current + 1);
  UPDATE public.menu_meta SET version = v_next, saved_at = now() WHERE id = 1;

  RETURN jsonb_build_object('saved', true, 'version', v_next);
END;
$$;

-- 10. RPC: Load Blue Card settings
CREATE OR REPLACE FUNCTION public.menu_load_bluecard()
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  r public.menu_bluecard_setting%ROWTYPE;
BEGIN
  SELECT * INTO r FROM public.menu_bluecard_setting WHERE id = 1;
  IF NOT FOUND THEN
    INSERT INTO public.menu_bluecard_setting (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
    SELECT * INTO r FROM public.menu_bluecard_setting WHERE id = 1;
  END IF;

  RETURN jsonb_build_object(
    'version', r.version,
    'saved_at', to_char(r.saved_at AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI:SS'),
    'settings', jsonb_build_object(
      'enabled', r.enabled,
      'url', r.url,
      'timeout_default', r.timeout_default,
      'timeout_insert_transpos', r.timeout_insert_transpos,
      'timeout_3', r.timeout_3,
      'timeout_4', r.timeout_4,
      'earn_retry', r.earn_retry,
      'settlement_retry', r.settlement_retry,
      'settlement_lookback_days', r.settlement_lookback_days,
      'store_forward_interval', r.store_forward_interval
    )
  );
END;
$$;

-- 11. RPC: Save Blue Card settings with optimistic concurrency control
CREATE OR REPLACE FUNCTION public.menu_save_bluecard(
  p_version INTEGER,
  p_settings JSONB,
  p_force_version INTEGER DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  v_current INTEGER;
  v_next INTEGER;
  v_saved_at TIMESTAMPTZ;
BEGIN
  SELECT version INTO v_current FROM public.menu_bluecard_setting WHERE id = 1 FOR UPDATE;
  IF v_current IS NULL THEN
    INSERT INTO public.menu_bluecard_setting (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
    SELECT version INTO v_current FROM public.menu_bluecard_setting WHERE id = 1 FOR UPDATE;
  END IF;

  IF p_force_version IS NULL AND p_version IS DISTINCT FROM v_current THEN
    RETURN jsonb_build_object('saved', false, 'version', v_current);
  END IF;

  v_next := COALESCE(p_force_version, v_current + 1);
  UPDATE public.menu_bluecard_setting
  SET
    enabled = (p_settings->>'enabled')::INTEGER,
    url = (p_settings->>'url')::TEXT,
    timeout_default = (p_settings->>'timeout_default')::INTEGER,
    timeout_insert_transpos = (p_settings->>'timeout_insert_transpos')::INTEGER,
    timeout_3 = (p_settings->>'timeout_3')::INTEGER,
    timeout_4 = (p_settings->>'timeout_4')::INTEGER,
    earn_retry = (p_settings->>'earn_retry')::INTEGER,
    settlement_retry = (p_settings->>'settlement_retry')::INTEGER,
    settlement_lookback_days = (p_settings->>'settlement_lookback_days')::INTEGER,
    store_forward_interval = (p_settings->>'store_forward_interval')::INTEGER,
    version = v_next,
    saved_at = now()
  WHERE id = 1
  RETURNING saved_at INTO v_saved_at;

  RETURN jsonb_build_object(
    'saved', true,
    'version', v_next,
    'saved_at', to_char(v_saved_at AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI:SS')
  );
END;
$$;

-- Restrict RPC execution strictly to service_role (used by Vercel server-side API routes)
REVOKE ALL ON FUNCTION public.menu_load_data() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.menu_load_data() TO service_role;

REVOKE ALL ON FUNCTION public.menu_save_data(INTEGER, JSONB, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.menu_save_data(INTEGER, JSONB, INTEGER) TO service_role;

REVOKE ALL ON FUNCTION public.menu_load_bluecard() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.menu_load_bluecard() TO service_role;

REVOKE ALL ON FUNCTION public.menu_save_bluecard(INTEGER, JSONB, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.menu_save_bluecard(INTEGER, JSONB, INTEGER) TO service_role;
