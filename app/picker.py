"""File chooser in its own process, invoked only by an explicit UI action."""
import sys
from locations import data_folder,language
english=language(data_folder())=='en'
import tkinter as tk
from tkinter import filedialog
root=tk.Tk()
root.withdraw()
root.attributes('-topmost',True)
try:
    if sys.argv[1]=='folder':
        path=filedialog.askdirectory(title='Select hand history folder' if english else '选择手牌文件夹',parent=root,mustexist=True)
    else:
        path=filedialog.askopenfilename(title='Select hand history file' if english else '选择本地手牌文件',parent=root,filetypes=[('Hands' if english else '手牌','*.txt *.zip *.csv')])
    sys.stdout.buffer.write((path or '').encode('utf8'))
finally:root.destroy()
