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

def _preference(home,key,value):
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(dir=home,delete=False) as f:
        f.write(value.encode('ascii'))
    temp=Path(f.name)
    try:temp.replace(home/(key+'.txt'))
    finally:temp.unlink(missing_ok=True)
    return {key:value}


def save_language(home,value):
    if value not in LANGUAGES:raise ValueError('Unsupported language')
    return _preference(home,'language',value)


DARK_THEMES=('midnight','graphite','carbon')
THEMES=('sand','forest','rose')+DARK_THEMES


def theme(home):
    try:
        value=(home/'theme.txt').read_text('ascii').strip()
        if value in THEMES:return value
    except (OSError,UnicodeError):pass
    return 'sand'


def save_theme(home,value):
    if value not in THEMES:raise ValueError('Unsupported theme')
    return _preference(home,'theme',value)
