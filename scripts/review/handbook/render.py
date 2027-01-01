"""Render classroom instructions and a self-contained preview from the same run."""

from base64 import b64encode
from hashlib import sha256
import json
import os
import subprocess

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from local.browser_env import browser_environment
from .printing import check_pdf, print_font
from .sources import HERE, regular

PORTAL = 'https://coder.lab.apple1ab.site/lab/'
CLOUD = 'https://cloud.lab.apple1ab.site/'
URLS = {
    'home': PORTAL, 'users': PORTAL + 'admin/users', 'project': PORTAL + 'storage',
    'new': PORTAL + 'workspaces/new', 'workspaces': PORTAL + 'workspaces',
    'training': PORTAL + 'training', 'resources': PORTAL + 'resources',
    'submit': PORTAL + 'training/new', 'example': PORTAL + 'training/new?example=linear',
    'gpu': PORTAL + 'admin/gpu', 'cloud': CLOUD, 'papers': CLOUD + 'apps/lab_papers/',
}
AUDIENCES = {
    'student': ('学生', '学生上手图解'),
    'advisor': ('导师', '导师速查'),
    'admin': ('管理员', '管理员速查'),
}


def render(output, folder, photo, date, record, client):
    env = Environment(
        loader=FileSystemLoader(HERE), undefined=StrictUndefined, autoescape=select_autoescape(['html']),
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
    )
    pages = json.loads((HERE / 'pages.json').read_text())
    scenes = json.loads((HERE / 'scenes.json').read_text())
    roles = {role: [] for role, _ in AUDIENCES.values()}
    for i, scene in enumerate(scenes, start=1):
        scene['index'] = f'{i:02}'
        roles[scene['role']].append(scene)
    if [s for group in roles.values() for s in group] != scenes or len({s['id'] for s in scenes}) != len(scenes):
        raise ValueError('场景必须有唯一编号并按读者分组排列')
    script = (HERE / 'preview.js').read_text()
    preview = env.get_template('preview.html').render(
        roles=roles, scenes=scenes, photo=photo, date=date, css=(HERE / 'preview.css').read_text(), script=script,
        fingerprint=b64encode(sha256(script.encode()).digest()).decode('ascii'),
    )
    (folder / 'preview.html').write_text(preview)
    output['preview.html'] = preview.encode()
    intro = env.get_template('introduction.txt').render(
        year=date.year, month=date.month, day=date.day, count=len(scenes), groups=len(record['groups']),
        revision=record['revision'], client=client,
    )
    output['先读我.txt'] = intro.encode()

    guide = env.get_template('guide.html')
    css = (HERE / 'guide.css').read_text()
    books = {}
    for name, (role, title) in AUDIENCES.items():
        stem = name + '-guide'
        books[stem] = len(pages[name])
        html = guide.render(pages=pages[name], role=title, css=css, urls=URLS, date=date, photo=photo)
        (folder / (stem + '.html')).write_text(html)
        output[f'{role}/{stem}.html'] = html.encode()
    with browser_environment(os.environ, font=print_font(folder)) as browser:
        subprocess.run(
            ['node', HERE / 'verify.cjs', folder, str(len(scenes)), json.dumps(books)],
            check=True, env=browser, timeout=120,
        )
    for name, (role, _) in AUDIENCES.items():
        filename = name + '-guide.pdf'
        data = regular(folder / filename, 8 * 1024 * 1024)
        check_pdf(data, pages[name], URLS)
        output[f'{role}/{filename}'] = data
