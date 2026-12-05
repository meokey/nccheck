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
G0 Z5
G1 X165 Y190 Z-16 F500
G0 Z5
M5
