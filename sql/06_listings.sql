CREATE TABLE public.vehicles (
 vehicle_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 modification_id integer REFERENCES public.modifications,
 match_method text, confidence numeric CHECK(confidence BETWEEN 0 AND 1), verified_at timestamptz
);
CREATE TABLE public.sellers (
 seller_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 provider text NOT NULL, external_key text NOT NULL, kind text,
 UNIQUE(provider,external_key), UNIQUE(provider,seller_id)
);
CREATE TABLE public.listings (
 listing_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 provider text NOT NULL, external_id text NOT NULL, lifecycle integer NOT NULL DEFAULT 1 CHECK(lifecycle>0),
 vehicle_id bigint REFERENCES public.vehicles, seller_id bigint, url text NOT NULL,
 first_seen timestamptz NOT NULL, last_seen timestamptz NOT NULL CHECK(last_seen>=first_seen),
 FOREIGN KEY(provider,seller_id) REFERENCES public.sellers(provider,seller_id),
 UNIQUE(provider,external_id,lifecycle)
);
CREATE INDEX listings_vehicle ON public.listings(vehicle_id);
CREATE INDEX listings_seller ON public.listings(seller_id);
CREATE TABLE public.listing_snapshots (
 snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 listing_id bigint NOT NULL REFERENCES public.listings,
 observed_at timestamptz NOT NULL, received_at timestamptz NOT NULL DEFAULT now(), source_url text NOT NULL,
 mileage_km integer CHECK(mileage_km>=0), amount numeric(18,2) CHECK(amount>=0),
 currency text CHECK(currency ~ '^[A-Z]{3}$'), CHECK((amount IS NULL)=(currency IS NULL)),
 status text NOT NULL CHECK(status IN ('active','unknown','removed','sold')),
 sale_evidence text, CHECK(status<>'sold' OR nullif(btrim(sale_evidence),'') IS NOT NULL),
 UNIQUE(listing_id,observed_at), UNIQUE(listing_id,snapshot_id)
);
CREATE TABLE public.price_history (
 listing_id bigint NOT NULL, snapshot_id bigint PRIMARY KEY, effective_at timestamptz NOT NULL,
 event text NOT NULL CHECK(event IN ('initial','changed','undisclosed')),
 FOREIGN KEY(listing_id,snapshot_id) REFERENCES public.listing_snapshots(listing_id,snapshot_id)
);
CREATE INDEX price_chronology ON public.price_history(listing_id,effective_at DESC);
CREATE VIEW public.listing_prices AS SELECT p.*,s.amount,s.currency FROM public.price_history p
 JOIN public.listing_snapshots s USING(listing_id,snapshot_id);
