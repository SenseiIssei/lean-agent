# Benchmarks

Does an agent build leaner programs with the skill than without it? Two sets of runs try to answer that.

`suite.py` runs every program the same way and measures it (start time, idle memory and CPU,
memory under load, throughput), `report.py` turns the results into tables.

## Round 1 (10.12.2026)

Four tasks (logtop, links, meter, inbox), three arms: only a one-line rule, the rule plus the
skill, and the machine as it is set up day to day. Two runs per arm and task, each program
measured three times, Windows 11.

- Every arm built small programs: 1 to 19 MB peak private memory, under 0.3 MB on disk.
- The differences between the two runs of the same arm were as large as those between arms.
  `links` with the skill: once 2,016 and once 10,535 links created per second.
- `meter` started in about 1 s in three of four runs, rule or skill, because of the same
  library choice. The skill did not prevent it.

So far there is no measurable effect of the skill. Two runs per arm are too few to show one;
the next round needs more runs per arm before the skill is changed on the strength of it.
