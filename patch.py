import json, os, plistlib, struct, sys, zipfile

src, out = sys.argv[1], sys.argv[2]
LOAD = b'@executable_path/Frameworks/NuvioZoom.dylib\0'

def patch(data):
    d = bytearray(data)
    magic, _, _, _, ncmds, size = struct.unpack_from('<6I', d)
    assert magic == 0xfeedfacf, 'not a thin 64-bit binary'
    assert LOAD not in d[:32 + size], 'already patched'
    for needed in (b'MPVPlayerBridgeImpl', b'setResizeModeMode:', b'MPVPlayerViewController'):
        assert needed in d, 'player code changed, missing %r' % needed
    n = (24 + len(LOAD) + 7) // 8 * 8
    cmd = (struct.pack('<6I', 0xc, n, 24, 2, 0x10000, 0x10000) + LOAD).ljust(n, b'\0')
    start = 32 + size
    assert d[start:start + n] == bytes(n), 'no room in header'
    d[start:start + n] = cmd
    struct.pack_into('<2I', d, 16, ncmds + 1, size + n)
    return bytes(d)

with zipfile.ZipFile(src) as a, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as b:
    app = next(n.split('/')[1] for n in a.namelist() if n.startswith('Payload/') and '.app/' in n)
    main = 'Payload/%s/%s' % (app, app[:-4])
    a.getinfo(main)
    for info in a.infolist():
        data = a.read(info)
        if info.filename == main:
            data = patch(data)
        b.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    extra = zipfile.ZipInfo('Payload/%s/Frameworks/NuvioZoom.dylib' % app)
    extra.create_system = 3
    extra.external_attr = 0o100755 << 16
    b.writestr(extra, open('NuvioZoom.dylib', 'rb').read(), compress_type=zipfile.ZIP_DEFLATED)
print('patched', out)

# add this version to the SideStore/AltStore source
if len(sys.argv) > 3:
    url, date = sys.argv[3], sys.argv[4]
    with zipfile.ZipFile(out) as z:
        p = plistlib.loads(z.read('Payload/%s/Info.plist' % app))
    owner = os.environ['GITHUB_REPOSITORY'].split('/')[0]
    try:
        source = json.load(open('apps.json'))
    except FileNotFoundError:
        source = {'name': 'Nuvio Zoom', 'identifier': 'io.github.%s.nuviozoom' % owner.lower(), 'apps': [{
            'name': 'Nuvio Zoom', 'developerName': owner,
            'localizedDescription': 'Nuvio Enhanced with zoom and position controls.',
            'iconURL': 'https://github.com/%s.png' % owner, 'versions': []}]}
    entry = source['apps'][0]
    entry['bundleIdentifier'] = p['CFBundleIdentifier']
    entry['appPermissions'] = {'entitlements': [], 'privacy': {
        k: v for k, v in p.items() if k.endswith('UsageDescription')}}
    new = {'version': p['CFBundleShortVersionString'], 'buildVersion': p['CFBundleVersion'],
           'date': date, 'downloadURL': url, 'size': os.path.getsize(out),
           'minOSVersion': p.get('MinimumOSVersion', '16.0')}
    if os.path.exists('notes.md'):
        new['localizedDescription'] = open('notes.md', encoding='utf-8').read().strip()
    old = [v for v in entry['versions'] if v['downloadURL'] != url]
    entry['versions'] = sorted(old + [new], key=lambda v: v['date'], reverse=True)
    json.dump(source, open('apps.json', 'w'), indent=2)
