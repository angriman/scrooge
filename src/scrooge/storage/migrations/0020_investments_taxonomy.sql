-- Scrooge database, migration 0020: separate Securities leaf from Investments group
-- and move Withholding tax from Banking to Investments.
--
-- 1. Rename the built-in security buy/sell leaf from key `investments` to `securities`
--    (label `Securities`) on both `expenses` (child of group `investments`) and `income`
--    (top-level) sides, while keeping the top-level expense group key `investments`
--    (`Investments`). Transactions and overrides reference categories by integer id, so all
--    history and manual overrides follow automatically.
-- 2. Move `withholding_tax` under the `investments` expense group so dividend/investment tax
--    lives with investments rather than bank fees.
-- 3. Keep `banking` group's stored English label aligned with `categories.LABELS_EN`.

UPDATE categories
SET key = 'securities',
    name = 'Securities'
WHERE key = 'investments'
  AND (
      (side = 'expenses' AND parent_id IS NOT NULL)
      OR (side = 'income' AND parent_id IS NULL)
  )
  AND NOT EXISTS (
      SELECT 1 FROM categories c2
      WHERE c2.key = 'securities'
        AND c2.side = categories.side
        AND coalesce(c2.parent_id, 0) = coalesce(categories.parent_id, 0)
  );

UPDATE categories
SET parent_id = (
        SELECT id FROM categories
        WHERE side = 'expenses' AND parent_id IS NULL AND key = 'investments'
    ),
    sort_order = (
        SELECT coalesce(max(c2.sort_order), 0) + 1
        FROM categories c2
        WHERE c2.parent_id = (
            SELECT id FROM categories
            WHERE side = 'expenses' AND parent_id IS NULL AND key = 'investments'
        )
    )
WHERE side = 'expenses'
  AND parent_id IS NOT NULL
  AND key = 'withholding_tax'
  AND EXISTS (
      SELECT 1 FROM categories
      WHERE side = 'expenses' AND parent_id IS NULL AND key = 'investments'
  )
  AND NOT EXISTS (
      SELECT 1 FROM categories c2
      WHERE c2.side = 'expenses'
        AND c2.parent_id = (
            SELECT id FROM categories
            WHERE side = 'expenses' AND parent_id IS NULL AND key = 'investments'
        )
        AND c2.key = 'withholding_tax'
  );

UPDATE categories
SET name = 'Banking'
WHERE side = 'expenses'
  AND parent_id IS NULL
  AND key = 'banking';
