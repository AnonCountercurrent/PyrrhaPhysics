"""Run the joint worker against two independent captures and a one-mesh reference."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time
from uuid import uuid4

from layer_run import distance, execute, read, stamp


IDS = ('b' * 32, 'a' * 32)
GROUP = 'c' * 32
FIELDS = ('jobId', 'clothId', 'topologyHash', 'inputHash')


def prepare(opt, path, mode):
    root = path / 'cache' / 'pyrrha'
    root.mkdir(parents=True)
    subprocess.run([str(opt.core), mode, str(root)], check=True, timeout=60)
    group = root / GROUP
    group.mkdir()
    members = []
    for job in reversed(IDS):
        info = read(root / job / 'job.json')
        members.append({key: info[key] for key in FIELDS})
    with (group / 'pair.json').open('x') as stream:
        json.dump(dict(schemaVersion=1, groupId=GROUP, members=members), stream)
    return group


def command(opt, group):
    return [str(opt.worker), 'layers', '--job', str(group / 'pair.json')]


def declined(opt, args):
    proc = subprocess.run(args, env=opt.env, capture_output=True, timeout=30)
    assert proc.returncode == 1, (args, proc.returncode, proc.stderr)


def member_paths(group):
    return [group.parent / job for job in IDS]


def run(opt, group, expected=0, during=None):
    with (group / 'engine.log').open('xb') as log:
        with subprocess.Popen(command(opt, group), env=opt.env, stdout=log, stderr=subprocess.STDOUT) as proc:
            if during:
                deadline = time.monotonic() + 60
                while proc.poll() is None and time.monotonic() < deadline:
                    try:
                        status = read(group / 'status.json')
                    except OSError:
                        status = {}
                    if status.get('phase') == 'processing':
                        during(group)
                        break
                    time.sleep(.005)
                else:
                    raise RuntimeError('No processing state at ' + str(group))
            code = proc.wait(timeout=240)
    if code != expected:
        print((group / 'engine.log').read_bytes()[-1500:].decode('utf-8', 'replace'))
        raise RuntimeError('Unexpected exit {} at {}'.format(code, group))
    status = read(group / 'status.json')
    assert status['phase'] == ('complete', 'failed', 'cancelled')[expected]
    assert (group / 'complete.json').exists() == (code == 0)
    if code:
        for member in member_paths(group):
            assert not (member / 'result.json').exists()
    return status


def samples(path):
    return list(struct.iter_unpack('<3f', (path / 'output' / 'positions.bin').read_bytes()))


def trace(group, mapping, frames):
    substeps = mapping['substeps']
    assert mapping['stepSamples'] == 217
    assert substeps * (frames - 1) == 216
    rows = {}
    for name, field, axis, minimum, count in (
            ('substeps', 'stepHash', 'step', 'stepMinimum', 217),
            ('layers', 'gapHash', 'frame', 'minimum', frames)):
        path = group / (name + '.csv')
        assert stamp(path) == mapping[field]
        with path.open(newline='') as stream:
            data = list(csv.DictReader(stream))
        assert [int(row[axis]) for row in data] == list(range(count))
        values = []
        for row in data:
            gap = float(row['gap_m'])
            a, b = int(row['first_face']), int(row['second_face'])
            assert math.isfinite(gap) and gap >= .001 - .000001 and 0 <= a < 128 and 0 <= b < 72
            values.append((gap, a, b))
        rows[name] = values
        closest = min(range(count), key=lambda i: values[i][0])
        gap, a, b = values[closest]
        assert mapping[minimum] == {axis: closest, 'distance': gap, 'firstFace': a, 'secondFace': b}
    assert rows['substeps'][::substeps] == rows['layers']
    assert rows['layers'][0][0] == mapping['initialGap']
    return 1000 * mapping['stepMinimum']['distance']


def success(opt, group, shared=False):
    def competition(folder):
        # The group and both members must already be claimed.
        declined(opt, command(opt, folder))
        for member in member_paths(folder) + [folder / 'simulation']:
            declined(opt, [str(opt.worker), 'run', '--job', str(member / 'job.json')])
        other = folder.parent / ('d' * 32)
        other.mkdir()
        doc = read(folder / 'pair.json')
        doc['groupId'] = other.name
        (other / 'pair.json').write_text(json.dumps(doc))
        declined(opt, command(opt, other))
        assert read(other / 'status.json')['phase'] == 'failed'
        assert not (other / 'complete.json').exists()
    status = run(opt, group, during=None if shared else competition)
    frames = 37 if shared else 217
    assert status['total'] == status['completed'] == frames
    receipt = read(group / 'complete.json')
    mapping = read(group / 'mapping.json')
    assert stamp(group / 'mapping.json') == receipt['mappingHash']
    assert mapping['combinedInputHash'] == read(group / 'simulation' / 'job.json')['inputHash']
    assert not (group / 'simulation' / 'result.json').exists()
    assert [m['jobId'] for m in mapping['members']] == list(IDS)
    assert [m['vertexBase'] for m in mapping['members']] == [0, 81]
    assert [m['faceBase'] for m in mapping['members']] == [0, 128]
    assert [m['channelBase'] for m in mapping['members']] == [0, 1]
    assert [m['clothId'] for m in mapping['members']] == ['inner', 'outer']
    gap = trace(group, mapping, frames)
    assert 1 <= gap < 2
    a, b = member_paths(group)
    for index, member in enumerate([a, b]):
        subprocess.run([str(opt.core), 'verify', str(member)], check=True, timeout=60)
        result = read(member / 'result.json')
        assert result['schemaVersion'] == 7 and result['layers']['index'] == index
        assert result['layers']['memberSchema'] == (6 if shared else 5)
        assert result['layers']['groupId'] == GROUP
        assert result['layers']['peerJob'] == IDS[1-index]
        assert stamp(member / 'result.json') == receipt['results'][index]
        assert stamp(member / 'output/positions.bin') == result['outputHash']
        assert len(samples(member)) == frames * (81, 49)[index]
    summary = dict(receipt=stamp(group / 'complete.json'), combinedInputHash=mapping['combinedInputHash'],
                   results=receipt['results'], frames=frames, stepSamples=mapping['stepSamples'],
                   minimumMm=gap, step=mapping['stepMinimum']['step'], frameMinMm=1000*mapping['minimum']['distance'])
    if shared:
        summary['contact'] = stamp(a / 'output/contact.bin')
        assert summary['contact'] == stamp(b / 'output/contact.bin')
        assert len((group / 'simulation/contact.csv').read_text().splitlines()) == 217
    else:
        ref = group.parent / 'press'
        execute(ref, opt.worker, opt.runtime)
        expected = samples(ref)
        inner, outer = samples(a), samples(b)
        assert len(expected) == 130 * frames
        errors = []
        for i in range(frames):
            both = inner[i*81:(i+1)*81] + outer[i*49:(i+1)*49]
            errors.extend(1000 * distance(value, expected[i*130+j]) for j, value in enumerate(both))
        assert max(errors) < .01 and all(math.isfinite(d) for d in errors)
        summary.update(peakMm=max(errors), p95Mm=sorted(errors)[int(.95*len(errors))], points=len(errors),
                       reference=stamp(ref/'result.json'))
    before = {p: stamp(p) for p in (group/'complete.json', group/'status.json', a/'result.json', b/'result.json')}
    declined(opt, command(opt, group))
    assert all(stamp(p) == h for p, h in before.items())
    return summary



def failures(opt, root):
    outcomes = {}
    for mode in ('extra', 'path', 'foreign', 'reused', 'mutated', 'cancel', 'interrupt', 'replace',
                 'miss', 'missOuter'):
        group = prepare(opt, root / mode, mode if mode.startswith('miss') else 'members')
        source = group / 'pair.json'
        request = read(source)
        first, second = member_paths(group)
        outside = group.parent.parent / ('e' * 32)
        if mode == 'extra':
            declined(opt, [str(opt.diagnostic), 'layers', '--job', str(source)])
            assert not (group / 'worker.log').exists()
            request['members'][0]['directory'] = str(outside)
        elif mode == 'path':
            outside.mkdir()
            (outside / 'keep').write_bytes(b'intact')
            request['members'][1]['jobId'] = '../' + outside.name
        elif mode == 'foreign':
            request['groupId'] = 'd' * 32
        elif mode == 'reused':
            (second / 'worker.log').write_bytes(b'prior')
        elif mode == 'mutated':
            request['members'][0]['inputHash'] = '1' * 64
        elif mode == 'cancel':
            (group / 'cancel.request').touch()
        source.write_text(json.dumps(request))
        def change(folder):
            if mode == 'interrupt':
                (folder / 'cancel.request').touch()
            else:
                request['members'][0]['clothId'] = 'replaced'
                source.write_text(json.dumps(request))
        status = run(opt, group, 2 if mode in ('cancel', 'interrupt') else 1,
                     change if mode in ('interrupt', 'replace') else None)
        outcomes[mode] = status
        if mode == 'path':
            assert [f.name for f in outside.iterdir()] == ['keep']
            assert (outside / 'keep').read_bytes() == b'intact'
        if mode == 'reused':
            assert (second / 'worker.log').read_bytes() == b'prior'
            assert not (first / 'worker.log').exists()
        if mode in ('extra', 'path', 'foreign', 'mutated', 'cancel'):
            assert all(not (d / 'worker.log').exists() for d in [first, second])
        if mode == 'replace':
            assert 'changed during simulation' in status['message']
        if mode.startswith('miss'):
            detail = json.loads(subprocess.check_output(
                [str(opt.core), 'failure', str(group / 'simulation')], timeout=60))
            assert detail['step'] == 11 and detail['substeps'] == 6
            base, cloth, count = (128, 'outer', 72) if mode == 'missOuter' else (0, 'inner', 128)
            for role in ('target', 'proxy'):
                local = detail['colliders'][0][role]['clothFace'] - base
                assert 0 <= local < count
                assert 'nearest to {}: {} face {}'.format(role, cloth, local) in status['message']
            assert 'Layer gap' in status['message']
            outcomes[mode + 'Error'] = detail
            if opt.review:
                import layer_review
                layer_review.check(opt.review, group, detail, int(mode == 'missOuter'))
        declined(opt, command(opt, group))
    return outcomes


def exercise(opt, root):
    paths = opt.runtime.read_text().splitlines()
    assert len(paths) == 3 and all(Path(p).is_dir() for p in paths)
    opt.env = os.environ.copy()
    opt.env['PATH'] = os.pathsep.join(paths + [str(Path(paths[-1])/'x64'), opt.env['PATH']])
    report = dict(schema=1, worker=stamp(opt.worker), core=stamp(opt.core))
    for mode in ('members', 'shared'):
        group = prepare(opt, root / mode, mode)
        report[mode] = success(opt, group, mode == 'shared')
        print(mode, report[mode], flush=True)
    report['failures'] = failures(opt, root)
    assert stamp(opt.worker) == report['worker'] and stamp(opt.core) == report['core']
    with (root / 'report.json').open('x') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    print(root.name, stamp(root / 'report.json'))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser()
    for name in ('core', 'worker', 'diagnostic', 'runtime', 'project'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--review', type=Path)
    parser.add_argument('--keep', action='store_true')
    opt = parser.parse_args()
    base = opt.project / 'data' if (opt.project / 'workspace.mel').is_file() else None
    if opt.keep:
        assert base
        root = base / ('joint-worker-' + uuid4().hex[:8])
        root.mkdir()
        print(root.name, flush=True)
        exercise(opt, root.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix='Pyrrha 联合 CUDA ', dir=base) as tmp:
            exercise(opt, Path(tmp).resolve())
