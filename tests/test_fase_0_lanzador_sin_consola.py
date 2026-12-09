"""
Pruebas de la Fase 0: el lanzador sin consola (pythonw.exe via ImportarXML.vbs)
no debe tronar porque sys.stdout/sys.stderr llegan en None, y el log de una
corrida debe quedar en un archivo ademas de en la caja de texto.
"""
import os
import subprocess
import sys

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

import main


def test_log_se_escribe_en_archivo_sin_stdout():
    """Simula el arranque con pythonw.exe: sys.stdout y sys.stderr en None
    antes de importar main.py. Si el modulo no los reemplaza antes de su
    primer print(), el proceso hijo termina con AttributeError."""
    codigo = (
        "import sys; sys.stdout = None; sys.stderr = None; "
        "import main; "
        "assert sys.stdout is not None; "
        "assert sys.stderr is not None; "
        "print('ok sin consola')"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=RAIZ_REPO,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert resultado.returncode == 0, resultado.stderr


def test_printlogger_escribe_en_archivo_de_la_corrida(tmp_path):
    logger = main.PrintLogger(text_widget=None)
    ruta = tmp_path / "log Importar XML a Contabilidad.txt"
    logger.fijar_archivo_log(str(ruta))
    logger.write("hola mundo\n")
    logger.cerrar_archivo_log()
    assert ruta.read_text(encoding="utf-8") == "hola mundo\n"


def test_printlogger_sobrescribe_el_archivo_en_cada_corrida(tmp_path):
    logger = main.PrintLogger(text_widget=None)
    ruta = tmp_path / "log Importar XML a Contabilidad.txt"
    logger.fijar_archivo_log(str(ruta))
    logger.write("corrida 1\n")
    logger.fijar_archivo_log(str(ruta))
    logger.write("corrida 2\n")
    logger.cerrar_archivo_log()
    assert ruta.read_text(encoding="utf-8") == "corrida 2\n"


def test_manejar_excepcion_no_atrapada_no_truena_sin_ventana(monkeypatch):
    """No debe depender de una ventana real: se sustituye messagebox.showerror
    (en una maquina con pantalla de verdad abriria un dialogo de verdad y el
    test se quedaria esperando a que alguien le haga click). Lo que importa
    aqui es que el traceback completo llegue al log."""
    llamadas = []
    monkeypatch.setattr(main.messagebox, "showerror", lambda titulo, msg: llamadas.append((titulo, msg)))

    logger = main.PrintLogger(text_widget=None)
    stdout_previo = sys.stdout
    sys.stdout = logger
    try:
        try:
            raise ValueError("falla de prueba")
        except ValueError:
            main.manejar_excepcion_no_atrapada(*sys.exc_info())
    finally:
        sys.stdout = stdout_previo

    assert len(llamadas) == 1
    assert "falla de prueba" in llamadas[0][1]
