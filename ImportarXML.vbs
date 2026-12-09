' ====================================================================
' ImportarXML.vbs - lanzador SIN ventana de consola
'
' Abre main.py con el pythonw.exe del venv de este repo (Python "sin
' consola") para que no quede una ventana negra de Command Prompt abierta
' mientras se usa el programa. Se puede abrir con doble clic.
'
' Si no existe el venv, o le faltan librerias, esta es la UNICA vez que
' se abre una ventana visible: para crear el venv e instalar
' requirements.txt. Despues de eso el programa abre siempre oculto.
'
' Este archivo va SIN acentos a proposito: VBScript lee el archivo en
' ANSI y los acentos se verian mal.
' ====================================================================
Option Explicit

Dim shell, fso, carpeta, pythonw, resultado
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
carpeta = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = carpeta

' 0 = ventana oculta. El ultimo parametro True = esperar a que termine.
Const VENTANA_OCULTA = 0
Const VENTANA_NORMAL = 1

pythonw = carpeta & "\venv\Scripts\pythonw.exe"

If Not fso.FileExists(pythonw) Then
    resultado = MsgBox("No se encontro el entorno virtual de la aplicacion." & vbCrLf & vbCrLf & _
                       "Se va a crear ahora. Se abrira una ventana mientras se instalan las " & _
                       "librerias necesarias; puede tardar un par de minutos." & vbCrLf & vbCrLf & _
                       "Continuar?", vbYesNo + vbQuestion, "Importar XML a Contabilidad")
    If resultado <> vbYes Then WScript.Quit 1

    ' Esta es la UNICA ventana visible: el usuario ve el avance de la instalacion.
    shell.Run "cmd /c python -m venv venv && venv\Scripts\python.exe -m pip install -r requirements.txt & pause", _
              VENTANA_NORMAL, True

    If Not fso.FileExists(pythonw) Then
        MsgBox "No se pudo crear el entorno virtual." & vbCrLf & vbCrLf & _
               "Revisa que Python este instalado y en el PATH, y vuelve a intentar, o corre " & _
               "run.bat para ver el error completo.", vbCritical, "Importar XML a Contabilidad"
        WScript.Quit 1
    End If
End If

' Lanzar la aplicacion y NO esperar: este script termina y no deja nada abierto.
shell.Run """" & pythonw & """ main.py", VENTANA_OCULTA, False
