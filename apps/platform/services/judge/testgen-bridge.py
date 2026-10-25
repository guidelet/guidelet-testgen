"""JSON adapter to the installed Final_TestcaseGenerator Docker judge."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def run(request):
    root = Path(request['root']).resolve()
    sys.path.insert(0, str(root))
    from testgen.domain import Solution
    from testgen.runtime import RuntimeCatalog
    from testgen.docker_judge import DockerJudge
    from testgen.remote_judge import RemoteDockerJudge
    from testgen.retrying_judge import RetryingJudge, retry_setup
    from testgen.checker import checker_from_profile

    settings = json.loads((root / 'config/judge.json').read_text(encoding='utf-8'))
    mode = os.environ.get('TESTGEN_JUDGE_MODE', settings['mode'])
    if mode not in ('auto', 'local', 'remote'):
        raise ValueError('TESTGEN_JUDGE_MODE must be auto, local or remote')
    workspace = Path(__file__).resolve().parents[2] / 'work'
    workspace.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ktoxzjudge-docker-', dir=workspace) as tmp:
        work = Path(tmp)
        catalog_data = json.loads((root / 'config/runtimes.json').read_text(encoding='utf-8'))
        # Keep the public C++20 contract, using the same compiler image.
        cpp = dict(next(r for r in catalog_data['runtimes'] if r['id'] == 'cpp17'))
        cpp.update(id='cpp20', dialects=['C++20'], compile=cpp['compile'].replace('gnu++17', 'gnu++20'))
        catalog_data['runtimes'].append(cpp)
        (work / 'runtimes.json').write_text(json.dumps(catalog_data), encoding='utf-8')
        catalog = RuntimeCatalog(work / 'runtimes.json')
        limits = json.loads((root / 'config/sandbox.json').read_text(encoding='utf-8'))
        limits['run_timeout_seconds'] = max(.05, request['timeLimitMs'] / 1000)
        limits['memory'] = str(request['memoryLimitMb']) + 'm'
        (work / 'sandbox.json').write_text(json.dumps(limits), encoding='utf-8')
        local = False
        if mode != 'remote':
            try:
                probe = subprocess.run(['docker', 'info', '--format', '{{.OSType}}'], capture_output=True, text=True, timeout=15)
                local = probe.returncode == 0 and probe.stdout.strip() == 'linux'
            except (OSError, subprocess.TimeoutExpired):
                pass
            if mode == 'local' and not local:
                raise RuntimeError('Local Docker Linux engine unavailable')
        image = catalog.images['main']
        if local:
            if subprocess.run(['docker', 'image', 'inspect', image['tag']], capture_output=True).returncode:
                subprocess.run(['docker', 'build', '-t', image['tag'], '-f', str(root / 'docker' / image['dockerfile']), str(root / 'docker')], stdout=sys.stderr, stderr=sys.stderr, timeout=600, check=True)
            backend = DockerJudge(work / 'build', catalog, work / 'sandbox.json')
        else:
            backend = retry_setup(lambda: RemoteDockerJudge(work / 'build', os.environ.get('TESTGEN_JUDGE_HOST', settings['ssh_host']), catalog, work / 'sandbox.json'), label='remote Docker', max_attempts=settings['infra_max_attempts'], delay_seconds=settings['infra_retry_delay_seconds'])
            backend.ensure_images([image], root / 'docker')
        judge = RetryingJudge(backend, max_attempts=settings['infra_max_attempts'], delay_seconds=settings['infra_retry_delay_seconds'])
        language = request['language']
        if language not in ('cpp20', 'python3'):
            raise ValueError('Unsupported submission language')
        source = work / ('main.cpp' if language == 'cpp20' else 'main.py')
        source.write_text(request['source'], encoding='utf-8')
        solution = Solution('submission', '', 'C++' if language == 'cpp20' else 'Python', source, dialect='C++20' if language == 'cpp20' else 'Python3')
        compiled = judge.compile(solution)
        if compiled.verdict == 'CE':
            return {'compileError': compiled.stderr, 'results': []}
        if compiled.verdict != 'PASS':
            raise RuntimeError(compiled.stderr or compiled.verdict)
        checker = checker_from_profile({'kind': request['checkerType'].upper()})
        results = []
        for case in request['tests']:
            started = time.monotonic()
            result = judge.execute(solution, case['id'], case['input_text'])
            verdict = result.verdict
            if verdict == 'PASS':
                verdict = 'AC' if checker.accepts_case(result.actual, case['expected_output'], case['input_text']) else 'WA'
            if verdict not in ('AC', 'WA', 'RE', 'TLE'):
                raise RuntimeError(result.stderr or verdict)
            results.append({'id': case['id'], 'verdict': verdict, 'stdout': result.actual, 'stderr': result.stderr, 'elapsedMs': round((time.monotonic() - started) * 1000)})
        return {'results': results, 'backend': 'local' if local else 'remote'}


if __name__ == '__main__':
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(json.dumps(run(json.load(sys.stdin)), ensure_ascii=False))
    except Exception as error:
        print(json.dumps({'error': str(error)}))
        sys.exit(1)
