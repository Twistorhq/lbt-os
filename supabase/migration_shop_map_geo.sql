-- Shop God's-eye map: stored coordinates for leads and customers.
-- File only; applying it is a founder step. Additive and idempotent.
-- Coordinates are nullable on purpose: a record with no stored point
-- is counted as unlocated on the map, never guessed. geo_source names
-- where a point came from (manual | intake | geocoder name) so the
-- map can say so. Jobs are located through their customer.
-- Depends on: schema.sql (leads, customers).
-- Prepared by Twistor Holdings LLC

ALTER TABLE leads ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS lon DOUBLE PRECISION;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS geo_source TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS lon DOUBLE PRECISION;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS geo_source TEXT;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'leads_lat_lon_range') THEN
        ALTER TABLE leads ADD CONSTRAINT leads_lat_lon_range CHECK (
            (lat IS NULL AND lon IS NULL)
            OR (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)
        );
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'customers_lat_lon_range') THEN
        ALTER TABLE customers ADD CONSTRAINT customers_lat_lon_range CHECK (
            (lat IS NULL AND lon IS NULL)
            OR (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)
        );
    END IF;
END $$;
