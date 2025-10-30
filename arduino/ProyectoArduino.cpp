#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include "DHT.h"
#include "arduino_secrets.h"

#define DHTPIN 55
#define DHTTYPE DHT22
#define SENSOR_PIN A0
#define SENSOR_POWER 6
#define MQ135PIN A6

DHT dht(DHTPIN, DHTTYPE);

// --- Variables globales de sensores ---
float temperatura = 0;
float humedad = 0;
float co2 = 0;
int humedadSuelo = 0;

// --- Temporizadores ---
unsigned long tiempoUltimaLecturaDHT = 0;
unsigned long tiempoUltimaLecturaYL = 0;
unsigned long tiempoUltimaLecturaMQ = 0;

// --- Intervalos ---
const unsigned long intervaloSensor = 30000;   // 30 seg
const unsigned long tiempoYLEncendido = 200; // 200ms para estabilización YL-69

// --- Variables de control YL-69 ---
bool ylEncendido = false;
unsigned long tiempoYLInicio = 0;

// --- Constantes MQ135 ---
float Ro = 400.0;
float Vc = 5.0;
float RL = 10.0;

// --- MQTT ---
const char* mqtt_server = "192.168.1.19"; // IP de la maquina fisica
const int mqtt_port = 1883;
const char* mqtt_topic = "invernadero/sensores";

WiFiClient espClient;
PubSubClient client(espClient);

void ConectarWiFi();
void reconnectMQTT();

void setup() {
  Serial.begin(9600);

  // Esperar máximo 2 segundos a que Serial esté disponible
  unsigned long startSerial = millis();
  while (!Serial && millis() - startSerial < 2000) {
    ; // espera no bloqueante
  }

  if (Serial) {
    Serial.println("Invernadero Inteligente");
  }

  // Conexión WiFi
  ConectarWiFi();

  // Configurar cliente MQTT
  client.setServer(mqtt_server, mqtt_port);
  reconnectMQTT();

  // Inicializar sensores
  dht.begin();
  pinMode(SENSOR_POWER, OUTPUT);
  digitalWrite(SENSOR_POWER, LOW);

  // Calentamiento MQ-135
  if (Serial) Serial.println("Calentando MQ-135...");
  delay(15000); // Solo al inicio
  if (Serial) Serial.println("Inicio de lecturas");
}


void loop() {
  unsigned long tiempoActual = millis();

  // Reconexion a MQTT por si hay fallos
  if (!client.connected()) {
    reconnectMQTT();
  }
  client.loop(); // Forzar a mantener la conexion

  // --- Lectura DHT22 ---
  if (tiempoActual - tiempoUltimaLecturaDHT >= intervaloSensor) {
    humedad = dht.readHumidity();
    temperatura = dht.readTemperature();

    if (isnan(humedad) || isnan(temperatura)) {
      Serial.println("Error al leer DHT22");
    } else {
      Serial.print("Humedad: "); Serial.print(humedad);
      Serial.print("%  Temperatura: "); Serial.print(temperatura); Serial.println("°C");
    }
    tiempoUltimaLecturaDHT = tiempoActual;
  }

  // --- Lectura MQ135 ---
  if (tiempoActual - tiempoUltimaLecturaMQ >= intervaloSensor) {
    int valorADC = analogRead(MQ135PIN);
    float Vout = valorADC * (Vc / 1023.0);
    float Rs = ((Vc * RL) / Vout) - RL;
    co2 = 400.0 / (Rs / Ro);

    Serial.print("CO2 aproximado (ppm): "); Serial.print(co2); Serial.print(" - ");
    if (co2 < 700) Serial.println("Bajo");
    else if (co2 < 1100) Serial.println("Normal");
    else if (co2 <= 1400) Serial.println("Óptimo");
    else if (co2 <= 1700) Serial.println("Alto");
    else Serial.println("Muy alto");

    tiempoUltimaLecturaMQ = tiempoActual;
  }

  // --- Lectura YL-69 sin delay ---
  if (!ylEncendido && (tiempoActual - tiempoUltimaLecturaYL >= intervaloSensor)) {
    digitalWrite(SENSOR_POWER, HIGH); // encender sensor
    tiempoYLInicio = tiempoActual;
    ylEncendido = true;
  }

  if (ylEncendido && (tiempoActual - tiempoYLInicio >= tiempoYLEncendido)) {
    // Promedio de 5 lecturas
    long suma = 0;
    for (int i = 0; i < 5; i++) {
      suma += analogRead(SENSOR_PIN);
    }
    humedadSuelo = map(suma / 5, 1023, 203, 0, 100);
    digitalWrite(SENSOR_POWER, LOW); // apagar sensor

    Serial.print("Humedad del suelo: "); Serial.print(humedadSuelo); Serial.println(" %");

    tiempoUltimaLecturaYL = tiempoActual;
    ylEncendido = false;
  }

  // --- Publicar datos por MQTT ---
  if (client.connected()) {
    String payload = "{";
    payload += "\"temperatura\":" + String(temperatura) + ",";
    payload += "\"humedad\":" + String(humedad) + ",";
    payload += "\"humedadSuelo\":" + String(humedadSuelo) + ",";
    payload += "\"co2\":" + String(co2);
    payload += "}";
    client.publish(mqtt_topic, payload.c_str());
  }
}

// --- Función de conexión WiFi ---
void ConectarWiFi() {
  Serial.print("Conectando a WiFi...");
  WiFi.begin(SECRET_SSID, SECRET_PASS);

  unsigned long startTime = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startTime < 20000) {
    Serial.print(".");
    delay(500);
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nConectado a WiFi!");
    Serial.print("IP: "); Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nNo se pudo conectar a WiFi.");
  }
}

// --- Función de conexión MQTT ---
void reconnectMQTT() {
  while (!client.connected() && WiFi.status() == WL_CONNECTED) {
    Serial.print("Conectando a MQTT...");
    if (client.connect("ArduinoGiga")) {
      Serial.println("Conectado a broker MQTT");
    } else {
      Serial.print("Fallo, rc=");
      Serial.print(client.state());
      Serial.println(" reintentando en 2s");
      delay(2000);
    }
  }
}