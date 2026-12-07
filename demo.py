import argparse
import json
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from delivery.http import serve_delivery
from edition.http import serve_edition
from wire import json_text, request_json, resource, running_server, server_url


@contextmanager
def running_services(directory, edition_port=0, delivery_port=0, **delivery_hooks):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        edition = stack.enter_context(serve_edition(directory / 'edition.sqlite3', edition_port))
        delivery = stack.enter_context(serve_delivery(directory / 'delivery.sqlite3', server_url(edition),
                                                      delivery_port, **delivery_hooks))
        edition.delivery_url = server_url(delivery)
        stack.enter_context(running_server(edition))
        stack.enter_context(running_server(delivery))
        yield server_url(edition), server_url(delivery)


def _call(base, path, body=None):
    status, result = request_json(base, path, body)
    if status != 200:
        raise RuntimeError(f'{path}: HTTP {status} {result}')
    return result


def _publish(edition, wall_id, base_id, edits, request_id):
    proof = _call(edition, '/proofs', {'wall_id': wall_id, 'base_id': base_id, 'edits': edits})
    return _call(edition, '/editions', {'wall_id': wall_id, 'proof_id': proof['proof_id'],
                                       'request_id': request_id})


def _take(delivery, sample, side):
    return _call(delivery, '/takes', {'sample_id': sample, 'side': side,
                                     'request_id': f'{sample}-{side}'})


def run_demo(edition, delivery, *, trace=True):
    fixture_path = Path(__file__).resolve().parent / 'examples' / 'mural.json'
    fixture = json.loads(fixture_path.read_text(encoding='utf-8'))
    registered = _call(edition, '/walls', fixture['wall'])
    wall_id = registered['wall_id']
    first = _publish(edition, wall_id, registered['base_id'], [], 'demo-publish-0')
    started, empty = fixture['samples']['started'], fixture['samples']['empty']
    for sample in (started, empty):
        _call(delivery, '/samples', {'wall_id': wall_id, 'sample_id': sample})
    left = _take(delivery, started, 'left')
    correction = _publish(edition, wall_id, first['edition_id'], fixture['correction'], 'demo-publish-1')
    old_right = _take(delivery, started, 'right')['panel']
    new_right = _take(delivery, empty, 'right')['panel']
    original_left = _call(delivery, resource('/takes', left['request_id']))
    report = _call(delivery, '/closings', {'sample_id': started})

    expected = {
        'old_right': {'rows': ['SU'], 'sources': {'seam': 'demo-wall:E0', 'right': 'demo-wall:E1'}},
        'empty_right': {'rows': ['TU'], 'sources': {'seam': 'demo-wall:E1', 'right': 'demo-wall:E1'}},
        'recovered_left': ['LS'],
    }
    actual = {
        'old_right': {key: old_right[key] for key in ('rows', 'sources')},
        'empty_right': {key: new_right[key] for key in ('rows', 'sources')},
        'recovered_left': original_left['panel']['rows'],
    }
    downstream_expected = {
        'rows': ['LSU'], 'sources': {'left': 'demo-wall:E0', 'seam': 'demo-wall:E0', 'right': 'demo-wall:E1'},
    }
    downstream_actual = {key: report[key] for key in ('rows', 'sources')}
    if (actual != expected or downstream_actual != downstream_expected or original_left != left
            or report['takes']['left'] != original_left or report['takes']['right']['panel'] != old_right):
        raise RuntimeError(f'Unexpected mural sample or closing: {actual}, {downstream_actual}')
    if trace:
        payload = {
            'case_id': 'v6',
            'input': {**fixture, 'first_edition': first['edition_id'], 'correction_edition': correction['edition_id']},
            'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['edition/release.py', 'edition/handoff.py', 'delivery/fulfillment.py',
                           'delivery/render.py', 'closing/reconcile.py', 'closing/assembly.py'],
            'oracle': '手算三列。A 首交留下 S，A 右独有列采用 U。B 首领用 T 和 U。A 去掉重复接缝拼成 LSU。',
        }
        print('POINTWISE_SCENARIO ' + json_text(payload))
    return report


def main():
    parser = argparse.ArgumentParser(description='Run the mural sampling services or demonstrate the public API')
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--edition-port', type=int)
    parser.add_argument('--delivery-port', type=int)
    args = parser.parse_args()
    if args.serve and args.data_dir is None:
        parser.error('--serve requires --data-dir')
    with ExitStack() as stack:
        directory = args.data_dir
        if directory is None:
            directory = stack.enter_context(TemporaryDirectory(prefix='mural-demo-'))
        edition_port = args.edition_port if args.edition_port is not None else (8765 if args.serve else 0)
        delivery_port = args.delivery_port if args.delivery_port is not None else (8766 if args.serve else 0)
        edition, delivery = stack.enter_context(running_services(directory, edition_port, delivery_port))
        if args.serve:
            print(json_text({'edition': edition, 'delivery': delivery}), flush=True)
            try:
                Event().wait()
            except KeyboardInterrupt:
                return
        else:
            run_demo(edition, delivery)


if __name__ == '__main__':
    main()
