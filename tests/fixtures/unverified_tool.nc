;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=100|width=80|height=10
;@MKR|UNIT|value=mm
;@MKR|TOOL|number=4|name=TestTool_2.0|type=Flat End|handlediameter=6|diameter=2|tipdiameter=2|flutelength=8
;@MKR|END

G90 G21
T4 M6
G0 X150 Y190
S8000 M3
G0 Z5
G1 X170 Y190 Z-5 F500
G0 Z5
M5
