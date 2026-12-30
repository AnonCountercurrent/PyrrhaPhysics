"""A sealed member is unreadable until both cloth outputs are published."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def stamp(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def flip(path):
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    return data


def test(exe, root):
    def run(mode, path, ok=True):
        proc = subprocess.run([str(exe), mode, str(path)], timeout=30, capture_output=True)
        assert (proc.returncode == 0) == ok, (mode, path, proc.returncode, proc.stderr)
        if not ok:
            assert proc.returncode == 1 and proc.stderr
        return proc.stderr

    def members(folder):
        return [folder / (letter * 32) for letter in 'abc']

    for mode, message in (('busy', b'already attempted'), ('cross', b'Layer separation'),
                          ('short', b'Incomplete layer output'), ('rest', b'rest pose changed'),
                          ('late', b'late cancel'), ('stop', b'cancelled after first seal'),
                          ('stepcross', b'step 4'), ('missing', b'out-of-order layer sample'),
                          ('stepfile', b'Incomplete layer separation record'),
                          ('recordstop', b'cancelled with substeps'), ('recordfile', b'Cannot read complete substep'),
                          ('before', b'invalid file size'), ('corrupt', b'Cannot read complete array')):
        folder = root / mode
        error = run(mode, folder, False)
        assert message in error, (mode, error)
        first, second, group = members(folder)
        assert not (group / 'complete.json').exists()
        for path in (first, second):
            run('play', path, False)
            run('read', path, False)
        if mode == 'busy':
            assert (second / 'output/saved').read_bytes() == b'prior'
            assert not (first / 'output').exists()
        if mode in ('late', 'stop'):
            assert (first / 'result.json').is_file()
            assert (second / 'result.json').exists() == (mode == 'late')

    recorded = root / "recorded"
    run("record", recorded)
    for member in members(recorded)[:2]:
        extra = member / "output/substeps.bin"
        meta = read(member / "result.json")["subframePositions"]
        assert extra.stat().st_size == meta["bytes"] and len(meta["indexHash"]) == 64
        run("inspect", member)
        run("play", member)
        data = extra.read_bytes()
        for offset in (0, 8, len(data)-1):
            extra.write_bytes(data[:offset] + bytes([data[offset] ^ 1]) + data[offset+1:])
            run("play", member, False)
            run("read", member, False)
        extra.write_bytes(data[:-1])
        run("play", member, False)
        extra.write_bytes(data)
        run("read", member)

    for mode, schema in (('bare', 5), ('mas', 6), ('samples', 5), ('good', 5)):
        folder = root / mode
        run(mode, folder)
        first, second, group = members(folder)
        mapping = group / 'mapping.json'
        receipt = group / 'complete.json'
        trace = group / 'layers.csv'
        assert read(receipt)['mappingHash'] == stamp(mapping)
        assert read(mapping)['gapHash'] == stamp(trace)
        if mode == 'samples':
            doc = read(mapping)
            assert doc['stepSamples'] == 10 and doc['stepMinimum']['step'] == 4
            assert doc['stepHash'] == stamp(group / 'substeps.csv')
            assert doc['stepMinimum']['distance'] < doc['minimum']['distance']
        with trace.open(newline='') as stream:
            gaps = list(csv.DictReader(stream))
        assert [int(row['frame']) for row in gaps] == [-2, -1, 0, 1]
        assert min(float(row['gap_m']) for row in gaps) == read(mapping)['minimum']['distance']
        for i, path in enumerate([first, second]):
            result = path / 'result.json'
            assert stamp(result) == read(receipt)['results'][i]
            assert read(result)['schemaVersion'] == 7
            assert read(result)['layers']['memberSchema'] == schema
            assert read(result)['jobId'] == read(mapping)['members'][i]['jobId'] == path.name
            assert read(result)['inputHash'] == read(path / 'job.json')['inputHash']
            run('read', path)
            run('play', path)
            run('inspect', path, mode != 'bare')

    def rejected():
        for path in (first, second):
            run('read', path, False)
            run('play', path, False)

    for path in (receipt, mapping, first / 'result.json', second / 'result.json',
                 second / 'output/positions.bin'):
        original = path.read_bytes()
        path.unlink()
        rejected()
        path.write_bytes(original[:-4])
        rejected()
        path.write_bytes(original)
    for path in (first / 'result.json', second / 'result.json', mapping):
        original = path.read_bytes()
        path.write_bytes(original + b' ')
        rejected()
        path.write_bytes(original)
    peer = second / 'result.json'
    other = members(root / 'mas')[1] / 'result.json'
    original = peer.read_bytes()
    peer.write_bytes(other.read_bytes())
    rejected()
    peer.write_bytes(original)
    for key, value in [('groupId', '../another'), ('index', -1), ('peerJob', first.name.upper()),
                       ('combinedInputHash', '0' * 64), ('memberSchema', 1)]:
        data = read(peer)
        data['layers'][key] = value
        peer.write_text(json.dumps(data), encoding='utf-8')
        rejected()
        peer.write_bytes(original)
    for key, value in [('inputHash', '1' * 64), ('clothId', 'other'), ('schemaVersion', 5),
                       ('topologyHash', '0' * 64), ('outputHash', '2' * 64)]:
        data = read(peer)
        data[key] = value
        peer.write_text(json.dumps(data), encoding='utf-8')
        rejected()
        peer.write_bytes(original)
    binary = second / 'output/positions.bin'
    data = flip(binary)
    for path in (first, second):
        run('read', path, False)
    run('play', first)
    run('play', second, False)
    binary.write_bytes(data)
    contact = first / 'output/contact.bin'
    data = flip(contact)
    run('read', first)
    run('play', first)
    run('inspect', first, False)
    run('inspect', second)
    contact.write_bytes(data)
    for path in (first, second):
        run('inspect', path)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    base = Path(sys.argv[2]) / 'data' if len(sys.argv) > 2 and sys.argv[2] else None
    if base:
        base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='Pyrrha 双层发布 ', dir=base) as directory:
        test(sys.argv[1], Path(directory))
