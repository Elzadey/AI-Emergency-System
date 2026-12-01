/*
 * =================================================================================
 * Honeywell Industrial Digital Twin — ESP32 Real-Time Fire & Hazard IoT Sensor Node
 * =================================================================================
 * Microcontroller: ESP32 (DOIT ESP32 DEVKIT V1 or NodeMCU ESP32)
 * Hardware Sensors Connected:
 *   - DHT11 / DHT22 / Thermistor (Temperature Pin GPIO 4)
 *   - MQ-2 / MQ-135 Gas & Smoke Sensor (Analog Input Pin GPIO 34 / ADC1_CH6)
 *   - IR Flame Sensor Module (Digital Input Pin GPIO 15)
 *   - Status Indicator LED (GPIO 2)
 *
 * Protocol: Wi-Fi + Firebase Realtime Database HTTPS REST API
 * Destination JSON Node: /esp32_devices/esp32_node_01.json
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>

// =================================================================================
// 1. NETWORK & FIREBASE CONFIGURATION (REPLACE WITH YOUR CREDENTIALS)
// =================================================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";         // Replace with Wi-Fi Name
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";     // Replace with Wi-Fi Password

// Your Firebase Realtime Database Endpoint URL (without trailing slash)
const char* FIREBASE_HOST = "https://honeywell-hackathon-default-rtdb.firebaseio.com";
const char* DEVICE_ID     = "esp32_node_01";
const char* TARGET_ROOM   = "room_mfg_a";             // Room in Pygame Simulator
const float TARGET_POS_X  = 800.0;                   // World X coordinate
const float TARGET_POS_Y  = 500.0;                   // World Y coordinate

// =================================================================================
// 2. HARDWARE PIN DEFINITIONS
// =================================================================================
const int PIN_FLAME      = 15;   // Digital IR Flame Sensor Input (LOW = Flame Detected)
const int PIN_SMOKE_ADC  = 34;   // Analog MQ-2/MQ-135 Smoke Sensor Input (0 - 4095)
const int PIN_TEMP_ADC   = 35;   // Analog Temperature/Thermistor Input
const int PIN_LED_STATUS = 2;    // Built-in Blue LED

// Timing variables
unsigned long lastSendTime = 0;
const unsigned long sendInterval = 1000; // Send telemetry every 1000ms (1 second)

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n--- Honeywell ESP32 IoT Guidance Node Startup ---");

  // Configure Hardware Pins
  pinMode(PIN_FLAME, INPUT);
  pinMode(PIN_SMOKE_ADC, INPUT);
  pinMode(PIN_TEMP_ADC, INPUT);
  pinMode(PIN_LED_STATUS, OUTPUT);

  digitalWrite(PIN_LED_STATUS, LOW);

  // Connect to Wi-Fi
  Serial.print("Connecting to Wi-Fi: ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int attempt = 0;
  while (WiFi.status() != WL_CONNECTED && attempt < 30) {
    delay(500);
    Serial.print(".");
    digitalWrite(PIN_LED_STATUS, !digitalRead(PIN_LED_STATUS));
    attempt++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\n[Wi-Fi] Connected successfully!");
    Serial.print("[Wi-Fi] IP Address: ");
    Serial.println(WiFi.localIP());
    digitalWrite(PIN_LED_STATUS, HIGH);
  } else {
    Serial.println("\n[Wi-Fi] Failed to connect. Will retry during loop.");
  }
}

void loop() {
  if (millis() - lastSendTime >= sendInterval) {
    lastSendTime = millis();
    readSensorsAndSendToFirebase();
  }
}

void readSensorsAndSendToFirebase() {
  // Check Wi-Fi Connection
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[Wi-Fi] Reconnecting...");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    return;
  }

  // 1. Read IR Flame Sensor (Digital Input: Active LOW or Active HIGH based on sensor module)
  int flameVal = digitalRead(PIN_FLAME);
  bool flameDetected = (flameVal == LOW); // LOW indicates flame detected on standard IR modules

  // 2. Read Smoke / Gas Sensor (ADC 0 to 4095)
  int rawSmoke = analogRead(PIN_SMOKE_ADC);
  float smokeDensity = ((float)rawSmoke / 4095.0f); // Normalized smoke ratio (0.0 to 1.0)

  // 3. Read Temperature Sensor (Calculated estimation or raw thermistor scale)
  int rawTemp = analogRead(PIN_TEMP_ADC);
  float temperatureC = 25.0f + ((float)rawTemp / 4095.0f) * 75.0f; // Scale 25°C to 100°C

  // High hazard override test
  if (flameDetected) {
    temperatureC = max(temperatureC, 85.0f);
    smokeDensity = max(smokeDensity, 0.75f);
  }

  // Serial Monitor Debug Output
  Serial.printf("[Sensors] Temp: %.1f °C | Smoke: %.2f | Flame: %s\n",
                temperatureC, smokeDensity, flameDetected ? "🔥 DETECTED" : "CLEAR");

  // 4. Construct JSON Payload for Firebase REST API
  char jsonBuffer[380];
  snprintf(jsonBuffer, sizeof(jsonBuffer),
           "{"
             "\"device_id\":\"%s\","
             "\"room_id\":\"%s\","
             "\"pos\":[%.1f,%.1f],"
             "\"temperature\":%.2f,"
             "\"smoke_density\":%.2f,"
             "\"flame_detected\":%s,"
             "\"timestamp\":%lu"
           "}",
           DEVICE_ID, TARGET_ROOM, TARGET_POS_X, TARGET_POS_Y,
           temperatureC, smokeDensity,
           flameDetected ? "true" : "false",
           millis());

  // 5. Send HTTPS PUT request to Firebase Realtime Database
  WiFiClientSecure client;
  client.setInsecure(); // Skip TLS SSL certificate validation for demo compatibility

  HTTPClient http;
  String firebaseEndpoint = String(FIREBASE_HOST) + "/esp32_devices/" + String(DEVICE_ID) + ".json";

  if (http.begin(client, firebaseEndpoint)) {
    http.addHeader("Content-Type", "application/json");
    
    int httpResponseCode = http.PUT(jsonBuffer);

    if (httpResponseCode > 0) {
      Serial.printf("[Firebase] Data Sent! Response Code: %d\n", httpResponseCode);
      digitalWrite(PIN_LED_STATUS, HIGH);
    } else {
      Serial.printf("[Firebase] HTTP Error: %s\n", http.errorToString(httpResponseCode).c_str());
      digitalWrite(PIN_LED_STATUS, LOW);
    }
    http.end();
  }
}
