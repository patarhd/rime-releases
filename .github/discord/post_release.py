"""Posts a Rime release into #changelog on the Rime Client Discord server.

The release's own notes (its "- " lines) are sorted into short sections and sent
as one embed by the channel's webhook. The webhook address lives only in the
GitHub Actions secret RIME_UPDATES_WEBHOOK and is never printed: errors are
reported by kind only, because network errors can carry the address.

  python post_release.py --dry-run v0.2.39   prints the message it would send
  python post_release.py check               checks the secret, posts nothing
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

REPO = os.environ.get('GITHUB_REPOSITORY', 'patarhd/rime-releases')
CHANNEL = '1579595605146079263'  # 🛠️・changelog
COLOUR = 0x91DDFF                # Rime's accent
SITE = 'https://rimeclient.com'
AGENT = 'Rime Updates'

# A note goes under the first section whose words it uses. A note may also
# start with a section's name and a colon ("HUD: ...") to choose it.
SECTIONS = [
    ('Setup', r'\bsetup\b|install|unpack|\bzip\b|windows\W+apps|uninstall'),
    ('Launcher', r'launcher|sign(ed|s)? (in|out)|microsoft account|\btray\b|versions page|servers page'),
    ('Chat', r'\bchat\b'),
    ('HUD', r'\bhud\b|fps counter|keystrokes|\bcps\b|minimap|armou?r|widget|crosshair|waypoint'),
    ('Menu', r'\bmenus?\b|\bcards?\b|\bbuttons?\b|\bswitches\b|\btheme\b|\baccent\b|\bmodules?\b|\bpresets?\b'),
    ('Performance', r'frame generation|\bfps\b|\bf11\b|refresh rate|performance|faster|smoother|stutter|memory|\blag\b'),
    ('Shader', r'shader|\bsky\b|\bsun\b|\bmoon\b|\bnights?\b|\bstars?\b|water|cloud|\bfog\b|lighting|shadow|'
               r'\brain\b|puddles?|portals?|reflect|mirror'),
    ('Fixes', r'\bfix|no longer|\bagain\b|crash|\bbug'),
    ('General', r''),
]
NAMES = {name.lower(): name for name, _ in SECTIONS}
# Shown before each section's name, so a section is easy to find at a glance.
EMOJI = {'Setup': '📦', 'Launcher': '🚀', 'Chat': '💬', 'HUD': '📊', 'Menu': '🎛️',
         'Performance': '⚡', 'Shader': '🌅', 'Fixes': '🔧', 'General': '✨'}


def notes_of(body):
    """The release's bullet lines, without their bullet."""
    lines = []
    for line in (body or '').splitlines():
        m = re.match(r'\s*[-*•]\s+(.+?)\s*$', line)
        if m:
            lines.append(m.group(1))
    return lines


def section_of(note):
    m = re.match(r'([A-Za-z ]{2,20}):\s+(.+)$', note)
    if m and m.group(1).strip().lower() in NAMES:
        return NAMES[m.group(1).strip().lower()], m.group(2)
    for name, words in SECTIONS:
        if not words or re.search(words, note, re.I):
            return name, note
    return 'General', note


def render(release):
    version = release['tag_name'].lstrip('v')
    grouped = {}
    for note in notes_of(release.get('body')):
        name, text = section_of(note)
        grouped.setdefault(name, []).append(text)
    if not grouped:
        grouped['General'] = ['Rime ' + version + ' is out.']
    fields = []
    for name, _ in SECTIONS:
        title = EMOJI[name] + ' ' + name
        chunk = ''
        for text in grouped.get(name, []):
            line = '• ' + text + '\n'
            if len(chunk) + len(line) > 1000:  # Discord's field limit is 1024
                fields.append({'name': title, 'value': chunk.rstrip(), 'inline': False})
                chunk = ''
            chunk += line
        if chunk:
            fields.append({'name': title, 'value': chunk.rstrip(), 'inline': False})
    return {
        'username': AGENT,
        'allowed_mentions': {'parse': []},
        'embeds': [{
            'title': 'Rime ' + version,
            'url': SITE + '/changelog.html',
            'description': 'Open Rime and it updates itself. New here? Early access is on [rimeclient.com](' + SITE + ').',
            'color': COLOUR,
            'fields': fields[:25],
            'timestamp': release.get('published_at'),
            'footer': {'text': 'Thanks for playing with Rime! • v' + version},
        }],
    }


def release_for(tag):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': AGENT}
    if os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    url = 'https://api.github.com/repos/' + REPO + '/releases/tags/' + tag
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return json.load(r)


def check(url):
    """The secret is a webhook that still posts to #changelog."""
    if not re.fullmatch(r'https://discord\.com/api/webhooks/\d+/[A-Za-z0-9._-]+', url or ''):
        raise RuntimeError('The webhook secret is missing or is not a Discord webhook address')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT}), timeout=30) as r:
        if json.load(r).get('channel_id') != CHANNEL:
            raise RuntimeError('The webhook posts to a different channel')


def send(url, payload):
    check(url)
    for attempt in range(4):
        req = urllib.request.Request(url + '?wait=true', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json', 'User-Agent': AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)['id']
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(min(float(json.loads(e.read()).get('retry_after', 1)), 30))
                continue
            raise RuntimeError('Discord refused the message (HTTP ' + str(e.code) + ')') from None
    raise RuntimeError('Discord kept rate-limiting the message')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    args = sys.argv[1:]
    dry = '--dry-run' in args
    args = [a for a in args if a != '--dry-run']
    tag = (args[0] if args else os.environ.get('TAG', '')).strip()
    if tag == 'check':
        check(os.environ.get('RIME_UPDATES_WEBHOOK'))
        print('The webhook secret works: it posts to #changelog. Nothing was posted.')
        return
    if not re.fullmatch(r'v?\d+(\.\d+){1,3}', tag):
        raise RuntimeError('Give a release tag such as v0.2.39')
    release = release_for(tag if tag.startswith('v') else 'v' + tag)
    if release.get('draft') or release.get('prerelease'):
        print('Skipped: ' + release['tag_name'] + ' is a draft or pre-release')
        return
    payload = render(release)
    if dry:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    print('Posted ' + release['tag_name'] + ' to #changelog; message ' + send(os.environ['RIME_UPDATES_WEBHOOK'], payload))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        # Never print the exception's text: it can contain the webhook address.
        message = str(e) if isinstance(e, RuntimeError) else type(e).__name__
        print('Not posted: ' + message)
        raise SystemExit(1)
