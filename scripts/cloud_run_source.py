"""Monta o contexto de build a partir de uma revisão Git, sem dados locais."""
import argparse
from io import BytesIO
from pathlib import Path
import subprocess
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    'osler', 'cloud/Dockerfile', 'cloud/run-requirements.txt', 'cloud/supabase-ca.crt',
    'cloud_app.py', '.streamlit/config.toml',
    'static/ritmo-r1.svg', 'static/ritmo-r1-icon.png',
    'static/fonts/ManropeVariable.woff2', 'static/fonts/Manrope-OFL.txt',
    'web/index.html', 'web/src', 'web/package.json', 'web/package-lock.json',
)


def prepare(destination, revision):
    allowed = subprocess.check_output(
        ['git', 'archive', '--format=zip', revision, *PATHS], cwd=ROOT,
    )
    forbidden = {'.env', 'secrets.toml', 'cloud-secrets.toml', 'osler.sqlite3'}
    with ZipFile(BytesIO(allowed)) as archive:
        if any(forbidden.intersection(Path(name).parts) or Path(name).suffix in {'.sqlite3', '.pdf', '.zip'}
               for name in archive.namelist()):
            raise ValueError('O contexto contém dados ou credenciais.')
        destination.mkdir(parents=True, exist_ok=False)
        archive.extractall(destination)
    (destination/'cloud'/'Dockerfile').rename(destination/'Dockerfile')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--revision', default='HEAD')
    args = parser.parse_args()
    prepare(args.destination, args.revision)
