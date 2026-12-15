"""Shared helpers: read Stellaris script files, snapshots of the game, and mods.

You do not run this file. The other tools import it, so keep it in the same folder.

Words used in all the tools:
  snapshot  a copy of one game version's script files, made by make_snapshot.py (the .zip or the unpacked folder)
  object    one named block in a file under common/, for example a building, a technology or a scripted trigger
"""
import difflib
import glob
import os
import re
import sys
import zipfile
from functools import cached_property

# Blocks whose first word says what they are, not which one they are: thousands of them share that word.
# They are told apart by the `key`, `name` or `id` inside.
GENERIC_BLOCKS = re.compile(
    r'^(defined?_te?xt|\w+_component_template|ship_section_template|component_set|special_project|message_type|'
    r'ship_design|ambient_object|ship_behavior|\w+_parts_list|event|\w+_event)$')
# Blocks that cannot be told apart at all. They are left out of every comparison.
NAMELESS_BLOCKS = re.compile(r'^(inline_script|\w+_name_format|terraform_link|part|random_list|if|else|else_if)$')

TOKEN = re.compile(r'#[^\n]*|"[^"\n]*"|[{}=]|[^\s{}="#]+')
EVENT_ID = re.compile(r'[A-Za-z_][\w-]*\.\d+')
# Flags and texts are sometimes called like an event: set_country_flag = my_mod.2
NOT_AN_EVENT = re.compile(r'(?:^|_)(?:flag|title|desc|name|text|tooltip)$', re.I)
FIELD = re.compile(r'([A-Za-z_][\w.:@]*)\s*[=<>]')


def use_utf8_output():
    """Mod names may hold any character; do not let the Windows console stop a tool because of one."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')


def read(path):
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        return f.read()


def strip_comments(text):
    """The text without # comments. A # inside quotes stays."""
    return re.sub(r'("[^"\n]*")|#[^\n]*', lambda m: m.group(1) or '', text.replace('\r', ''))


def count(number, word):
    """'1 object', '2 objects', '2 copies'"""
    return f'{number} {word}' if number == 1 else f'{number} {word[:-1]}ies' if word.endswith('y') else f'{number} {word}s'


def line_at(text, position):
    return text.count('\n', 0, position) + 1


def clean_lines(text):
    """The lines that count: no comments, no empty lines, spacing evened out."""
    return [re.sub(r'\s+', ' ', line).strip() for line in strip_comments(text).split('\n') if line.strip()]


def changed_lines(a, b):
    """How many lines were added or removed between two lists of lines."""
    return sum(1 for line in difflib.unified_diff(a, b, lineterm='', n=0)
               if line[:1] in '+-' and line[:3] not in ('+++', '---'))


def tokens_of(text):
    """(word, start, end) of every word, brace and equals sign; comments are skipped"""
    return [(m.group(0), m.start(), m.end()) for m in TOKEN.finditer(text) if not m.group(0).startswith('#')]


def block_positions(text):
    """(word, start, end) of every top-level `word = { ... }`; end is None for a top-level `word = value`"""
    tokens = tokens_of(text)
    out, depth, i = [], 0, 0
    while i < len(tokens):
        word, start, _ = tokens[i]
        if word == '{':
            depth += 1
        elif word == '}':
            depth = max(0, depth - 1)
        elif depth == 0 and word != '=' and i + 2 < len(tokens) and tokens[i + 1][0] == '=':
            end = None
            i += 2
            if tokens[i][0] == '{':
                d = 0
                while i < len(tokens):
                    d += {'{': 1, '}': -1}.get(tokens[i][0], 0)
                    if d == 0:
                        break
                    i += 1
                end = tokens[min(i, len(tokens) - 1)][2]
            out.append((word.strip('"'), start, end))
        i += 1
    return out


def blocks(text):
    """(word, whole block without comments) of every top-level `word = { ... }`; (word, None) for `word = value`"""
    text = strip_comments(text)
    return [(word, None if end is None else text[start:end]) for word, start, end in block_positions(text)]


def inner_value(body, names):
    """The value of the first of `names` that stands directly inside the block, not deeper. '{' if it is a block."""
    found, depth = {}, 0
    tokens = [word for word, _, _ in tokens_of(body)]
    for i, word in enumerate(tokens):
        if word == '{':
            depth += 1
        elif word == '}':
            depth -= 1
        elif depth == 1 and i + 2 < len(tokens) and tokens[i + 1] == '=' and tokens[i + 2] not in '}=':
            found.setdefault(word.lower(), tokens[i + 2].strip('"'))
    return next((found[n] for n in names if n in found), None)


def event_ids(text):
    """(id, position, the word before its '=' or '', the words of the blocks around it) of everything that looks like
    the id of an event"""
    tokens, around = tokens_of(text), []
    for i, (word, start, _) in enumerate(tokens):
        key = tokens[i - 2][0] if i > 1 and tokens[i - 1][0] == '=' else ''
        if word == '{':
            around.append(key)
        elif word == '}':
            if around:
                around.pop()
        elif EVENT_ID.fullmatch(word.strip('"')):
            yield word.strip('"'), start, key, tuple(around)


def events_defined(text):
    """Events are defined by `id = my_mod.1` directly inside a top-level block. Vanilla also makes some with a top-level
    inline_script that gets the id as a parameter, such as EVENT_ID = shroud.4080."""
    return {event for event, _, key, around in event_ids(text)
            if len(around) == 1 and (key == 'id' or around[0] == 'inline_script')}


def events_fired(text, on_actions=False):
    """[(id, position)] of events fired by an effect (country_event = { id = my_mod.2 }) or, in a file of
    common/on_actions, listed under events or random_events"""
    return [(event, start) for event, start, key, around in event_ids(text)
            if key == 'id' and len(around) > 1 and around[-1].endswith('event')
            or on_actions and around and around[-1] in ('events', 'random_events')]


def events_named(text):
    """[(id, position)] of events named in any way: anomalies, for example, write on_success = my_mod.3. Left out is what
    only looks like an event: flags, texts, and the ids of points of interest."""
    return [(event, start) for event, start, key, around in event_ids(text)
            if not NOT_AN_EVENT.search(key) and not (key == 'id' and len(around) > 1 and not around[-1].endswith('event'))]


def objects(text):
    """(name, block) of every object in a file of common/ or events/."""
    for word, body in blocks(text):
        if body is None or word.startswith('@') or NAMELESS_BLOCKS.match(word):
            continue
        if GENERIC_BLOCKS.match(word):
            name = inner_value(body, ('id',) if word.endswith('event') else ('key', 'name'))
            if name and name != '{':
                yield name, body
        else:
            yield word, body


def is_script(name):
    """Does the game read this file of common/ or events/? Files that end in .txt, and files without any ending: the game
    has been seen to load those too, and vanilla has one. Not files such as old.bak or table.csv."""
    name = os.path.basename(name)
    return name.endswith('.txt') or '.' not in name


def script_files(root, folder):
    """Every script file under root/folder, as (path on disk, path from root with forward slashes), in name order."""
    for path in sorted(glob.glob(os.path.join(glob.escape(root), *folder.split('/'), '**', '*'), recursive=True)):
        if is_script(path) and os.path.isfile(path):
            yield path, os.path.relpath(path, root).replace('\\', '/')


def localisation_keys(path):
    found = {}
    for line in read(path).split('\n'):
        m = re.match(r'\s*([\w.\-:]+?):\d*\s+"(.*)"\s*$', line)
        if m:
            found[m.group(1)] = m.group(2)
    return found


def snapshot_folder(path):
    """The folder of a snapshot. A .zip is unpacked beside itself the first time."""
    if os.path.isdir(path):
        return path.rstrip('/\\')
    if not zipfile.is_zipfile(path):
        sys.exit(f'Not a snapshot (neither a folder nor a .zip): {path}')
    folder = path[:-4]
    done = os.path.join(folder, '.unpacked')
    if not os.path.isfile(done) or os.path.getmtime(done) < os.path.getmtime(path):
        if os.path.isdir(folder) and not os.path.isfile(done) and os.listdir(folder):
            sys.exit(f'{folder} exists and was not made by these tools. Rename it, or pass it instead of the .zip.')
        print(f'unpacking {path} ...', file=sys.stderr)
        with zipfile.ZipFile(path) as z:
            z.extractall(folder)
        with open(done, 'w', encoding='utf-8') as f:
            f.write('unpacked from ' + os.path.basename(path) + '\n')
    return folder


class ScriptFolder:
    """What the game and a mod have in common: a folder with common/, events/, interface/, gfx/ and localisation/."""

    def __init__(self, root):
        self.root = root

    @cached_property
    def objects(self):
        """folder -> {object name: (file, block)}; folders are 'common/buildings', ..., and 'events'."""
        out = {}
        for path, rel in list(script_files(self.root, 'common')) + list(script_files(self.root, 'events')):
            folder = 'events' if rel.startswith('events/') else os.path.dirname(rel)
            if folder.startswith('common/inline_scripts'):
                continue
            for name, body in objects(read(path)):
                out.setdefault(folder, {})[name] = (rel, body)
        return out

    @cached_property
    def folders_of(self):
        """object name -> the folders that define it"""
        out = {}
        for folder, names in self.objects.items():
            for name in names:
                out.setdefault(name, set()).add(folder)
        return out

    @cached_property
    def events(self):
        """Ids of the events defined here"""
        return {event for path, _ in script_files(self.root, 'events') for event in events_defined(read(path))}

    @cached_property
    def variables(self):
        """Global @variables, the ones in common/scripted_variables."""
        out = set()
        for path, _ in script_files(self.root, 'common/scripted_variables'):
            out.update(re.findall(r'^\s*(@\w+)\s*=', strip_comments(read(path)), re.M))
        return out

    @cached_property
    def inline_scripts(self):
        start = 'common/inline_scripts/'
        return {re.sub(r'\.txt$', '', rel[len(start):]) for _, rel in script_files(self.root, start.rstrip('/'))}

    @cached_property
    def sprites(self):
        out = set()
        for path in glob.glob(os.path.join(glob.escape(self.root), '**', '*.gfx'), recursive=True):
            out.update(re.findall(r'\bname\s*=\s*"?(GFX_\w+)"?', strip_comments(read(path)), re.I))
        return out

    @cached_property
    def entities(self):
        out = set()
        for path in glob.glob(os.path.join(glob.escape(self.root), 'gfx', '**', '*.asset'), recursive=True):
            out.update(re.findall(r'\bentity\s*=\s*\{\s*name\s*=\s*"?([\w.-]+)"?', strip_comments(read(path))))
        # Script says "habitat_phase_01_entity" where the files say "mammalian_01_habitat_phase_01_entity":
        # the game puts the empire's ship set in front.
        for name in list(out):
            m = re.match(r'^[a-z]+_\d+_(.+_entity)$', name)
            if m:
                out.add(m.group(1))
        return out

    @cached_property
    def fields(self):
        """folder -> every word that stands before =, < or > in that folder, at any depth"""
        out = {}
        for path, rel in list(script_files(self.root, 'common')) + list(script_files(self.root, 'events')):
            folder = 'events' if rel.startswith('events/') else os.path.dirname(rel)
            out.setdefault(folder, set()).update(FIELD.findall(strip_comments(read(path))))
        return out


class Snapshot(ScriptFolder):
    """One game version, from make_snapshot.py."""

    def __init__(self, path):
        super().__init__(snapshot_folder(path))
        if not os.path.isdir(os.path.join(self.root, 'common')):
            sys.exit(f'{self.root} holds no common/ folder: is this a snapshot made by make_snapshot.py?')
        settings = os.path.join(self.root, 'launcher-settings.json')
        m = re.search(r'"rawVersion"\s*:\s*"v?([^"]+)"', read(settings)) if os.path.isfile(settings) else None
        self.version = m.group(1) if m else '?'

    @cached_property
    def docs(self):
        """The game's own lists: {'effect': names, 'trigger': names, 'scope': names, 'modifier': names}; {} if missing."""
        folder = os.path.join(self.root, 'script_documentation')
        out = {}
        for kind, file, pattern in (('effect', 'effects.log', r'^([A-Za-z_]\w*) - '),
                                    ('trigger', 'triggers.log', r'^([A-Za-z_]\w*) - '),
                                    ('scope', 'scopes.log', r'^([A-Za-z_]\w*) - '),
                                    ('modifier', 'modifiers.log', r'^- (\w+), Category:')):
            path = os.path.join(folder, file)
            if os.path.isfile(path):
                out[kind] = set(re.findall(pattern, read(path), re.M))
        return out

    @cached_property
    def localisation(self):
        out = {}
        for path in sorted(glob.glob(os.path.join(glob.escape(self.root), 'localisation', 'english', '**', '*.yml'),
                                     recursive=True)):
            out.update(localisation_keys(path))
        return out

    @cached_property
    def all_files(self):
        """Every file of the installed game, in lower case, from the snapshot's file list."""
        path = os.path.join(self.root, 'game_files_manifest.tsv')
        if not os.path.isfile(path):
            return set()
        return {line.split('\t')[0].lower() for line in read(path).split('\n')[1:] if line}

    def what_is(self, word):
        """What a word is in this game version: 'trigger', 'effect', 'object in common/buildings', ... (may be several)"""
        if word.startswith('@'):
            return {'scripted variable'} if word in self.variables else set()
        out = {kind for kind, names in self.docs.items() if word in names}
        out |= {'object in ' + folder for folder in self.folders_of.get(word, ()) if folder != 'events'}
        if word in self.events:
            out.add('event')
        return out


class Mod(ScriptFolder):
    """One mod folder, the one that holds descriptor.mod."""

    def __init__(self, path):
        super().__init__(path.rstrip('/\\'))
        if not os.path.isdir(self.root):
            sys.exit(f'Mod folder not found: {path}')
        descriptor = os.path.join(self.root, 'descriptor.mod')
        text = read(descriptor) if os.path.isfile(descriptor) else ''
        self.descriptor = dict(re.findall(r'^\s*(name|version|supported_version|remote_file_id)\s*=\s*"([^"]*)"', text, re.M))
        self.name = self.descriptor.get('name', os.path.basename(self.root))

    @cached_property
    def scripts(self):
        """(path on disk, path from the mod folder, text without comments) of every script file"""
        return [(path, rel, strip_comments(read(path)))
                for folder in ('common', 'events') for path, rel in script_files(self.root, folder)]

    @cached_property
    def own_variables(self):
        """Every @variable the mod sets, also the ones at the top of a single file."""
        return {v for _, _, text in self.scripts for v in re.findall(r'^\s*(@\w+)\s*=', text, re.M)}

    @cached_property
    def inline_scripts_used(self):
        """inline script the mod does not have itself -> the files that use it. Paths with a $PARAMETER$ are skipped."""
        out = {}
        for _, rel, text in self.scripts:
            for name in (re.findall(r'\binline_script\s*=\s*"?([^\s{}"]+)"?', text)
                         + re.findall(r'\binline_script\s*=\s*\{[^{}]*?\bscript\s*=\s*"?([^\s{}"]+)"?', text)):
                if '$' not in name and name not in self.inline_scripts:
                    out.setdefault(name, []).append(rel)
        return out

    @cached_property
    def namespaces(self):
        return {n for _, rel, text in self.scripts if rel.startswith('events/')
                for n in re.findall(r'^\s*namespace\s*=\s*"?([\w-]+)"?', text, re.M)}

    @cached_property
    def files(self):
        return {os.path.relpath(p, self.root).replace('\\', '/').lower()
                for p in glob.glob(os.path.join(glob.escape(self.root), '**', '*'), recursive=True) if os.path.isfile(p)}
