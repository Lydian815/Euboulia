from pathlib import Path
import sys

LANGUAGES=('en','zh-CN','zh-TW','fr','de','es','ru','pt-BR','ja','it')

def data_folder():
    if sys.platform=='darwin':
        return Path.home()/'Library'/'Application Support'/'Euboulia'
    return Path(__file__).resolve().parent/'local'

def language(home):
    try:
        value=(home/'language.txt').read_text('ascii').strip()
        if value in LANGUAGES:return value
    except (OSError,UnicodeError):pass
    return 'en'

def save_language(home,value):
    from tempfile import NamedTemporaryFile
    if value not in LANGUAGES:raise ValueError('Unsupported language')
    with NamedTemporaryFile(dir=home,delete=False) as f:
        f.write(value.encode('ascii'))
    temp=Path(f.name)
    try:temp.replace(home/'language.txt')
    finally:temp.unlink(missing_ok=True)
    return dict(language=value)
