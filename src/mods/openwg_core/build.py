import json
import re
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZIP_STORED, ZipFile


SOURCE = Path(__file__).resolve().parent
IDENTIFIER = 'net.openwg.fix.battleresultscache'
SCRIPT = 'scripts/client/gui/mods/mod_battle_results_cache_fix.py'


def build(root):
    metadata = json.loads((SOURCE / 'mod.json').read_text(encoding='utf-8'))
    client_version = re.search(r'v\.(\d+(?:\.\d+){3})', (root / 'version.xml').read_text()).group(1)
    folder = root / 'build' / 'mods' / client_version / 'net.openwg'
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / '{}_{}.wotmod'.format(IDENTIFIER, metadata['version'])
    package_meta = ElementTree.Element('root')
    for key, value in (
        ('id', IDENTIFIER),
        ('version', metadata['version']),
        ('name', 'OpenWG Battle Results Cache Fix'),
        ('description', 'Caches battle results and resolves pending requests.'),
    ):
        ElementTree.SubElement(package_meta, key).text = value
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        staged = Path(staging)
        compiled = staged / 'cache.pyc'
        subprocess.run([
            str(root / 'py27_dist' / 'python.exe'), '-B', '-c',
            'import py_compile,sys; py_compile.compile(sys.argv[1],sys.argv[2],sys.argv[3],doraise=True)',
            str(SOURCE / Path(SCRIPT).name), str(compiled), SCRIPT,
        ], check=True)
        package = staged / output.name
        with ZipFile(package, 'w', ZIP_STORED) as archive:
            archive.writestr('meta.xml', ElementTree.tostring(package_meta, encoding='utf-8'))
            archive.write(compiled, 'res/' + SCRIPT + 'c')
            archive.write(SOURCE / 'LICENSE', 'LICENSE')
        with ZipFile(package) as archive:
            if archive.testzip() is not None:
                raise ValueError('Corrupt OpenWG cache package')
        package.replace(output)
    return output


if __name__ == '__main__':
    print(build(Path.cwd()))
