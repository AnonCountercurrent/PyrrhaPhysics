"""Read a failed pair through the public review CLI. Only touch private test captures."""
import json
import subprocess

from layer_run import read, stamp


def ask(exe, manifest, action='contact-failure', request=None, code=0, stop=None):
    command = [str(exe), action, '--input', str(manifest)]
    if stop:
        command.extend(['--cancel-file', str(stop)])
    raw = None if request is None else json.dumps(request).encode('ascii')
    proc = subprocess.run(command, input=raw, capture_output=True, timeout=30)
    assert proc.returncode == code, (command, proc.returncode, proc.stdout[-300:], proc.stderr[-300:])
    doc = json.loads(proc.stdout.splitlines()[-1])
    assert doc['phase'] == ('complete', 'failed', 'cancelled')[code]
    if code:
        assert not any(name in doc for name in ('failure', 'layers', 'gap', 'section'))
    return doc


def identity(exe, path, report, layer):
    # The request puts outer first, while the combined stream begins with inner.
    rec = ask(exe, path)
    assert rec['failure'] == report
    info = rec['layers']
    assert info['requestSha256'] == stamp(path) and info['groupId'] == path.parent.name
    assert info['combinedInputHash'] == report['inputHash']
    assert info['combinedTopologyHash'] == report['topologyHash']
    jobs = info['members']
    assert [j['clothId'] for j in jobs] == ['inner', 'outer']
    assert [j['vertexBase'] for j in jobs] == [0, 81]
    assert [j['faceBase'] for j in jobs] == [0, 128]
    assert [j['faceCount'] for j in jobs] == [128, 72]
    assert [j['channelBase'] for j in jobs] == [0, 1]
    for declared, actual in zip(reversed(read(path)['members']), jobs):
        assert all(actual[key] == value for key, value in declared.items())
    rejected = report['colliders'][report['failedIndex']]
    for key in ('target', 'proxy'):
        local = rejected[key]['clothFace'] - jobs[layer]['faceBase']
        assert 0 <= local < jobs[layer]['faceCount']
        assert info[key] == dict(member=layer, face=local)
    gap = info['gap']
    assert gap['mm'] > 1 and 0 <= gap['firstFace'] < 128 and 0 <= gap['secondFace'] < 72
    single = ask(exe, path.parent / 'simulation' / 'job.json')
    assert single == {k: v for k, v in rec.items() if k != 'layers'}
    opts = dict(schemaVersion=1, groupId=info['groupId'], requestSha256=info['requestSha256'],
                inputHash=report['inputHash'], jobId=report['jobId'], recordSha256=rec['recordSha256'],
                colliderId=rejected['id'], mode='target', radiusMm=100, angleDegrees=45)
    cut = ask(exe, path, 'contact-section', opts)
    assert cut['layers'] == info and cut['failure'] == report and cut['section']['options'] == opts
    assert cut['section']['surfaces'][0]['lines']
    for name in ('groupId', 'requestSha256', 'jobId', 'inputHash', 'recordSha256'):
        ask(exe, path, 'contact-section', dict(opts, **{name: 'changed'}), 1)
    for name in ('groupId', 'requestSha256'):
        ask(exe, path, 'contact-section', {k: v for k, v in opts.items() if k != name}, 1)
    ask(exe, path, code=2, stop=path)
    return opts


def invalid(exe, path, options):
    group = path.parent
    folder = group / 'simulation'
    first, second = [group.parent / v['jobId'] for v in read(path)['members']]
    original = path.read_bytes()
    request = read(path)

    def corrupt(file, change):
        assert file.is_file()
        data = file.read_bytes()
        try:
            file.write_bytes(change(data))
            ask(exe, path, code=1)
        finally:
            file.write_bytes(data)

    for file in (first / 'input' / 'samples.bin', second / 'input' / 'motion.bin',
                 second / 'input' / 'triangles.bin', first / 'input' / 'targets.bin',
                 folder / 'input' / 'strengths.bin', folder / 'contact-failure.bin',
                 first / 'worker.log', folder / 'worker.log'):
        corrupt(file, lambda raw: raw[:-1] + bytes([raw[-1] ^ 1]))
    for file in (group / 'status.json', folder / 'status.json'):
        for name, value in [('phase', 'complete'), ('completed', 3), ('message', 'no detail')]:
            corrupt(file, lambda raw: json.dumps(dict(json.loads(raw), **{name: value})).encode())
    for file in (group / 'complete.json', group / 'mapping.json', group / 'cancel.request',
                 folder / 'result.json', first / 'result.json', second / 'result.json'):
        with file.open('xb') as stream:
            stream.write(b'{}')
        try:
            ask(exe, path, code=1)
        finally:
            file.unlink()
    for field, value in [('jobId', '../bad'), ('jobId', second.name), ('topologyHash', 'a'*64),
                         ('inputHash', 'b'*64), ('clothId', 'aliased'), ('unexpected', 1)]:
        def change(raw):
            doc = json.loads(raw)
            doc['members'][0][field] = value
            return json.dumps(doc).encode()
        corrupt(path, change)
    corrupt(path, lambda raw: b'{"schemaVersion": 1, ' + raw[1:])
    corrupt(path, lambda raw: json.dumps(dict(request, groupId='d'*32)).encode())
    # Reordering a valid request cannot change the physical order. It does
    # invalidate an old view's pinned digest, even for identical job inputs.
    try:
        request['members'].reverse()
        path.write_text(json.dumps(request))
        assert ask(exe, path)['layers']['members'][0]['clothId'] == 'inner'
        ask(exe, path, 'contact-section', options, 1)
    finally:
        path.write_bytes(original)


def check(exe, group, error, layer):
    path = group / 'pair.json'
    tracked = [p for p in group.parent.rglob('*') if p.is_file() and 'engine' not in p.parts]
    before = {p: (stamp(p), p.stat().st_mtime_ns) for p in tracked}
    options = identity(exe, path, error, layer)
    assert before == {p: (stamp(p), p.stat().st_mtime_ns) for p in tracked}
    invalid(exe, path, options)
    assert identity(exe, path, error, layer) == options
    assert all(stamp(p) == original[0] for p, original in before.items())
    assert not (group / 'complete.json').exists()
