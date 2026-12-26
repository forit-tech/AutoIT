BEGIN;
CREATE TABLE public.autodata_observations (
    provider text NOT NULL,
    fingerprint text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    url text NOT NULL,
    observed_on date NOT NULL,
    raw jsonb NOT NULL,
    normalized jsonb NOT NULL,
    modification_id integer REFERENCES public.modifications,
    conflicts jsonb NOT NULL,
    PRIMARY KEY (provider, fingerprint),
    CHECK ((modification_id IS NULL) = (conflicts <> '{}'::jsonb))
);
CREATE INDEX autodata_version_idx ON public.autodata_observations(modification_id);
GRANT SELECT, INSERT ON public.autodata_observations TO autoit_import;
COMMIT;
