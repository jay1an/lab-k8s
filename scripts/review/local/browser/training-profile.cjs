// Synthetic hardware shared by the offline browser scenarios.
const gpu = 'tesla-t4-16gb'
const t4 = {
  gpu_type_id: gpu, gpu_tier: 'standard', environment: 'pytorch-2.7.1-cu128', product: 'Tesla T4',
  nominal_memory_gib: 16, visible_memory_mib: 15360, max_cards: 2, total: 4, available: 3, max_free_on_node: 2,
  python: '3.13.18', pytorch: '2.7.1+cu128', cuda: '12.8', cudnn: '9.7.1',
  compute_capability: '7.5', image_digest: 'sha256:' + 'a'.repeat(64),
}

module.exports = { gpu, t4 }
