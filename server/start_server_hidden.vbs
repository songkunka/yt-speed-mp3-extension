Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
WshShell.Run """C:\Users\WINDOWS\AppData\Local\Programs\Python\Python313\pythonw.exe"" -X utf8 server.py", 0, False
