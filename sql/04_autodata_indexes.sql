CREATE INDEX IF NOT EXISTS autodata_version_name ON public.modifications(lower(version_name), model_year_from);
CREATE INDEX IF NOT EXISTS autodata_generation_key ON public.generations(model_id, generation_code, start_year);
CREATE INDEX IF NOT EXISTS autodata_provider_time ON public.autodata_observations(provider, received_at);
