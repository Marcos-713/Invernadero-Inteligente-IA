Set objShell = CreateObject("Shell.Application")
objShell.ShellExecute "C:\Scripts\start_service.bat", "", "", "runas", 0

#Ajustar a ruta