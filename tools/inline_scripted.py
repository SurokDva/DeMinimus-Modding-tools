"""Copy a mod with every call of its own scripted effects and triggers replaced by their content.

You do not run this file; run_cwtools.py uses it. Why: CWTools checks the scope of code ("this trigger works on a planet,
not on a country") in events, but not inside scripted effects and triggers, because it does not know from where they are
called. In the copy made here, that code stands in the event that calls it, so it is checked there.

Each replaced call is wrapped in marker comments, so that a finding can be traced back to the file you wrote.
"""
import os
import re
import shutil

from stellaris_files import block_positions, is_script, read, strip_comments

MAX_DEPTH = 12


def definitions(mod, kind):
    """{name: (content, file, line)} of the mod's scripted effects or triggers"""
    out, folder = {}, os.path.join(mod, 'common', 'scripted_' + kind)
    for file in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not is_script(file) or not os.path.isfile(os.path.join(folder, file)):
            continue
        text = read(os.path.join(folder, file)).replace('\r', '')
        for name, start, end in block_positions(text):
            if end and not name.startswith('@'):
                opening = text.index('{', start)
                out[name] = (text[opening + 1:end - 1], f'common/scripted_{kind}/{file}', text.count('\n', 0, opening) + 1)
    return out


def end_of_block(text, opening):
    """The position after the } that closes the { at `opening`"""
    depth = 0
    for m in re.compile(r'#[^\n]*|"[^"\n]*"|[{}]').finditer(text, opening):
        depth += {'{': 1, '}': -1}.get(m.group(0), 0)
        if depth == 0:
            return m.end()
    raise ValueError('braces do not match')


def expand(text, effects, triggers, pattern, depth=0):
    if depth > MAX_DEPTH:
        raise RecursionError(f'scripted effects or triggers call each other more than {MAX_DEPTH} deep')
    out, position = [], 0
    while True:
        m = pattern.search(text, position)
        if not m:
            return ''.join(out) + text[position:]
        line_start = text.rfind('\n', 0, m.start()) + 1
        if '#' in text[line_start:m.start()]:                          # inside a comment
            out.append(text[position:m.end()])
            position = m.end()
            continue
        name, value, end = m.group(1), m.group(2), m.end()
        content, file, line = triggers[name] if name in triggers else effects[name]
        if value == '{':                                               # called with parameters
            end = end_of_block(text, m.end() - 1)
            for key, given in re.findall(r'(\w+)\s*=\s*("[^"]*"|[^\s{}]+)', strip_comments(text[m.end():end - 1])):
                content = content.replace(f'${key}$', given)
        content = expand(content, effects, triggers, pattern, depth + 1)
        if name in triggers:
            opening = 'NOT = {' if value == 'no' else 'AND = {'
        else:
            opening = 'if = { limit = { always = yes }'
        resume = text.count('\n', 0, end) + 1                          # the line on which the call ended
        out.append(f'{text[position:m.start()]}{opening}\n# @begin {name} {file}:{line}\n{content}\n# @end {resume}\n}}')
        position = end


def make_copy(mod, out):
    """Write the copy. Returns how many scripted effects and triggers were put in place."""
    effects, triggers = definitions(mod, 'effects'), definitions(mod, 'triggers')
    every = sorted(set(effects) | set(triggers), key=len, reverse=True)
    pattern = re.compile(r'(?<![\w.:@$])(' + '|'.join(map(re.escape, every)) + r')\s*=\s*(yes|no|\{)') if every else None
    shutil.rmtree(out, ignore_errors=True)
    for root, _, files in os.walk(mod):
        for file in files:
            source = os.path.join(root, file)
            rel = os.path.relpath(source, mod).replace('\\', '/')
            script = rel.startswith(('common/', 'events/')) and is_script(file)
            if rel.startswith(('common/scripted_effects/', 'common/scripted_triggers/')) and script:
                continue                                               # all of it now stands where it is called
            if script and not file.endswith('.txt') and file + '.txt' not in files:
                rel += '.txt'                                          # CWTools reads no file without this ending
            target = os.path.join(out, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if script and pattern:
                with open(target, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(expand(read(source).replace('\r', ''), effects, triggers, pattern))
            else:
                shutil.copy2(source, target)
    return len(every)


def name_in_mod(mod, rel):
    """The name in your mod of a file of the copy: without the .txt that make_copy added"""
    return rel if os.path.isfile(os.path.join(mod, rel)) or not rel.endswith('.txt') else rel[:-4]


def never_called(mod):
    """Scripted effects and triggers that nothing in the mod calls: they vanish from the copy, so they are not checked"""
    effects, triggers = definitions(mod, 'effects'), definitions(mod, 'triggers')
    words = {}
    for folder in ('common', 'events'):
        for root, _, files in os.walk(os.path.join(mod, folder)):
            for file in files:
                if is_script(file):
                    for word in re.findall(r'(?<![\w$])(\w+)\s*=', strip_comments(read(os.path.join(root, file)))):
                        words[word] = words.get(word, 0) + 1
    return sorted(n for n in set(effects) | set(triggers) if words.get(n, 0) < 2)


def original_place(path, line):
    """(scripted effect or trigger, file, line) in your mod for a line of the copy. For a line that was not put in by
    this tool: (None, None, line)."""
    # One entry per open block: what it is, its first line in your file, and a pair of lines that belong together
    # (a line of the copy, and the line of the block that stands there).
    stack = [(None, None, 1, 1, 1)]
    for number, text in enumerate(read(path).split('\n')[:line], 1):
        begin = re.match(r'# @begin (\S+) (\S+):(\d+)', text)
        end = re.match(r'# @end (\d+)', text)
        if begin:
            stack.append((begin.group(1), begin.group(2), int(begin.group(3)), number + 1, 1))
        elif end and len(stack) > 1:
            stack.pop()
            stack[-1] = (*stack[-1][:3], number + 1, int(end.group(1)))
    name, file, first, in_copy, in_block = stack[-1]
    return name, file, first + in_block - 1 + line - in_copy
