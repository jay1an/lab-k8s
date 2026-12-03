# R35H counted-node Pod credit (W2)

Product `dd61e65`, additive to R35G.

A current `gpu_pods` entry is credited against the node allocation only when its node is one
of the nodes already counted in this refresh's verified inventory for that exact GPU type
(role compute, ready, uncordoned, eligible, complete devices, matching selector). A Pod on a
retired/uncordoned/ineligible/outside-selector node never reduces the external allocation of
the counted pool, even if its reservation/build labels are exact. This prevents crediting a
managed Pod that is not inside the 4-card inventory being reported.

`external = max(counted_node_allocated - matched_pods_on_counted_nodes, 0)`; active
reservations still subtract once. Public `/resources/snapshot` still strips `gpu_pods`.
