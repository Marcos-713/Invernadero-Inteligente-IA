import sys
import io
import json
import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
import psycopg2  # type: ignore
import paho.mqtt.client as mqtt
import warnings
import time

# -----------------------
# Forzar UTF-8 y line buffering
# -----------------------
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)

# --- Configuración PostgreSQL ---
DB_HOST = "localhost"
DB_NAME = "invernadero"
DB_USER = "postgres"
DB_PASSWORD = "0570"
TABLA_LECTURAS = "lecturas"
NUM_ULTIMOS_REGISTROS = 100 # Ajustar a lecturas en base de datos

# --- Configuración MQTT ---
MQTT_BROKER = "192.168.1.19" # Ajustar a IP local
MQTT_PORT = 1883
MQTT_TOPIC_OUT = "invernadero/alerta"

# --- Variables global ---
ultimo_resultado = None

# -- SQLAlchemy --
USE_SQLALCHEMY = True  # cambia a False si prefieres psycopg2 puro

if USE_SQLALCHEMY:
    from sqlalchemy import create_engine  # type: ignore
    engine = create_engine(f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}")
else:
    warnings.filterwarnings("ignore", category=UserWarning, module="pandas")

# --- Función de análisis ---
def analizar_datos(df):
    if df.empty or len(df) < 10:
        return None, 0, []

    columnas = ["temperatura", "humedad", "humedad_suelo", "co2"]
    for col in columnas:
        if col not in df.columns:
            df[col] = 0

    X = df[columnas]
    modelo = IsolationForest(contamination=0.05, random_state=42)
    df["anomaly"] = modelo.fit_predict(X)

    num_anomalias = int((df["anomaly"] == -1).sum())
    riesgo = "ALTO" if num_anomalias > 0 else "NORMAL"

    alertas = []
    ultima = df.iloc[-1]

    if ultima["temperatura"] < 20:
        alertas.append("Temperatura baja → riesgo de estrés por frío")
    elif ultima["temperatura"] > 28:
        alertas.append("Temperatura alta → riesgo de estrés térmico")

    if ultima["humedad"] < 60:
        alertas.append("Humedad baja → estrés hídrico")
    elif ultima["humedad"] > 80:
        alertas.append("Humedad alta → riesgo de hongos (mildiu, botrytis)")

    if ultima["humedad_suelo"] < 30:
        alertas.append("Humedad del suelo baja → estrés hídrico para raíces")
    elif ultima["humedad_suelo"] > 80:
        alertas.append("Humedad del suelo alta → riesgo de pudrición de raíces")

    if ultima["co2"] > 1300:
        alertas.append("CO₂ elevado → mala ventilación, riesgo de hongos")
    elif ultima["co2"] < 600:
        alertas.append("CO₂ bajo → fotosíntesis limitada")

    return riesgo, num_anomalias, alertas

# --- Función para calcular tendencias ---
def calcular_tendencias(df):
    try:
        tendencias = {
            "promedios": {
                "temperatura_50": float(round(df["temperatura"].tail(50).mean(), 2)),
                "temperatura_300": float(round(df["temperatura"].mean(), 2)),
                "humedad_50": float(round(df["humedad"].tail(50).mean(), 2)),
                "humedad_300": float(round(df["humedad"].mean(), 2)),
                "co2_50": float(round(df["co2"].tail(50).mean(), 2)),
                "co2_300": float(round(df["co2"].mean(), 2)),
            },
            "variacion": {
                "temp": float(round(df["temperatura"].tail(10).mean() - df["temperatura"].tail(50).mean(), 2)),
                "humedad": float(round(df["humedad"].tail(10).mean() - df["humedad"].tail(50).mean(), 2)),
                "co2": float(round(df["co2"].tail(10).mean() - df["co2"].tail(50).mean(), 2)),
            },
            "extremos": {
                "temp_max": float(df["temperatura"].max()),
                "temp_min": float(df["temperatura"].min()),
                "humedad_max": float(df["humedad"].max()),
                "humedad_min": float(df["humedad"].min()),
                "co2_max": float(df["co2"].max()),
                "co2_min": float(df["co2"].min()),
            }
        }
        return tendencias
    except Exception as e:
        print(f"Error al calcular tendencias: {e}")
        return {}

# --- Función para leer datos ---
def obtener_ultimos_registros():
    try:
        query = f"""
            SELECT * FROM {TABLA_LECTURAS}
            ORDER BY timestamp DESC
            LIMIT {NUM_ULTIMOS_REGISTROS}
        """
        if USE_SQLALCHEMY:
            df = pd.read_sql(query, engine)
        else:
            conn = psycopg2.connect(
                host=DB_HOST,
                database=DB_NAME,
                user=DB_USER,
                password=DB_PASSWORD,
                options="-c client_encoding=UTF8"
            )
            df = pd.read_sql(query, conn)
            conn.close()

        df = df.sort_values(by="timestamp")
        return df
    except Exception as e:
        print(f"Error al conectar a la base de datos: {e}")
        return pd.DataFrame()

# --- Inicialización MQTT ---
client = mqtt.Client()
client.connect(MQTT_BROKER, MQTT_PORT, 60)
client.loop_start()
print("Conectado a MQTT y listo para publicar alertas")

# --- Bucle principal ---
while True:
    print("Iteración del bucle principal...")
    df_lecturas = obtener_ultimos_registros()
    riesgo, num_anomalias, alertas_agricolas = analizar_datos(df_lecturas)

    if riesgo is not None:
        tendencias = calcular_tendencias(df_lecturas)
        resultado = {
            "riesgo": riesgo,
            "anomalias": num_anomalias,
            "ultima_lectura": df_lecturas.iloc[-1].to_dict() if not df_lecturas.empty else {},
            "alertas_agricolas": alertas_agricolas,
            "tendencias": tendencias
        }

        if resultado != ultimo_resultado:
            client.publish(MQTT_TOPIC_OUT, json.dumps(resultado, default=str))
            print(f"Publicado en {MQTT_TOPIC_OUT}: {resultado}")
            ultimo_resultado = resultado
        else:
            print("Resultado idéntico al anterior, no se publica")
    else:
        print("No hay suficientes datos para análisis")

    time.sleep(300)