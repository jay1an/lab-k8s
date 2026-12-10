-- $1 is the test owner UUID. reservations.id is the reservation ID.
SELECT r.id AS reservation_id, r.grant_id, r.workspace_id, r.build_id,
       r.state, r.gpu_standard, r.gpu_premium, r.extra_gpu_cards,
       g.gpu_scope, g.valid_until, g.revoked_at
FROM reservations r
LEFT JOIN grants g ON g.id = r.grant_id
WHERE r.subject_id = $1
ORDER BY r.created_at DESC;

-- Current build's allocation (the build must be verified by Coder):
SELECT r.id AS reservation_id, r.grant_id,
       (r.gpu_standard + r.gpu_premium - r.extra_gpu_cards) AS base_gpu_cards,
       r.extra_gpu_cards, g.valid_until, r.state
FROM reservations r
LEFT JOIN grants g ON g.id = r.grant_id AND g.gpu_scope = 'tier_extra'
WHERE r.subject_id = $1 AND r.workspace_id = $2 AND r.build_id = $3
ORDER BY r.created_at DESC LIMIT 1;
