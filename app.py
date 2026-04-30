from flask import Flask, request, jsonify, send_file, send_from_directory
import anthropic
import io
import zipfile
import json
import uuid
import re
import os
import time
import threading
from datetime import datetime
import xml.etree.ElementTree as ET
from xml.dom import minidom

# Paden naar fixture libraries per console-merk
import platform as _platform
_IS_WINDOWS = _platform.system() == 'Windows'

def get_library_path(brand='grandMA3'):
    """Geef het pad naar de fixture library van het opgegeven console-merk."""
    if brand == 'grandMA3':
        if _IS_WINDOWS:
            return os.path.join(os.environ.get('PROGRAMDATA', 'C:/ProgramData'),
                                'MALightingTechnology', 'gma3', 'fixturetypes')
        return os.path.expanduser("~/MALightingTechnology/gma3_library/fixturetypes")
    # Andere merken: geen automatische library-save ondersteund
    return None

# Backwards compat
GMA3_LIBRARY = get_library_path('grandMA3')

# API key uit config.txt
def load_api_key():
    config_path = os.path.join(os.path.dirname(__file__), 'config.txt')
    try:
        with open(config_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith('ANTHROPIC_API_KEY=') and not line.startswith('#'):
                    key = line.split('=', 1)[1].strip()
                    if key and not key.startswith('sk-ant-api...'):
                        return key
    except FileNotFoundError:
        pass
    return None

app = Flask(__name__)

# ─────────────────────────────────────────────
# GDTF Attribute definities
# ─────────────────────────────────────────────
ATTRIBUTE_DEFS = {
    # ── Dimmer ──
    "Dimmer":               {"fg": "Dimmer",   "feat": "Dimmer",          "pretty": "Dim",            "unit": "None"},
    # ── Shutter / Strobe ──
    "Shutter1":                  {"fg": "Beam",  "feat": "Beam", "pretty": "Sh1",           "unit": "None"},
    "Shutter1Strobe":            {"fg": "Beam",  "feat": "Beam", "pretty": "Strobe1",       "unit": "Frequency",    "main": "Shutter1"},
    "Shutter1StrobePulseOpen":   {"fg": "Beam",  "feat": "Beam", "pretty": "Pulse Open1",   "unit": "Frequency",    "main": "Shutter1"},
    "Shutter1StrobePulseClose":  {"fg": "Beam",  "feat": "Beam", "pretty": "Pulse Close1",  "unit": "Frequency",    "main": "Shutter1"},
    "Shutter1StrobeRandom":      {"fg": "Beam",  "feat": "Beam", "pretty": "Random1",       "unit": "Frequency",    "main": "Shutter1"},
    "Shutter2":                  {"fg": "Beam",  "feat": "Beam", "pretty": "Sh2",           "unit": "None"},
    "Shutter2Strobe":            {"fg": "Beam",  "feat": "Beam", "pretty": "Strobe2",       "unit": "Frequency",    "main": "Shutter2"},
    "Shutter2StrobePulseOpen":   {"fg": "Beam",  "feat": "Beam", "pretty": "Pulse Open2",   "unit": "Frequency",    "main": "Shutter2"},
    "Shutter2StrobePulseClose":  {"fg": "Beam",  "feat": "Beam", "pretty": "Pulse Close2",  "unit": "Frequency",    "main": "Shutter2"},
    "Shutter2StrobeRandom":      {"fg": "Beam",  "feat": "Beam", "pretty": "Random2",       "unit": "Frequency",    "main": "Shutter2"},
    "Shutter3":                  {"fg": "Beam",  "feat": "Beam", "pretty": "Sh3",           "unit": "None"},
    "Shutter3Strobe":            {"fg": "Beam",  "feat": "Beam", "pretty": "Strobe3",       "unit": "Frequency",    "main": "Shutter3"},
    # ── Position ──
    "Pan":                  {"fg": "Position", "feat": "PanTilt",         "pretty": "P",              "unit": "Angle"},
    "Tilt":                 {"fg": "Position", "feat": "PanTilt",         "pretty": "T",              "unit": "Angle"},
    "PanRotate":            {"fg": "Position", "feat": "PanTilt",         "pretty": "P Rotate",       "unit": "AngularSpeed"},
    "TiltRotate":           {"fg": "Position", "feat": "PanTilt",         "pretty": "T Rotate",       "unit": "AngularSpeed"},
    "PanTiltDistance":      {"fg": "Position", "feat": "PanTilt",         "pretty": "Dist",           "unit": "None"},
    "PositionEffect":       {"fg": "Position", "feat": "PanTilt",         "pretty": "Pos FX",         "unit": "None"},
    "PositionEffectRate":   {"fg": "Position", "feat": "PanTilt",         "pretty": "Pos FX Rate",    "unit": "Frequency",    "main": "PositionEffect"},
    "PositionEffectFade":   {"fg": "Position", "feat": "PanTilt",         "pretty": "Pos FX Fade",    "unit": "Time",         "main": "PositionEffect"},
    "PositionMSpeed":       {"fg": "Position", "feat": "PanTilt",         "pretty": "Pos MSpeed",     "unit": "None"},
    # ── Color additive ──
    "ColorAdd_R":           {"fg": "Color",    "feat": "RGB",             "pretty": "R",              "unit": "ColorComponent"},
    "ColorAdd_G":           {"fg": "Color",    "feat": "RGB",             "pretty": "G",              "unit": "ColorComponent"},
    "ColorAdd_B":           {"fg": "Color",    "feat": "RGB",             "pretty": "B",              "unit": "ColorComponent"},
    "ColorAdd_W":           {"fg": "Color",    "feat": "RGB",             "pretty": "W",              "unit": "ColorComponent"},
    "ColorAdd_A":           {"fg": "Color",    "feat": "RGB",             "pretty": "A",              "unit": "ColorComponent"},
    "ColorAdd_UV":          {"fg": "Color",    "feat": "RGB",             "pretty": "UV",             "unit": "ColorComponent"},
    "ColorAdd_RY":          {"fg": "Color",    "feat": "RGB",             "pretty": "RY",             "unit": "ColorComponent"},
    "ColorAdd_GY":          {"fg": "Color",    "feat": "RGB",             "pretty": "GY",             "unit": "ColorComponent"},
    "ColorAdd_WW":          {"fg": "Color",    "feat": "RGB",             "pretty": "WW",             "unit": "ColorComponent"},
    "ColorAdd_CW":          {"fg": "Color",    "feat": "RGB",             "pretty": "CW",             "unit": "ColorComponent"},
    # ── Color subtractive ──
    "ColorSub_C":           {"fg": "Color",    "feat": "ColorMix",        "pretty": "C",              "unit": "ColorComponent"},
    "ColorSub_M":           {"fg": "Color",    "feat": "ColorMix",        "pretty": "M",              "unit": "ColorComponent"},
    "ColorSub_Y":           {"fg": "Color",    "feat": "ColorMix",        "pretty": "Y",              "unit": "ColorComponent"},
    # ── Color wheel / correction ──
    "Color1":               {"fg": "Color",    "feat": "Color",           "pretty": "C1",             "unit": "None"},
    "Color2":               {"fg": "Color",    "feat": "Color",           "pretty": "C2",             "unit": "None"},
    "CTC":                  {"fg": "Color",    "feat": "ColorCorrection", "pretty": "CTC",            "unit": "ColorComponent"},
    "CTB":                  {"fg": "Color",    "feat": "ColorCorrection", "pretty": "CTB",            "unit": "ColorComponent"},
    "CTO":                  {"fg": "Color",    "feat": "ColorCorrection", "pretty": "CTO",            "unit": "ColorComponent"},
    "Tint":                 {"fg": "Color",    "feat": "ColorCorrection", "pretty": "Tint",           "unit": "None"},
    "ColorMacro1":          {"fg": "Color",    "feat": "Color",           "pretty": "CMacro1",        "unit": "None"},
    "ColorMacro1Rate":      {"fg": "Color",    "feat": "Color",           "pretty": "CMacro1 Rate",   "unit": "Frequency",    "main": "ColorMacro1"},
    "HSB_Hue":              {"fg": "Color",    "feat": "HSB",             "pretty": "Hue",            "unit": "Angle"},
    "HSB_Saturation":       {"fg": "Color",    "feat": "HSB",             "pretty": "Sat",            "unit": "None"},
    "HSB_Brightness":       {"fg": "Color",    "feat": "HSB",             "pretty": "Bri",            "unit": "None"},
    "HSB_Quality":          {"fg": "Color",    "feat": "HSB",             "pretty": "Quality",        "unit": "None"},
    "ColorMixMode":         {"fg": "Color",    "feat": "ColorCorrection", "pretty": "ColorMix Mode",  "unit": "None"},
    # ── Gobo ──
    "Gobo1":                {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G1",             "unit": "None"},
    "Gobo1Pos":             {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G1 <>",          "unit": "Angle"},
    "Gobo1PosRotate":       {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G1 CR",          "unit": "AngularSpeed", "main": "Gobo1Pos"},
    "Gobo1PosShake":        {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G1 Shake",       "unit": "Frequency",    "main": "Gobo1Pos"},
    "Gobo2":                {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G2",             "unit": "None"},
    "Gobo2Pos":             {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G2 <>",          "unit": "Angle"},
    "Gobo2PosRotate":       {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G2 CR",          "unit": "AngularSpeed", "main": "Gobo2Pos"},
    "Gobo2PosShake":        {"fg": "Gobo",     "feat": "Gobo",            "pretty": "G2 Shake",       "unit": "Frequency",    "main": "Gobo2Pos"},
    # ── Animation wheel ──
    "AnimationWheel1":           {"fg": "Gobo",  "feat": "Gobo", "pretty": "Anim1",         "unit": "None"},
    "AnimationWheel1Pos":        {"fg": "Gobo",  "feat": "Gobo", "pretty": "Anim1 <>",      "unit": "Angle"},
    "AnimationWheel1PosRotate":  {"fg": "Gobo",  "feat": "Gobo", "pretty": "Anim1 CR",      "unit": "AngularSpeed", "main": "AnimationWheel1Pos"},
    # ── Beam / optics ──
    "Zoom":                 {"fg": "Focus",    "feat": "Focus",           "pretty": "Zoom",           "unit": "Angle"},
    "ZoomMSpeed":           {"fg": "Focus",    "feat": "Focus",           "pretty": "Zoom MSpeed",    "unit": "None"},
    "Focus1":               {"fg": "Focus",    "feat": "Focus",           "pretty": "Focus1",         "unit": "None"},
    "Focus1Distance":       {"fg": "Focus",    "feat": "Focus",           "pretty": "Focus1 Dist",    "unit": "Length"},
    "Iris":                 {"fg": "Beam",     "feat": "Beam",            "pretty": "Iris",           "unit": "None"},
    "IrisMSpeed":           {"fg": "Beam",     "feat": "Beam",            "pretty": "Iris MSpeed",    "unit": "None"},
    "IrisStrobe":           {"fg": "Beam",     "feat": "Beam",            "pretty": "Iris Strobe",    "unit": "Frequency",    "main": "Iris"},
    "IrisPulseOpen":        {"fg": "Beam",     "feat": "Beam",            "pretty": "Iris Pulse Open","unit": "Frequency",    "main": "Iris"},
    "IrisPulseClose":       {"fg": "Beam",     "feat": "Beam",            "pretty": "Iris Pulse Close","unit": "Frequency",   "main": "Iris"},
    "Frost1":               {"fg": "Beam",     "feat": "Beam",            "pretty": "Frost1",         "unit": "None"},
    "Frost2":               {"fg": "Beam",     "feat": "Beam",            "pretty": "Frost2",         "unit": "None"},
    "Prism1":               {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism1",         "unit": "None"},
    "Prism1Pos":            {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism1 Pos",     "unit": "AngularSpeed"},
    "Prism1PosRotate":      {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism1 Rot",     "unit": "AngularSpeed"},
    "Prism2":               {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism2",         "unit": "None"},
    "Prism2Pos":            {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism2 Pos",     "unit": "AngularSpeed"},
    "Prism2PosRotate":      {"fg": "Beam",     "feat": "Beam",            "pretty": "Prism2 Rot",     "unit": "AngularSpeed"},
    "BeamEffectIndexRotate":{"fg": "Beam",     "feat": "Beam",            "pretty": "Beam FX Rot",    "unit": "AngularSpeed"},
    "Focus2":               {"fg": "Focus",    "feat": "Focus",           "pretty": "Focus2",         "unit": "None"},
    "Focus2Distance":       {"fg": "Focus",    "feat": "Focus",           "pretty": "Focus2 Dist",    "unit": "Length"},
    # ── Shapers (blades) ──
    "Shaper1A":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade1A",        "unit": "Angle"},
    "Shaper1B":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade1B",        "unit": "Angle"},
    "Shaper2A":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade2A",        "unit": "Angle"},
    "Shaper2B":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade2B",        "unit": "Angle"},
    "Shaper3A":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade3A",        "unit": "Angle"},
    "Shaper3B":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade3B",        "unit": "Angle"},
    "Shaper4A":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade4A",        "unit": "Angle"},
    "Shaper4B":             {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Blade4B",        "unit": "Angle"},
    "ShaperRot":            {"fg": "Shapers",  "feat": "Shaper",          "pretty": "Shaper Rot",     "unit": "Angle"},
    # ── Effects ──
    "Effects1":             {"fg": "Control",  "feat": "Control",         "pretty": "Fx1",            "unit": "None"},
    "Effects1Rate":         {"fg": "Control",  "feat": "Control",         "pretty": "Fx1 Rate",       "unit": "Frequency",    "main": "Effects1"},
    "Effects1Fade":         {"fg": "Control",  "feat": "Control",         "pretty": "Fx1 Fade",       "unit": "Time",         "main": "Effects1"},
    "Effects2":             {"fg": "Control",  "feat": "Control",         "pretty": "Fx2",            "unit": "None"},
    "Effects2Rate":         {"fg": "Control",  "feat": "Control",         "pretty": "Fx2 Rate",       "unit": "Frequency",    "main": "Effects2"},
    "Effects2Fade":         {"fg": "Control",  "feat": "Control",         "pretty": "Fx2 Fade",       "unit": "Time",         "main": "Effects2"},
    # ── LED controle ──
    "LEDFrequency":         {"fg": "Control",  "feat": "Control",         "pretty": "LED Freq",       "unit": "Frequency"},
    "LEDFrequencyAdjust":   {"fg": "Control",  "feat": "Control",         "pretty": "LED Freq Adj",   "unit": "None"},
    # ── Control ──
    "Control1":             {"fg": "Control",  "feat": "Control",         "pretty": "Ctrl1",          "unit": "None"},
    "Control2":             {"fg": "Control",  "feat": "Control",         "pretty": "Ctrl2",          "unit": "None"},
    "Control3":             {"fg": "Control",  "feat": "Control",         "pretty": "Ctrl3",          "unit": "None"},
    "Control4":             {"fg": "Control",  "feat": "Control",         "pretty": "Ctrl4",          "unit": "None"},
    "ResetAll":             {"fg": "Control",  "feat": "Control",         "pretty": "Reset",          "unit": "None"},
    "Lamp":                 {"fg": "Control",  "feat": "Control",         "pretty": "Lamp",           "unit": "None"},
    "Fan1Mode":             {"fg": "Control",  "feat": "Control",         "pretty": "Fan",            "unit": "None"},
    "NoFeature":            {"fg": "Control",  "feat": "Control",         "pretty": "NoFeature",      "unit": "None"},
}

EXTRACTION_PROMPT = """Je bent een expert in DMX lichtarmaturen en GDTF bestanden. Analyseer alle bijgevoegde afbeeldingen van een armatuur handleiding.

Geef ALLEEN geldige JSON terug, geen andere tekst, in dit formaat:

{
  "manufacturer": "Fabrikantsnaam",
  "fixtureName": "Volledige naam armatuur",
  "shortName": "KorteNaam",
  "description": "Korte beschrijving",
  "beamType": "Wash",
  "pixelCount": 0,
  "weight": 5.2,
  "width": 300,
  "height": 500,
  "depth": 250,
  "panRange": 540,
  "tiltRange": 270,
  "luminousFlux": 15000,
  "powerConsumption": 350,
  "modes": [
    {
      "name": "Naam van de modus",
      "channels": [
        {
          "offset": 1,
          "name": "Kanaalnaam",
          "gdtfAttribute": "Dimmer",
          "resolution": "8bit",
          "ranges": [
            {"from": 0, "to": 255, "name": "Dimmer", "type": "linear"}
          ]
        }
      ]
    }
  ]
}

Regels voor beamType — kies ÉÉN van: Wash, Spot, Beam, Fresnel, PC, Glow, None
- Wash: LED wash, PAR, blinder, flood
- Spot: moving head met gobos en iris
- Beam: moving head met zeer smalle bundel (beam effect)
- Fresnel/PC: Fresnel of PC lens armatuur
- Glow: decoratief / geen bundel

Regels voor pixelCount: het aantal individueel adresseerbare pixels/leds. 0 als niet van toepassing.
- Bv. een 10-pixel LED bar met R/G/B per pixel → pixelCount: 10
- Een enkelvoudige LED PAR → pixelCount: 0

Regels voor afmetingen: in millimeter (bv. 300 = 30cm). Gebruik 0 als niet vermeld.
Regels voor panRange/tiltRange: totale hoek in graden (bv. 540 voor 270° links + 270° rechts). Gebruik 0 als niet vermeld.
Regels voor luminousFlux: in lumen. Gebruik 0 als niet vermeld.
Regels voor powerConsumption: in watt. Gebruik 0 als niet vermeld.

Regels voor gdtfAttribute — gebruik ALLEEN deze namen (gesorteerd per groep):

DIMMER: Dimmer

KRITIEK — "Dimmer" ALLEEN voor echte intensiteitskanalen:
- Gebruik "Dimmer" UITSLUITEND voor kanalen die lichtsterkte/helderheid direct regelen.
- NOOIT "Dimmer" voor: kleurcorrectie, tint, groencorrectie, frequentie, snelheid, modus-selectie, CTC, CTO.
- Bij twijfel → gebruik "NoFeature" of "Control1-4", NOOIT "Dimmer".
- Verkeerd gebruik geeft MA3-fout: "Duplicated attribute Dimmer" conflict!

BEAM: Shutter1, Shutter1Strobe, Shutter1StrobePulseOpen, Shutter1StrobePulseClose, Shutter1StrobeRandom,
  Shutter2, Shutter2Strobe, Shutter2StrobePulseOpen, Shutter2StrobePulseClose, Shutter2StrobeRandom,
  Shutter3, Shutter3Strobe

POSITION: Pan, Tilt, PanRotate, TiltRotate, PanTiltDistance,
  PositionEffect, PositionEffectRate, PositionEffectFade, PositionMSpeed

COLOR — additief: ColorAdd_R, ColorAdd_G, ColorAdd_B, ColorAdd_RY, ColorAdd_GY,
  ColorAdd_W, ColorAdd_WW, ColorAdd_CW, ColorAdd_A, ColorAdd_UV

COLOR — subtractief: ColorSub_C, ColorSub_M, ColorSub_Y

COLOR — overig: Color1, Color2, ColorMacro1, ColorMacro1Rate,
  HSB_Hue, HSB_Saturation, HSB_Brightness, HSB_Quality,
  CTC, CTB, CTO, Tint, ColorMixMode

GOBO: Gobo1, Gobo1Pos, Gobo1PosRotate, Gobo1PosShake,
  Gobo2, Gobo2Pos, Gobo2PosRotate, Gobo2PosShake,
  AnimationWheel1, AnimationWheel1Pos, AnimationWheel1PosRotate

BEAM OPTICS: Zoom, ZoomMSpeed, Focus1, Focus1Distance, Focus2, Focus2Distance,
  Iris, IrisMSpeed, IrisStrobe, IrisPulseOpen, IrisPulseClose,
  Frost1, Frost2, Prism1, Prism1Pos, Prism1PosRotate, Prism2, Prism2Pos, Prism2PosRotate,
  BeamEffectIndexRotate

SHAPER: Shaper1A, Shaper1B, Shaper2A, Shaper2B, Shaper3A, Shaper3B, Shaper4A, Shaper4B, ShaperRot

EFFECTS: Effects1, Effects1Rate, Effects1Fade, Effects2, Effects2Rate, Effects2Fade

LED CONTROLE: LEDFrequency, LEDFrequencyAdjust

CONTROL: Control1, Control2, Control3, Control4, ResetAll, Lamp, Fan1Mode, NoFeature

Regels voor Shutter / Strobe kanalen — ZEER BELANGRIJK:
- Het EERSTE shutter/strobe kanaal krijgt "Shutter1"
- Een TWEEDE onafhankelijk shutter/strobe kanaal (apart lichtsysteem, aparte strobe buis, backplate, aux strip) krijgt "Shutter2"
- Moderne LED strobes hebben vaak: een hoofdstrobe (Shutter1) + een aparte strobe strip of achterplaat (Shutter2)
- Als een kanaal geometryGroup "aux" of "aux2" heeft EN het is een strobe/shutter → gebruik "Shutter2" (of "Shutter3" voor een derde systeem)
- Gebruik ranges EXACT zoals vermeld in de DMX tabel. Neem ALLEEN de ranges op die ook echt in de tabel staan.
- Voorbeeld met gesloten en open:
  Gesloten: {"from": 0, "to": 0, "name": "Closed", "type": "discrete"}
  Open: {"from": 1, "to": 9, "name": "Open", "type": "discrete"}
  Strobe: {"from": 10, "to": 255, "name": "Strobe", "type": "speed"}
- Voorbeeld zonder gesloten (Open begint op 0):
  Open: {"from": 0, "to": 19, "name": "Open", "type": "discrete"}
  Strobe: {"from": 20, "to": 255, "name": "Strobe", "type": "speed"}
- Het systeem kiest automatisch de eerste "Open" range als standaard (default). NOOIT "Closed" als default!
- Gebruik NOOIT "Shutter1Strobe" of "Shutter2Strobe" als gdtfAttribute voor eenvoudige strobe — dat wordt automatisch afgeleid.
- Wél "Shutter1StrobePulseOpen" gebruiken als een range specifiek "Opening pulse" of "Pulse open" heet.
- Wél "Shutter1StrobePulseClose" gebruiken als een range specifiek "Closing pulse" of "Pulse close" heet.
- Wél "Shutter1StrobeRandom" gebruiken als een range specifiek "Random strobe" of "Strobe random" heet.

Regels voor kleurcorrectie kanalen:
- "CTC" (Color Temperature Correction): kanaal dat wit kouder maakt (richting blauw). 0=neutraal/warm, 255=koud.
- "CTB" (Color Temperature Blue): kanaal specifiek voor blauw-correctie.
- "CTO" (Color Temperature Orange): kanaal dat wit warmer maakt (richting oranje). 0=neutraal, 255=warm.
- "Tint" (Green/Magenta Correction): groen/magenta balans. 0=Minus Green/Magenta, 128=Neutraal, 255=Plus Green.
  Gebruik "Tint" voor kanalen die "Green Correction", "Tint", "Plus/Minus Green" of "G/M Balance" heten.
- NIET "Control2" of "Control3" gebruiken voor kleurcorrectie — gebruik het juiste correctie-attribuut.

Regels voor ColorMacro:
- Gebruik "ColorMacro1" voor kanalen met genummerde kleur-macro's/presets (Macro 1, Macro 2, Color Preset 1...).
- "ColorMacro1Rate" voor een bijbehorend snelheidskanaal van de macro (Macro Speed, Macro Fade).

Regels voor LED frequentie kanalen:
- Gebruik "LEDFrequency" voor kanalen die de LED PWM-frequentie selecteren (LED Frequency Selection, LED Flicker, PWM Frequency)
- Gebruik "LEDFrequencyAdjust" voor het bijbehorende fijn-instelling kanaal (LED Frequency Fine, Frequency Adjust)
- NIET "Control3" of "Control4" gebruiken als het specifiek over LED-frequentie gaat

Regels voor PanRotate / TiltRotate:
- Gebruik "PanRotate" voor kanalen die continue rotatie snelheid van pan aansturen (Pan Infinite, Pan Speed, Pan Rotation)
- Gebruik "TiltRotate" voor kanalen die continue rotatie snelheid van tilt aansturen (Tilt Infinite, Tilt Speed, Tilt Rotation)
- Dit zijn aparte kanalen naast Pan/Tilt — niet als vervanging!
- Range type: "speed" (bv. 128=stop, 1-127=CW, 129-255=CCW)

KRITIEK — 16-bit fijn-kanalen correct herkennen:
- Als de DMX tabel "Dimmer" gevolgd door "Dimmer Fine" toont (of "Pan"+"Pan Fine", "Tilt"+"Tilt Fine", "Hue"+"Hue Fine", etc.):
  → het EERSTE kanaal krijgt resolution "16bit" (grof/MSB)
  → het TWEEDE kanaal krijgt resolution "fine" (fijn/LSB)
  → BEIDE houden HETZELFDE gdtfAttribute (bv. beide "Dimmer", beide "Pan")
  → het fijn-kanaal krijgt GEEN ranges (lege array [])
- Namen die altijd "fine" betekenen: "... Fine", "... fine", "... LSB", "... low", "... lo"
- Namen die altijd "16bit" (grof) betekenen: "... MSB", "... high", "... hi", als er een bijhorend fine-kanaal bestaat
- NOOIT twee aparte kanalen met hetzelfde gdtfAttribute en beide resolution "8bit" als er een fine-kanaal bij hoort
- NOOIT een fine-kanaal een ander gdtfAttribute geven dan het bijbehorende grof-kanaal

Regels voor resolution (samenvatting):
- "8bit" voor normale 8-bit kanalen (geen fijn-kanaal aanwezig voor dit attribuut)
- "16bit" voor het grof-kanaal (MSB) van een 16-bit paar — alleen als er ook een fine-kanaal bestaat
- "fine" voor het fijn-kanaal (LSB) van een 16-bit paar

Regels voor ranges type:
- "linear" voor geleidelijke regeling (0-255 = dimmen)
- "discrete" voor vaste waarden met labels (0-9=uit, 10-20=rood, etc.)
- "speed" voor snelheidsregeling (128=stop, 1-127=CW, 129-255=CCW)

KRITIEK — ranges volledigheid:
- Neem ALLE discrete waarden op, ook bij zeer lange lijsten (kleur-macro's, gel-filters, presets, scene-lijsten).
- Nooit afkorten, samenvatten of stoppen halverwege een lijst. Geen "..." of "etc." in de output.
- Elk rij in de DMX tabel = één range-entry: {"from": X, "to": X, "name": "...", "type": "discrete"}
- Voorbeeld kleur-macro met 160 waarden → exact 160 range-entries in de array.
- Als een kanaalwaarden-tabel meerdere pagina's beslaat: combineer alle pagina's en neem alle waarden op.

KRITIEK — kanaaltelling:
- Tel ALLE kanalen in de DMX tabel van een modus. Miss er geen.
- Als een tabel 14 rijen heeft → geef exact 14 channels terug.
- Fijn-kanalen (16-bit) zijn ook echte kanalen en tellen mee in het totaal.
- Controleer je telling voor je antwoordt.

Regels voor geometryGroup — optioneel veld voor fixtures met MEERDERE aparte LED-systemen:
- Laat weg (of gebruik "main") voor het hoofdsysteem (hoofdkleur pixels, primaire lichtbron)
- Gebruik "aux" voor een secundair LED-systeem (bv. achterkant strobe strip, rand-leds, backlight)
- Gebruik "aux2" voor een derde systeem, enz.
- Wanneer een kanaal tot een secundair systeem behoort, voeg "geometryGroup": "aux" toe.
- Voorbeelden van kanalen die "aux" krijgen: Auxiliary Dimmer, Auxiliary Strobe, Auxiliary White 1-N
- Het eerste voorkomen van een kleurattribuut in een aux-groep = master (voor de hele strip)
- Daarna: individuele pixels. Bij enkel witte pixels: eerste = master, rest = per-pixel
- Gebruik "aux" ALLEEN als er werkelijk een apart adresseerbaar lichtsysteem is op het armatuur

Geef ALLE modi en ALLE kanalen terug die in de handleiding staan.
Als er geen DMX tabel zichtbaar is, geef dan terug: {}"""


STEP1_PROMPT = """Je bent een expert in DMX lichtarmaturen. Analyseer de bijgevoegde afbeeldingen van een armatuur handleiding.

Geef ALLEEN geldige JSON terug in dit exacte formaat:

{
  "manufacturer": "Fabrikantsnaam",
  "fixtureName": "Volledige naam armatuur",
  "shortName": "KorteNaam",
  "description": "Korte beschrijving",
  "beamType": "Wash",
  "pixelCount": 0,
  "weight": 5.2,
  "width": 300,
  "height": 500,
  "depth": 250,
  "panRange": 540,
  "tiltRange": 270,
  "luminousFlux": 15000,
  "powerConsumption": 350,
  "modes": [
    {
      "name": "Naam van de modus",
      "channelCount": 14,
      "pageHints": [0, 1]
    }
  ]
}

Regels:
- Geef ALLE modi (DMX modes/kanaaltellingen) terug die in de handleiding staan.
- "channelCount": exact aantal DMX kanalen in die modus (tel ook fine-kanalen mee).
- "pageHints": lijst van 0-gebaseerde indices van de afbeeldingen die de DMX tabel voor die modus bevatten.
  Welke afbeelding(en) tonen de DMX kanalen tabel voor die modus?
- Geef GEEN kanaaldetails — alleen de lijst van modi met hun kanaaltelling en paginaverwijzingen.
- Geef {} als er geen DMX tabel zichtbaar is."""


def _build_step2_prompt(fixture_info, mode_name, channel_count):
    """Bouw de prompt voor stap 2: per-modus kanaalextractie."""
    return f"""Je bent een expert in DMX lichtarmaturen en GDTF bestanden.

Armatuur: {fixture_info.get('manufacturer', '')} {fixture_info.get('fixtureName', '')}
Modus: {mode_name} ({channel_count} kanalen)

Analyseer de bijgevoegde afbeeldingen en geef de VOLLEDIGE kanaallijst voor modus "{mode_name}" terug.

Geef ALLEEN een geldige JSON array terug (geen object, geen andere tekst):

[
  {{
    "offset": 1,
    "name": "Kanaalnaam",
    "gdtfAttribute": "Dimmer",
    "resolution": "8bit",
    "ranges": [
      {{"from": 0, "to": 255, "name": "Dimmer", "type": "linear"}}
    ]
  }}
]

Regels voor gdtfAttribute — gebruik ALLEEN deze namen:

DIMMER: Dimmer

KRITIEK — "Dimmer" ALLEEN voor echte intensiteitskanalen:
- Gebruik "Dimmer" UITSLUITEND voor kanalen die lichtsterkte/helderheid direct regelen.
- NOOIT "Dimmer" voor: kleurcorrectie, tint, groencorrectie, frequentie, snelheid, modus-selectie, CTC, CTO.
- Bij twijfel → gebruik "NoFeature" of "Control1-4", NOOIT "Dimmer".
- Verkeerd gebruik geeft MA3-fout: "Duplicated attribute Dimmer" conflict!

BEAM: Shutter1, Shutter1Strobe, Shutter1StrobePulseOpen, Shutter1StrobePulseClose, Shutter1StrobeRandom,
  Shutter2, Shutter2Strobe, Shutter2StrobePulseOpen, Shutter2StrobePulseClose, Shutter2StrobeRandom,
  Shutter3, Shutter3Strobe

POSITION: Pan, Tilt, PanRotate, TiltRotate, PanTiltDistance,
  PositionEffect, PositionEffectRate, PositionEffectFade, PositionMSpeed

COLOR — additief: ColorAdd_R, ColorAdd_G, ColorAdd_B, ColorAdd_RY, ColorAdd_GY,
  ColorAdd_W, ColorAdd_WW, ColorAdd_CW, ColorAdd_A, ColorAdd_UV

COLOR — subtractief: ColorSub_C, ColorSub_M, ColorSub_Y

COLOR — overig: Color1, Color2, ColorMacro1, ColorMacro1Rate,
  HSB_Hue, HSB_Saturation, HSB_Brightness, HSB_Quality,
  CTC, CTB, CTO, Tint, ColorMixMode

GOBO: Gobo1, Gobo1Pos, Gobo1PosRotate, Gobo1PosShake,
  Gobo2, Gobo2Pos, Gobo2PosRotate, Gobo2PosShake,
  AnimationWheel1, AnimationWheel1Pos, AnimationWheel1PosRotate

BEAM OPTICS: Zoom, ZoomMSpeed, Focus1, Focus1Distance, Focus2, Focus2Distance,
  Iris, IrisMSpeed, IrisStrobe, IrisPulseOpen, IrisPulseClose,
  Frost1, Frost2, Prism1, Prism1Pos, Prism1PosRotate, Prism2, Prism2Pos, Prism2PosRotate,
  BeamEffectIndexRotate

SHAPER: Shaper1A, Shaper1B, Shaper2A, Shaper2B, Shaper3A, Shaper3B, Shaper4A, Shaper4B, ShaperRot

EFFECTS: Effects1, Effects1Rate, Effects1Fade, Effects2, Effects2Rate, Effects2Fade

LED CONTROLE: LEDFrequency, LEDFrequencyAdjust

CONTROL: Control1, Control2, Control3, Control4, ResetAll, Lamp, Fan1Mode, NoFeature

Regels voor Shutter / Strobe kanalen:
- Eerste shutter/strobe kanaal → "Shutter1"
- Tweede onafhankelijk shutter/strobe kanaal (aparte strip, backplate) → "Shutter2"
- NOOIT "Shutter1Strobe" of "Shutter2Strobe" als gdtfAttribute — wordt automatisch afgeleid uit ranges.
- Gebruik ranges EXACT zoals in de DMX tabel. Neem ALLEEN ranges op die echt in de tabel staan.
- Voorbeeld met gesloten:
  {{"from": 0, "to": 0, "name": "Closed", "type": "discrete"}}
  {{"from": 1, "to": 9, "name": "Open", "type": "discrete"}}
  {{"from": 10, "to": 255, "name": "Strobe", "type": "speed"}}
- Voorbeeld zonder gesloten (Open begint op 0):
  {{"from": 0, "to": 19, "name": "Open", "type": "discrete"}}
  {{"from": 20, "to": 255, "name": "Strobe", "type": "speed"}}
- De eerste "Open" range wordt automatisch als standaard gebruikt. NOOIT "Closed" als standaard!

Regels voor Tint / Kleurcorrectie:
- Gebruik "Tint" voor groen/magenta correctie kanalen (Green Correction, Tint, Plus/Minus Green)
- Gebruik "LEDFrequency" voor LED PWM-frequentie selectie kanalen
- Gebruik "LEDFrequencyAdjust" voor LED frequentie fine-aanpassing kanalen
- NIET "Control2/3/4" gebruiken als het specifiek om kleurcorrectie of LED-frequentie gaat

KRITIEK — 16-bit fijn-kanalen correct herkennen:
- Als de DMX tabel "X" gevolgd door "X Fine" toont (of "X MSB"+"X LSB", "X High"+"X Low"):
  → het EERSTE kanaal: resolution "16bit", zelfde gdtfAttribute als anders
  → het TWEEDE kanaal: resolution "fine", ZELFDE gdtfAttribute als het eerste, GEEN ranges ([])
- Voorbeelden van fine-kanaalnamen: "Dimmer Fine", "Pan Fine", "Tilt Fine", "Hue Fine", "Saturation Fine"
- NOOIT twee kanalen met hetzelfde gdtfAttribute en beide resolution "8bit" als er een fine-kanaal bij hoort
- NOOIT een ander gdtfAttribute geven aan een fine-kanaal dan aan het bijbehorende grof-kanaal

Regels voor resolution (samenvatting):
- "8bit" voor normale 8-bit kanalen zonder fine-partner
- "16bit" voor het grof-kanaal (MSB) — alleen als er ook een fine-kanaal bestaat
- "fine" voor het fijn-kanaal (LSB)

Regels voor ranges type:
- "linear" voor geleidelijke regeling
- "discrete" voor vaste waarden met labels
- "speed" voor snelheidsregeling (128=stop, 1-127=CW, 129-255=CCW)

Regels voor geometryGroup (optioneel):
- Laat weg voor het hoofdsysteem
- "aux" voor secundair LED-systeem (backplate, rand-leds, aux strip)
- "aux2" voor derde systeem

KRITIEK — ranges volledigheid:
- Neem ALLE discrete waarden op, ook bij zeer lange lijsten (kleur-macro's, gel-filters, presets).
- Nooit afkorten of stoppen halverwege. Geen "..." in de output.
- Elk rij in de DMX tabel = één range-entry.
- Als de tabel meerdere pagina's beslaat: combineer alle pagina's.

KRITIEK — kanaaltelling:
- Geef precies {channel_count} channels terug voor modus "{mode_name}".
- Fine-kanalen zijn ook echte kanalen en tellen mee.
- Controleer je telling voor je antwoordt.

Geef ALLEEN de JSON array terug, geen andere tekst."""


# Progress tracking voor twee-staps analyse (per request-thread)
_analyze_progress = {}
_analyze_progress_lock = threading.Lock()


def _set_progress(req_id, text):
    with _analyze_progress_lock:
        _analyze_progress[req_id] = text


def _clear_progress(req_id):
    with _analyze_progress_lock:
        _analyze_progress.pop(req_id, None)


# CIE xy coördinaten per kleurattribuut (voor MA3 3D kleurrendering)
EMITTER_DEFS = {
    # Color = "x,y,Y" (CIE 1931 chromaticiteit + relatieve helderheid, ZONDER accolades)
    'ColorAdd_R':  {'Name': 'Red',     'Color': '0.690000,0.308000,28.000000',  'WL': '630.000000'},
    'ColorAdd_G':  {'Name': 'Green',   'Color': '0.145000,0.716000,67.000000',  'WL': '532.000000'},
    'ColorAdd_B':  {'Name': 'Blue',    'Color': '0.136000,0.040000,5.000000',   'WL': '460.000000'},
    'ColorAdd_W':  {'Name': 'White',     'Color': '0.313000,0.337000,100.000000', 'WL': ''},
    'ColorAdd_WW': {'Name': 'WarmWhite','Color': '0.450000,0.408000,85.000000',  'WL': ''},
    'ColorAdd_CW': {'Name': 'CoolWhite','Color': '0.285000,0.295000,95.000000',  'WL': ''},
    'ColorAdd_A':  {'Name': 'Amber',   'Color': '0.580000,0.380000,14.000000',  'WL': '595.000000'},
    'ColorAdd_UV': {'Name': 'UV',      'Color': '0.167000,0.008000,2.000000',   'WL': '365.000000'},
    'ColorAdd_RY': {'Name': 'RedYellow','Color': '0.570000,0.420000,22.000000', 'WL': '590.000000'},
    'ColorAdd_GY': {'Name': 'GreenYellow','Color': '0.380000,0.600000,50.000000','WL': '565.000000'},
    'ColorSub_C':  {'Name': 'Cyan',    'Color': '0.225000,0.329000,15.000000',  'WL': ''},
    'ColorSub_M':  {'Name': 'Magenta', 'Color': '0.321000,0.154000,8.000000',   'WL': ''},
    'ColorSub_Y':  {'Name': 'Yellow',  'Color': '0.419000,0.505000,18.000000',  'WL': ''},
    'CTC':         {'Name': 'CTC',     'Color': '0.313000,0.337000,100.000000', 'WL': ''},
    'CTO':         {'Name': 'CTO',     'Color': '0.420000,0.390000,100.000000', 'WL': ''},
}


def sanitize(text):
    return re.sub(r'[^\w\s\-]', '', str(text)).strip()


PIXEL_COLOR_ATTRS = {
    'ColorAdd_R','ColorAdd_G','ColorAdd_B','ColorAdd_W','ColorAdd_WW','ColorAdd_CW',
    'ColorAdd_A','ColorAdd_UV','ColorAdd_RY','ColorAdd_GY',
    'ColorSub_C','ColorSub_M','ColorSub_Y',
}

def _is_strobe_range(r):
    return 'strobe' in (r.get('name') or '').lower() or r.get('type') == 'speed'

def _detect_pixel_count(channels):
    """Telt hoe vaak kleurattributen herhaald worden → aantal pixels.
    Als alle kleurattributen even vaak voorkomen: dat is het pixelCount.
    Als sommige 1x meer voorkomen dan andere: de extra zijn master-kanalen,
    en het werkelijke pixelCount = minimum (zonder master)."""
    attr_counts = {}
    for ch in channels:
        if ch.get('resolution') == 'fine':
            continue
        attr = ch.get('gdtfAttribute', 'NoFeature')
        if attr in PIXEL_COLOR_ATTRS:
            attr_counts[attr] = attr_counts.get(attr, 0) + 1
    if not attr_counts:
        return 0
    max_count = max(attr_counts.values())
    min_count = min(attr_counts.values())
    # Als max > min: sommige attrs hebben een master-kanaal → aftrekken
    if max_count > min_count:
        return min_count
    return max_count

_FINE_NAME_RE = re.compile(r'\b(fine|lsb|low|lo)\b', re.IGNORECASE)
_FINE_STRIP_RE = re.compile(r'[\s_\-]*(fine|lsb|low|lo)\s*$', re.IGNORECASE)

def _auto_fix_fine_channels(channels):
    """Corrigeer automatisch 16-bit fine-kanalen die de AI als twee 8-bit kanalen heeft
    uitgelezen. Werkt ook als kanalen niet aaneengesloten zijn of het attribuut afwijkt.

    Strategie per potentieel fine-kanaal (naam bevat 'Fine/LSB/Low'):
      1. Zoek de dichtstbijzijnde voorgaande coarse met hetzelfde gdtfAttribute.
      2. Als niet gevonden: zoek op naam (strip 'Fine' → vergelijk met kanaal-naam).
      3. Als gevonden: zet coarse → '16bit', fine → 'fine', overneem gdtfAttribute van coarse.
    """
    fixed = [dict(ch) for ch in channels]

    for i, ch in enumerate(fixed):
        if not _FINE_NAME_RE.search(ch.get('name', '')):
            continue
        if ch.get('resolution', '8bit') == 'fine':
            # Fine al correct gemarkeerd — zorg dat het bijbehorende coarse ook '16bit' is.
            attr = ch.get('gdtfAttribute', 'NoFeature')
            base_name = _FINE_STRIP_RE.sub('', ch.get('name', '')).strip().lower()
            # Zoek het coarse-kanaal: zelfde attribuut, geen fine-naam, offset voor dit kanaal
            best_coarse = None
            for other in fixed:
                if other is ch or other.get('resolution') == 'fine':
                    continue
                if _FINE_NAME_RE.search(other.get('name', '')):
                    continue
                attr_match = (attr != 'NoFeature' and other.get('gdtfAttribute') == attr)
                name_match = other.get('name', '').strip().lower() == base_name
                if (attr_match or name_match) and other['offset'] < ch['offset']:
                    if best_coarse is None or other['offset'] > best_coarse['offset']:
                        best_coarse = other
            if best_coarse is not None:
                best_coarse['resolution'] = '16bit'
                if attr == 'NoFeature':
                    ch['gdtfAttribute'] = best_coarse.get('gdtfAttribute', 'NoFeature')
            continue
        if ch.get('resolution', '8bit') != '8bit':
            continue

        # Naam zonder het woord Fine/LSB/Low → basis voor naam-match
        base_name = _FINE_STRIP_RE.sub('', ch.get('name', '')).strip().lower()
        attr = ch.get('gdtfAttribute', 'NoFeature')

        best_j = None

        # Poging 1: zelfde gdtfAttribute, geen fine-naam, offset vóór dit kanaal
        for j, other in enumerate(fixed):
            if j == i:
                continue
            if other.get('resolution', '8bit') not in ('8bit', '16bit'):
                continue
            if _FINE_NAME_RE.search(other.get('name', '')):
                continue
            if other.get('gdtfAttribute') == attr and other['offset'] < ch['offset']:
                if best_j is None or other['offset'] > fixed[best_j]['offset']:
                    best_j = j

        # Poging 2: naam-match als attribuut niet overeenkwam
        if best_j is None:
            for j, other in enumerate(fixed):
                if j == i:
                    continue
                if other.get('resolution', '8bit') not in ('8bit', '16bit'):
                    continue
                if _FINE_NAME_RE.search(other.get('name', '')):
                    continue
                if other.get('name', '').strip().lower() == base_name and other['offset'] < ch['offset']:
                    if best_j is None or other['offset'] > fixed[best_j]['offset']:
                        best_j = j

        if best_j is not None:
            fixed[best_j]['resolution'] = '16bit'
            fixed[i]['resolution'] = 'fine'
            fixed[i]['ranges'] = []
            # Zorg dat fine hetzelfde attribuut heeft als coarse
            fixed[i]['gdtfAttribute'] = fixed[best_j].get('gdtfAttribute', attr)

    return fixed


def generate_gdtf_xml(data, has_thumbnail=False, custom_mesh_filename=None):
    """Genereer GDTF XML vanuit fixture data."""
    modes = data.get('modes', [])
    mesh_type = data.get('meshType', 'auto')  # auto, cylinder, moving_head

    # Fixture fysieke eigenschappen
    beam_type       = data.get('beamType', 'Wash')
    valid_beams     = {'Wash','Spot','Beam','Fresnel','PC','Glow','None'}
    if beam_type not in valid_beams:
        beam_type = 'Wash'
    weight          = float(data.get('weight') or 0)
    width           = float(data.get('width') or 0.3)    # al in meters (frontend doet mm/1000)
    height_m        = float(data.get('height') or 0.3)   # al in meters
    depth           = float(data.get('depth') or 0.3)    # al in meters
    pan_range       = float(data.get('panRange') or 0)
    tilt_range      = float(data.get('tiltRange') or 0)
    lumen           = float(data.get('luminousFlux') or 1000)
    watt            = float(data.get('powerConsumption') or 100)

    # Pixel detectie — handmatige override of automatisch
    first_mode_channels = modes[0].get('channels', []) if modes else []
    pixel_count = _detect_pixel_count(first_mode_channels)
    if data.get('pixelCount') and int(data.get('pixelCount', 0)) > 1:
        pixel_count = int(data['pixelCount'])

    # ── Hulpfunctie: pixel-count voor een reeks kanalen ──
    def _aux_pixel_count(chs):
        counts = {}
        for c in chs:
            a = c.get('gdtfAttribute', 'NoFeature')
            if a in PIXEL_COLOR_ATTRS:
                counts[a] = counts.get(a, 0) + 1
        if not counts:
            return 0
        mx, mn = max(counts.values()), min(counts.values())
        if len(counts) == 1:
            # Alleen één kleurtype (bv. alleen W): eerste = master, rest = pixels
            return max(mx - 1, 0)
        return mn if mx > mn else mx

    # Detecteer auxiliary geometry-groepen (geometryGroup != 'main')
    # Scan ALLE modi om de maximale pixelcount per groep te vinden
    # (sommige modi hebben meer pixels dan andere, bv. 24CH vs 62CH)
    aux_group_info = {}  # grp → {pixel_count, color_attr_counts}
    for mode in modes:
        for ch in mode.get('channels', []):
            if ch.get('resolution') == 'fine':
                continue
            grp = ch.get('geometryGroup', 'main')
            if not grp or grp == 'main':
                continue
            # Accumuleer kleurattribuut-counts per modus per groep
            if grp not in aux_group_info:
                aux_group_info[grp] = {'pixel_count': 0, 'color_attr_counts': {}}

    # Bereken pixelcount per groep per modus, sla het maximum op
    for mode in modes:
        grp_mode_counts = {}
        for ch in mode.get('channels', []):
            if ch.get('resolution') == 'fine':
                continue
            grp = ch.get('geometryGroup', 'main')
            if not grp or grp == 'main' or grp not in aux_group_info:
                continue
            a = ch.get('gdtfAttribute', 'NoFeature')
            if a in PIXEL_COLOR_ATTRS:
                if grp not in grp_mode_counts:
                    grp_mode_counts[grp] = {}
                grp_mode_counts[grp][a] = grp_mode_counts[grp].get(a, 0) + 1
        for grp, cnt in grp_mode_counts.items():
            n = _aux_pixel_count(
                [{'gdtfAttribute': a} for a, c in cnt.items() for _ in range(c)]
            )
            if n > aux_group_info[grp]['pixel_count']:
                aux_group_info[grp]['pixel_count'] = n
                aux_group_info[grp]['color_attr_counts'] = cnt

    # Detecteer of Shutter1 / Shutter2 / Shutter3 strobe-ranges hebben
    shutter_has_strobe = {}   # {'Shutter1': True/False, 'Shutter2': ..., 'Shutter3': ...}
    for mode in modes:
        for ch in mode.get('channels', []):
            a = ch.get('gdtfAttribute')
            if a in ('Shutter1', 'Shutter2', 'Shutter3'):
                if any(_is_strobe_range(r) for r in ch.get('ranges', [])):
                    shutter_has_strobe[a] = True
    has_shutter_strobe  = shutter_has_strobe.get('Shutter1', False)
    has_shutter2_strobe = shutter_has_strobe.get('Shutter2', False)
    has_shutter3_strobe = shutter_has_strobe.get('Shutter3', False)

    # Verzamel alle gebruikte attributen
    used_attrs = set()
    for mode in modes:
        for ch in mode.get('channels', []):
            attr = ch.get('gdtfAttribute', 'NoFeature')
            if attr and ch.get('resolution', '8bit') != 'fine':
                if attr not in ATTRIBUTE_DEFS:
                    attr = 'NoFeature'
                used_attrs.add(attr)
    if not used_attrs:
        used_attrs.add('NoFeature')

    # Voeg ShutterXStrobe toe als attribute als we strobe-ranges detecteren
    if has_shutter_strobe  and 'Shutter1' in used_attrs: used_attrs.add('Shutter1Strobe')
    if has_shutter2_strobe and 'Shutter2' in used_attrs: used_attrs.add('Shutter2Strobe')
    if has_shutter3_strobe and 'Shutter3' in used_attrs: used_attrs.add('Shutter3Strobe')

    # Voeg parent-attributen toe voor sub-attributen die een MainAttribute referentie hebben
    parent_attrs = set()
    for attr in list(used_attrs):
        d = ATTRIBUTE_DEFS.get(attr, ATTRIBUTE_DEFS['NoFeature'])
        if 'main' in d and d['main'] not in used_attrs and d['main'] in ATTRIBUTE_DEFS:
            parent_attrs.add(d['main'])
    all_attrs_for_xml = used_attrs | parent_attrs

    # Welke emitters zijn nodig?
    used_emitters = {attr: EMITTER_DEFS[attr] for attr in used_attrs if attr in EMITTER_DEFS}

    # Bouw feature groups structuur
    feature_groups = {}
    for attr in all_attrs_for_xml:
        d = ATTRIBUTE_DEFS.get(attr, ATTRIBUTE_DEFS['NoFeature'])
        fg, feat = d['fg'], d['feat']
        feature_groups.setdefault(fg, {}).setdefault(feat, set()).add(attr)

    # ── Root ──
    root = ET.Element('GDTF', DataVersion="1.2")
    ft = ET.SubElement(root, 'FixtureType',
        CanHaveChildren="Yes",
        Description=data.get('description', ''),
        FixtureTypeID=str(uuid.uuid4()).upper(),
        LongName=data.get('fixtureName', 'Unknown'),
        Manufacturer=data.get('manufacturer', 'Unknown'),
        Name=data.get('fixtureName', 'Unknown'),
        RefFT="",
        ShortName=data.get('shortName', 'Fix')[:10],
        Thumbnail="thumbnail" if has_thumbnail else "",
    )

    # ── AttributeDefinitions ──
    ad = ET.SubElement(ft, 'AttributeDefinitions')
    ET.SubElement(ad, 'ActivationGroups')

    fgs_el = ET.SubElement(ad, 'FeatureGroups')
    for fg_name in sorted(feature_groups):
        fg_el = ET.SubElement(fgs_el, 'FeatureGroup', Name=fg_name, Pretty=fg_name)
        for feat_name in sorted(feature_groups[fg_name]):
            ET.SubElement(fg_el, 'Feature', Name=feat_name)

    attrs_el = ET.SubElement(ad, 'Attributes')
    for attr in sorted(all_attrs_for_xml):
        d = ATTRIBUTE_DEFS.get(attr, ATTRIBUTE_DEFS['NoFeature'])
        ae = ET.SubElement(attrs_el, 'Attribute',
            Feature=f"{d['fg']}.{d['feat']}",
            Name=attr,
            PhysicalUnit=d['unit'],
            Pretty=d['pretty']
        )
        if 'main' in d:
            ae.set('MainAttribute', d['main'])

    # ── Wheels / PhysicalDescriptions ──
    ET.SubElement(ft, 'Wheels')
    phys = ET.SubElement(ft, 'PhysicalDescriptions')
    ET.SubElement(phys, 'ColorSpace', Mode="sRGB")
    ET.SubElement(phys, 'Filters')

    emitters_el = ET.SubElement(phys, 'Emitters')
    for attr in sorted(used_emitters):
        ed = used_emitters[attr]
        em_kwargs = {'Color': ed['Color'], 'DiodePart': '', 'Name': ed['Name']}
        if ed['WL']:
            em_kwargs['DominantWaveLength'] = ed['WL']
        ET.SubElement(emitters_el, 'Emitter', **em_kwargs)

    ET.SubElement(phys, 'DMXProfiles')
    ET.SubElement(phys, 'CRIs')
    ET.SubElement(phys, 'Connectors')
    props = ET.SubElement(phys, 'Properties')
    ET.SubElement(props, 'OperatingTemperature', High="40.000000", Low="0.000000")
    ET.SubElement(props, 'Weight', Value=f"{weight:.6f}")
    ET.SubElement(props, 'LegHeight', Value="0.000000")

    # ── Hulp: positiematrix ──
    IDENTITY = ("{1.000000,0.000000,0.000000,0.000000}"
                "{0.000000,1.000000,0.000000,0.000000}"
                "{0.000000,0.000000,1.000000,0.000000}"
                "{0,0,0,1}")
    # Vaste beam-afmetingen per mesh-type — gebaseerd op echte GDTF-bestanden
    # Beam radius = straal van de lens-schijf, beam_z_offset = positie binnen parent geometry
    if mesh_type == 'moving_head':
        beam_radius    = 0.060   # 12cm lens diameter
        beam_z_offset  = -0.130  # onderkant Head geometry
    elif mesh_type == 'moving_bar':
        beam_radius    = 0.025   # 5cm per-pixel lens
        beam_z_offset  = -0.035  # voorkant bar
    elif mesh_type == 'cylinder':
        beam_radius    = 0.070   # 14cm lens
        beam_z_offset  = -0.060  # voorkant cilinder-body
    else:
        beam_radius    = 0.075   # 15cm lens (box/wash)
        beam_z_offset  = -0.150  # voorkant box

    def make_pos(x=0.0, y=0.0, z=0.0):
        return (f"{{1.000000,0.000000,0.000000,{x:.6f}}}"
                f"{{0.000000,1.000000,0.000000,{y:.6f}}}"
                f"{{0.000000,0.000000,1.000000,{z:.6f}}}"
                f"{{0,0,0,1}}")

    BEAM_POS = make_pos(z=beam_z_offset)

    # ── Models ──
    # Vaste, realistische proporties per mesh-type — gebaseerd op echte GDTF-bestanden
    # (Showtec, SHEHDS, Briteq, Robe). Auto-scaling geeft te rare resultaten.
    # Beam = altijd een vlakke schijf (H=0.002), geen dikke cilinder.
    models_el = ET.SubElement(ft, 'Models')

    # Custom mesh: strip extensie voor het File attribuut (GDTF verwacht bestandsnaam zonder pad)
    custom_file = custom_mesh_filename.rsplit('.', 1)[0] if custom_mesh_filename else ""

    if mesh_type == 'moving_head':
        # Base1_1 / Yoke1_1 / Head1_1 = ingebouwde MA3 moving-head primitives
        ET.SubElement(models_el, 'Model', File=custom_file or "", Name="Body",
                      Height="0.130000", Length="0.320000",
                      PrimitiveType="Base1_1", Width="0.320000")
        ET.SubElement(models_el, 'Model', File="", Name="Yoke",
                      Height="0.380000", Length="0.160000",
                      PrimitiveType="Yoke1_1", Width="0.120000")
        ET.SubElement(models_el, 'Model', File="", Name="Head",
                      Height="0.280000", Length="0.250000",
                      PrimitiveType="Head1_1", Width="0.250000")
        ET.SubElement(models_el, 'Model', File="", Name="Beam",
                      Height="0.001000", Length="0.120000",
                      PrimitiveType="Cylinder", Width="0.120000")
    elif mesh_type == 'moving_bar':
        # Body = kleine beugel/mount, Bar = lange balk
        ET.SubElement(models_el, 'Model', File=custom_file or "", Name="Body",
                      Height="0.100000", Length="0.100000",
                      PrimitiveType="Cube", Width="0.100000")
        ET.SubElement(models_el, 'Model', File="", Name="Bar",
                      Height="0.070000", Length="0.070000",
                      PrimitiveType="Cube", Width="0.800000")
        if pixel_count > 1:
            px_w = round(0.800 / pixel_count, 6)
            ET.SubElement(models_el, 'Model', File="", Name="Pixel",
                          Height="0.060000", Length="0.060000",
                          PrimitiveType="Cube", Width=f"{px_w:.6f}")
        ET.SubElement(models_el, 'Model', File="", Name="Beam",
                      Height="0.002000", Length="0.050000",
                      PrimitiveType="Cylinder", Width="0.050000")
    elif mesh_type == 'cylinder':
        # Ronde PAR / follow spot — platte cilinder
        ET.SubElement(models_el, 'Model', File=custom_file or "", Name="Body",
                      Height="0.250000", Length="0.120000",
                      PrimitiveType="Cylinder", Width="0.250000")
        if pixel_count > 1:
            px_w = round(0.200 / pixel_count, 6)
            ET.SubElement(models_el, 'Model', File="", Name="Pixel",
                          Height=f"{px_w:.6f}", Length="0.020000",
                          PrimitiveType="Cylinder", Width=f"{px_w:.6f}")
        ET.SubElement(models_el, 'Model', File="", Name="Beam",
                      Height="0.002000", Length="0.140000",
                      PrimitiveType="Cylinder", Width="0.140000")
    else:
        # Box — LED PAR, blinder, flood, wash
        ET.SubElement(models_el, 'Model', File=custom_file or "", Name="Body",
                      Height="0.200000", Length="0.300000",
                      PrimitiveType="Cube", Width="0.300000")
        if pixel_count > 1:
            px_w = round(0.280 / pixel_count, 6)
            ET.SubElement(models_el, 'Model', File="", Name="Pixel",
                          Height="0.180000", Length="0.280000",
                          PrimitiveType="Cube", Width=f"{px_w:.6f}")
        ET.SubElement(models_el, 'Model', File="", Name="Beam",
                      Height="0.002000", Length="0.150000",
                      PrimitiveType="Cylinder", Width="0.150000")

    # Modellen voor elke auxiliary groep
    for grp, info in aux_group_info.items():
        gc = grp[0].upper() + grp[1:]   # "aux" → "Aux"
        n  = info['pixel_count']
        ET.SubElement(models_el, 'Model', File="", Name=f"{gc}Strip",
                      Height="0.060000", Length="0.060000",
                      PrimitiveType="Cube", Width="0.400000")
        if n > 0:
            apx_w = max(round(0.400 / n, 6), 0.015)
            ET.SubElement(models_el, 'Model', File="", Name=f"{gc}Pixel",
                          Height="0.050000", Length="0.050000",
                          PrimitiveType="Cube", Width=f"{apx_w:.6f}")

    # ── Geometries ──
    geos = ET.SubElement(ft, 'Geometries')

    # BeamAngle = kern van de bundel (50% intensiteit)
    # FieldAngle = rand van de bundel (10% intensiteit) — MOET groter zijn dan BeamAngle
    # MA3 gebruikt het verschil voor de zichtbare beam-cone in 3D
    _BEAM_ANGLES = {
        'Beam':    ('5.000000',   '10.000000'),   # zeer smalle, collimated beam
        'Spot':    ('20.000000',  '28.000000'),   # spot met gobo/iris
        'Wash':    ('30.000000',  '50.000000'),   # brede LED wash
        'Fresnel': ('20.000000',  '60.000000'),   # zachte rand
        'PC':      ('25.000000',  '55.000000'),   # pebble convex
        'Glow':    ('120.000000', '150.000000'),  # decoratief/achtergrond
        'None':    ('25.000000',  '40.000000'),   # fallback
    }
    _ba, _fa = _BEAM_ANGLES.get(beam_type, _BEAM_ANGLES['None'])

    def _add_beams_to(parent, n_pixels, px_w, l_per, w_per):
        """Voeg Beam/Pixel children toe aan een geometry element."""
        if n_pixels > 1:
            for i in range(n_pixels):
                x_off = (i - (n_pixels - 1) / 2.0) * px_w
                ET.SubElement(parent, 'Beam',
                    BeamAngle=_ba, BeamRadius=f"{beam_radius:.6f}", BeamType=beam_type,
                    ColorRenderingIndex="80", ColorTemperature="6000.000000",
                    FieldAngle=_fa, LampType="LED",
                    LuminousFlux=f"{l_per:.6f}",
                    Model="Pixel", Name=f"Pixel{i+1}", Position=make_pos(x=x_off, z=beam_z_offset),
                    PowerConsumption=f"{w_per:.6f}", RectangleRatio="1.000000", ThrowRatio="1.000000"
                )
        else:
            ET.SubElement(parent, 'Beam',
                BeamAngle=_ba, BeamRadius=f"{beam_radius:.6f}", BeamType=beam_type,
                ColorRenderingIndex="80", ColorTemperature="6000.000000",
                FieldAngle=_fa, LampType="LED",
                LuminousFlux=f"{lumen:.6f}", Model="Beam", Name="Beam", Position=BEAM_POS,
                PowerConsumption=f"{watt:.6f}", RectangleRatio="1.000000", ThrowRatio="1.000000"
            )

    # Vaste pixel-breedte per mesh type (zelfde als in Models sectie)
    if mesh_type == 'moving_bar':
        bar_total_w = 0.800
    elif mesh_type == 'cylinder':
        bar_total_w = 0.200
    else:
        bar_total_w = 0.280
    pixel_w   = bar_total_w / pixel_count if pixel_count > 1 else bar_total_w
    lumen_per = lumen / pixel_count if pixel_count > 1 else lumen
    watt_per  = watt  / pixel_count if pixel_count > 1 else watt

    def _add_aux_geometries(parent_geo):
        """Voeg auxiliary strip/pixel geometries toe als children van parent_geo."""
        AUX_BEAM_R = 0.018   # vaste 3.6cm lens per aux pixel
        AUX_STRIP_W = 0.400  # totale breedte aux strip
        for grp, info in aux_group_info.items():
            gc = grp[0].upper() + grp[1:]
            n  = info['pixel_count']
            strip = ET.SubElement(parent_geo, 'Geometry',
                                  Model=f"{gc}Strip", Name=f"{gc}Strip", Position=IDENTITY)
            if n > 0:
                apx_w = max(AUX_STRIP_W / n, 0.015)
                for i in range(n):
                    x_off = (i - (n - 1) / 2.0) * apx_w
                    ET.SubElement(strip, 'Beam',
                        BeamAngle="15.000000", BeamRadius=f"{AUX_BEAM_R:.6f}", BeamType="Wash",
                        ColorRenderingIndex="80", ColorTemperature="6000.000000",
                        FieldAngle="25.000000", LampType="LED",
                        LuminousFlux=f"{lumen/max(n,1):.6f}",
                        Model=f"{gc}Pixel", Name=f"{gc}Pixel{i+1}",
                        Position=make_pos(x=x_off, z=0.030),
                        PowerConsumption=f"{watt/max(n,1):.6f}",
                        RectangleRatio="1.000000", ThrowRatio="1.000000"
                    )

    if mesh_type == 'moving_head':
        base_geo = ET.SubElement(geos, 'Geometry', Model="Body", Name="Body", Position=IDENTITY)
        # Axis = roterend element (vereist door GDTF 1.2 spec voor Pan/Tilt bewegende delen)
        yoke_geo = ET.SubElement(base_geo, 'Axis', Model="Yoke", Name="Yoke", Position=IDENTITY)
        head_geo = ET.SubElement(yoke_geo, 'Axis', Model="Head", Name="Head", Position=IDENTITY)
        ET.SubElement(head_geo, 'Beam',
            BeamAngle=_ba, BeamRadius=f"{beam_radius:.6f}", BeamType=beam_type,
            ColorRenderingIndex="80", ColorTemperature="6000.000000",
            FieldAngle=_fa, LampType="LED",
            LuminousFlux=f"{lumen:.6f}", Model="Beam", Name="Beam", Position=BEAM_POS,
            PowerConsumption=f"{watt:.6f}", RectangleRatio="1.000000", ThrowRatio="1.000000"
        )
        _add_aux_geometries(base_geo)
    elif mesh_type == 'moving_bar':
        body_geo = ET.SubElement(geos, 'Geometry', Model="Body", Name="Body", Position=IDENTITY)
        bar_geo  = ET.SubElement(body_geo, 'Geometry', Model="Bar", Name="Bar", Position=IDENTITY)
        _add_beams_to(bar_geo, pixel_count, pixel_w, lumen_per, watt_per)
        _add_aux_geometries(body_geo)
    else:
        body_geo = ET.SubElement(geos, 'Geometry', Model="Body", Name="Body", Position=IDENTITY)
        _add_beams_to(body_geo, pixel_count, pixel_w, lumen_per, watt_per)
        _add_aux_geometries(body_geo)

    # ── DMX Modes ──
    dmx_modes_el = ET.SubElement(ft, 'DMXModes')

    for mode in modes:
        mode_el = ET.SubElement(dmx_modes_el, 'DMXMode',
            Geometry="Body", Name=mode.get('name', 'Default'))
        chs_el = ET.SubElement(mode_el, 'DMXChannels')

        channels = _auto_fix_fine_channels(mode.get('channels', []))

        # Bouw 16-bit paren — per attribuut coarse+fine koppelen op offset-volgorde.
        # We eisen NIET dat ze aaneengesloten zijn: sommige fixtures hebben alle
        # coarse-kanalen vooraan en alle fine-kanalen achteraan.
        fine_offsets = set()
        coarse_to_fine = {}
        attrs_with_fine = set(
            ch.get('gdtfAttribute') for ch in channels if ch.get('resolution') == 'fine'
        )
        for attr_key in attrs_with_fine:
            coarses = sorted(
                [c['offset'] for c in channels
                 if c.get('gdtfAttribute') == attr_key and c.get('resolution') == '16bit'],
            )
            fines = sorted(
                [c['offset'] for c in channels
                 if c.get('gdtfAttribute') == attr_key and c.get('resolution') == 'fine'],
            )
            for coarse_off, fine_off in zip(coarses, fines):
                coarse_to_fine[coarse_off] = fine_off
                fine_offsets.add(fine_off)

        # Bijhouden welke pixel elk kleurattribuut al bezet (per modus)
        pixel_attr_counter = {}

        # Precompute: hoeveel keer komt elk kleurattribuut voor in MAIN groep
        color_attr_counts = {}
        for _c in channels:
            if _c.get('resolution') == 'fine':
                continue
            if _c.get('geometryGroup', 'main') != 'main':
                continue
            _a = _c.get('gdtfAttribute', 'NoFeature')
            if _a in PIXEL_COLOR_ATTRS:
                color_attr_counts[_a] = color_attr_counts.get(_a, 0) + 1

        # Per-modus teller voor aux groepen
        mode_aux_counters = {grp: {} for grp in aux_group_info}

        for ch in channels:
            if ch['offset'] in fine_offsets:
                continue

            attr = ch.get('gdtfAttribute', 'NoFeature')
            if attr not in ATTRIBUTE_DEFS:
                attr = 'NoFeature'

            resolution = ch.get('resolution', '8bit')
            is_16bit   = resolution == '16bit'
            fine_off   = coarse_to_fine.get(ch['offset'])
            offset_str = f"{ch['offset']},{fine_off}" if fine_off else str(ch['offset'])
            res_factor = 2 if is_16bit else 1
            max_val    = 65535 if is_16bit else 255

            COLOR_ATTRS = {'ColorAdd_R', 'ColorAdd_G', 'ColorAdd_B'}
            highlight = f"{max_val}/{res_factor}" if attr in {'Dimmer'} | COLOR_ATTRS else "None"

            # ── Geometry toewijzing ──
            ch_grp = ch.get('geometryGroup', 'main')

            if ch_grp != 'main' and ch_grp in aux_group_info:
                # ── Auxiliary geometry groep ──
                gc   = ch_grp[0].upper() + ch_grp[1:]
                info = aux_group_info[ch_grp]
                n_pix = info['pixel_count']
                g_attr_counts = info['color_attr_counts']
                ctr  = mode_aux_counters[ch_grp]

                if attr in PIXEL_COLOR_ATTRS and n_pix > 0:
                    pix_idx = ctr.get(attr, 0)
                    ctr[attr] = pix_idx + 1
                    total_for_attr = g_attr_counts.get(attr, 0)
                    has_master = total_for_attr > n_pix
                    if has_master and pix_idx == 0:
                        geo = f'{gc}Strip'
                    elif has_master:
                        geo = f'{gc}Pixel{min(pix_idx, n_pix)}'
                    else:
                        geo = f'{gc}Pixel{min(pix_idx + 1, n_pix)}'
                else:
                    geo = f'{gc}Strip'

            elif mesh_type == 'moving_head':
                if attr == 'Pan':
                    geo = 'Yoke'
                else:
                    geo = 'Head'
            elif mesh_type == 'moving_bar':
                if pixel_count > 1 and attr in PIXEL_COLOR_ATTRS:
                    pix_idx = pixel_attr_counter.get(attr, 0)
                    pixel_attr_counter[attr] = pix_idx + 1
                    total_for_attr = color_attr_counts.get(attr, 0)
                    has_master    = total_for_attr > pixel_count
                    is_group_color = total_for_attr < pixel_count  # 1 kanaal voor alle pixels → naar Bar
                    if is_group_color:
                        geo = 'Bar'
                    elif has_master and pix_idx == 0:
                        geo = 'Bar'
                    elif has_master:
                        geo = f'Pixel{min(pix_idx, pixel_count)}'
                    else:
                        geo = f'Pixel{min(pix_idx + 1, pixel_count)}'
                else:
                    geo = 'Bar'
            elif pixel_count > 1 and attr in PIXEL_COLOR_ATTRS:
                pix_idx = pixel_attr_counter.get(attr, 0)
                pixel_attr_counter[attr] = pix_idx + 1
                total_for_attr = color_attr_counts.get(attr, 0)
                has_master    = total_for_attr > pixel_count
                is_group_color = total_for_attr < pixel_count
                if is_group_color:
                    geo = 'Body'
                elif has_master and pix_idx == 0:
                    geo = 'Body'
                elif has_master:
                    geo = f'Pixel{min(pix_idx, pixel_count)}'
                else:
                    geo = f'Pixel{min(pix_idx + 1, pixel_count)}'
            else:
                geo = 'Body'

            emitter_name = used_emitters[attr]['Name'] if attr in used_emitters else attr

            # InitialFunction: voor Shutter met strobe → verwijzen naar "Open/Closed" CF
            if attr == 'Shutter1' and has_shutter_strobe:
                init_func = f"{geo}_Shutter1.Shutter1.Open/Closed"
            elif attr == 'Shutter2' and has_shutter2_strobe:
                init_func = f"{geo}_Shutter2.Shutter2.Open/Closed"
            elif attr == 'Shutter3' and has_shutter3_strobe:
                init_func = f"{geo}_Shutter3.Shutter3.Open/Closed"
            else:
                init_func = f"{geo}_{attr}.{attr}.{emitter_name}"

            ch_el = ET.SubElement(chs_el, 'DMXChannel',
                DMXBreak="1", Geometry=geo,
                Highlight=highlight,
                InitialFunction=init_func,
                Offset=offset_str)

            # Aux-dimmers zijn GEEN grand master — ze mogen onafhankelijk van de
            # hoofd-dimmer werken (aparte geometry branch).
            is_main_dimmer = (attr == 'Dimmer' and ch_grp == 'main')
            lc = ET.SubElement(ch_el, 'LogicalChannel',
                Attribute=attr, DMXChangeTimeLimit="0.000000",
                Master="Grand" if is_main_dimmer else "None",
                MibFade="0.000000", Snap="No")

            ranges = ch.get('ranges', [])

            # Fysieke waarden per attribuut
            # Center = (max_val+1)//2 → 128 voor 8-bit, 32768 voor 16-bit (= exact midden)
            if attr == 'Pan':
                phys_from = f"{-pan_range/2:.6f}" if pan_range else "-270.000000"
                phys_to   = f"{pan_range/2:.6f}"  if pan_range else "270.000000"
                default_val = (max_val + 1) // 2
            elif attr == 'Tilt':
                phys_from = f"{-tilt_range/2:.6f}" if tilt_range else "-135.000000"
                phys_to   = f"{tilt_range/2:.6f}"  if tilt_range else "135.000000"
                default_val = (max_val + 1) // 2
            elif attr in ('Shutter1', 'Shutter2', 'Shutter3') or attr in COLOR_ATTRS:
                phys_from, phys_to = "0.000000", "1.000000"
                if attr in ('Shutter1', 'Shutter2', 'Shutter3'):
                    # Default = eerste DMX waarde van de Open-range (nooit Closed of Strobe)
                    open_range = next(
                        (r for r in ranges
                         if not _is_strobe_range(r)
                         and 'closed' not in (r.get('name') or '').lower()),
                        None
                    )
                    default_val = int(open_range['from']) if open_range else 1
                    # MA3 3D gebruikt Highlight voor de preview-staat van elk kanaal.
                    # Factory GDTF (Robe) zet Shutter Highlight = Open DMX waarde;
                    # zonder dit blijft de shutter "closed" in 3D → geen zichtbare beam.
                    ch_el.set('Highlight', f"{default_val}/{res_factor}")
                else:
                    default_val = max_val
            else:
                phys_from, phys_to = "0.000000", "1.000000"
                default_val = 0

            # Stel de DMXChannel Default nu in (na berekening default_val)
            ch_el.set('Default', f"{default_val}/{res_factor}")

            # ── Shutter met strobe → meerdere ChannelFunctions ──
            shutter_strobe_attr = None
            strobe_map = {'Shutter1': 'Shutter1Strobe', 'Shutter2': 'Shutter2Strobe', 'Shutter3': 'Shutter3Strobe'}
            if attr in strobe_map and ranges and any(_is_strobe_range(r) for r in ranges):
                shutter_strobe_attr = strobe_map[attr]

            if shutter_strobe_attr:
                # Groepeer opeenvolgende ranges per type
                cf_groups = []
                for r in ranges:
                    cf_attr = shutter_strobe_attr if _is_strobe_range(r) else attr
                    if cf_groups and cf_groups[-1][0] == cf_attr:
                        cf_groups[-1][1].append(r)
                    else:
                        cf_groups.append([cf_attr, [r]])

                # Strobe frequentiebereik (Hz) — standaard LED PAR waarden
                STROBE_MIN_HZ = 0.3
                STROBE_MAX_HZ = 25.0

                for cf_attr, cf_ranges in cf_groups:
                    cf_name   = 'Strobe' if cf_attr == shutter_strobe_attr else 'Open/Closed'
                    dmx_start = cf_ranges[0].get('from', 0)

                    if cf_attr == shutter_strobe_attr:
                        p_from = f"{STROBE_MIN_HZ:.6f}"
                        p_to   = f"{STROBE_MAX_HZ:.6f}"
                    else:
                        p_from, p_to = phys_from, phys_to

                    cf = ET.SubElement(lc, 'ChannelFunction',
                        Attribute=cf_attr, CustomName="",
                        DMXFrom=f"{dmx_start}/{res_factor}",
                        Default=f"{default_val}/{res_factor}",
                        Max="1.000000", Min="0.000000",
                        Name=cf_name,
                        OriginalAttribute=ch.get('name', ''),
                        PhysicalFrom=p_from, PhysicalTo=p_to,
                        RealAcceleration="0.000000", RealFade="0.000000"
                    )

                    if cf_attr == shutter_strobe_attr:
                        # Genereer stappen van min→max strobe (zoals Robe), zodat
                        # MA3 een vloeiende Hz-interpolatie heeft.
                        STEPS = 8
                        for r in cf_ranges:
                            r_from_dmx = r.get('from', 0)
                            r_to_dmx   = r.get('to', max_val)
                            r_name     = (r.get('name') or 'Strobe')[:48]
                            for step in range(STEPS):
                                t       = step / (STEPS - 1)
                                dmx_val = round(r_from_dmx + t * (r_to_dmx - r_from_dmx))
                                hz_val  = STROBE_MIN_HZ + t * (STROBE_MAX_HZ - STROBE_MIN_HZ)
                                if step == 0:
                                    cs_name = f"{r_name} slow"
                                elif step == STEPS - 1:
                                    cs_name = f"{r_name} fast"
                                else:
                                    cs_name = ""
                                ET.SubElement(cf, 'ChannelSet',
                                    DMXFrom=f"{dmx_val}/{res_factor}",
                                    Name=cs_name,
                                    PhysicalFrom=f"{hz_val:.6f}",
                                    PhysicalTo=f"{hz_val:.6f}",
                                    WheelSlotIndex="0")
                    else:
                        # Shutter1 open/closed ranges — PhysicalFrom/To: 0=closed, 1=open
                        for r in cf_ranges:
                            r_name = (r.get('name') or '')[:64]
                            closed = any(x in r_name.lower()
                                         for x in ('clos', 'black', 'off', 'uit', 'dicht'))
                            phys_val = "0.000000" if closed else "1.000000"
                            ET.SubElement(cf, 'ChannelSet',
                                DMXFrom=f"{r.get('from', 0)}/{res_factor}",
                                Name=r_name,
                                PhysicalFrom=phys_val, PhysicalTo=phys_val,
                                WheelSlotIndex="0")

            # ── Normaal kanaal ──
            else:
                cf_kwargs = dict(
                    Attribute=attr, CustomName="",
                    DMXFrom=f"0/{res_factor}",
                    Default=f"{default_val}/{res_factor}",
                    Max="1.000000", Min="0.000000",
                    Name=emitter_name,
                    OriginalAttribute=ch.get('name', ''),
                    PhysicalFrom=phys_from, PhysicalTo=phys_to,
                    RealAcceleration="0.000000", RealFade="0.000000"
                )
                if attr in used_emitters:
                    cf_kwargs['Emitter'] = emitter_name

                if not ranges or (len(ranges) == 1 and ranges[0].get('type') == 'linear'):
                    cf = ET.SubElement(lc, 'ChannelFunction', **cf_kwargs)
                    ET.SubElement(cf, 'ChannelSet',
                        DMXFrom=f"0/{res_factor}", Name="Min", WheelSlotIndex="0")
                    ET.SubElement(cf, 'ChannelSet',
                        DMXFrom=f"{max_val}/{res_factor}", Name="Max", WheelSlotIndex="0")
                else:
                    cf = ET.SubElement(lc, 'ChannelFunction', **cf_kwargs)
                    for r in ranges:
                        dmx_from_r = r.get('from', 0)
                        rng_name   = (r.get('name') or '')[:64]
                        ET.SubElement(cf, 'ChannelSet',
                            DMXFrom=f"{dmx_from_r}/{res_factor}",
                            Name=rng_name, WheelSlotIndex="0")
                        if r.get('type') == 'linear' and r.get('to', dmx_from_r) != dmx_from_r:
                            ET.SubElement(cf, 'ChannelSet',
                                DMXFrom=f"{r['to']}/{res_factor}",
                                Name=f"{rng_name} max", WheelSlotIndex="0")

        # ── Virtuele dimmers voor per-pixel geometries (Offset="None") ──
        # Pixels hebben geen eigen fysiek DMX-dimmerkanaal; zonder virtuele dimmer
        # kan MA3 ze niet onafhankelijk naar zwart brengen (dim-FX werken niet).
        # Default=255/1 → standaard volledig aan, zodat master-dimmer de overall intensity
        # bepaalt en de virtuele pixel-dimmer het per-pixel niveau.

        def _add_virtual_dimmer(geo_name):
            """Voeg een virtueel Dimmer-kanaal toe voor een pixel-geometry (Offset=None).
            Formaat: {Geometry}_VirtualDimmer.Dimmer.Dim — zelfde patroon als echte GDTF bestanden."""
            init = f"{geo_name}_VirtualDimmer.Dimmer.Dim"
            vch = ET.SubElement(chs_el, 'DMXChannel',
                DMXBreak="1", Default="255/1", Geometry=geo_name,
                Highlight="255/1", InitialFunction=init, Offset="None")
            vlc = ET.SubElement(vch, 'LogicalChannel',
                Attribute="Dimmer", DMXChangeTimeLimit="0.000000",
                Master="None", MibFade="0.000000", Snap="No")
            vcf = ET.SubElement(vlc, 'ChannelFunction',
                Attribute="Dimmer", CustomName="", DMXFrom="0/1",
                Default="255/1", Max="1.000000", Min="0.000000",
                Name="Dim", OriginalAttribute="",
                PhysicalFrom="0.000000", PhysicalTo="1.000000",
                RealAcceleration="0.000000", RealFade="0.000000")
            ET.SubElement(vcf, 'ChannelSet', DMXFrom="0/1",   Name="", PhysicalFrom="0.000000", PhysicalTo="0.000000", WheelSlotIndex="0")
            ET.SubElement(vcf, 'ChannelSet', DMXFrom="255/1", Name="", PhysicalFrom="1.000000", PhysicalTo="1.000000", WheelSlotIndex="0")

        # Bijhouden welke geometries al een fysieke Dimmer hebben
        processed_geo_dimmers = set()
        for _ch in channels:
            if _ch.get('gdtfAttribute') == 'Dimmer' and _ch.get('resolution') != 'fine':
                # geo-naam wordt bepaald door dezelfde logica als boven — gebruik grp
                _grp = _ch.get('geometryGroup', 'main')
                if _grp == 'main':
                    processed_geo_dimmers.add('Bar' if mesh_type == 'moving_bar' else
                                              ('Head' if mesh_type == 'moving_head' else 'Body'))
                else:
                    _gc = _grp[0].upper() + _grp[1:]
                    processed_geo_dimmers.add(f"{_gc}Strip")

        # Relations Master pad = {Geometry}_{Attribute} (korte vorm, geen dots)
        # Follower = {Geometry}_{Attribute}.{Attribute}.{CFName} (volledige InitialFunction)
        main_dim_geo = ('Bar' if mesh_type == 'moving_bar' else
                        'Head' if mesh_type == 'moving_head' else 'Body')
        main_master_path = f"{main_dim_geo}_Dimmer"

        # Virtuele dimmers: alleen voor pixels met INDIVIDUELE kleurkanalen
        # (= minstens pixel_count kanalen per kleur → elk pixel heeft eigen kanaal)
        if pixel_count > 1:
            main_chs = [c for c in channels if c.get('geometryGroup', 'main') == 'main']
            pixel_attrs_in_mode = {
                c.get('gdtfAttribute')
                for c in main_chs
                if c.get('gdtfAttribute') in PIXEL_COLOR_ATTRS and c.get('resolution') != 'fine'
            }
            # Alleen individuele dimmers als er genoeg kleurkanalen zijn (1 per pixel)
            pixel_individual_attrs = {
                a for a in pixel_attrs_in_mode
                if color_attr_counts.get(a, 0) >= pixel_count
            }
            if pixel_individual_attrs:
                for i in range(pixel_count):
                    geo_px = f"Pixel{i+1}"
                    if geo_px not in processed_geo_dimmers:
                        _add_virtual_dimmer(geo_px)

        # Virtuele dimmers voor aux pixels
        for grp, info in aux_group_info.items():
            gc    = grp[0].upper() + grp[1:]
            n_pix = info['pixel_count']
            if n_pix < 1:
                continue
            grp_chs = [c for c in channels if c.get('geometryGroup') == grp]
            aux_color_attrs = {
                c.get('gdtfAttribute')
                for c in grp_chs
                if c.get('gdtfAttribute') in PIXEL_COLOR_ATTRS and c.get('resolution') != 'fine'
            }
            if aux_color_attrs:
                for i in range(n_pix):
                    geo_px = f"{gc}Pixel{i+1}"
                    if geo_px not in processed_geo_dimmers:
                        _add_virtual_dimmer(geo_px)

        # ── Relations (dimmer → pixels, inclusief virtuele pixel-dimmers) ──
        rels_el = ET.SubElement(mode_el, 'Relations')

        def _add_pixel_relations(master_path, pixel_geo, color_attrs_set):
            """Voeg Multiply-Relations toe van master-dimmer én virtuele pixel-dimmer naar kleuren.
            master_path: korte form {Geo}_{Attr} (Relations Master, geen dots)
            """
            for pat_attr in sorted(color_attrs_set):
                emn = used_emitters.get(pat_attr, {}).get('Name', pat_attr)
                follower = f"{pixel_geo}_{pat_attr}.{pat_attr}.{emn}"
                # Master dimmer (Bar/Body/Head) → pixel kleur
                ET.SubElement(rels_el, 'Relation',
                    Name=f"{master_path}→{pixel_geo}_{pat_attr}",
                    Master=master_path,
                    Follower=follower,
                    Type="Multiply")
                # Virtuele pixel dimmer → pixel kleur
                # {Geometry}_VirtualDimmer (korte form, geen dots)
                vdim_path = f"{pixel_geo}_VirtualDimmer"
                ET.SubElement(rels_el, 'Relation',
                    Name=f"{vdim_path}→{pixel_geo}_{pat_attr}",
                    Master=vdim_path,
                    Follower=follower,
                    Type="Multiply")

        # Main groep — alleen Relations als pixels individuele kleurkanalen hebben
        if pixel_count > 1:
            main_chs = [c for c in channels if c.get('geometryGroup', 'main') == 'main']
            has_dimmer = any(
                c.get('gdtfAttribute') == 'Dimmer' and c.get('resolution') != 'fine'
                for c in main_chs
            )
            if has_dimmer:
                pixel_attrs_in_mode = {
                    c.get('gdtfAttribute')
                    for c in main_chs
                    if c.get('gdtfAttribute') in PIXEL_COLOR_ATTRS and c.get('resolution') != 'fine'
                }
                pixel_individual_attrs = {
                    a for a in pixel_attrs_in_mode
                    if color_attr_counts.get(a, 0) >= pixel_count
                }
                if pixel_individual_attrs:
                    for i in range(pixel_count):
                        _add_pixel_relations(main_master_path, f"Pixel{i+1}", pixel_individual_attrs)

        # Aux groepen
        for grp, info in aux_group_info.items():
            gc    = grp[0].upper() + grp[1:]
            n_pix = info['pixel_count']
            if n_pix < 1:
                continue
            grp_chs = [c for c in channels if c.get('geometryGroup') == grp]
            has_aux_dim = any(
                c.get('gdtfAttribute') == 'Dimmer' and c.get('resolution') != 'fine'
                for c in grp_chs
            )
            if has_aux_dim:
                aux_color_attrs = {
                    c.get('gdtfAttribute')
                    for c in grp_chs
                    if c.get('gdtfAttribute') in PIXEL_COLOR_ATTRS and c.get('resolution') != 'fine'
                }
                aux_master_path = f"{gc}Strip_Dimmer"
                for i in range(n_pix):
                    _add_pixel_relations(aux_master_path, f"{gc}Pixel{i+1}", aux_color_attrs)

        ET.SubElement(mode_el, 'FTMacros')

    # ── Revisions ──
    revs = ET.SubElement(ft, 'Revisions')
    ET.SubElement(revs, 'Revision',
        Date=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        Text="Aangemaakt met GDTF Fixture Builder",
        UserID="0"
    )
    ET.SubElement(ft, 'FTPresets')
    ET.SubElement(ft, 'Protocols')

    # Pretty print
    raw = ET.tostring(root, encoding='unicode')
    pretty = minidom.parseString(raw).toprettyxml(indent="  ")
    lines = pretty.split('\n')
    xml_output = '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n' + '\n'.join(lines[1:])
    return xml_output


# ─────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')


def _robust_json_parse(json_str):
    """Parse JSON van AI-respons met herstel van veelvoorkomende fouten.
    Claude geeft soms JSON met letterlijke newlines/tabs in strings terug,
    of trailing komma's. Dit probeert het te repareren voor json.loads.
    """
    # Poging 1: directe parse
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        pass

    # Poging 2: vervang ongeëscapete control-tekens BINNEN strings
    def _fix_ctrl_chars(s):
        out = []
        in_str = False
        esc = False
        for ch in s:
            if esc:
                out.append(ch)
                esc = False
            elif ch == '\\' and in_str:
                out.append(ch)
                esc = True
            elif ch == '"':
                in_str = not in_str
                out.append(ch)
            elif in_str and ch == '\n':
                out.append('\\n')
            elif in_str and ch == '\r':
                out.append('\\r')
            elif in_str and ch == '\t':
                out.append('\\t')
            else:
                out.append(ch)
        return ''.join(out)

    try:
        return json.loads(_fix_ctrl_chars(json_str))
    except json.JSONDecodeError:
        pass

    # Poging 3: verwijder trailing komma's voor ] en }
    cleaned = re.sub(r',(\s*[}\]])', r'\1', json_str)
    try:
        return json.loads(_fix_ctrl_chars(cleaned))
    except json.JSONDecodeError:
        pass

    # Niet herstelbaar
    return None


def _call_claude(client, content, max_tokens=32000, retries=2):
    """Voer een Claude API call uit via streaming (vereist voor lange requests)."""
    last_err = None
    for attempt in range(retries):
        try:
            with client.messages.stream(
                model="claude-opus-4-6",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": content}]
            ) as stream:
                return stream.get_final_message()
        except anthropic.InternalServerError as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
        except anthropic.RateLimitError as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
    raise last_err


def _build_image_content(images):
    """Zet image-dicts om naar Claude content blokken."""
    return [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": img['mediaType'],
                "data": img['data']
            }
        }
        for img in images
    ]


@app.route('/api/analyze-progress', methods=['GET'])
def analyze_progress():
    req_id = request.args.get('id', '')
    with _analyze_progress_lock:
        text = _analyze_progress.get(req_id, '')
    return jsonify(text=text)


@app.route('/api/analyze', methods=['POST'])
def analyze():
    data = request.json or {}
    images = data.get('images', [])
    req_id = data.get('progressId', str(uuid.uuid4()))

    api_key = load_api_key()
    if not api_key:
        return jsonify(success=False,
            error="Geen API sleutel gevonden. Open config.txt en vul je sleutel in achter ANTHROPIC_API_KEY="), 400
    if not images:
        return jsonify(success=False, error="Geen afbeeldingen gestuurd."), 400

    try:
        client = anthropic.Anthropic(api_key=api_key)

        # ── Stap 1: Structuur-call ────────────────────────────────────────────
        _set_progress(req_id, "Stap 1/2 — structuur en modi analyseren…")
        step1_content = _build_image_content(images)
        step1_content.append({"type": "text", "text": STEP1_PROMPT})

        step1_resp = _call_claude(client, step1_content, max_tokens=4096)
        step1_text = step1_resp.content[0].text.strip()

        step1_match = re.search(r'\{[\s\S]*\}', step1_text)
        step1_data = _robust_json_parse(step1_match.group()) if step1_match else None

        # Als stap 1 mislukt of geen modi geeft → fallback naar enkelvoudige call
        if not step1_data or not step1_data.get('modes'):
            _set_progress(req_id, "Alternatieve analyse…")
            content = _build_image_content(images)
            content.append({"type": "text", "text": EXTRACTION_PROMPT})
            response = _call_claude(client, content, max_tokens=32000)
            text = response.content[0].text.strip()
            match = re.search(r'\{[\s\S]*\}', text)
            if not match:
                _clear_progress(req_id)
                return jsonify(success=False,
                    error="AI kon geen fixture data vinden. Probeer een duidelijkere foto van de DMX tabel."), 400
            fixture_data = _robust_json_parse(match.group())
            if not fixture_data or not fixture_data.get('modes'):
                _clear_progress(req_id)
                return jsonify(success=False,
                    error="Geen DMX tabel gevonden in de handleiding. Zorg dat de DMX kanalen tabel zichtbaar is."), 400
            _clear_progress(req_id)
            return jsonify(success=True, data=fixture_data)

        # ── Stap 2+: Per modus een aparte call ───────────────────────────────
        fixture_info = {k: v for k, v in step1_data.items() if k != 'modes'}
        modes_meta = step1_data.get('modes', [])
        parsed_modes = []
        total = len(modes_meta)

        def _extract_channels_from_text(text):
            """Haal een kanaallijst uit AI-tekst — probeert array en object-met-channels."""
            # Probeer bare array [...]
            arr_match = re.search(r'\[[\s\S]*\]', text)
            if arr_match:
                parsed = _robust_json_parse(arr_match.group())
                if isinstance(parsed, list) and parsed:
                    return parsed
            # Fallback: object met "channels" sleutel {"channels": [...]}
            obj_match = re.search(r'\{[\s\S]*\}', text)
            if obj_match:
                parsed = _robust_json_parse(obj_match.group())
                if isinstance(parsed, dict) and isinstance(parsed.get('channels'), list):
                    return parsed['channels'] or None
            return None

        for idx, mode_meta in enumerate(modes_meta):
            mode_name = mode_meta.get('name', f'Mode {idx + 1}')
            channel_count = mode_meta.get('channelCount', 0)
            page_hints = mode_meta.get('pageHints', [])

            _set_progress(req_id, f"Modus {idx + 1}/{total}: {mode_name} analyseren…")

            # Selecteer relevante afbeeldingen op basis van pageHints
            if page_hints:
                relevant_images = [images[i] for i in page_hints if 0 <= i < len(images)]
                if not relevant_images:
                    relevant_images = images
            else:
                relevant_images = images

            prompt_text = _build_step2_prompt(fixture_info, mode_name, channel_count)
            channels = None

            # Poging 1: pageHints afbeeldingen
            for attempt in range(2):
                try:
                    content2 = _build_image_content(relevant_images)
                    content2.append({"type": "text", "text": prompt_text})
                    resp2 = _call_claude(client, content2, max_tokens=32000)
                    channels = _extract_channels_from_text(resp2.content[0].text.strip())
                    if channels:
                        break
                except Exception:
                    pass
                if attempt == 0:
                    time.sleep(1)

            # Poging 2: als pageHints niet hielp, stuur alle afbeeldingen
            if not channels and relevant_images is not images:
                _set_progress(req_id, f"Modus {idx + 1}/{total}: {mode_name} — tweede poging met alle pagina's…")
                try:
                    content2 = _build_image_content(images)
                    content2.append({"type": "text", "text": prompt_text})
                    resp2 = _call_claude(client, content2, max_tokens=32000)
                    channels = _extract_channels_from_text(resp2.content[0].text.strip())
                except Exception:
                    pass

            parsed_modes.append({"name": mode_name, "channels": channels or []})

        # ── Resultaat samenvoegen ──────────────────────────────────────────────
        fixture_data = dict(fixture_info)
        fixture_data['modes'] = parsed_modes

        _clear_progress(req_id)

        # Als twee-staps volledig mislukt: val terug op enkelvoudige call
        if all(not m.get('channels') for m in parsed_modes):
            _set_progress(req_id, "Alternatieve analyse (enkelvoudig)…")
            content = _build_image_content(images)
            content.append({"type": "text", "text": EXTRACTION_PROMPT})
            response = _call_claude(client, content, max_tokens=32000)
            text = response.content[0].text.strip()
            match = re.search(r'\{[\s\S]*\}', text)
            if not match:
                _clear_progress(req_id)
                return jsonify(success=False,
                    error="AI kon geen fixture data vinden. Probeer een duidelijkere foto van de DMX tabel."), 400
            fixture_data = _robust_json_parse(match.group())
            if not fixture_data or not fixture_data.get('modes'):
                _clear_progress(req_id)
                return jsonify(success=False,
                    error="Geen DMX tabel gevonden in de handleiding. Zorg dat de DMX kanalen tabel zichtbaar is."), 400
            _clear_progress(req_id)
            return jsonify(success=True, data=fixture_data)

        return jsonify(success=True, data=fixture_data)

    except anthropic.AuthenticationError:
        _clear_progress(req_id)
        return jsonify(success=False,
            error="Ongeldige API sleutel. Controleer je Anthropic API sleutel op console.anthropic.com."), 401
    except anthropic.RateLimitError:
        _clear_progress(req_id)
        return jsonify(success=False,
            error="API limiet bereikt. Probeer het over enkele seconden opnieuw."), 429
    except json.JSONDecodeError as e:
        _clear_progress(req_id)
        return jsonify(success=False, error=f"Kon de AI respons niet verwerken: {str(e)}"), 500
    except Exception as e:
        _clear_progress(req_id)
        return jsonify(success=False, error=f"Fout: {str(e)}"), 500


def is_local():
    """Geeft True als het verzoek van dezelfde machine komt."""
    return request.remote_addr in ('127.0.0.1', '::1')


@app.route('/api/generate', methods=['POST'])
def generate():
    fixture_data = request.json
    if not fixture_data:
        return jsonify(success=False, error="Geen fixture data."), 400

    try:
        import base64 as b64mod
        thumbnail_b64  = fixture_data.pop('thumbnail', '') or ''
        custom_mesh    = fixture_data.pop('customMesh', None) or None
        has_thumbnail  = bool(thumbnail_b64)
        has_custom_mesh = bool(custom_mesh and custom_mesh.get('data'))

        gdtf_xml = generate_gdtf_xml(
            fixture_data,
            has_thumbnail=has_thumbnail,
            custom_mesh_filename=custom_mesh.get('filename') if has_custom_mesh else None,
        )

        mfr = sanitize(fixture_data.get('manufacturer', 'Unknown'))
        name = sanitize(fixture_data.get('fixtureName', 'Unknown'))
        version = datetime.now().strftime("%Y-%m-%d")
        filename = f"{mfr}@{name}@{version}.gdtf"

        # Bouw ZIP in geheugen — MA3 vereist ZIP_STORED (geen compressie)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as zf:
            zf.writestr('description.xml', gdtf_xml.encode('utf-8'))
            if has_thumbnail:
                raw = thumbnail_b64.split(',')[-1]
                zf.writestr('thumbnail.png', b64mod.b64decode(raw))
            if has_custom_mesh:
                # Mesh bestand in models/ map (GDTF conventie)
                raw = custom_mesh['data'].split(',')[-1]
                mesh_fn = custom_mesh.get('filename', 'model.3ds')
                zf.writestr(f'models/{mesh_fn}', b64mod.b64decode(raw))
        zip_bytes = buf.getvalue()

        # Sla op in console library — alleen als verzoek van localhost komt
        console_brand = fixture_data.get('consoleBrand', 'grandMA3')
        saved_to_library = False
        library_path = None
        lib_dir = get_library_path(console_brand) if is_local() else None
        if lib_dir and os.path.isdir(lib_dir):
            library_path = os.path.join(lib_dir, filename)
            with open(library_path, 'wb') as f:
                f.write(zip_bytes)
            saved_to_library = True
            print(f"✓ Opgeslagen in {console_brand} library: {filename}")

        # Stuur ook terug als download (voor backup / als library niet gevonden)
        response = send_file(
            io.BytesIO(zip_bytes),
            mimetype='application/octet-stream',
            as_attachment=True,
            attachment_filename=filename,
        )
        response.headers['X-Saved-To-Library'] = 'true' if saved_to_library else 'false'
        response.headers['X-Library-Path'] = library_path or ''
        response.headers['Access-Control-Expose-Headers'] = 'X-Saved-To-Library, X-Library-Path, Content-Disposition'
        return response

    except Exception as e:
        import traceback
        return jsonify(success=False, error=f"{type(e).__name__}: {str(e)}\n\n{traceback.format_exc()}"), 500


@app.route('/api/key-status', methods=['GET'])
def key_status():
    key = load_api_key()
    return jsonify(found=bool(key))


@app.route('/api/open-folder', methods=['POST'])
def open_folder():
    """Open de map in Finder (Mac) of Explorer (Windows) — alleen lokaal."""
    if not is_local():
        return jsonify(success=False, error="Niet toegestaan."), 403
    import subprocess, platform
    data = request.json or {}
    path = data.get('path', '')
    if not path or not os.path.exists(path):
        return jsonify(success=False, error="Pad niet gevonden."), 400
    try:
        folder = os.path.dirname(path) if os.path.isfile(path) else path
        if platform.system() == 'Windows':
            subprocess.Popen(['explorer', folder])
        else:
            subprocess.Popen(['open', folder])
        return jsonify(success=True)
    except Exception as e:
        return jsonify(success=False, error=str(e)), 500


@app.route('/api/library-status', methods=['GET'])
def library_status():
    """Library status — alleen zichtbaar als verzoek van localhost komt."""
    if not is_local():
        return jsonify(exists=False, path='')
    brand = request.args.get('brand', 'grandMA3')
    lib_dir = get_library_path(brand) or ''
    exists = bool(lib_dir) and os.path.isdir(lib_dir)
    return jsonify(exists=exists, path=lib_dir)


if __name__ == '__main__':
    import webbrowser, threading, time

    def open_browser():
        time.sleep(1.2)
        webbrowser.open('http://localhost:5174')

    threading.Thread(target=open_browser, daemon=True).start()
    import socket
    try:
        local_ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        local_ip = '...'
    print(f"\n⚡  GDTF Fixture Builder gestart")
    print(f"   Lokaal:   http://localhost:5174")
    print(f"   Netwerk:  http://{local_ip}:5174  ← gebruik dit op je telefoon\n")
    app.run(debug=False, port=5174, host='0.0.0.0')
