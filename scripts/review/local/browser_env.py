"""Local Chromium font setup. Do not depend on an old installation or the host's fonts."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import tarfile
from xml.sax.saxutils import escape

from .cloud_instance import PACKAGE, verified_bundle
from .isolated import ROOT
from .scratch import temporary

FONT = 'core/fonts/NotoSansSC-Regular.ttf'


def font_source(directory, cloud=None):
    explicit = os.environ.get('LAB_TEST_CJK_FONT')
    if explicit or cloud:
        return Path(explicit).resolve(strict=True) if explicit else cloud / FONT

    if not os.environ.get('LAB_TEST_NEXTCLOUD') and not (ROOT / 'target/tools' / PACKAGE).is_file():
        return None
    # The portal can run first, before the Cloud instance is unpacked.
    with verified_bundle() as source, tarfile.open(fileobj=source, mode='r|bz2') as archive:
        for entry in archive:
            if entry.name == 'nextcloud/' + FONT and entry.isfile():
                path = directory / Path(FONT).name
                with archive.extractfile(entry) as stream, path.open('xb') as output:
                    shutil.copyfileobj(stream, output)
                return path
    raise RuntimeError('Missing Chinese font in the pinned Nextcloud archive')


@contextmanager
def browser_environment(base, cloud=None, *, font=None):
    env = base.copy()
    if os.environ.get('LAB_BROWSER_DEPS'):
        env['LAB_BROWSER_DEPS'] = str(Path(os.environ['LAB_BROWSER_DEPS']).resolve())
    with temporary('lab-fonts-') as work:
        root = Path(work)
        fonts = root / 'fonts'
        fonts.mkdir()
        source = font or font_source(root, cloud)
        if source:
            (fonts / source.name).symlink_to(source.resolve(strict=True))
            env['LAB_BROWSER_CJK'] = '1'
        # The bundled Chromium defaults to a private directory with only Latin fonts.
        config = root / 'fonts.conf'
        config.write_text(f"""<fontconfig>
  <dir>{escape(str(fonts))}</dir>
  <dir>/usr/share/fonts</dir>
  <dir>/usr/local/share/fonts</dir>
  <dir>/tmp/fonts</dir>
  <cachedir>{escape(str(root / 'cache'))}</cachedir>
</fontconfig>
""")
        env.update(FONTCONFIG_PATH=work, FONTCONFIG_FILE=str(config))
        yield env
