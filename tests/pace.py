"""Session timing regression tests without private histories."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'out'/'Euboulia'))
from fast_view import PlayTime

def pace(*times):
    clock=PlayTime()
    for stamp in times:clock.add(stamp)
    return clock.finish()

assert pace()['handsPerHour'] is None
assert pace('2025-01-01 12:00:00')['handsPerHour'] is None
assert pace('2025-01-01 12:00:00','2025-01-01 12:00:00')['timedHands']==0
assert pace('2024-02-29 23:55:00','2024-03-01 00:10:00',
            '2024-03-01 00:10:00','2024-03-01 00:25:01',
            '2024-12-31 23:58:00','2025-01-01 00:03:00')==dict(
    activeSeconds=1200,timedHands=5,sessionCount=2,handsPerHour=15)
print('Session breaks, simultaneous hands, leap day and year boundary OK')
