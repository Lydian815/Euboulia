from pathlib import Path
def data_folder():
    return Path(__file__).resolve().parent/'local'

def language(home):
    try:
        if (home/'language.txt').read_text('ascii').strip()=='zh-CN':return 'zh-CN'
    except (OSError,UnicodeError):pass
    return 'en'

def save_language(home,value):
    from tempfile import NamedTemporaryFile
    if value not in ('en','zh-CN'):raise ValueError('Unsupported language')
    with NamedTemporaryFile(dir=home,delete=False) as f:
        f.write(value.encode('ascii'))
    temp=Path(f.name)
    try:temp.replace(home/'language.txt')
    finally:temp.unlink(missing_ok=True)
    return dict(language=value)
