# Génère firmware/diagram.json : disposition lisible, étiquettes, alimentations en chaîne.
# Usage (depuis la racine du dépôt) : python firmware/outils/generer_diagramme.py firmware/diagram.json
import json, sys
parts, c = [], []
def part(t, i, top, left, **attrs): parts.append({"type": t, "id": i, "top": top, "left": left, "attrs": attrs})
def texte(i, top, left, s): part("wokwi-text", i, top, left, text=s)
def w(a, b, color="green", route=None): c.append([a, b, color, route or []])

part("wokwi-esp32-devkit-v1", "esp", 0, 0)
texte("t_titre", -150, -330, "PortGuard Twin · esp01 (zones Z1, Z2, Z4)")

# Capteurs : une ligne par zone, son à gauche, RF à droite (tourner = intensité)
LIGNES = [("z1", "Z1", -100), ("z2", "Z2", 20), ("z4", "Z4", 140)]
COL_SON, COL_RF = -330, -220
BROCHES = {"son_z1": "D34", "rf_z1": "D35", "son_z2": "D32", "rf_z2": "D33", "son_z4": "VP", "rf_z4": "VN"}
for z, Z, top in LIGNES:
    part("wokwi-potentiometer", f"son_{z}", top, COL_SON)
    part("wokwi-potentiometer", f"rf_{z}", top, COL_RF)
    texte(f"t_son_{z}", top - 22, COL_SON + 4, f"{Z} son")
    texte(f"t_rf_{z}", top - 22, COL_RF + 4, f"{Z} RF")
for pot, pin in BROCHES.items():
    w(f"{pot}:SIG", f"esp:{pin}", "green")
# alimentation en chaîne : son -> rf dans chaque ligne, puis rf_z1 -> rf_z2 -> rf_z4 -> ESP32
for z, _, _ in LIGNES:
    w(f"son_{z}:VCC", f"rf_{z}:VCC", "red"); w(f"son_{z}:GND", f"rf_{z}:GND", "black")
w("rf_z1:VCC", "rf_z2:VCC", "red"); w("rf_z2:VCC", "rf_z4:VCC", "red")
w("rf_z1:GND", "rf_z2:GND", "black"); w("rf_z2:GND", "rf_z4:GND", "black")
w("rf_z4:VCC", "esp:3V3", "red"); w("rf_z4:GND", "esp:GND.2", "black")

# Boutons (touches clavier 1 à 4), GND en chaîne
BOUTONS = [("b1", "blue", "B1 RID D1 (touche 1)", "1", "D25"), ("b2", "blue", "B2 RID D6 (touche 2)", "2", "D26"),
           ("b3", "red", "B3 inconnu (touche 3)", "3", "D27"), ("b4", "green", "B4 acquitter (touche 4)", "4", "D14")]
for k, (b, col, lab, key, pin) in enumerate(BOUTONS):
    part("wokwi-pushbutton", b, 290, -330 + k * 110, color=col, label=lab, key=key)
    w(f"{b}:1.l", f"esp:{pin}", "blue")
for (a, *_), (b, *_) in zip(BOUTONS, BOUTONS[1:]):
    w(f"{a}:2.r", f"{b}:2.l", "black")
w("b4:2.r", "esp:GND.2", "black")

# Sorties : OLED, LED de zone, sirène, caméra (servo), projecteur (relais + LED jaune)
part("board-ssd1306", "oled", -120, 170, i2cAddress="0x3c")
w("oled:SDA", "esp:D21", "blue"); w("oled:SCL", "esp:D22", "purple")
w("oled:VCC", "esp:3V3", "red"); w("oled:GND", "esp:GND.1", "black")

texte("t_leds", -10, 180, "LED zones  Z1   Z2   Z4")
for k, z in enumerate(("z1", "z2", "z4")):
    part("wokwi-neopixel", f"led_{z}", 15, 255 + k * 40)
w("esp:RX2", "led_z1:DIN", "violet"); w("led_z1:DOUT", "led_z2:DIN", "violet"); w("led_z2:DOUT", "led_z4:DIN", "violet")
for z in ("z1", "z2", "z4"):
    w(f"led_{z}:VDD", "esp:VIN", "red"); w(f"led_{z}:VSS", "esp:GND.1", "black")

texte("t_sirene", 50, 400, "Sirène")
part("wokwi-buzzer", "sirene", 70, 395, volume="0.1")
w("sirene:2", "esp:TX2", "orange"); w("sirene:1", "esp:GND.1", "black")

texte("t_camera", 70, 180, "Caméra (servo)")
part("wokwi-servo", "camera", 95, 180)
w("camera:PWM", "esp:D18", "orange"); w("camera:V+", "esp:VIN", "red"); w("camera:GND", "esp:GND.1", "black")

texte("t_projo", 240, 180, "Projecteur (relais + LED)")
part("wokwi-relay-module", "relais", 265, 180)
part("wokwi-resistor", "r_projo", 280, 320, value="220")
part("wokwi-led", "projecteur", 235, 400, color="yellow")
w("relais:IN", "esp:D19", "orange"); w("relais:VCC", "esp:VIN", "red"); w("relais:GND", "esp:GND.1", "black")
w("relais:COM", "esp:3V3", "red"); w("relais:NO", "r_projo:1", "yellow"); w("r_projo:2", "projecteur:A", "yellow")
w("projecteur:C", "esp:GND.1", "black")

w("esp:TX0", "$serialMonitor:RX", ""); w("esp:RX0", "$serialMonitor:TX", "")
d = {"version": 1, "author": "P2 · Omar Boulahjour (PortGuard Twin)", "editor": "wokwi",
     "parts": parts, "connections": c, "dependencies": {},
     "serialMonitor": {"display": "always", "newline": "lf"}}
with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as f:
    f.write(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
print(len(parts), "parts,", len(c), "connections")
