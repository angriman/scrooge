-- Distinguish full static position cost basis overrides ('position') from
-- pre-history opening share cost basis anchors ('opening') that prepend a
-- FIFO opening lot and accumulate subsequent imported trades automatically.
ALTER TABLE position_costs
    ADD COLUMN scope TEXT NOT NULL DEFAULT 'position'
        CHECK (scope IN ('position', 'opening'));
