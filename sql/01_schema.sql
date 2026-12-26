-- AutoIT. Первичное создание каталога в пустой схеме PostgreSQL.
BEGIN;

CREATE TABLE brands (
    brand_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (trim(name) <> ''),
    origin_country text
);

CREATE TABLE models (
    model_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    brand_id integer NOT NULL REFERENCES brands (brand_id),
    name text NOT NULL CHECK (trim(name) <> ''),
    UNIQUE (brand_id, name)
);

-- Годы выпуска поколения. Неизвестные значения оставляем NULL.
CREATE TABLE generations (
    generation_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_id integer NOT NULL REFERENCES models (model_id),
    generation_code text,
    start_year smallint CHECK (start_year BETWEEN 1800 AND 9999),
    end_year smallint CHECK (end_year BETWEEN 1800 AND 9999),
    CHECK (end_year >= start_year)
);

-- Модельные годы конкретной версии могут зависеть от рынка.
CREATE TABLE modifications (
    modification_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    generation_id integer NOT NULL REFERENCES generations (generation_id),
    version_name text,
    market_region text,
    engine text,
    fuel_type text,
    displacement_cc integer CHECK (displacement_cc > 0), -- см³, NULL для электромобиля
    power_hp integer CHECK (power_hp > 0),              -- метрические л.с.
    transmission text,
    drivetrain text,
    steering_side text CHECK (steering_side IN ('left', 'right', 'center')),
    body_type text,
    model_year_from smallint CHECK (model_year_from BETWEEN 1800 AND 9999),
    model_year_to smallint CHECK (model_year_to BETWEEN 1800 AND 9999),
    trim_level text,
    CHECK (model_year_to >= model_year_from)
);

-- Дата просмотра источника может отличаться от даты публикации.
CREATE TABLE modification_sources (
    source_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    modification_id integer NOT NULL REFERENCES modifications (modification_id),
    url text NOT NULL CHECK (url ~* '^https?://[^[:space:]]+$'),
    observed_on date NOT NULL,
    note text
);

-- Индекс UNIQUE (brand_id, name) уже покрывает поиск по brand_id.
CREATE INDEX generations_model_idx ON generations (model_id);
CREATE INDEX modifications_generation_market_idx ON modifications (generation_id, market_region);
CREATE INDEX modification_sources_modification_idx ON modification_sources (modification_id);
CREATE INDEX modifications_power_idx ON modifications (power_hp);
CREATE INDEX modifications_displacement_idx ON modifications (displacement_cc);

COMMIT;
