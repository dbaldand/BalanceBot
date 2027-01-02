# v4: moved servo holes
Only change found in the new STL vs the previous file: the two M3 holes at y=-101.9 moved 10 mm in -x: (-85.38 -> -95.37) and (-10.23 -> -20.23). All other cross-section areas match.
Applied to the STEP (old holes filled, new holes cut through) and rebuilt: SIMP windows recomputed (7 windows -> base 689.4 cm3), top platform unchanged (142.0 cm3). Same clean-up as v3 (smooth windows, hidden cavity removed, 1 mm edge fillet).
Checks: bboxes identical, holes at 6 expected positions, every body 1 shell, watertight, 1 component.
Fix (Dec 14): earlier v1-v4 builds accidentally rounded the top edges of some mounting holes (edge selection bug). Now the 2 mm fillet touches only the outer rim; all input hole cylinders verified present and unrounded. Base 689.0 cm3.
