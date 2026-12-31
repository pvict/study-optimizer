"""Restaura o histórico sem alterar uma pasta existente, mesmo offline."""
import argparse
import base64
from pathlib import Path
import sys

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def read_archive(source, key_file):
    data = source.read_bytes()
    prefix = b'RITMO-1\n'
    if not data.startswith(prefix):
        if source.suffix.lower() == '.rr1':
            raise ValueError('Identificador do arquivo inválido.')
        return data
    if not key_file:
        raise ValueError('Informe o caminho do arquivo da chave com --chave.')
    try:
        key = base64.b64decode(key_file.read_bytes().strip(), altchars=b'-_', validate=True)
        return AESGCM(key).decrypt(data[8:20], data[20:], prefix)
    except (ValueError, InvalidTag):
        raise ValueError('Chave incorreta ou arquivo danificado.') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origem', type=Path)
    parser.add_argument('--chave', type=Path)
    parser.add_argument('--destino', required=True, type=Path)
    parser.add_argument('--somente-zip', action='store_true',
                        help='Descriptografar o dossiê ou a configuração para um novo ZIP privado.')
    args = parser.parse_args()
    try:
        data = read_archive(args.origem, args.chave)
        if args.somente_zip:
            if args.destino.suffix.lower() != '.zip' or not data.startswith(b'PK\x03\x04'):
                raise ValueError('Use um arquivo ZIP novo.')
            with args.destino.open('xb') as output:
                output.write(data)
        else:
            from osler.backups import restore_backup
            restore_backup(data, args.destino)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print('Recuperado em', args.destino.resolve())


if __name__ == '__main__':
    main()
