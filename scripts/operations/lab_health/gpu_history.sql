-- Only aggregate counts and timestamps leave Policy. The two hour buckets
-- allow a healthy clock rollover without treating a new empty hour as a gap.
WITH progress AS (
    SELECT checkpoint FROM gpu_history_cursor WHERE singleton
), devices AS (
    SELECT count(*) AS fresh
    FROM progress
    CROSS JOIN LATERAL jsonb_each(nullif(checkpoint->'Nodes', 'null')) n
    CROSS JOIN LATERAL jsonb_array_elements(nullif(n.value->'Cards', 'null')) c
    WHERE (n.value->>'At')::timestamptz > now() - interval '45 seconds'
      AND (n.value->>'At')::timestamptz <= now()
      AND jsonb_typeof(c.value->'Util') = 'number'
), recent AS (
    SELECT coalesce(sum(capacity_ms), 0) AS capacity,
           coalesce(sum(measured_ms), 0) AS measured,
           coalesce(sum(known_ms), 0) AS known
    FROM gpu_history_hours
    WHERE hour_at BETWEEN date_trunc('hour', now()) - interval '1 hour' AND date_trunc('hour', now())
)
SELECT json_build_object(
    'since', checkpoint->>'Since', 'received', checkpoint->>'Received',
    'last', checkpoint->>'LastMeasured', 'fresh', fresh,
    'capacity', capacity, 'measured', measured, 'known', known
)
FROM progress, devices, recent;
