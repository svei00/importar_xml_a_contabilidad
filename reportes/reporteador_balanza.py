"""
reporteador_balanza.py - Fase 17 (paso 2): si la balanza del mes anterior no
esta en disco (ver balanza_contpaqi.buscar_balanza_automaticamente), se
genera llamando al reporteador (otro repo de Svei, p.ej.
D:\\repos\\contpaqi_reporteador) por linea de comandos, comando 'balanza'.

Solo corre si settings.json trae 'reporteador.python' (el interprete, el
venv de ESE repo) y 'reporteador.repo' (su carpeta). Si falta cualquiera de
los dos, o la llamada falla por lo que sea (no esta instalado, tronó, se
tardó demasiado), esta funcion NUNCA lanza: solo devuelve False, y quien la
llama (main.py) cae al dialogo de pedirla a mano, igual que antes de la
Fase 17.
"""
import subprocess

TIMEOUT_SEGUNDOS = 120


def generar_balanza(python_exe, repo_dir, carpeta_salida, periodo, ejecutar=subprocess.run):
    """
    Corre '<python_exe> main.py balanza --periodo <periodo> --salida <carpeta_salida>'
    dentro de repo_dir (comando 'balanza' del reporteador). True si el
    proceso termino con codigo 0; False en cualquier otro caso.
    """
    if not python_exe or not repo_dir:
        return False
    try:
        resultado = ejecutar(
            [python_exe, "main.py", "balanza", "--periodo", periodo, "--salida", carpeta_salida],
            cwd=repo_dir, capture_output=True, text=True, timeout=TIMEOUT_SEGUNDOS)
    except (OSError, subprocess.SubprocessError):
        return False
    return resultado.returncode == 0
