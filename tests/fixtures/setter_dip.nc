;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=100|width=80|height=10
;@MKR|UNIT|value=mm
;@MKR|TOOL|number=3|name=TestTool_4.0|type=Flat End|handlediameter=6|diameter=4|tipdiameter=4|flutelength=12
;@MKR|END

G90 G21
T3 M6
G0 X140 Y190
S8000 M3
G0 Z8
G1 X160 Y190 Z-2 F1000
G1 X185 Y190 Z8
G1 X195 Y190
G0 Z10
M5
