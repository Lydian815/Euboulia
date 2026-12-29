"""File chooser in its own process, invoked only by an explicit UI action."""
from pathlib import Path
import subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from locations import data_folder,language


def mac_prompt(folder):
    # Avoid asking for Automation access to Finder or System Events.
    command='choose folder' if folder else 'choose file'
    return f'''on run argv
    activate
    try
        return POSIX path of ({command} with prompt (item 1 of argv))
    on error number -128
        return ""
    end try
end run'''


def mac_picker(folder,title):
    return subprocess.check_output(['/usr/bin/osascript','-e',mac_prompt(folder),title],
                                    encoding='utf-8').rstrip('\r\n')


def tk_picker(folder,title,english):
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk()
    root.withdraw()
    root.attributes('-topmost',True)
    try:
        if folder:return filedialog.askdirectory(title=title,parent=root,mustexist=True)
        return filedialog.askopenfilename(title=title,parent=root,filetypes=[('Hands' if english else '手牌','*.txt *.zip *.csv')])
    finally:root.destroy()


if __name__=='__main__':
    folder=sys.argv[1]=='folder'
    english=language(data_folder())=='en'
    if folder:title='Select hand history folder' if english else '选择手牌文件夹'
    else:title='Select hand history file' if english else '选择本地手牌文件'
    if sys.platform=='darwin':
        path=mac_picker(folder,title+('' if folder else ' · TXT / ZIP / CSV'))
    else:path=tk_picker(folder,title,english)
    sys.stdout.buffer.write((path or '').encode('utf8'))
