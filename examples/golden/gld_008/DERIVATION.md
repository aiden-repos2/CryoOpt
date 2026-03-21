# GLD-008 independent control derivation

The valid control contains exactly one local fixed-power contribution:

`Q_payload = 3 W`.

Because it enters the refrigerated stage and no contribution leaves that stage,
the complete total-heat-lift ledger is:

- known and gross heat input: `3 W`
- known and gross heat output: `0 W`
- signed balance and cooling required: `3 - 0 = 3 W`
- heating required: `0 W`
- load counted against capacity and capacity required: `3 W`

With constant capacity `C = 10 W`:

- margin: `C - Q = 10 - 3 = 7 W`
- utilization: `Q / C = 3 / 10 = 0.3`
- reserve fraction: `(C - Q) / C = 7 / 10 = 0.7`

The `0.7` reserve exceeds the configured threshold `0.2`, so the stage is
feasible, meets reserve, and is the only eligible bottleneck at rank 1. There is
no passive edge, making the passive boundary residual and conservation tolerance
exactly zero.

The invalid variant repeats the same 3 W physical entry with the same explicit
owner ID. It has no analytical ledger because the ownership collision is a
project-schema failure and analysis must not begin.
