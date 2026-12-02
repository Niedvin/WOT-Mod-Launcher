from __future__ import print_function

import argparse
import hashlib
import imp
import os
import py_compile
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from xml.etree import ElementTree


SOURCE = os.path.dirname(os.path.abspath(__file__))
MOD_ID = 'ua.early_spot'
ENTRY = 'res/scripts/client/gui/mods/mod_early_spot.pyc'
PANEL_COLORS = (('confirmed', (255, 106, 101)), ('isps', (255, 155, 85)), ('prediction', (255, 220, 134)))


def png_chunk(name, data):
    payload = name + data
    return struct.pack('!I', len(data)) + payload + struct.pack('!I', zlib.crc32(payload) & 0xffffffff)


def panel_texture(color):
    width, height = 64, 8
    header = struct.pack('!IIBBBBB', width, height, 8, 6, 0, 0, 0)
    accent = struct.pack('4B', color[0], color[1], color[2], 255)
    background = struct.pack('4B', 15, 20, 27, 232)
    rows = ('\0' + accent + background * (width - 1)) * height
    return '\x89PNG\r\n\x1a\n' + png_chunk('IHDR', header) + png_chunk('IDAT', zlib.compress(rows)) + png_chunk('IEND', '')


def game_root():
    root = os.getcwd()
    if os.path.isfile(os.path.join(root, 'version.xml')):
        return root
    root = SOURCE
    while not os.path.isfile(os.path.join(root, 'version.xml')):
        parent = os.path.dirname(root)
        if parent == root:
            raise IOError('World of Tanks version.xml was not found')
        root = parent
    return root


def replace(source, target):
    backup = target + '.previous'
    if os.path.exists(backup):
        raise IOError('Unresolved previous build at ' + backup)
    existed = os.path.exists(target)
    if existed:
        os.rename(target, backup)
    try:
        os.rename(source, target)
    except OSError:
        if existed:
            os.rename(backup, target)
        raise
    if existed:
        os.unlink(backup)


def build(install):
    if sys.version_info[:2] != (2, 7):
        raise RuntimeError('Build with py27_dist/python.exe')
    root = game_root()
    version_xml = ElementTree.parse(os.path.join(root, 'version.xml'))
    version = re.search(r'\bv\.(\d+(?:\.\d+){3})\b', version_xml.findtext('version')).group(1)
    if version != '2.4.2.1' or version_xml.findtext('meta/realm').strip() != 'EU':
        raise ValueError('This build targets World of Tanks EU 2.4.2.1')
    if install:
        processes = subprocess.check_output([
            'powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
            'Get-Process | Where-Object ProcessName -eq WorldOfTanks | Select-Object -ExpandProperty Id',
        ])
        if processes.strip():
            raise RuntimeError('Close World of Tanks before installing')

    meta = os.path.join(SOURCE, 'meta.xml')
    props = ElementTree.parse(meta)
    assert props.findtext('id') == MOD_ID
    filename = '%s_%s.wotmod' % (MOD_ID, props.findtext('version'))
    directory = os.path.join(root, 'build', 'mods', version)
    if not os.path.isdir(directory):
        os.makedirs(directory)
    target = os.path.join(directory, filename)
    script = os.path.join(SOURCE, 'mod_early_spot.py')
    temporary = tempfile.mkdtemp(prefix='early-spot-', dir=directory)
    try:
        bytecode = os.path.join(temporary, 'mod_early_spot.pyc')
        py_compile.compile(script, bytecode, ENTRY[4:-1], doraise=True)
        pending = os.path.join(temporary, filename)
        with zipfile.ZipFile(pending, 'w', zipfile.ZIP_STORED) as package:
            for member, path in (('meta.xml', meta), (ENTRY, bytecode), ('source/mod_early_spot.py', script)):
                with open(path, 'rb') as stream:
                    package.writestr(zipfile.ZipInfo(member), stream.read())
            for name, color in PANEL_COLORS:
                entry = zipfile.ZipInfo('res/gui/maps/early_spot/%s.png' % name)
                package.writestr(entry, panel_texture(color))
        with zipfile.ZipFile(pending) as package:
            assert package.testzip() is None
            assert package.read(ENTRY)[:4] == imp.get_magic()
        replace(pending, target)
    finally:
        shutil.rmtree(temporary)

    if install:
        live = os.path.join(root, 'mods', version, filename)
        pending = live + '.pending'
        shutil.copyfile(target, pending)
        try:
            replace(pending, live)
        finally:
            if os.path.exists(pending):
                os.unlink(pending)
        print('Installed', live)
    print('Built', target)
    with open(target, 'rb') as stream:
        print('SHA256', hashlib.sha256(stream.read()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--install', action='store_true')
    build(parser.parse_args().install)
