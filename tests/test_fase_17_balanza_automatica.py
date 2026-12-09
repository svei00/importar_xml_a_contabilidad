"""
Pruebas de la Fase 17: la balanza del mes anterior se busca sola (carpeta del
mes en curso y del mes anterior, patron 'NN. Mes') antes de pedirla a mano, y
si no esta en ningun lado se llama al reporteador por linea de comandos.
"""
import os
import sys

import pytest

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ_REPO)

from datos.balanza_contpaqi import (nombre_carpeta_mes, nombre_archivo_balanza,
                              candidatos_balanza_automatica, buscar_balanza_automaticamente)
from reportes.reporteador_balanza import generar_balanza


def test_nombre_carpeta_y_archivo_mes():
    assert nombre_carpeta_mes(2026, 8) == "08. Agosto"
    assert nombre_archivo_balanza(2026, 7) == "Balanza de Comprobacion 07-2026.xlsx"


def test_candidatos_son_mes_actual_y_mes_anterior(tmp_path):
    candidatos = candidatos_balanza_automatica(str(tmp_path), "2026-09")
    assert len(candidatos) == 2
    assert os.path.join(str(tmp_path), "09. Septiembre", "Balanza de Comprobacion 08-2026.xlsx") in candidatos
    assert os.path.join(str(tmp_path), "08. Agosto", "Balanza de Comprobacion 08-2026.xlsx") in candidatos


def test_balanza_del_mes_anterior_se_encuentra_sola(tmp_path):
    carpeta_mes_anterior = tmp_path / "08. Agosto"
    carpeta_mes_anterior.mkdir()
    archivo = carpeta_mes_anterior / "Balanza de Comprobacion 08-2026.xlsx"
    archivo.write_bytes(b"contenido de prueba, no se lee aqui")

    ruta = buscar_balanza_automaticamente(str(tmp_path), "2026-09")
    assert ruta == str(archivo)


def test_prefiere_la_carpeta_del_mes_en_curso_si_esta_en_ambas(tmp_path):
    actual = tmp_path / "09. Septiembre"
    actual.mkdir()
    (actual / "Balanza de Comprobacion 08-2026.xlsx").write_bytes(b"x")
    anterior = tmp_path / "08. Agosto"
    anterior.mkdir()
    (anterior / "Balanza de Comprobacion 08-2026.xlsx").write_bytes(b"x")

    ruta = buscar_balanza_automaticamente(str(tmp_path), "2026-09")
    assert ruta == str(actual / "Balanza de Comprobacion 08-2026.xlsx")


def test_sin_ninguna_carpeta_no_encuentra_nada(tmp_path):
    assert buscar_balanza_automaticamente(str(tmp_path), "2026-09") is None


# --- Llamada al reporteador --------------------------------------------------
class _ResultadoFalso:
    def __init__(self, returncode):
        self.returncode = returncode


def test_generar_balanza_corre_el_comando_correcto(tmp_path):
    llamadas = []

    def ejecutar_falso(args, **kwargs):
        llamadas.append((args, kwargs))
        return _ResultadoFalso(0)

    ok = generar_balanza("venv/python.exe", "D:/repos/contpaqi_reporteador", str(tmp_path),
                         "2026-09", ejecutar=ejecutar_falso)
    assert ok is True
    assert len(llamadas) == 1
    args, kwargs = llamadas[0]
    assert args[:3] == ["venv/python.exe", "main.py", "balanza"]
    assert "--periodo" in args and "2026-09" in args
    assert kwargs["cwd"] == "D:/repos/contpaqi_reporteador"


def test_generar_balanza_sin_configuracion_no_truena():
    assert generar_balanza("", "D:/repos/contpaqi_reporteador", "/tmp", "2026-09") is False
    assert generar_balanza("python", "", "/tmp", "2026-09") is False


def test_generar_balanza_codigo_distinto_de_cero_es_false(tmp_path):
    ok = generar_balanza("python", "repo", str(tmp_path), "2026-09",
                         ejecutar=lambda *a, **k: _ResultadoFalso(1))
    assert ok is False


def test_generar_balanza_si_truena_no_lanza(tmp_path):
    def ejecutar_que_truena(*a, **k):
        raise OSError("no se encontro el ejecutable")
    assert generar_balanza("python", "repo", str(tmp_path), "2026-09",
                           ejecutar=ejecutar_que_truena) is False
