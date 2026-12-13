# NOMA optimization, v2 input (Part Studio 1 Copy 1 (1).step)
Same method as v1 (2D SIMP on base plate, 35% target on free area, PLA E=2.5 GPa, 4 in-plane load cases at tower, 6 mounting holes fixed; underside rim pockets on top platform).
Changes found vs first file: 8th body (second X rod at y=-10), wider rod slot/channel in base (y to -17.5, x to -100.4), tower yoke edit, relief + 2nd set-screw channel + 3rd-quadrant relief in top platform. All treated as kept-out; windows recomputed.
Result: base 773.3 -> 660.2 cm3, top 148.8 -> 133.6, total 955.0 -> 826.6 cm3 (-13%). Bboxes identical, all 6 base holes kept, other 6 bodies untouched.
Same limits: 2D approximation, assumed loads, no FEA, window edges not filleted.
