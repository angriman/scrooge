-- Scrooge database, migration 0017: dedicated built-in 'RSU / Stock vesting' income category.
--
-- Employer share vests from Morgan Stanley and Schwab were previously booked under `salary`.
-- Seed `stock_vesting` into already-populated databases (leaving an unseeded empty database
-- empty so `store.seed_categories` inserts the full taxonomy in order) and move existing
-- committed and staged non-manual share-vest income rows from `salary` to `stock_vesting`.

-- Make room right after `salary` when `categories` is already populated and lacks `stock_vesting`.
UPDATE categories
SET sort_order = sort_order + 1
WHERE EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'salary'
  )
  AND NOT EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'stock_vesting'
  )
  AND sort_order > (
      SELECT sort_order FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'salary'
  );

INSERT OR IGNORE INTO categories (key, name, parent_id, side, sort_order)
SELECT 'stock_vesting', 'RSU / Stock vesting', NULL, 'income', sort_order + 1
FROM categories
WHERE side = 'income'
  AND parent_id IS NULL
  AND key = 'salary'
  AND NOT EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'stock_vesting'
  );

-- Fallback for a populated database without a `salary` row: still seed `stock_vesting` at the end.
INSERT OR IGNORE INTO categories (key, name, parent_id, side, sort_order)
SELECT 'stock_vesting', 'RSU / Stock vesting', NULL, 'income',
       (SELECT coalesce(max(sort_order), 0) + 1 FROM categories)
WHERE EXISTS (SELECT 1 FROM categories)
  AND NOT EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'stock_vesting'
  );

-- Migrate existing committed and staged share-vest income rows that were rule-classified as
-- `salary` and have no manual category override.
UPDATE transactions
SET category_id = (
    SELECT id FROM categories
    WHERE side = 'income' AND parent_id IS NULL AND key = 'stock_vesting'
)
WHERE kind = 'income'
  AND description LIKE '%: salary in shares'
  AND category_source = 'rule'
  AND category_id = (
      SELECT id FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'salary'
  )
  AND EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'income' AND parent_id IS NULL AND key = 'stock_vesting'
  )
  AND NOT EXISTS (
      SELECT 1 FROM overrides o
      WHERE o.transaction_id = transactions.id AND o.category_id IS NOT NULL
  );
