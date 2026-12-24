-- Keep existing jobs readable, including single-card contracts with no placement.
-- Selection, budget and the exact type hold commit together at train dispatch.
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS placement jsonb;
ALTER TABLE training_jobs DROP CONSTRAINT IF EXISTS training_jobs_extra_gpu_cards_check;
ALTER TABLE training_jobs ADD CONSTRAINT training_jobs_extra_gpu_cards_check CHECK (
    COALESCE((spec->>'gpu_count')::integer,1) BETWEEN 1 AND 8 AND
    extra_gpu_cards BETWEEN 0 AND COALESCE((spec->>'gpu_count')::integer,1) AND
    (phase <> 'train' OR NOT (spec ? 'gpu_count') OR
     (placement IS NOT NULL AND placement ?& ARRAY['gpu_type_id','gpu_tier','node'] AND
      placement->>'gpu_tier' IN ('standard','premium')))
);

-- Each row stores the compatible per-node observations from its own revision.
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS training_nodes jsonb;

CREATE OR REPLACE VIEW live_card_holds AS
SELECT subject_id,grant_id,pool_id,gpu_type_id,gpu_standard,gpu_premium,extra_gpu_cards
FROM reservations WHERE state IN ('RESERVED','COMMITTED')
UNION ALL
SELECT owner_id,grant_id,
       CASE WHEN premium THEN 'gpu-premium' ELSE 'gpu-standard' END,
       COALESCE(placement->>'gpu_type_id','tesla-t4-16gb'),
       CASE WHEN premium THEN 0 ELSE cards END,
       CASE WHEN premium THEN cards ELSE 0 END,
       extra_gpu_cards
FROM (
    SELECT owner_id,grant_id,placement,extra_gpu_cards,
           placement->>'gpu_tier' = 'premium' AS premium,
           COALESCE((spec->>'gpu_count')::integer,1) AS cards
    FROM training_jobs WHERE phase='train'
) held;
