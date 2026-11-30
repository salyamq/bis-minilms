import os
from pathlib import Path
from secrets import token_urlsafe


def main():
    root = Path(__file__).resolve().parent.parent
    env_file = root / '.env'
    secrets = {
        'DJANGO_SECRET_KEY': token_urlsafe(48),
        'POSTGRES_PASSWORD': token_urlsafe(24),
        'MINILMS_DEMO_PASSWORD': token_urlsafe(16),
    }
    template = (root / '.env.example').read_text(encoding='utf-8').splitlines()
    try:
        fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        for line in template:
            name = line.partition('=')[0]
            handle.write(f'{name}={secrets[name]}\n' if name in secrets else f'{line}\n')
    print('Generated local configuration in .env.')


if __name__ == '__main__':
    main()
