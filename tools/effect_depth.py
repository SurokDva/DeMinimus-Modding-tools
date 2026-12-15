"""How deep do a mod's scripted effects call each other?

The game prepares scripted effects only a few levels deep. If effect A calls B, B calls C, and so on, five deep, it
writes this to error.log at the start (seen on 4.6.2):
  CRITICAL: Max effects post init recursive depth of 5 reached ... flatten your structure
So the limit is four. CWTools does not report this.

Usage:
  python effect_depth.py MOD_FOLDER [--game snapshots/4.6.0.zip]

With --game, vanilla's own scripted effects that you call are counted too. Depth 1 = calls no other scripted effect.

Exit code: 1 if an effect is too deep, otherwise 0.
"""
import argparse
import re
import sys

from stellaris_files import Mod, Snapshot, count, use_utf8_output

LIMIT = 4
FOLDER = 'common/scripted_effects'


def chains(mod, game=None):
    """The longest chain of calls for every scripted effect of the mod, longest first"""
    own = mod.objects.get(FOLDER, {})
    bodies = {**(game.objects.get(FOLDER, {}) if game else {}), **own}
    calls = {}
    for name, (_, body) in bodies.items():
        inside = body[body.index('{'):]
        calls[name] = sorted({w for w in re.findall(r'(?<![\w.:@])(\w+)\s*=', inside) if w in bodies and w != name})
    longest = {}

    def chain(name, above=()):
        if name in above:
            return [name + ' (calls itself)']
        if name not in longest:
            longest[name] = [name] + max((chain(c, above + (name,)) for c in calls[name]), key=len, default=[])
        return longest[name]

    return sorted((chain(name) for name in own), key=len, reverse=True)


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', help='snapshot of the game version the mod is for')
    ap.add_argument('mod')
    a = ap.parse_args()
    found = chains(Mod(a.mod), Snapshot(a.game) if a.game else None)
    deep = [c for c in found if len(c) > LIMIT]
    for c in deep or found[:1]:
        print(f'  {len(c)}  ' + ' > '.join(c))
    print(f'{count(len(found), "scripted effect")}, deepest {len(found[0]) if found else 0} (limit {LIMIT}): '
          + (f'{len(deep)} TOO DEEP' if deep else 'ok'))
    sys.exit(1 if deep else 0)


if __name__ == '__main__':
    main()
