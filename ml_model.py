# ml_model.py
import os
import pickle
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import OneHotEncoder
from sklearn.linear_model import LogisticRegression
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline


def _model_path(rfc):
    """Un modelo POR EMPRESA: empresas/<RFC>/modelo.pkl (evita contaminación entre clientes)."""
    safe = "".join(c for c in str(rfc) if c.isalnum()) or "GLOBAL"
    d = os.path.join("empresas", safe)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "modelo.pkl")


def build_pipeline():
    # Texto (concepto + proveedor) + Código Postal
    pre = ColumnTransformer(
        transformers=[
            ("txt", TfidfVectorizer(max_features=1000), "texto"),
            ("cp", OneHotEncoder(handle_unknown="ignore"), ["cp"]),
        ]
    )
    clf = LogisticRegression(max_iter=2000)
    return Pipeline(steps=[("pre", pre), ("clf", clf)])


def train(df: pd.DataFrame, rfc):
    if df is None or df.empty:
        print("⚠️ Sin datos de entrenamiento aún")
        return

    df = df.copy()
    df["texto"] = (
        df["concepto"].fillna("") + " " +
        df["proveedor"].fillna("") + " " +
        df["cp"].fillna("")
    ).str.lower()
    df["cp"] = df["cp"].fillna("").astype(str)

    # Se necesitan al menos 2 cuentas distintas para que el clasificador aprenda algo útil
    if df["cuenta"].nunique() < 2:
        print(f"⚠️ Solo hay {df['cuenta'].nunique()} cuenta(s) etiquetada(s); "
              f"se requieren ≥2 clases distintas para entrenar.")
        return

    X = df[["texto", "cp"]]
    y = df["cuenta"]

    pipe = build_pipeline()
    pipe.fit(X, y)

    with open(_model_path(rfc), "wb") as f:
        pickle.dump(pipe, f)
    print(f"✅ Modelo entrenado para {rfc} con {len(df)} ejemplos / {y.nunique()} cuentas.")
    if len(df) < 30:
        print(f"⚠️ Solo {len(df)} ejemplos: el modelo no es confiable todavía. "
              f"El umbral de confianza (ia_umbral_confianza) debe cubrir esto, "
              f"pero entre más ejemplos reales, mejor.")


def predict(concepto, proveedor, cp, rfc):
    """
    Devuelve (cuenta, probabilidad) de 0.0 a 1.0. (None, 0.0) si no hay
    modelo todavia o algo truena: el llamador usa su cuenta por defecto.

    Antes devolvia solo la cuenta y SIEMPRE contestaba algo, aunque el
    modelo no estuviera seguro (ver guardarraile_ia.py, Fase 9): por eso
    ahora se expone la probabilidad, para que el llamador pueda decir
    "no estoy segura" en vez de adivinar.
    """
    try:
        with open(_model_path(rfc), "rb") as f:
            pipe = pickle.load(f)
    except Exception:
        return None, 0.0

    df = pd.DataFrame([{
        "texto": (str(concepto) + " " + str(proveedor) + " " + str(cp)).lower(),
        "cp": str(cp),
    }])
    try:
        probabilidades = pipe.predict_proba(df)[0]
        clases = pipe.named_steps["clf"].classes_
        indice = probabilidades.argmax()
        return clases[indice], float(probabilidades[indice])
    except Exception:
        return None, 0.0
