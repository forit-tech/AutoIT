CREATE TABLE public.collection_runs (
 run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 provider text NOT NULL, revision text NOT NULL, started_at timestamptz NOT NULL DEFAULT now(),
 finished_at timestamptz, status text NOT NULL CHECK(status IN ('running','failed','done','interrupted')),
 cursor_pos integer NOT NULL DEFAULT 0, counts jsonb NOT NULL DEFAULT '{}', error text
);
CREATE INDEX collection_resume ON public.collection_runs(provider,revision,run_id DESC);
CREATE TABLE public.collection_review (
 provider text NOT NULL, revision text NOT NULL, row_no integer NOT NULL,
 reason text NOT NULL, raw jsonb NOT NULL, PRIMARY KEY(provider,revision,row_no)
);
CREATE VIEW public.fuel_observations AS
 SELECT modification_id,provider,fingerprint,url,observed_on,
 (raw->'record'->>'City (L/100 km)')::numeric AS city_l_100km,
 (raw->'record'->>'Highway (L/100 km)')::numeric AS highway_l_100km,
 (raw->'record'->>'Combined (L/100 km)')::numeric AS combined_l_100km,
 (raw->'record'->>'CO2 emissions (g/km)')::numeric AS co2_g_km
 FROM public.autodata_observations WHERE provider='nrcan' AND modification_id IS NOT NULL;
CREATE INDEX market_year ON public.modifications(market_region,model_year_from);
CREATE INDEX observation_unresolved ON public.autodata_observations(received_at DESC) WHERE modification_id IS NULL;
GRANT SELECT,INSERT,UPDATE ON public.collection_runs TO autoit_import;
GRANT SELECT,INSERT ON public.collection_review TO autoit_import;
GRANT SELECT ON public.fuel_observations TO autoit_import;
CREATE TABLE public.model_references (
 provider text NOT NULL, entity_id text NOT NULL, revision text NOT NULL,
 received_at timestamptz NOT NULL DEFAULT now(), url text NOT NULL, raw jsonb NOT NULL,
 PRIMARY KEY(provider,entity_id,revision)
);
GRANT SELECT,INSERT ON public.model_references TO autoit_import;
