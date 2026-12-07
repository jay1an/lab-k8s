#!/bin/sh
# Contract fixture for the GPU external-data channel; models the helper output
# shape, not W2's real lab-policy-helper.
cat >/dev/null
printf '%s\n' '{"allow":"true","namespace":"coder-u-11111111-1111-4111-8111-111111111111","home_claim":"home-11111111111141118111111111111111","home_volume":"lab-home-11111111111141118111111111111111","uid":"10001","gid":"10002","build_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","reservation_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","spec_revision":"1","gpu_type_id":"tesla-t4-16gb","gpu_count":"4","gpu_node_selector_json":"{\"lab.example/gpu-model\": \"Tesla-T4\"}","gpu_visible_memory_bytes":"64424509440","gpu_nominal_memory_bytes":"68719476736","gpu_whole_card":"true","gpu_mixed_card_node":"false"}'
