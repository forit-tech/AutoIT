-- В pgAdmin сначала создайте роль autoit_import с правом входа.
-- Выполните этот файл в Query Tool базы autoit_dev от владельца таблиц.
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'autoit_dev' THEN
        RAISE EXCEPTION 'Откройте autoit_dev';
    END IF;
END $$;
GRANT CONNECT ON DATABASE autoit_dev TO autoit_import;
GRANT USAGE ON SCHEMA public TO autoit_import;
GRANT SELECT, INSERT ON public.brands, public.models, public.generations,
    public.modifications, public.modification_sources TO autoit_import;
COMMIT;
