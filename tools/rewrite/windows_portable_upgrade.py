"""Exercise the v4.0.2 to installed v5 migration on a disposable Windows x64 runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import zipfile

OLD_SHA = '6f23ff77260204aaf44a9026dec62cd9dcdafa4de3478710c07a52ce6ce14f64'
BASE = 'https://github.com/Eric-Hou1997/Tech-Card-Manager/releases/download'
ROOT = Path(__file__).resolve().parents[2]


def wait(predicate, message, timeout=120):
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        if predicate():
            return
        time.sleep(.25)
    raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(work, packages):
    name = 'TCM-v4.0.2-Windows-x64-EXE.zip'
    archive = work / name
    subprocess.run(['curl.exe', '-fsSL', '--retry', '3', '-o', str(archive), f'{BASE}/v4.0.2/{name}'], check=True)
    assert digest(archive) == OLD_SHA
    portable = work / '旧目录 Old Portable'
    with zipfile.ZipFile(archive) as z:
        z.extract('Tech-Card-Manager.exe', portable)
    version = json.loads((ROOT / 'rewrite/package.json').read_text())['version']
    release = packages / f'TCM-v{version}-Windows-x64-EXE.zip'
    extracted = work / '解压 Upgrade'
    with zipfile.ZipFile(release) as z:
        setup = f'TCM-v{version}-Windows-x64-Setup.exe'
        assert set(z.namelist()) == {setup, 'Upgrade.cmd', 'LICENSE', 'NOTICE'}
        z.extractall(extracted)
        assert digest(extracted / setup) == digest(packages / setup)
    media = work / '媒体 Movies'
    media.mkdir()
    nfo = media / 'Movie.nfo'
    nfo.write_bytes(b'\xef\xbb\xbf<movie><title>Portable upgrade</title><imdbid>tt3228774</imdbid></movie>\r\n')
    nfo_sha = digest(nfo)
    settings = portable / 'data/settings.json'
    settings.parent.mkdir()
    settings.write_text(json.dumps({'roots_configured': True, 'library_roots': [
        {'path': str(media), 'name': 'Previous Movies', 'source': 'manual', 'enabled': True, 'kind': 'movies'}],
        'silent_start': True, 'auto_start': False, 'auto_start_configured': True, 'language': 'en-US', 'interval_seconds': 300}))
    data = Path(os.environ['APPDATA']) / 'io.github.eric-hou1997.tcm'
    marker = Path(os.environ['LOCALAPPDATA']) / 'io.github.eric-hou1997.tcm/portable-upgrade.json'
    db_file = data / 'workspace.sqlite'
    assert not db_file.exists() and not marker.exists()
    events = work / 'events.jsonl'
    env = dict(os.environ, REWRITE_PROBE_REPORT=str(events), REWRITE_PROBE_AUTOCLOSE='1')
    print('Started official v4.0.2 Portable migration exercise', flush=True)
    with subprocess.Popen([str(portable / 'Tech-Card-Manager.exe'), '--login-startup'], cwd=portable) as old:
        try:
            engine = portable / 'runtime/engine/windows-engine.ps1'
            wait(engine.exists, 'Stock Portable did not initialize its embedded runtime')
            assert digest(engine) == '93e509c3a14a9578cdf4172005ed95ed3ee48f3b6a242f246795f9ccd1e0edc0'
            old_card = portable / 'runtime/engine/technical-specs-card.js'
            wait(old_card.exists, 'Stock Portable did not extract its card script')
            assert digest(old_card) == 'd3e1fea19ba0e056325c2f7252c7dc679ff7712ef5c8b251f5c9f1f706706c21'
            # Exercise the exact installer discovery before ending the isolated old process.
            new_binary = next((ROOT / 'rewrite/src-tauri/target/x86_64-pc-windows-msvc/release').glob('Tech-Card-Manager.exe'))
            subprocess.run([str(new_binary), '--locate-portable-upgrade', str(extracted / setup)], check=True)
            assert Path(json.loads(marker.read_text())).samefile(portable)
            print('Running v4.0.2 and its media workspace were located', flush=True)
        finally:
            if old.poll() is None:
                old.terminate()
            old.wait(timeout=20)
    settings_sha = digest(settings)
    subprocess.run([os.environ['COMSPEC'], '/d', '/c', 'Upgrade.cmd'], cwd=extracted, env=env, check=True, timeout=300)
    print('Installer and manual restart command completed.', flush=True)
    wait(lambda: events.exists() and 'frontend-mounted-ipc-roundtrip' in events.read_text(), 'Installed frontend did not start')
    wait(lambda: 'process-exit' in events.read_text(), 'New app did not finish its native startup check')
    with sqlite3.connect(db_file.as_uri() + '?mode=ro', uri=True) as db:
        config = json.loads(db.execute('SELECT body FROM configuration WHERE id=1').fetchone()[0])
        assert config['locale'] == 'en-US' and any(Path(r['path']).samefile(media) for r in config['roots']), config
        assert db.execute("SELECT count(*) FROM operations WHERE id LIKE 'startup-tcm-%' AND json_extract(result,'$.kind')='migration'").fetchone()[0] == 1
    assert digest(settings) == settings_sha and digest(nfo) == nfo_sha and digest(old_card) == 'd3e1fea19ba0e056325c2f7252c7dc679ff7712ef5c8b251f5c9f1f706706c21'
    print(f'Official v4.0.2 detected while running, compatibility ZIP installed v{version}, native IPC and exit observed, old settings, media path, NFO and original card preserved.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packages', type=Path)
    args = parser.parse_args()
    if os.name != 'nt' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or os.environ.get('RUNNER_ARCH') != 'X64':
        raise SystemExit('Use a disposable GitHub-hosted Windows x64 runner')
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as directory:
        check(Path(directory), args.packages.resolve())
