#!/usr/bin/env python3
"""Small argv-only adapter to Omarchy's default-app commands."""
import configparser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

APPS = {
    'browser': [('chromium', 'Chromium', 'chromium'), ('chrome', 'Chrome', 'google-chrome-stable'), ('brave', 'Brave', 'brave'), ('brave-origin', 'Brave Origin', 'brave-origin'), ('edge', 'Edge', 'microsoft-edge-stable'), ('firefox', 'Firefox', 'firefox'), ('zen', 'Zen', 'zen-browser')],
    'editor': [('code', 'VS Code', 'code'), ('cursor', 'Cursor', 'cursor'), ('zed', 'Zed', 'zeditor'), ('sublime_text', 'Sublime Text', 'sublime_text'), ('helix', 'Helix', 'hx'), ('vim', 'Vim', 'vim'), ('emacs', 'Emacs', 'emacs'), ('nvim', 'Neovim', 'nvim')],
    'terminal': [(x, x.title(), x) for x in ('alacritty', 'foot', 'ghostty', 'kitty')],
    'agent': [(value, label, value) for value, label in (
        ('pi', 'Pi'), ('omp', 'Oh My Pi'), ('opencode', 'OpenCode'),
        ('claude', 'Claude Code'), ('codex', 'Codex'), ('grok', 'Grok'),
        ('gemini', 'Gemini'), ('openclaw', 'OpenClaw'), ('hermes', 'Hermes'),
        ('copilot', 'GitHub Copilot'), ('crush', 'Crush'),
        ('cursor-agent', 'Cursor CLI'), ('muse', 'Muse Code'))],
}

def run(*args):
    return subprocess.run(['omarchy', 'default', *args], check=True, capture_output=True, text=True, timeout=15).stdout.strip()

def available(row):
    return bool(shutil.which(row[2]))

def set_agent(app):
    # Match omarchy-default-agent's path. Its setter installs and launches;
    # this panel only changes the saved preference.
    target = Path.home() / '.config/omarchy/defaults/agent'
    target.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as out:
            name = out.name
            out.write(app + '\n')
        os.replace(name, target)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)

MIME_CATEGORIES = {
    # category: (does this MIME type belong to it?, type queried for the current default)
    'file manager': (lambda m: m == 'inode/directory', 'inode/directory'),
    'video player': (lambda m: m.startswith('video/'), 'video/mp4'),
    'music player': (lambda m: m.startswith('audio/'), 'audio/mpeg'),
}


def handlers(matches):
    """Discover apps declaring a matching MIME type, honoring XDG desktop-file overrides."""
    roots = [Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share')))]
    roots += [Path(x) for x in os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share').split(':') if x]
    seen, result = set(), []
    for root in roots:
        folder = root / 'applications'
        for path in sorted(folder.rglob('*.desktop')) if folder.is_dir() else []:
            desktop_id = str(path.relative_to(folder)).replace('/', '-')
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            config = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                config.read(path, encoding='utf-8')
                entry = config['Desktop Entry']
                if entry.get('Type') != 'Application' or entry.get('Hidden', '').lower() == 'true':
                    continue
                mimes = [m for m in entry.get('MimeType', '').split(';') if m and matches(m)]
                if not mimes:
                    continue
                if not entry.get('Exec') or (entry.get('TryExec') and not shutil.which(entry['TryExec'])):
                    continue
                label = entry.get('Name', desktop_id)
                # Generic names like "Media Player" (mpv) hide which app it is.
                program = desktop_id.removesuffix('.desktop').rsplit('.', 1)[-1]
                if program.casefold() not in label.casefold():
                    label = f'{label} ({program})'
                result.append(dict(value=desktop_id, label=label, mimes=mimes))
            except (OSError, UnicodeError, configparser.Error, KeyError):
                continue
    return sorted(result, key=lambda row: (row['label'].casefold(), row['value']))


def mime_default(probe, app=None, mimes=()):
    if app:
        subprocess.run(['xdg-mime', 'default', app, *mimes], check=True, capture_output=True, text=True, timeout=15)
        if mime_default(probe) != app:
            raise ValueError('The desktop did not accept the selected default')
        return app
    return subprocess.run(['xdg-mime', 'query', 'default', probe], check=True,
                          capture_output=True, text=True, timeout=15).stdout.strip()


def main(args):
    if args:
        if len(args) != 2 or args[0] not in (*APPS, *MIME_CATEGORIES):
            raise ValueError('Expected a category and application')
        category, app = args
        if category in MIME_CATEGORIES:
            matches, probe = MIME_CATEGORIES[category]
            row = next((r for r in handlers(matches) if r['value'] == app), None)
            if not row:
                raise ValueError(f'Application is not an available {category}')
            mimes = row['mimes'] if probe in row['mimes'] else [*row['mimes'], probe]
            mime_default(probe, app, mimes)
        elif not any(row[0] == app and available(row) for row in APPS[category]):
            raise ValueError('Application is unsupported or not installed')
        elif category == 'agent':
            set_agent(app)
        else:
            run(category, app)
    result = []
    for category, apps in APPS.items():
        current = run(category)
        if category == 'editor' and current == 'zeditor':
            current = 'zed'
        result.append(dict(category=category, current=current,
                           apps=[dict(value=r[0], label=r[1]) for r in apps if available(r)]))
    for category, (matches, probe) in MIME_CATEGORIES.items():
        apps = [dict(value=r['value'], label=r['label']) for r in handlers(matches)]
        result.append(dict(category=category, current=mime_default(probe), apps=apps))
    print(json.dumps(result))

if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(getattr(error, 'stderr', None) or str(error), file=sys.stderr)
        sys.exit(1)
