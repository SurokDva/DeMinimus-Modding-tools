"""Check a mod with CWTools from the command line: syntax, names and scopes, without opening VS Code.

Usage:
  python run_cwtools.py --game snapshots/4.6.0.zip --cwtools cwtools MOD_FOLDER

Options:
  --cwtools FOLDER   the folder made by setup_cwtools.py
  --known FILE       your own list of false positives, in the form of cwtools_known.json; used beside that list
  --out FOLDER       where to put the working copy and the raw results; default: cwtools_out/<mod folder name>

What it does:
  1. copies the mod and puts the content of your scripted effects and triggers where they are called, because CWTools
     checks scopes only there (see inline_scripted.py);
  2. runs the CWTools program on the copy, with the game files of your snapshot;
  3. sorts the findings: KNOWN false positives (counted), HINTS about style and speed (counted), and TO READ (listed).

A run takes a few minutes; the first one with a new snapshot takes longer, because CWTools builds a cache of it.

A finding under TO READ is not always a mistake: the rules are made by volunteers and can lag behind the game. Look the
name up in the snapshot. If vanilla does the same thing, add the message to your --known file with the reason.

Exit code: 0 nothing to read, 1 something to read, 2 the check did not run as it should.
"""
import argparse
import collections
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import urllib.parse

import inline_scripted
from stellaris_files import Mod, Snapshot, read, use_utf8_output

HERE = os.path.dirname(os.path.abspath(__file__))
GIVE_UP_AFTER = 1500        # seconds
QUIET_FOR = 45              # seconds without a message from CWTools: it has finished


def path_of(uri):
    """file:///c%3A/x -> c:/x"""
    path = urllib.parse.unquote(urllib.parse.urlsplit(uri).path)
    return path[1:] if re.match(r'/[A-Za-z]:', path) else path


def settings_for(cwtools, game):
    """CWTools asks its editor for settings. These are the extension's defaults, plus our rules and game files."""
    configuration = json.loads(read(os.path.join(cwtools, 'package.json')))['contributes']['configuration']
    groups = configuration if isinstance(configuration, list) else [configuration]
    defaults = {key: value.get('default') for group in groups for key, value in group['properties'].items()}
    section = collections.Counter(key.split('.')[0] for key in defaults).most_common(1)[0][0]
    settings = {}
    for key, value in defaults.items():
        *parents, last = key.split('.')
        if parents[:1] == [section]:
            place = settings
            for p in parents:
                place = place.setdefault(p, {})
            place[last] = value
    settings[section]['rules_version'] = 'manual'
    settings[section]['rules_folder'] = os.path.join(cwtools, 'rules', 'stellaris', 'config')
    settings[section].setdefault('errors', {})['vanilla'] = False
    # Without the game files CWTools silently falls back to a generic game and checks no trigger or effect scopes.
    settings[section].setdefault('cache', {})['stellaris'] = game
    return settings


def run_server(program, root, cwtools, settings):
    """Play the part of the editor: start CWTools, show it the folder, collect its findings. ({uri: findings}, log)"""
    server = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=os.path.dirname(program))
    lock, findings, log, last = threading.Lock(), {}, [], [time.time()]

    def send(message):
        body = json.dumps({'jsonrpc': '2.0', **message}).encode()
        with lock:
            server.stdin.write(b'Content-Length: %d\r\n\r\n' % len(body) + body)
            server.stdin.flush()

    def setting(name):
        value = settings
        for part in (name or '').split('.'):
            if part:
                value = value.get(part) if isinstance(value, dict) else None
        return value

    def listen():
        while True:
            length = None
            while True:
                line = server.stdout.readline()
                if not line:
                    return
                if not line.strip():
                    break
                key, _, value = line.decode().partition(':')
                if key.lower() == 'content-length':
                    length = int(value)
            message = json.loads(server.stdout.read(length))
            method = message.get('method')
            if method == 'textDocument/publishDiagnostics':
                findings[message['params']['uri']] = message['params']['diagnostics']
                last[0] = time.time()
            elif method and 'id' in message:                           # a question, which needs an answer
                answer = None
                if method == 'workspace/configuration':
                    answer = [setting(item.get('section')) for item in message['params'].get('items', [])]
                send({'id': message['id'], 'result': answer})
            elif method:
                log.append(f'{method}: {json.dumps(message.get("params"))[:300]}')
                last[0] = time.time()

    def listen_to_errors():
        for line in server.stderr:
            log.append('stderr: ' + line.decode(errors='replace').rstrip())

    for target in (listen, listen_to_errors):
        threading.Thread(target=target, daemon=True).start()
    uri = pathlib.Path(root).as_uri()
    send({'id': 1, 'method': 'initialize', 'params': {
        'processId': os.getpid(), 'rootUri': uri, 'rootPath': root,
        'workspaceFolders': [{'uri': uri, 'name': os.path.basename(root)}],
        'capabilities': {'workspace': {'configuration': True, 'workspaceFolders': True},
                         'textDocument': {'publishDiagnostics': {'relatedInformation': True}}},
        'initializationOptions': {'language': 'stellaris', 'uiLanguage': 'en', 'isVanillaFolder': False,
                                  'rulesCache': os.path.join(cwtools, 'rules'), 'rules_version': 'manual',
                                  'repoPath': '', 'diagnosticLogging': False}}})
    time.sleep(2)
    send({'method': 'initialized', 'params': {}})
    send({'method': 'workspace/didChangeConfiguration', 'params': {'settings': settings}})
    start = time.time()
    while time.time() - start < GIVE_UP_AFTER:
        time.sleep(5)
        if server.poll() is not None:
            log.append(f'CWTools stopped by itself, code {server.returncode}')
            break
        if findings and time.time() - last[0] > QUIET_FOR:
            break
    else:
        log.append('gave up waiting')
    server.kill()
    return findings, log


def main():
    use_utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', required=True, help='snapshot of the game version the mod is for')
    ap.add_argument('--cwtools', required=True, help='the folder made by setup_cwtools.py')
    ap.add_argument('--known', help='your own list of false positives')
    ap.add_argument('--out')
    ap.add_argument('mod')
    a = ap.parse_args()
    mod, game, cwtools = Mod(os.path.abspath(a.mod)), Snapshot(os.path.abspath(a.game)), os.path.abspath(a.cwtools)
    program = os.path.join(cwtools, 'server', 'CWTools Server' + ('.exe' if os.name == 'nt' else ''))
    if not os.path.isfile(program):
        sys.exit(f'{program} not found. Make the folder with setup_cwtools.py first.')
    known = json.loads(read(os.path.join(HERE, 'cwtools_known.json')))
    if a.known:
        known += json.loads(read(a.known))

    folder = os.path.basename(mod.root)
    out = os.path.abspath(a.out or os.path.join('cwtools_out', folder))
    copy = os.path.join(out, 'Stellaris', 'mod', folder)               # CWTools wants the game's name in the path
    count = inline_scripted.make_copy(mod.root, copy)
    print(f'{mod.name}: {count} scripted effects and triggers put in place; running CWTools ...', flush=True)
    start = time.time()
    findings, log = run_server(program, copy, cwtools, settings_for(cwtools, game.root))
    for name, data in (('findings.json', json.dumps(findings, indent=1)), ('log.txt', '\n'.join(log))):
        with open(os.path.join(out, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(data)

    counted, hints, to_read = collections.Counter(), collections.Counter(), set()
    modifiers = game.docs.get('modifier', set())
    for uri, items in findings.items():
        path = path_of(uri)
        rel = inline_scripted.name_in_mod(mod.root, os.path.relpath(path, copy).replace('\\', '/'))
        for item in items:
            message = re.sub(r'\s+', ' ', item['message']).strip()
            code, line = item.get('code'), item['range']['start']['line'] + 1
            wrong_scope = code == 'CW247'                              # always to be read
            if item.get('severity') in (3, 4) and not wrong_scope:     # 3 = information, 4 = hint
                hints[f'{code} {message[:110]}'] += 1
                continue
            m = re.match(r'^Expected a modifier value, got (\w+)$', message)
            reason = ('modifier from the game\'s own list, which the rules lack' if m and m.group(1) in modifiers else
                      next((k['reason'] for k in known if re.search(k['message'], message)), None))
            if reason and not wrong_scope:
                counted[reason] += 1
                continue
            name, file, line = inline_scripted.original_place(path, line) if os.path.isfile(path) else (None, None, line)
            to_read.add((file or rel, line, f' (in {name})' if name else '', code, message[:300]))

    print(f'finished in {time.time() - start:.0f} s: {sum(map(len, findings.values()))} findings')
    if counted:
        print('\nKNOWN false positives:')
        for reason, n in counted.most_common():
            print(f'  {n:5}  {reason}')
    if hints:
        print(f'\nHINTS about style and speed, not errors: {sum(hints.values())}')
        for text, n in hints.most_common(5):
            print(f'  {n:5}  {text}')
    unused = inline_scripted.never_called(mod.root)
    if unused:
        print(f'\nNOT CHECKED, because nothing in the mod calls them: {", ".join(unused)}')
    print(f'\nTO READ: {len(to_read)}')
    for file, line, inside, code, message in sorted(to_read, key=lambda x: (x[0], x[1], str(x[3]), x[4])):
        print(f'  {file}, line {line}{inside}\n      {code}: {message}')

    generic = any('not found in custom config' in line for line in log)
    if generic or not findings or any('stopped by itself' in line or 'gave up' in line for line in log):
        print(f'\nTHE CHECK IS NOT COMPLETE: ' + ('CWTools did not load the game files, so scopes were not checked.' if generic
                                                  else 'CWTools stopped early or reported nothing at all.')
              + f' See {os.path.join(out, "log.txt")}')
        sys.exit(2)
    sys.exit(1 if to_read else 0)


if __name__ == '__main__':
    main()
