"""Does a mod need an update for a new game version?

Compares two snapshots (see make_snapshot.py) and tells you, per mod:
  - names the mod uses that the new version no longer has: triggers, effects, modifiers, scopes, events, on_actions,
    @variables, inline scripts, objects, sprites, entities and textures
  - vanilla files, objects, events and defines the mod copies, and which of them Paradox has changed since
  - things worth a look: objects the mod refers to whose definition changed, replaced texts, new vanilla objects

Usage:
  python check_update.py --old snapshots/4.5.4.zip --new snapshots/4.6.0.zip MOD_FOLDER [MOD_FOLDER ...]

Options:
  --diff       show what Paradox changed in each vanilla object your mod has a copy of
  --out FILE   also write the report to a file (Markdown)

Each mod gets one of three verdicts:
  UPDATE NEEDED    something is gone, or a vanilla copy in the mod is out of date
  REVIEW           nothing is broken that this tool can see, but read the listed points
  NO BREAK FOUND   nothing found

What it cannot see: a trigger or effect that keeps its name and now behaves differently. Read the patch notes,
load the game and look at error.log.

Exit code: 1 if a mod needs an update, otherwise 0.
"""
import argparse
import difflib
import fnmatch
import os
import re
import sys

from stellaris_files import (FIELD, Mod, Snapshot, blocks, changed_lines, clean_lines, count, localisation_keys,
                             objects, read, use_utf8_output)

WORD = re.compile(r'(?<![\w$@])(@\w+|[A-Za-z_]\w*(?:\.\d+)?)')
# In these folders the game merges entries of one name, or they are handled on their own below: not copies.
NOT_COPIES = ('common/on_actions', 'common/economic_plans', 'common/scripted_variables', 'common/defines',
              'common/inline_scripts')


def folder_of(rel):
    return 'events' if rel.startswith('events/') else os.path.dirname(rel)


def short(items, limit=25):
    items = list(items)
    return ', '.join(items[:limit]) + (f' ... and {len(items) - limit} more' if len(items) > limit else '')


def defines_of(folder_root, only=None):
    """{'NGroup.NAME': value} from common/defines of a game, or from the one file `only`"""
    out = {}
    folder = os.path.join(folder_root, 'common', 'defines')
    paths = [only] if only else [os.path.join(folder, f) for f in sorted(os.listdir(folder))] if os.path.isdir(folder) else []
    for path in paths:
        for group, body in blocks(read(path)):
            if body is None or not re.match(r'N[A-Z]', group):
                continue
            for m in re.finditer(r'^\s*([A-Z0-9_]+)\s*=\s*([^\n{]+?)\s*$', body, re.M):
                out[f'{group}.{m.group(1)}'] = m.group(2)
    return out


def copies(mod, old, new):
    """Vanilla things the mod carries a copy of: [(mod file, what, state, old lines, new lines)]
    state: '' = unchanged in the game, 'gone', or how much changed"""
    out, whole = [], set()

    def add(rel, what, before, after):
        before, after = clean_lines(before), clean_lines(after) if after is not None else None
        n = changed_lines(before, after) if after is not None else 0
        out.append((rel, what, 'gone' if after is None else f'{n} lines' if n else '', before, after or []))

    for path, rel, _ in mod.scripts:
        before, after = os.path.join(old.root, rel), os.path.join(new.root, rel)
        if os.path.isfile(before):
            whole.add(rel)
            add(rel, 'the whole file', read(before), read(after) if os.path.isfile(after) else None)
    for _, rel, text in mod.scripts:
        folder = folder_of(rel)
        if rel in whole or folder.startswith(NOT_COPIES):
            continue
        for name, _ in objects(text):
            if name in old.objects.get(folder, {}):
                after = new.objects.get(folder, {}).get(name)
                add(rel, name, old.objects[folder][name][1], after[1] if after else None)
    old_defines, new_defines = None, None
    for path, rel, _ in mod.scripts:
        if rel.startswith('common/defines/') and rel not in whole:
            old_defines = old_defines if old_defines is not None else defines_of(old.root)
            new_defines = new_defines if new_defines is not None else defines_of(new.root)
            for name in defines_of(mod.root, only=path):
                if name in old_defines:
                    a, b = old_defines[name], new_defines.get(name)
                    out.append((rel, name, 'gone' if b is None else '' if a == b else f'{a} -> {b}', [a], [b or '']))
    return out


def words_used(mod):
    """word -> up to three places, for every word in the mod's scripts that the mod does not define itself"""
    hooked = set(mod.objects.get('common/on_actions', {}))
    own = set(mod.folders_of) | mod.events | mod.own_variables | mod.namespaces | hooked | {'yes', 'no'}
    out = {}
    for _, rel, text in mod.scripts:
        for n, line in enumerate(text.split('\n'), 1):
            for m in WORD.finditer(line):
                if m.group(1) not in own:
                    places = out.setdefault(m.group(1), [])
                    if len(places) < 3:
                        places.append(f'{rel}:{n}')
    return out


def check(mod, old, new, show_diff=False):
    """(verdict, broken, review, notes): three lists of report lines"""
    broken, review, notes = [], [], []

    # 1. The version the mod says it supports
    supported = mod.descriptor.get('supported_version', '').lstrip('vV')
    if not supported:
        notes.append('descriptor.mod has no supported_version')
    elif not fnmatch.fnmatch(new.version, supported):
        notes.append(f'supported_version is "{supported}": raise it for {new.version}, or the launcher marks the mod as out of date')

    # 2. Copies of vanilla
    copied = copies(mod, old, new)
    stale = [c for c in copied if c[2]]
    notes.append(f'vanilla copies in the mod: {len(copied)}, out of date: {len(stale)}')
    for rel in sorted({c[0] for c in stale}):
        mine = [c for c in stale if c[0] == rel]
        changed = [f'{what} ({state})' for _, what, state, _, _ in mine if state != 'gone']
        if changed:
            broken.append(f'{rel} holds {count(len(changed), "out-of-date copy")}; '
                          f'changed by Paradox: {", ".join(changed)}')
        for what in (what for _, what, state, _, _ in mine if state == 'gone'):
            broken.append(f'{rel} holds a copy of something no longer in the game: {what}')
        if show_diff:
            for _, what, _, before, after in mine:
                lines = difflib.unified_diff(before, after, f'{what} in {old.version}', f'{what} in {new.version}',
                                             lineterm='', n=2)
                broken.append('what changed:\n\n```diff\n' + '\n'.join(lines) + '\n```')

    # 3. Names the mod uses
    used = words_used(mod)
    changed_objects = {}
    for word, places in sorted(used.items()):
        before = {k for k in old.what_is(word) if not (k in old.docs and k not in new.docs)}
        after = new.what_is(word)
        if before and not after:
            broken.append(f'gone: {word} (was: {", ".join(sorted(before))}), used at {", ".join(places)}')
        elif before - after:
            review.append(f'{word} is no longer: {", ".join(sorted(before - after))} (still: {", ".join(sorted(after))}), '
                          f'used at {", ".join(places)}')
        for kind in before & after:
            if kind.startswith('object in '):
                folder = kind[len('object in '):]
                n = changed_lines(clean_lines(old.objects[folder][word][1]), clean_lines(new.objects[folder][word][1]))
                if n:
                    changed_objects.setdefault(folder, []).append(f'{word} ({n} lines)')
    for name, places in sorted(mod.inline_scripts_used.items()):
        if name in old.inline_scripts and name not in new.inline_scripts:
            broken.append(f'gone: inline script {name}, used in {", ".join(sorted(set(places)))}')
    for name in sorted(mod.objects.get('common/on_actions', {})):
        if name in old.objects.get('common/on_actions', {}) and name not in new.objects.get('common/on_actions', {}):
            broken.append(f'gone: on_action {name}: your events on it no longer fire')
    for folder, names in sorted(changed_objects.items()):
        review.append(f'changed in {folder}, and your mod refers to it: {short(names)}')

    # 4. Fields that vanilla no longer uses in the same folder: a renamed or removed setting
    for _, rel, text in mod.scripts:
        folder = folder_of(rel)
        for word in sorted(set(FIELD.findall(text))):
            if word in old.fields.get(folder, ()) and word not in new.fields.get(folder, ()):
                if word not in used or not new.what_is(word):
                    review.append(f'field {word} in {rel}: vanilla used it in this folder before, and does not any more')

    # 5. Graphics
    wanted = [('sprite', {w for w in used if w.upper().startswith('GFX_')} - mod.sprites, old.sprites, new.sprites)]
    entities = {m for _, _, text in mod.scripts for m in re.findall(r'\b\w*entity\s*=\s*"?([\w.-]+)"?', text)} - {'yes', 'no'}
    wanted.append(('entity', entities - mod.entities, old.entities, new.entities))
    textures = set()
    for rel in mod.files:
        if rel.endswith('.gfx'):
            textures |= {t.lower() for t in re.findall(r'textureFile\s*=\s*"([^"]+)"', read(os.path.join(mod.root, rel)), re.I)}
    wanted.append(('texture', textures - mod.files, old.all_files, new.all_files))
    for kind, names, before, after in wanted:
        for name in sorted(names):
            if name in before and name not in after:
                broken.append(f'gone: {kind} {name}')
            elif name not in after and after:
                review.append(f'{kind} {name}: not found in either game version, nor in the mod')

    # 6. Replaced texts
    replaced = {}
    for rel in mod.files:
        if rel.startswith('localisation/') and '/replace/' in rel and rel.endswith('.yml'):
            replaced.update(localisation_keys(os.path.join(mod.root, rel)))
    for key in sorted(k for k in replaced if k in old.localisation):
        if key not in new.localisation:
            review.append(f'replaced text {key}: the key is gone from the game')
        elif new.localisation[key] != old.localisation[key]:
            review.append(f'replaced text {key}: Paradox changed the original, your version hides that')

    # 7. New vanilla objects
    for folder, names in sorted(mod.objects.items()):
        if folder.startswith(NOT_COPIES) or folder == 'events':
            continue
        before, after = old.objects.get(folder, {}), new.objects.get(folder, {})
        for name in sorted(n for n in names if n in after and n not in before):
            broken.append(f'name clash: the new game version now has its own {name} in {folder}')
        added = sorted(n for n in after if n not in before and n not in names)
        if added and any(n in before for n in names):
            review.append(f'{count(len(added), "new vanilla object")} in {folder}, where the mod changes others: {short(added, 8)}')

    return 'UPDATE NEEDED' if broken else 'REVIEW' if review else 'NO BREAK FOUND', broken, review, notes


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old', required=True, help='snapshot of the version the mod was made for')
    ap.add_argument('--new', required=True, help='snapshot of the new version')
    ap.add_argument('--diff', action='store_true', help='show what Paradox changed in the copied objects')
    ap.add_argument('--out', help='also write the report to this file')
    ap.add_argument('mods', nargs='+')
    a = ap.parse_args()
    old, new = Snapshot(a.old), Snapshot(a.new)
    report, table, worst = [], [], 0
    for path in a.mods:
        mod = Mod(path)
        verdict, broken, review, notes = check(mod, old, new, a.diff)
        worst = max(worst, verdict == 'UPDATE NEEDED')
        table.append(f'| {mod.name} | {verdict} |')
        report.append(f'\n## {mod.name}: {verdict}\n')
        report += [f'- {line}' for line in notes]
        for title, lines in (('Fix these', broken), ('Read these', review)):
            if lines:
                report += [f'\n**{title}**\n'] + [f'- {line}' for line in lines]
    head = [f'# Mod check: Stellaris {old.version} -> {new.version}', '']
    for game, label in ((old, 'old'), (new, 'new')):
        if len(game.docs) < 4:
            head.append(f'WARNING: the {label} snapshot lacks script documentation, so triggers, effects, modifiers or '
                        'scopes are NOT checked. See make_snapshot.py.\n')
    text = '\n'.join(head + ['| Mod | Verdict |', '|---|---|'] + table + report) + '\n'
    print(text)
    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
    sys.exit(worst)


if __name__ == '__main__':
    main()
